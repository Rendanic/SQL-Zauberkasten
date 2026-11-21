#!/usr/bin/env python3
"""Tests for zk_rman.py and zk_rman_filter.py (no rlwrap and no rman needed).

The answers of the RMAN parser and of the session in testdata/ were recorded with rman 26ai.

    python3 -m unittest rlwrap/test_zk_rman.py
"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import zk_rman  # noqa: E402
import zk_rman_filter  # noqa: E402


def data(name):
    with open(os.path.join(HERE, 'testdata', name), encoding='utf-8') as handle:
        return handle.read()


RECORDED = json.loads(data('rman_probes.json'))
SESSION = data('rman_session.txt')


class Runner:
    """Stands in for rman: the recorded answer to 'text )', nothing for a text that was not recorded."""

    def __init__(self):
        self.scripts = []

    def __call__(self, script):
        self.scripts.append(script)
        text = script[:-2].strip() if script.endswith(' );') else script
        return RECORDED.get(text, '')


class Session:
    def __init__(self, answers):
        self.answers = answers
        self.questions = []

    def __call__(self, question):
        self.questions.append(question)
        return self.answers.get(question, '')


class Clock:
    def __init__(self):
        self.value = 1000.0

    def __call__(self):
        return self.value


class ParseProbe(unittest.TestCase):
    def answer(self, text):
        return zk_rman.parse_probe(RECORDED[text], ' '.join(text.split()))

    def test_the_words_after_a_valid_beginning(self):
        words = self.answer('list backup')
        for word in ('summary', 'tag', 'of', 'by', ';'):
            self.assertIn(word, words)

    def test_kinds_and_the_end_of_the_statement(self):
        self.assertEqual(self.answer('backup tablespace'), ['root', 'double-quoted-string', 'identifier', 'single-quoted-string'])
        self.assertEqual(self.answer('backup datafile'), ['double-quoted-string', 'integer', 'single-quoted-string'])
        self.assertIn(';', self.answer('report schema'))
        self.assertNotIn(';', self.answer('backup'))

    def test_multi_word_keywords_stay_in_one_piece(self):
        self.assertIn('database root', self.answer('backup'))
        self.assertIn('skip offline', self.answer('backup'))

    def test_the_start_of_a_line(self):
        self.assertIn('backup', self.answer(''))

    def test_not_valid_when_the_parser_stops_earlier(self):
        # the bad word is not the ")" at the end: the beginning is not a statement
        self.assertIsNone(zk_rman.parse_probe(RECORDED['frobnicate'], 'frobnicate'))

    def test_no_answer(self):
        self.assertIsNone(zk_rman.parse_probe('', 'backup'))
        self.assertIsNone(zk_rman.parse_probe('RMAN-06171: not connected to target database\n', 'backup'))

    def test_classify(self):
        keywords, kinds, end = zk_rman.classify(self.answer('list backup of tablespace'))
        self.assertIn('identifier', kinds)
        self.assertFalse(end)
        keywords, kinds, end = zk_rman.classify(self.answer('report schema'))
        self.assertEqual((kinds, end), ([], True))
        self.assertIn('at', keywords)
        self.assertNotIn(';', keywords)
        keywords, kinds, end = zk_rman.classify(['new', 'double-quoted-string', 'single-quoted-string', '@', ';'])
        self.assertEqual((keywords, kinds, end), (['new'], ['double-quoted-string', 'single-quoted-string'], True))


class ProbeCase(unittest.TestCase):
    def setUp(self):
        self.runner = Runner()
        self.probe = zk_rman.Probe(self.runner)

    def test_asks_the_parser_with_a_bad_word_at_the_end(self):
        self.probe.ask('backup  database')
        self.assertEqual(self.runner.scripts, ['backup database );'])
        self.probe.ask('')
        self.assertEqual(self.runner.scripts[-1], ' );')

    def test_every_text_is_asked_once(self):
        self.probe.ask('list backup')
        self.probe.ask('list   backup')
        self.assertEqual(len(self.runner.scripts), 1)

    def test_a_beginning_that_is_not_valid(self):
        self.assertIsNone(self.probe.ask('frobnicate'))
        self.assertFalse(self.probe.valid('frobnicate'))
        self.assertTrue(self.probe.valid('report'))

    def test_the_commands_include_the_ones_the_list_cuts_off(self):
        commands = self.probe.commands()
        for word in ('backup', 'report', 'restore', 'run', 'show', 'set', 'startup', 'shutdown', 'validate', 'sql'):
            self.assertIn(word, commands)
        self.assertNotIn('repair', commands)  # not accepted by this rman
        self.assertNotIn('@', commands)
        self.assertEqual(commands, sorted(commands))

    def test_the_cache_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'sub', 'cache.json')
            first = zk_rman.Probe(self.runner, path)
            first.ask('list backup')
            first.save()
            runner = Runner()
            second = zk_rman.Probe(runner, path)
            self.assertIn('summary', second.ask('list backup'))
            self.assertEqual(runner.scripts, [])

    def test_a_broken_cache_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'cache.json')
            with open(path, 'w') as handle:
                handle.write('{ not json')
            self.assertIn('summary', zk_rman.Probe(self.runner, path).ask('list backup'))


class Traces(unittest.TestCase):
    def test_only_the_trace_files_named_in_the_answer_are_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            client = os.path.join(directory, 'diag', 'clients', 'user_x', 'RMAN_1', 'trace')
            os.makedirs(client)
            names = ['ora_rman_1_0.trc', 'ora_rman_1_0.trm', 'ora_rman_1_1.trc', 'ora_rman_1_1.trm', 'ora_rman_2_0.trc']
            for name in names:
                open(os.path.join(client, name), 'w').close()
            answer = ('RMAN-01009: syntax error\n'
                      'RMAN Client Diagnostic Trace file : %s/ora_rman_1_0.trc\n'
                      'RMAN Client Diagnostic Trace file : %s/ora_rman_1_1.trc\n' % (client, client))
            zk_rman.forget_traces(answer)
            self.assertEqual(sorted(os.listdir(client)), ['ora_rman_2_0.trc'])

    def test_a_path_outside_of_the_client_adr_is_left_alone(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'other.trc')
            open(path, 'w').close()
            zk_rman.forget_traces('RMAN Client Diagnostic Trace file : %s\n' % path)
            self.assertTrue(os.path.exists(path))


class Text(unittest.TestCase):
    def test_split_word(self):
        self.assertEqual(zk_rman.split_word('backup tablespace users,sy'), ('backup tablespace users,', 'sy'))
        self.assertEqual(zk_rman.split_word('backup '), ('backup ', ''))
        self.assertEqual(zk_rman.split_word("backup database format '/tm"), ('backup database format ', "'/tm"))
        self.assertEqual(zk_rman.split_word('backup (da'), ('backup (', 'da'))

    def test_statement_text(self):
        self.assertEqual(zk_rman.statement_text('', 'backup  database '), 'backup database')
        self.assertEqual(zk_rman.statement_text('backup database', 'format '), 'backup database format')
        self.assertEqual(zk_rman.statement_text('', 'backup database; list '), 'list')
        self.assertEqual(zk_rman.statement_text('', 'run { backup '), 'backup')
        self.assertEqual(zk_rman.statement_text('run {', 'allocate channel c1 device type disk; backup '), 'backup')
        self.assertEqual(zk_rman.statement_text('', '} list '), 'list')

    def test_name_kind(self):
        cases = {
            'backup tablespace': 'tablespace',
            'backup tablespace users,': 'tablespace',
            'backup tablespace users,sysaux,': 'tablespace',
            'backup tablespace users': None,
            'backup datafile 1,2,': 'datafile',
            'list backup of pluggable database': 'pdb',
            'configure device type': 'device',
            'delete backupset': 'backupkey',
            'list backup tag': 'tag',
            'backup': None,
            '': None,
        }
        for text, kind in cases.items():
            self.assertEqual(zk_rman.name_kind(text), kind, text)

    def test_cache_file_for(self):
        first = zk_rman.cache_file_for('/nonexistent/rman')
        self.assertTrue(first.endswith('.json'))
        self.assertEqual(first, zk_rman.cache_file_for('/nonexistent/rman'))
        self.assertNotEqual(first, zk_rman.cache_file_for('/nonexistent/other'))


class Session_(unittest.TestCase):
    def test_report_schema(self):
        tablespaces, numbers, pdbs = zk_rman.parse_schema(SESSION)
        self.assertEqual(tablespaces[:3], ['SYSTEM', 'PDB$SEED:SYSTEM', 'SYSAUX'])
        for name in ('USERS', 'ORCLPDB:SYSTEM', 'TEMP', 'ORCLPDB:TEMP'):
            self.assertIn(name, tablespaces)
        self.assertEqual(numbers, ['1', '2', '3', '4', '7', '9', '11', '12', '13', '14'])
        self.assertEqual(pdbs, ['PDB$SEED', 'ORCLPDB'])
        self.assertNotIn('DB1', tablespaces)  # the incarnation list behind it is no table of files

    def test_list_backup_summary(self):
        self.assertEqual(zk_rman.parse_backups(SESSION), (['1'], ['TAG20261115T111610']))

    def test_not_connected(self):
        self.assertEqual(zk_rman.parse_schema(data('rman_not_connected.txt')), ([], [], []))
        self.assertEqual(zk_rman.parse_backups(data('rman_not_connected.txt')), ([], []))


class Complete(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.runner = Runner()
        self.probe = zk_rman.Probe(self.runner)
        self.session = Session({'report schema;': SESSION, 'list backup summary;': SESSION})
        self.state = {'prompt': zk_rman_filter.PROMPT}
        self.provider = zk_rman_filter.Provider(self.session, self.state, now=self.clock)

    def run_complete(self, line, prefix=None, completions=(), pending=''):
        if prefix is None:
            prefix = zk_rman.split_word(line)[1]
        return zk_rman_filter.complete(line, prefix, list(completions), self.probe, self.provider, pending)

    def test_commands(self):
        result = self.run_complete('')
        for word in ('backup ', 'report ', 'restore ', 'run ', 'show '):
            self.assertIn(word, result)
        self.assertEqual(self.run_complete('sh'), ['show ', 'shutdown '])
        self.assertEqual(self.run_complete('RES'), ['RESTORE ', 'RESYNC '])

    def test_words_after_the_command(self):
        result = self.run_complete('backup ')
        for word in ('database ', 'tablespace ', 'archivelog ', 'incremental ', 'as '):
            self.assertIn(word, result)
        self.assertEqual(self.run_complete('list backup su'), ['summary '])

    def test_case_follows_the_typed_text(self):
        self.assertIn('database ', self.run_complete('backup '))
        self.assertIn('DATABASE ', self.run_complete('BACKUP '))
        self.assertEqual(set(self.run_complete('backup DA')),
                         {'DATABASE ', 'DATABASE ROOT ', 'DATAFILE ', 'DATAFILECOPY ', 'DATAPUMP ', 'DATAPUMP BACKUP '})

    def test_multi_word_keywords(self):
        self.assertIn('skip offline ', self.run_complete('backup sk'))

    def test_tablespaces_of_the_session(self):
        result = self.run_complete('backup tablespace ')
        self.assertIn('SYSTEM ', result)
        self.assertIn('ORCLPDB:SYSTEM ', result)
        self.assertEqual(self.run_complete('backup tablespace sys'), ['SYSTEM ', 'SYSAUX '])
        self.assertEqual(self.run_complete('backup tablespace users,sys'), ['SYSTEM ', 'SYSAUX '])
        self.assertEqual(self.run_complete('backup tablespace users, '), self.run_complete('backup tablespace '))

    def test_a_word_that_rlwrap_breaks_at_a_dollar_sign(self):
        # rlwrap breaks at $: the prefix is only the end of the name
        result = self.run_complete('backup tablespace pdb$seed:sy', 'seed:sy')
        self.assertEqual(result, ['SEED:SYSTEM ', 'SEED:SYSAUX '])

    def test_file_numbers(self):
        self.assertEqual(self.run_complete('backup datafile ')[:3], ['1 ', '2 ', '3 '])
        self.assertEqual(self.run_complete('backup datafile 1,1'), ['1 ', '11 ', '12 ', '13 ', '14 '])

    def test_pluggable_databases_tags_and_keys(self):
        self.assertEqual(self.run_complete('list backup of pluggable database '), ['root ', 'PDB$SEED ', 'ORCLPDB '])
        self.assertEqual(set(self.run_complete('list backup tag ')), {'like ', 'TAG20261115T111610 '})
        result = self.run_complete('delete backupset ')
        self.assertIn('1 ', result)
        self.assertIn('tag ', result)  # the keywords of the parser come first

    def test_device_types_need_no_session(self):
        self.state['prompt'] = '2> '
        self.assertEqual(self.run_complete('configure device type '), ['disk ', 'sbt ', 'sbt_tape '])

    def test_a_quoted_string_is_a_file_name_of_rlwrap(self):
        result = self.run_complete("backup database format '/tm", '/tm', ['/tmp/'])
        self.assertEqual(result, ['/tmp/'])
        result = self.run_complete('backup database format ', '', ['x.dbf'])
        self.assertIn('new ', result)
        self.assertIn('x.dbf', result)

    def test_a_quoted_string_that_is_no_file_name(self):
        # behind tag or device type a string is not a file: no file names of rlwrap
        self.assertNotIn('x.dbf', self.run_complete('list backup tag ', '', ['x.dbf']))
        self.assertNotIn('x.dbf', self.run_complete('configure device type ', '', ['x.dbf']))
        self.assertIn('x.dbf', self.run_complete('catalog start with ', '', ['x.dbf']))
        self.assertIn('x.dbf', self.run_complete('backup database format ', '', ['x.dbf']))

    def test_takes_file_name(self):
        for text in ('backup database format', 'catalog start with', 'restore spfile from', 'backup spfile to destination'):
            self.assertTrue(zk_rman.takes_file_name(text), text)
        for text in ('list backup tag', 'configure device type', 'backup', ''):
            self.assertFalse(zk_rman.takes_file_name(text), text)

    def test_not_after_a_complete_statement_that_ends(self):
        self.assertEqual(self.run_complete('report schema at '), [])  # a date is asked for, not a keyword

    def test_nothing_for_a_beginning_that_is_no_statement(self):
        self.assertEqual(self.run_complete('frobnicate '), [])

    def test_the_rest_of_the_statement_is_not_rman_syntax(self):
        self.assertEqual(self.run_complete('host ls ', '', ['f']), ['f'])
        self.assertEqual(self.run_complete('sql "alter', 'alter', ['f']), ['f'])
        self.assertEqual(self.run_complete('@scr', 'scr', ['script.rman']), ['script.rman'])
        self.assertEqual(self.run_complete('# a comment ', '', ['f']), ['f'])

    def test_a_statement_over_several_lines(self):
        self.assertEqual(self.run_complete('format ', pending='backup database'), self.run_complete('backup database format '))
        self.assertIn('SYSTEM ', self.run_complete('tablespace ', pending='backup'))

    def test_a_run_block(self):
        self.assertEqual(self.run_complete('backup ', pending='run {'), self.run_complete('backup '))
        self.assertEqual(self.run_complete('backup tablespace sys', pending='run { allocate channel c1 device type disk;'),
                         ['SYSTEM ', 'SYSAUX '])

    def test_names_are_asked_once_for_a_while(self):
        self.run_complete('backup tablespace ')
        self.run_complete('backup datafile ')
        self.assertEqual(self.session.questions, ['report schema;'])
        self.clock.value += 31
        self.run_complete('backup tablespace ')
        self.assertEqual(self.session.questions, ['report schema;', 'report schema;'])

    def test_forget_asks_again(self):
        self.run_complete('backup tablespace ')
        self.provider.forget()
        self.run_complete('backup tablespace ')
        self.assertEqual(len(self.session.questions), 2)

    def test_no_question_in_the_middle_of_a_statement(self):
        self.state['prompt'] = '2> '
        self.assertEqual(self.run_complete('tablespace ', pending='backup'), ['root '])
        self.assertEqual(self.session.questions, [])

    def test_not_connected(self):
        provider = zk_rman_filter.Provider(Session({'report schema;': data('rman_not_connected.txt')}), self.state,
                                           now=self.clock)
        result = zk_rman_filter.complete('backup tablespace ', '', [], self.probe, provider)
        self.assertEqual(result, ['root '])

    def test_a_session_that_fails(self):
        def broken(question):
            raise RuntimeError('timeout')

        provider = zk_rman_filter.Provider(broken, self.state, now=self.clock)
        result = zk_rman_filter.complete('backup tablespace ', '', [], self.probe, provider)
        self.assertEqual(result, ['root '])


class Style(unittest.TestCase):
    def test_style(self):
        self.assertEqual(zk_rman_filter.style('show', '', ''), 'show')
        self.assertEqual(zk_rman_filter.style('show', 'S', ''), 'SHOW')
        self.assertEqual(zk_rman_filter.style('show', '', 'BACKUP'), 'SHOW')
        self.assertEqual(zk_rman_filter.style('show', 'Sh', 'x'), 'show')


if __name__ == '__main__':
    unittest.main()
