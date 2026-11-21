#!/usr/bin/env python3
"""rlwrap filter of the SQL-Zauberkasten: tab completion in the dgmgrl prompt.

Started by dgmgrl.sh through rlwrap (rlwrap -z), see rlwrap/README.md.

    DGMGRL> sw<TAB>                          ->  switchover
    DGMGRL> switchover to <TAB><TAB>         lists the standby databases of the configuration
    DGMGRL> edit database DB1_SITE2 set property Log<TAB>   ->  LogXptMode
    DGMGRL> show database verbose <TAB>      lists the databases

What may come next is taken from the help of dgmgrl itself (see zk_dg.py), the names (databases, properties,
instances) are asked from the open session with show configuration and show database verbose, so they are the ones
of the connection that is in use. TNS aliases come from the tnsnames.ora, file names from rlwrap.

Only the Python standard library is used (Python 3.6 or newer).
"""

import os
import shlex
import shutil
import subprocess
import sys
import time
import traceback

# no __pycache__ in the directory of the Zauberkasten
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import zk_dg  # noqa: E402

PROMPT = 'DGMGRL> '
ASK_TIMEOUT = 3

# rlwrap is started with -e '' (nothing is added behind a completion), so a space is added here
SPACE = ' '

# marker: the value is a file name, rlwrap's own list (file names) is used
FILES = object()

# values of a few properties
PROPERTY_VALUES = {
    'logxptmode': ['SYNC', 'ASYNC', 'FASTSYNC'],
    'binding': ['MANDATORY', 'OPTIONAL'],
    'logshipping': ['ON', 'OFF'],
}

# commands whose rest is free text (an operating system command, a comment): rlwrap's own list (file names)
PASS_THROUGH = ('host', 'rem')

# commands that need a standby as target: the primary is not offered
STANDBY_ONLY = ('switchover', 'failover', 'reinstate', 'convert')


def debug(text):
    """Appends a line to the file in ZK_FILTER_DEBUG (to see what rlwrap and the filter say to each other)."""
    path = os.environ.get('ZK_FILTER_DEBUG')
    if path:
        try:
            with open(path, 'a') as handle:
                handle.write(text + '\n')
        except OSError:
            pass


def is_file_placeholder(name):
    return ('file' in name and 'datafile' not in name) or name == 'directory-location'


def style(keyword, partial, tokens):
    """The case of the typed text: show/SHOW. Words in mixed case (MaxProtection) stay as they are."""
    if keyword != keyword.lower() and keyword != keyword.upper():
        return keyword
    typed = partial if partial else (tokens[-1] if tokens else '')
    return keyword.upper() if typed.isupper() else keyword.lower()


class Provider:
    """Values of the placeholders. ask(question) gives the answer of the open dgmgrl session or None."""

    def __init__(self, ask, grammar, tns_dirs=None, now=time.time):
        self.ask = ask
        self.grammar = grammar
        self.tns_dirs = tns_dirs if tns_dirs is not None else tns_directories()
        self.now = now
        self.cache = {}
        self.down_until = 0

    def forget(self):
        self.cache.clear()
        self.down_until = 0

    def run(self, command, ttl):
        """Text of a command in the open session, cached for ttl seconds ('' if the session does not answer)."""
        entry = self.cache.get(command)
        if entry and self.now() - entry[0] < ttl:
            return entry[1]
        if self.now() < self.down_until:
            return ''
        text = ''
        try:
            text = self.ask(command) or ''
        except Exception:  # noqa: BLE001
            debug('ask failed: ' + traceback.format_exc())
        if not text.strip():
            self.down_until = self.now() + 20
        self.cache[command] = (self.now(), text)
        return text

    def configuration(self):
        return zk_dg.parse_members(self.run('show configuration', 15))

    def member_names(self, tokens):
        members = self.configuration()[1]
        if tokens and tokens[0].lower() in STANDBY_ONLY:
            members = [item for item in members if not zk_dg.is_primary(item[1])]
        return [name for name, _ in members]

    def primary(self):
        for name, role in self.configuration()[1]:
            if zk_dg.is_primary(role):
                return name
        return None

    def property_names(self, tokens):
        upper = [token.upper() for token in tokens]
        if 'CONFIGURATION' in upper:
            return zk_dg.parse_properties(self.run('show configuration verbose', 60))
        database = zk_dg.target_database(tokens)
        if database is None and 'ALL' in upper and 'MEMBERS' in upper:
            database = self.primary()
        if database is None:
            return []
        return zk_dg.parse_properties(self.run('show database verbose %s' % database, 60))

    def instance_names(self, tokens):
        database = zk_dg.target_database(tokens)
        databases = [database] if database else [name for name, _ in self.configuration()[1][:6]]
        names = []
        for name in databases:
            for instance in zk_dg.parse_instances(self.run('show database verbose %s' % name, 60)):
                if instance not in names:
                    names.append(instance)
        return names

    def value_choices(self, tokens):
        if len(tokens) >= 3 and tokens[-1] == '=':
            prop = tokens[-2].lower()
            if prop in PROPERTY_VALUES:
                return PROPERTY_VALUES[prop]
            if prop == 'dgconnectidentifier':
                return self.aliases()
        return []

    def aliases(self):
        return zk_dg.tns_aliases(self.tns_dirs)

    def values(self, name, tokens):
        if name.endswith('db-unique-name'):
            return self.member_names(tokens)
        if name == 'configuration-name':
            config = self.configuration()[0]
            return [config] if config else []
        if name == 'property-name':
            return self.property_names(tokens)
        if name in ('instance-name', 'instance name'):
            return self.instance_names(tokens)
        if name.endswith('connect-identifier'):
            return self.aliases()
        if name == 'command':
            return list(self.grammar.commands)
        if name == 'value':
            return self.value_choices(tokens)
        if is_file_placeholder(name):
            return FILES
        return []


def tns_directories():
    """Directories with the tnsnames.ora that dgmgrl reads: TNS_ADMIN, else the base home and the home."""
    if os.environ.get('TNS_ADMIN'):
        return [os.environ['TNS_ADMIN']]
    directories = []
    home = os.environ.get('ORACLE_HOME', '')
    base_home = os.environ.get('ORACLE_BASE_HOME', '')
    if not base_home and home and os.access(os.path.join(home, 'bin', 'orabasehome'), os.X_OK):
        try:
            result = subprocess.run([os.path.join(home, 'bin', 'orabasehome')], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, universal_newlines=True, timeout=5)
            base_home = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ''
        except (OSError, subprocess.SubprocessError):
            base_home = ''
    for path in (base_home, home):
        if path:
            directories.append(os.path.join(path, 'network', 'admin'))
    return directories


def complete(line, prefix, completions, grammar, provider):
    """Completion handler: what the grammar allows at this place, otherwise rlwrap's own list (file names)."""
    prefix = prefix or ''
    tokens, partial, in_quote = zk_dg.split_typed(line)
    if in_quote or line.lstrip().startswith(('@', '!')):
        return completions
    if tokens and tokens[0].lower() == 'connect' and '@' in partial:
        # connect user/password@<alias>: rlwrap breaks the word at the @
        return [alias + SPACE for alias in provider.aliases() if alias.lower().startswith(prefix.lower())]
    if tokens and (not grammar.known(tokens[0]) or tokens[0].lower() in PASS_THROUGH):
        return completions

    keywords, placeholders = grammar.expected(tokens)
    candidates = []
    for keyword in keywords:
        candidates.append(keyword if keyword == '=' else style(keyword, partial, tokens))
    files = False
    for name in placeholders:
        values = provider.values(name, tokens)
        if values is FILES:
            files = True
        else:
            candidates.extend(values)

    seen = set()
    result = []
    cut = len(partial) - len(prefix)
    if cut >= 0 and partial.endswith(prefix):
        for candidate in candidates:
            if candidate in seen or not candidate.lower().startswith(partial.lower()):
                continue
            seen.add(candidate)
            result.append(candidate[cut:] + SPACE)
    if files:
        result.extend(completions)
    return result


def find_dgmgrl():
    """The dgmgrl that rlwrap started, else the one of ORACLE_HOME or the PATH."""
    candidates = []
    try:
        candidates.append(shlex.split(os.environ.get('RLWRAP_COMMAND_LINE', ''))[0])
    except (IndexError, ValueError):
        pass
    if os.environ.get('ORACLE_HOME'):
        candidates.append(os.path.join(os.environ['ORACLE_HOME'], 'bin', 'dgmgrl'))
    candidates.append(shutil.which('dgmgrl') or '')
    for candidate in candidates:
        if candidate and os.path.basename(candidate).startswith('dgmgrl') and os.access(candidate, os.X_OK):
            return candidate
    return None


def run_dgmgrl(binary, script):
    """The answer of dgmgrl (not logged on) to commands like help."""
    result = subprocess.run([binary, '-silent'], input=script, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            universal_newlines=True, timeout=30)
    return result.stdout


def load_grammar():
    """The grammar from 'help' and 'help <command>' of the dgmgrl that is used, None if it cannot be asked."""
    binary = find_dgmgrl()
    if binary is None:
        return None
    command_help = run_dgmgrl(binary, 'help\nexit\n')
    commands = zk_dg.parse_command_list(command_help)
    if not commands:
        return None
    script = ''.join('help %s\n' % command for command in commands) + 'exit\n'
    return zk_dg.Grammar.from_help(command_help, run_dgmgrl(binary, script))


def main():
    # rlwrapfilter.py: the library of the rlwrap that is running (dgmgrl.sh hands it over in ZK_FILTERLIB)
    for variable in ('ZK_FILTERLIB', 'RLWRAP_FILTERDIR'):
        if os.environ.get(variable):
            sys.path.append(os.environ[variable])
    import rlwrapfilter

    flt = rlwrapfilter.RlwrapFilter()
    flt.help_text = ('rlwrap -z "python3 zk_dg_filter.py" dgmgrl\n'
                     'Tab completion for dgmgrl: commands, databases, properties (SQL-Zauberkasten)\n')
    state = {'grammar': None, 'provider': None, 'failed': False}

    def ask(question):
        return flt.cloak_and_dagger(question, PROMPT, ASK_TIMEOUT)

    def ensure():
        if state['grammar'] is None and not state['failed']:
            try:
                state['grammar'] = load_grammar()
            except Exception:  # noqa: BLE001
                debug('grammar failed: ' + traceback.format_exc())
            if state['grammar'] is None:
                state['failed'] = True
            else:
                state['provider'] = Provider(ask, state['grammar'])
        return state['grammar'], state['provider']

    # An error in here must never get in the way of dgmgrl: the input is passed on unchanged.
    def completion(line, prefix, completions):
        try:
            grammar, provider = ensure()
            if grammar is None:
                return completions
            result = complete(line, prefix, completions, grammar, provider)
            debug('completion line=%r prefix=%r rlwrap=%d -> %r' % (line, prefix, len(completions), result[:6]))
            return result
        except Exception:  # noqa: BLE001
            debug('completion failed: ' + traceback.format_exc())
            return completions

    def input_handler(line):
        # a command that changes the configuration: ask again the next time
        if state['provider'] is not None and line.split()[:1] and line.split()[0].lower() in (
                'add', 'remove', 'create', 'edit', 'enable', 'disable', 'switchover', 'failover', 'convert',
                'reinstate', 'connect', 'import', 'migrate', 'prepare'):
            state['provider'].forget()
        return line

    flt.completion_handler = completion
    flt.input_handler = input_handler
    flt.run()


if __name__ == '__main__':
    main()
