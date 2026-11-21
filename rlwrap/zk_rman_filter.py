#!/usr/bin/env python3
"""rlwrap filter of the SQL-Zauberkasten: tab completion in the rman prompt.

Started by rman.sh through rlwrap (rlwrap -z), see rlwrap/README.md.

    RMAN> sh<TAB>                                    ->  show / shutdown
    RMAN> backup <TAB><TAB>                          lists what may follow backup
    RMAN> backup tablespace <TAB><TAB>               lists the tablespaces of the database
    RMAN> list backup tag <TAB>                      lists the tags of the backups

What may follow is not described anywhere in RMAN, so the filter asks the RMAN parser: a statement that breaks off at a bad
word is answered with the list of the words that would have been accepted (see zk_rman.py). That needs no connection and
fits the RMAN that is used. The names (tablespaces, files, pluggable databases, tags, backup keys) are asked from the open
session with report schema and list backup summary, so they are the ones of the connection that is in use.

Only the Python standard library is used (Python 3.6 or newer).
"""

import os
import shlex
import sys
import time
import traceback

# no __pycache__ in the directory of the Zauberkasten
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import zk_rman  # noqa: E402

# the prompt of rman between statements; inside a statement or a run block it is 2>, 3> ...
PROMPT = 'RMAN> '
ASK_TIMEOUT = 5

# rlwrap is started with -e '' (nothing is added behind a completion), so a space is added here
SPACE = ' '

# commands behind which the names have to be asked again
CHANGING = ('backup', 'delete', 'change', 'crosscheck', 'catalog', 'connect', 'restore', 'recover', 'configure',
            'duplicate', 'drop', 'copy', 'register', 'switch', 'resync', 'run')


def debug(text):
    """Appends a line to the file in ZK_FILTER_DEBUG (to see what rlwrap and the filter say to each other)."""
    path = os.environ.get('ZK_FILTER_DEBUG')
    if path:
        try:
            with open(path, 'a') as handle:
                handle.write(text + '\n')
        except OSError:
            pass


def style(keyword, partial, text):
    """The case of the typed text: show/SHOW (RMAN is not case sensitive)."""
    typed = partial if partial else (text.split()[-1] if text.split() else '')
    return keyword.upper() if typed.isupper() else keyword.lower()


class Provider:
    """The names that an identifier or a number stands for. ask(question) gives the answer of the open rman session."""

    def __init__(self, ask, state, now=time.time):
        self.ask = ask
        self.state = state
        self.now = now
        self.cache = {}

    def forget(self):
        self.cache.clear()

    def usable(self):
        """Only at the prompt between statements: inside a statement the question would become a part of it."""
        return self.state.get('prompt') == PROMPT

    def run(self, command, ttl):
        entry = self.cache.get(command)
        if entry and self.now() - entry[0] < ttl:
            return entry[1]
        text = ''
        try:
            text = self.ask(command) or ''
        except Exception:  # noqa: BLE001
            debug('ask failed: ' + traceback.format_exc())
        zk_rman.forget_traces(text)
        self.cache[command] = (self.now(), text)
        return text

    def names(self, kind):
        if kind in zk_rman.STATIC_NAMES:
            return list(zk_rman.STATIC_NAMES[kind])
        if not self.usable():
            return []
        if kind in ('tablespace', 'datafile', 'pdb'):
            tablespaces, numbers, pdbs = zk_rman.parse_schema(self.run('report schema;', 30))
            return {'tablespace': tablespaces, 'datafile': numbers, 'pdb': pdbs}[kind]
        if kind in ('tag', 'backupkey'):
            keys, tags = zk_rman.parse_backups(self.run('list backup summary;', 30))
            return {'tag': tags, 'backupkey': keys}[kind]
        return []


def complete(line, prefix, completions, probe, provider, pending=''):
    """Completion handler: what the RMAN parser accepts at this place, otherwise rlwrap's own list (file names).

    rlwrap is started with -c, then prefix is the word as rlwrap breaks it (it also breaks at $ and -): the answers
    replace the prefix, a name like PDB$SEED:SYSTEM is cut accordingly.
    """
    prefix = prefix or ''
    before, partial = zk_rman.split_word(line)
    text = zk_rman.statement_text(pending, before)
    words = text.split()
    if line.lstrip().startswith(('@', '#')) or (words and words[0].lower() in zk_rman.PASS_THROUGH):
        return completions
    if not partial.endswith(prefix):
        return []
    cut = len(partial) - len(prefix)

    if not text:
        keywords, kinds = probe.commands(), []
    else:
        answer = probe.ask(text)
        if answer is None:
            return []
        keywords, kinds, _ = zk_rman.classify(answer)

    candidates = [style(keyword, partial, text) for keyword in keywords]
    if 'identifier' in kinds or 'integer' in kinds:
        kind = zk_rman.name_kind(text)
        if kind:
            candidates.extend(provider.names(kind))

    seen = set()
    result = []
    for candidate in candidates:
        if candidate in seen or not candidate.lower().startswith(partial.lower()):
            continue
        seen.add(candidate)
        result.append(candidate[cut:] + SPACE)
    if set(kinds) & set(zk_rman.QUOTED) and zk_rman.takes_file_name(text):
        result.extend(completions)  # a file name or a format: rlwrap completes file names
    return result


def find_rman():
    """The rman that rlwrap started, else the one of ORACLE_HOME or the PATH."""
    candidates = []
    try:
        candidates.append(shlex.split(os.environ.get('RLWRAP_COMMAND_LINE', ''))[0])
    except (IndexError, ValueError):
        pass
    if os.environ.get('ORACLE_HOME'):
        candidates.append(os.path.join(os.environ['ORACLE_HOME'], 'bin', 'rman'))
    for directory in os.environ.get('PATH', '').split(':'):
        candidates.append(os.path.join(directory, 'rman'))
    for candidate in candidates:
        if candidate and os.path.basename(candidate) == 'rman' and os.access(candidate, os.X_OK):
            return candidate
    return None


def main():
    # rlwrapfilter.py: the library of the rlwrap that is running (rman.sh hands it over in ZK_FILTERLIB)
    for variable in ('ZK_FILTERLIB', 'RLWRAP_FILTERDIR'):
        if os.environ.get(variable):
            sys.path.append(os.environ[variable])
    import rlwrapfilter

    flt = rlwrapfilter.RlwrapFilter()
    flt.help_text = ('rlwrap -z "python3 zk_rman_filter.py" rman\n'
                     'Tab completion for rman: what the RMAN parser accepts, names from the session (SQL-Zauberkasten)\n')
    state = {'prompt': '', 'pending': '', 'probe': None, 'provider': None, 'failed': False}

    def ask(question):
        return flt.cloak_and_dagger(question, PROMPT, ASK_TIMEOUT)

    def ensure():
        if state['probe'] is None and not state['failed']:
            binary = find_rman()
            if binary is None:
                state['failed'] = True
            else:
                runner = lambda script: zk_rman.run_rman(binary, script)  # noqa: E731
                state['probe'] = zk_rman.Probe(runner, zk_rman.cache_file_for(binary))
                state['provider'] = Provider(ask, state)
        return state['probe'], state['provider']

    # An error in here must never get in the way of rman: the input is passed on unchanged.
    def completion(line, prefix, completions):
        try:
            probe, provider = ensure()
            if probe is None:
                return completions
            result = complete(line, prefix, completions, probe, provider, state['pending'])
            probe.save()
            debug('completion line=%r prefix=%r pending=%r rlwrap=%d -> %r' % (
                line, prefix, state['pending'], len(completions), result[:6]))
            return result
        except Exception:  # noqa: BLE001
            debug('completion failed: ' + traceback.format_exc())
            return completions

    def prompt_handler(prompt):
        state['prompt'] = prompt
        if prompt == PROMPT:
            state['pending'] = ''
        return prompt

    def input_handler(line):
        # the lines of the statement that is not finished yet (the prompt is 2>, 3> ...)
        pending = (state['pending'] + ' ' + line).strip()
        state['pending'] = pending[pending.rindex(';') + 1:].strip() if ';' in pending else pending
        words = line.split()
        if state['provider'] is not None and words and words[0].lower().rstrip(';') in CHANGING:
            state['provider'].forget()
        return line

    flt.completion_handler = completion
    flt.prompt_handler = prompt_handler
    flt.input_handler = input_handler
    flt.run()


if __name__ == '__main__':
    main()
