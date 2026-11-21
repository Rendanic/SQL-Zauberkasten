#!/usr/bin/env python3
"""RMAN syntax by asking the RMAN parser itself (no rlwrap needed here).

RMAN has no help with a syntax description, but its parser says what it would accept: a statement that
breaks off at a bad word is answered with

    RMAN-01009: syntax error: found ")": expecting one of: "application, archivelog, as, ... database, ..."

and rman does not need a connection to the target for this. So "backup )" tells what may follow "backup".
The answer includes ";" when the statement may end there and kinds like identifier or integer where a name or a
number is expected. The words always fit the RMAN that is used, there is no grammar to keep up to date.

Two things are not in the answers and are added here: at the start of a line the list is cut off (report, restore,
run, show and about 20 more are missing), so a list of known commands is checked against the parser. The names that
stand for an identifier (tablespaces, files, tags ...) come from the open session, see zk_rman_filter.py.

Only the Python standard library is used (Python 3.6 or newer).
"""

import hashlib
import json
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

# kinds of values in the answer of the parser (everything else is a keyword)
KINDS = ('identifier', 'integer', 'double-quoted-string', 'single-quoted-string')
QUOTED = ('double-quoted-string', 'single-quoted-string')

EXPECT_RE = re.compile(r'^RMAN-01009: syntax error: found "[^"]*": expecting one of: "(.*)"\s*$', re.M)
COLUMN_RE = re.compile(r'^RMAN-01007: at line 1 column (\d+) ', re.M)
TRACE_RE = re.compile(r'^RMAN Client Diagnostic Trace file : (\S+)\s*$', re.M)
KEYWORD_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_$#]*( [A-Za-z_][A-Za-z0-9_$#]*)*$')

# Commands of RMAN. The list the parser gives at the start of a line is cut off, these are checked one by one
# against the parser, so a command that this RMAN does not have is not offered.
ROOT_CANDIDATES = (
    'advise', 'allocate', 'alter', 'backup', 'begin', 'call', 'catalog', 'change', 'configure', 'connect', 'convert',
    'copy', 'create', 'crosscheck', 'debug', 'declare', 'delete', 'describe', 'drop', 'duplicate', 'execute', 'exit',
    'flashback', 'grant', 'host', 'import', 'list', 'mount', 'open', 'print', 'purge', 'quit', 'recover', 'register',
    'release', 'remove', 'rename', 'repair', 'replace', 'report', 'restore', 'resync', 'revoke', 'run', 'send', 'set',
    'show', 'shutdown', 'sleep', 'spool', 'sql', 'startup', 'switch', 'transport', 'truncate', 'unregister', 'upgrade',
    'validate', 'wait',
)

# commands whose rest is not RMAN syntax: rlwrap's own list (file names)
PASS_THROUGH = ('host', 'sql', 'spool', 'rem')

# a quoted string is a file name or a directory behind these words: backup ... format '/x/%U', catalog start with '/x'
FILE_WORDS = ('format', 'destination', 'to', 'with', 'from', 'like', 'backuppiece', 'datafilecopy', 'controlfilecopy',
              'archivelog', 'file', 'log', 'spfile')


def run_rman(binary, script, timeout=20):
    """The answer of rman (not connected to a target) to the commands in script."""
    env = dict(os.environ)
    env['NLS_LANG'] = 'AMERICAN_AMERICA.AL32UTF8'  # the words of the parser in English
    result = subprocess.run([binary], input=script + '\nexit\n', stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            universal_newlines=True, timeout=timeout, env=env)
    return result.stdout


def parse_probe(output, text):
    """The words that may come after text, from the answer of rman to 'text )'.

    None if the parser already stops somewhere in text: it is not a valid beginning of a statement.
    """
    expect = EXPECT_RE.search(output)
    column = COLUMN_RE.search(output)
    if not expect or not column:
        return None
    # "text )" -> the bad word is at column len(text) + 2
    if int(column.group(1)) != len(text) + 2:
        return None
    items = [item.strip() for item in expect.group(1).split(',')]
    return [item for item in items if item]


def forget_traces(output):
    """Removes the trace files that the failed statement of a probe left in the ADR of the client."""
    for path in TRACE_RE.findall(output):
        if '/diag/clients/' not in path or not path.endswith('.trc'):
            continue
        for name in (path, path[:-4] + '.trm'):
            try:
                os.remove(name)
            except OSError:
                pass


class Probe:
    """Asks the RMAN parser what may follow a text. runner(script) gives the answer of rman."""

    def __init__(self, runner, cache_file=None):
        self.runner = runner
        self.cache_file = cache_file
        self.lock = threading.Lock()
        self.memory = {}
        if cache_file:
            try:
                with open(cache_file, encoding='utf-8') as handle:
                    self.memory = json.load(handle)
            except (OSError, ValueError):
                self.memory = {}

    def save(self):
        if not self.cache_file:
            return
        try:
            os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
            temp = '%s.%d' % (self.cache_file, os.getpid())
            with open(temp, 'w', encoding='utf-8') as handle:
                json.dump(self.memory, handle)
            os.replace(temp, self.cache_file)
        except OSError:
            pass

    def ask(self, text):
        """List of words that may follow text (with ';' if the statement may end there), None if text is not valid."""
        text = ' '.join(text.split()).lower()  # rman is not case sensitive: BACKUP and backup share the answer
        with self.lock:
            if text in self.memory:
                return self.memory[text]
        output = self.runner((text + ' );') if text else ' );')
        forget_traces(output)
        result = parse_probe(output, text)
        with self.lock:
            self.memory[text] = result
        return result

    def valid(self, text):
        return self.ask(text) is not None

    def commands(self):
        """The commands at the start of a line: the list of the parser plus the known ones that the parser accepts."""
        words = [item for item in (self.ask('') or []) if KEYWORD_RE.match(item)]
        missing = [word for word in ROOT_CANDIDATES if word not in words]
        if missing:
            with ThreadPoolExecutor(max_workers=8) as pool:
                checked = list(pool.map(self.valid, missing))
            words.extend(word for word, ok in zip(missing, checked) if ok)
        self.save()
        return sorted(set(words))


def classify(items):
    """(keywords, kinds, may end) from a list of words of the parser."""
    keywords = [item for item in items if item not in KINDS and KEYWORD_RE.match(item)]
    kinds = [item for item in items if item in KINDS]
    return keywords, kinds, ';' in items


# --- the statement typed so far
def statement_text(pending, before):
    """The beginning of the statement that is being typed: lines of it that are finished, and the line before the word.

    A run block is not part of it: "run { backup" is the statement "backup".
    """
    text = (pending + ' ' + before).strip()
    if '}' in text:
        text = text[text.rindex('}') + 1:]
    if ';' in text:
        text = text[text.rindex(';') + 1:]
    text = re.sub(r'^\s*run\s*\{', '', text, flags=re.I)
    text = re.sub(r'^\s*\{', '', text)
    return ' '.join(text.split())


def split_word(line):
    """(text before the word being typed, the word): the word ends the line, a blank, comma or ( start a new one."""
    match = re.search(r'[^\s,(]*$', line)
    return line[:match.start()], match.group(0)


def takes_file_name(text):
    """True if a quoted string behind this text is a file name (the last word is one of FILE_WORDS)."""
    words = text.lower().split()
    return bool(words) and words[-1].rstrip(',') in FILE_WORDS


# --- what an identifier or a number stands for
STATIC_NAMES = {'device': ['disk', 'sbt', 'sbt_tape']}


KIND_OF_KEYWORD = {
    'tablespace': 'tablespace', 'datafile': 'datafile', 'tag': 'tag',
    'backupset': 'backupkey', 'backuppiece': 'backupkey',
}


def name_kind(text):
    """Kind of the names that fit at the end of text, from the keyword in front: tablespace, datafile, pdb, tag, backupkey, device."""
    words = text.lower().split()
    index = len(words) - 1
    # backup tablespace users, <here>: the entries of the list that are finished end with a comma
    while index >= 0 and words[index].endswith(','):
        index -= 1
    if index < 0:
        return None
    word = words[index]
    before = words[index - 1] if index > 0 else ''
    if word == 'database' and before == 'pluggable':
        return 'pdb'
    if word == 'type' and before == 'device':
        return 'device'
    return KIND_OF_KEYWORD.get(word)


# --- what the session says
def parse_schema(text):
    """(tablespaces, file numbers, pdbs) from 'report schema'. Tablespaces of a pdb are written pdb:name."""
    tablespaces = []
    numbers = []
    pdbs = []
    section = ''
    rows = False
    for line in text.splitlines():
        if line.startswith('List of Permanent Datafiles'):
            section, rows = 'permanent', False
        elif line.startswith('List of Temporary Files'):
            section, rows = 'temporary', False
        elif section and rows and not line.strip():
            section = ''  # the table ends at the blank line behind its rows
        match = re.match(r'^(\d+)\s+\d+\s+(\S+)\s+\S+\s+\S', line)
        if not match or not section:
            continue
        rows = True
        number, tablespace = match.group(1), match.group(2)
        if tablespace not in tablespaces:
            tablespaces.append(tablespace)
        if section == 'permanent' and number not in numbers:
            numbers.append(number)
        if ':' in tablespace:
            pdb = tablespace.split(':', 1)[0]
            if pdb not in pdbs:
                pdbs.append(pdb)
    return tablespaces, numbers, pdbs


def parse_backups(text):
    """(keys, tags) from 'list backup summary'."""
    keys = []
    tags = []
    for line in text.splitlines():
        match = re.match(r'^(\d+)\s+[A-Z]\s+\S+\s+\S+\s+\S+\s+\S+\s+\d+\s+\d+\s+\S+\s+(\S+)\s*$', line)
        if match:
            if match.group(1) not in keys:
                keys.append(match.group(1))
            if match.group(2) not in tags:
                tags.append(match.group(2))
    return keys, tags


def cache_file_for(binary):
    """Where the answers of the parser of this rman are kept: one file per rman (path, size, date)."""
    try:
        info = os.stat(binary)
        key = '%s|%d|%d' % (os.path.realpath(binary), info.st_size, int(info.st_mtime))
    except OSError:
        key = binary
    base = os.environ.get('XDG_CACHE_HOME') or os.path.join(os.path.expanduser('~'), '.cache')
    return os.path.join(base, 'zk-rman', hashlib.sha1(key.encode()).hexdigest()[:16] + '.json')
