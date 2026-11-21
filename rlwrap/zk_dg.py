#!/usr/bin/env python3
"""The syntax of the dgmgrl commands and the completion that follows from it (no rlwrap needed here).

dgmgrl describes every command in its own help ("help show" ...):

    SHOW { DATABASE | FAR_SYNC | MEMBER } [VERBOSE]
      <db-unique-name> [<property-name>];

This module reads these descriptions into a grammar. Given the words typed so far, the grammar says what may come next:
keywords and placeholders (<db-unique-name> ...). Which values a placeholder stands for is decided by the caller.
The grammar is built from the help of the dgmgrl that is used, so it follows the version.

Only the Python standard library is used (Python 3.6 or newer).
"""

import os
import re

# --- nodes of the grammar: ('kw', text) ('ph', name) ('eq',) ('seq', items) ('alt', items) ('opt', node)
EPS = ('seq', ())


def mkseq(items):
    """Sequence without empty parts; one part stands for itself."""
    flat = []
    for item in items:
        if item == EPS:
            continue
        if item[0] == 'seq':
            flat.extend(item[1])
        else:
            flat.append(item)
    if not flat:
        return EPS
    return flat[0] if len(flat) == 1 else ('seq', tuple(flat))


def mkalt(items):
    """Alternatives without duplicates; None (no way at all) for none, one stands for itself."""
    unique = []
    for item in items:
        if item is not None and item not in unique:
            unique.append(item)
    if not unique:
        return None
    return unique[0] if len(unique) == 1 else ('alt', tuple(unique))


def nullable(node):
    kind = node[0]
    if kind == 'seq':
        return all(nullable(item) for item in node[1])
    if kind == 'alt':
        return any(nullable(item) for item in node[1])
    return kind == 'opt'


def first(node, out):
    """Appends the labels ('kw', text), ('ph', name), ('eq',) that can come first to the list out."""
    kind = node[0]
    if kind in ('kw', 'ph', 'eq'):
        if node not in out:
            out.append(node)
    elif kind == 'seq':
        for item in node[1]:
            first(item, out)
            if not nullable(item):
                break
    elif kind == 'alt':
        for item in node[1]:
            first(item, out)
    elif kind == 'opt':
        first(node[1], out)


def derive(node, token, reserved=frozenset()):
    """What is left of the node after the word 'token' (None: the word does not fit).

    A placeholder does not take a word that is a keyword of the command (reserved): 'verbose' in
    'show database verbose x' is the keyword, not the name of a database.
    """
    kind = node[0]
    if kind == 'kw':
        return EPS if token.upper() == node[1].upper() else None
    if kind == 'ph':
        return None if token in ('=', ';') or token.upper() in reserved else EPS
    if kind == 'eq':
        return EPS if token == '=' else None
    if kind == 'opt':
        return derive(node[1], token, reserved)
    if kind == 'alt':
        return mkalt([derive(item, token, reserved) for item in node[1]])
    items = node[1]
    if not items:
        return None
    head, rest = items[0], items[1:]
    results = []
    derived = derive(head, token, reserved)
    if derived is not None:
        results.append(mkseq((derived,) + rest))
    if nullable(head):
        skipped = derive(mkseq(rest), token, reserved)
        if skipped is not None:
            results.append(skipped)
    return mkalt(results)


def keywords_of(node, out):
    """Adds the keywords (upper case) of a node to the set out."""
    if node[0] == 'kw':
        out.add(node[1].upper())
    elif node[0] in ('seq', 'alt'):
        for item in node[1]:
            keywords_of(item, out)
    elif node[0] == 'opt':
        keywords_of(node[1], out)


# --- reading the syntax of one statement
LEX_RE = re.compile(r'''\s*(?:
    (?P<ph><[^>]*>)
  | (?P<str>"[^"]*")
  | (?P<word>[A-Za-z_][A-Za-z0-9_-]*)
  | (?P<eq>=)
  | (?P<punct>[\[\]{}|])
  | (?P<skip>.)
)''', re.X | re.S)


def placeholder(text):
    """Node for the inside of <...>: <a>, <new db-unique-name>, <db-unique-name | all>."""
    parts = [' '.join(part.split()).lower() for part in text.split('|')]
    nodes = [('ph', part) if ('-' in part or ' ' in part or index == 0) else ('kw', part.upper())
             for index, part in enumerate(parts)]
    return mkalt(nodes)


def lex(text):
    tokens = []
    for match in LEX_RE.finditer(text):
        kind = match.lastgroup
        value = match.group(kind)
        if kind == 'ph':
            tokens.append(placeholder(value[1:-1]))
        elif kind == 'str':
            inner = value[1:-1].strip()
            optional = inner.startswith('[')
            inner = inner.strip('[]<> ').strip()
            node = ('ph', ' '.join(inner.split()).lower())
            tokens.append(('opt', node) if optional else node)
        elif kind == 'word':
            # bare lower case words with a hyphen are placeholders (... ON { DATABASE | FAR_SYNC } db-unique-name)
            if value == value.lower() and '-' in value:
                tokens.append(('ph', value))
            else:
                tokens.append(('kw', value))
        elif kind == 'eq':
            tokens.append(('eq',))
        elif kind == 'punct':
            tokens.append(value)
    return tokens


def parse_syntax(text):
    """Grammar node for the text of one statement."""
    tokens = lex(text)
    state = {'pos': 0}
    closers = (']', '}')

    def peek():
        return tokens[state['pos']] if state['pos'] < len(tokens) else None

    def parse_item():
        token = peek()
        state['pos'] += 1
        if token in ('[', '{'):
            inner = parse_alt(closers)
            if peek() in closers:
                state['pos'] += 1
            return ('opt', inner) if token == '[' else inner
        return token

    def parse_seq(stop):
        items = []
        while peek() is not None and peek() not in stop:
            if peek() in closers or peek() == '|':
                state['pos'] += 1  # stray closing bracket or bar at the top level
                continue
            items.append(parse_item())
        return mkseq(items)

    def parse_alt(stop):
        branches = [parse_seq(tuple(stop) + ('|',))]
        while peek() == '|':
            state['pos'] += 1
            branches.append(parse_seq(tuple(stop) + ('|',)))
        return mkalt(branches) if len(branches) > 1 else branches[0]

    return parse_alt(())


# --- reading the help of dgmgrl
def parse_command_list(help_text):
    """['add', 'connect' ...] from the answer of 'help'."""
    words = []
    listing = False
    for line in help_text.splitlines():
        if line.startswith('The following commands'):
            listing = True
        elif listing and line.startswith('Use "help'):
            break
        elif listing:
            match = re.match(r'^([a-z]+)\s{2,}\S', line)
            if match:
                words.append(match.group(1))
    return words


def parse_statements(help_text, commands):
    """{'show': ['SHOW CONFIGURATION [LAG] ...', ...]} from the answers of 'help <command>'."""
    if not commands:
        return {}
    start = re.compile(r'^  (%s)\b' % '|'.join(re.escape(word) for word in commands), re.IGNORECASE)
    result = {}
    current = None
    lines = []

    def flush():
        if current is not None:
            text = ' '.join(lines).strip().rstrip(';')
            result.setdefault(current.lower(), []).append(text)

    for raw in help_text.splitlines():
        match = start.match(raw)
        if match and not raw.startswith('   '):
            flush()
            current = match.group(1)
            lines = [raw.strip()]
        elif current is not None and raw.strip() and raw.startswith('  '):
            lines.append(raw.strip())
        else:
            flush()
            current = None
            lines = []
    flush()
    return result


class Grammar:
    """What may follow the words typed so far, from the help of dgmgrl."""

    def __init__(self, commands, statements):
        self.commands = list(commands)
        self.syntax = {}
        for command, texts in statements.items():
            self.syntax[command] = [parse_syntax(text) for text in texts]
        # connect is free text (user/password@service): only the part behind the logon is known
        self.syntax['connect'] = [parse_syntax('CONNECT <logon> [AS { SYSDBA | SYSDG }]')]
        self.reserved = {}
        for command, asts in self.syntax.items():
            words = set()
            for ast in asts:
                keywords_of(ast, words)
            self.reserved[command] = frozenset(words)

    @classmethod
    def from_help(cls, command_help, syntax_help):
        """command_help: the answer of 'help', syntax_help: the answers of 'help <command>' for all commands."""
        commands = parse_command_list(command_help)
        return cls(commands, parse_statements(syntax_help, commands))

    def known(self, command):
        return command.lower() in self.syntax

    def expected(self, tokens):
        """(keywords, placeholders) that may come after the finished words (the first one is the command)."""
        keywords, placeholders = [], []
        if not tokens:
            return list(self.commands), placeholders
        labels = []
        reserved = self.reserved.get(tokens[0].lower(), frozenset())
        for ast in self.syntax.get(tokens[0].lower(), []):
            node = ast
            for token in tokens:
                node = derive(node, token, reserved)
                if node is None:
                    break
            if node is not None:
                first(node, labels)
        for label in labels:
            if label[0] == 'kw':
                keywords.append(label[1])
            elif label[0] == 'ph':
                placeholders.append(label[1])
            else:
                keywords.append('=')
        return keywords, placeholders


# --- the words typed so far
def split_typed(text):
    """(finished words, the word being typed or '' behind a blank, True if inside an open quote).

    '=' is a word of its own, ';' ends a statement (only the words behind the last one count).
    """
    words = []
    current = ''
    quote = ''
    for char in text:
        if quote:
            current += char
            if char == quote:
                quote = ''
        elif char in '\'"':
            quote = char
            current += char
        elif char.isspace():
            if current:
                words.append(current)
                current = ''
        elif char in '=;':
            if current:
                words.append(current)
                current = ''
            words.append(char)
        else:
            current += char
    if ';' in words:
        words = words[len(words) - words[::-1].index(';'):]
    return words, current, bool(quote)


# --- what dgmgrl answers
def parse_members(text):
    """(configuration name, [(member, role text)]) from 'show configuration'."""
    config = ''
    members = []
    match = re.search(r'^Configuration - (\S+)', text, re.M)
    if match:
        config = match.group(1)
    inside = False
    for line in text.splitlines():
        if re.match(r'^\s*Members:', line):
            inside = True
        elif inside and not line.strip():
            break
        elif inside:
            found = re.match(r'^\s*([A-Za-z0-9_.$#-]+) - (.+?)\s*$', line)
            if found:
                members.append((found.group(1), found.group(2)))
    return config, members


def is_primary(role):
    return 'primary' in role.lower()


def parse_section(text, title, pattern):
    """Names from the indented lines below a title like 'Properties:' or 'Instance(s):'."""
    names = []
    inside = False
    for line in text.splitlines():
        if re.match(r'^\s*%s\s*$' % re.escape(title), line):
            inside = True
        elif inside and not line.strip():
            break
        elif inside:
            found = re.match(pattern, line)
            if found:
                names.append(found.group(1))
    return names


def parse_properties(text):
    """Property names from 'show database verbose x' or 'show configuration verbose'."""
    return parse_section(text, 'Properties:', r'^\s+([A-Za-z0-9_]+)\s+=')


def parse_instances(text):
    """Instance names from 'show database verbose x'."""
    return parse_section(text, 'Instance(s):', r'^\s+([A-Za-z0-9_$#+]+)(?:\s|$)')


def target_database(tokens):
    """The member named behind DATABASE, MEMBER or FAR_SYNC: 'edit database x set property ...' -> 'x'."""
    for index, token in enumerate(tokens[:-1]):
        if token.upper() in ('DATABASE', 'MEMBER', 'FAR_SYNC', 'RECOVERY_APPLIANCE'):
            following = tokens[index + 1]
            if following.upper() != 'VERBOSE':
                return following
            if index + 2 < len(tokens):
                return tokens[index + 2]
    return None


# --- names of the TNS aliases
def tns_aliases(directories):
    """Alias names from the tnsnames.ora of these directories (IFILE= is followed)."""
    names = []
    seen = set()

    def read(path):
        path = os.path.abspath(path)
        if path in seen or not os.path.isfile(path):
            return
        seen.add(path)
        try:
            with open(path, encoding='utf-8', errors='replace') as handle:
                lines = handle.read().splitlines()
        except OSError:
            return
        for line in lines:
            include = re.match(r'^\s*IFILE\s*=\s*(\S+)', line, re.I)
            if include:
                read(include.group(1))
                continue
            alias = re.match(r'^([A-Za-z][A-Za-z0-9_.-]*)\s*=', line)
            if alias and alias.group(1) not in names:
                names.append(alias.group(1))

    for directory in directories:
        read(os.path.join(directory, 'tnsnames.ora'))
    return names
