#!/usr/bin/env python3
"""Tests for zk_dg.py and zk_dg_filter.py (no rlwrap and no dgmgrl needed).

The help and the answers of dgmgrl in testdata/ were recorded with dgmgrl 26ai.

    python3 -m unittest rlwrap/test_zk_dg.py
"""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import zk_dg  # noqa: E402
import zk_dg_filter  # noqa: E402


def data(name):
    with open(os.path.join(HERE, 'testdata', name), encoding='utf-8') as handle:
        return handle.read()


GRAMMAR = zk_dg.Grammar.from_help(data('dgmgrl_help_26ai_commands.txt'), data('dgmgrl_help_26ai_syntax.txt'))

ANSWERS = {
    'show configuration': data('dgmgrl_show_configuration.txt'),
    'show configuration verbose': data('dgmgrl_show_configuration_verbose.txt'),
    'show database verbose DB1_SITE1': data('dgmgrl_show_database_verbose.txt'),
    'show database verbose DB1_SITE2': data('dgmgrl_show_database_verbose.txt').replace('DB1_SITE1', 'DB1_SITE2'),
}


class Session:
    """Stands in for the open dgmgrl session: counts the questions."""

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


class Grammar(unittest.TestCase):
    def expected(self, text):
        tokens, _, _ = zk_dg.split_typed(text)
        keywords, placeholders = GRAMMAR.expected(tokens)
        return set(keywords), set(placeholders)

    def test_the_help_is_read_completely(self):
        self.assertEqual(len(GRAMMAR.commands), 29)
        for command in ('add', 'show', 'edit', 'switchover', 'validate', 'connect', 'help'):
            self.assertIn(command, GRAMMAR.commands)
            self.assertTrue(GRAMMAR.known(command))
        self.assertGreater(sum(len(asts) for asts in GRAMMAR.syntax.values()), 90)

    def test_commands_at_the_start(self):
        self.assertEqual(GRAMMAR.expected([])[0], GRAMMAR.commands)

    def test_show(self):
        keywords, placeholders = self.expected('show ')
        self.assertTrue({'CONFIGURATION', 'DATABASE', 'MEMBER', 'INSTANCE', 'FAST_START', 'OBSERVERS'} <= keywords)
        self.assertEqual(placeholders, set())

    def test_a_keyword_is_not_taken_for_a_name(self):
        # 'verbose' is the keyword, so a name comes next, not a property
        self.assertEqual(self.expected('show database verbose '), (set(), {'db-unique-name'}))
        self.assertEqual(self.expected('show database '), ({'VERBOSE'}, {'db-unique-name'}))

    def test_behind_the_name(self):
        self.assertEqual(self.expected('show database DB1_SITE1 '), ({'PARAMETER', 'TAG'}, {'property-name'}))
        self.assertEqual(self.expected('show database verbose DB1_SITE1 '), (set(), {'property-name'}))

    def test_edit_property(self):
        self.assertEqual(self.expected('edit database X set '), ({'PARAMETER', 'PROPERTY', 'STATE', 'TAG'}, set()))
        self.assertEqual(self.expected('edit database X set property '), (set(), {'property-name'}))
        self.assertEqual(self.expected('edit database X set property LogXptMode '), ({'='}, set()))
        self.assertEqual(self.expected('edit database X set property LogXptMode = '), (set(), {'value'}))
        self.assertEqual(self.expected('edit database X set property LogXptMode = SYNC '), (set(), set()))

    def test_equals_sign_without_blanks(self):
        self.assertEqual(self.expected('edit database X set property LogXptMode='), (set(), {'value'}))

    def test_options_in_brackets_and_alternatives(self):
        self.assertEqual(self.expected('switchover to '), ({'PLUGGABLE'}, {'db-unique-name'}))
        self.assertEqual(self.expected('switchover to X '), ({'WAIT'}, set()))
        self.assertEqual(self.expected('enable configuration '), ({'ALL'}, {'configuration-name'}))
        self.assertEqual(self.expected('set time '), ({'ON', 'OFF'}, set()))
        self.assertEqual(self.expected('add database X as '), ({'CONNECT'}, set()))

    def test_keywords_are_case_insensitive(self):
        self.assertEqual(self.expected('SHOW DATABASE '), self.expected('show database '))
        self.assertEqual(self.expected('Edit Database X Set Property P '), ({'='}, set()))

    def test_connect_only_knows_the_part_behind_the_logon(self):
        self.assertEqual(self.expected('connect '), (set(), {'logon'}))
        self.assertEqual(self.expected('connect / '), ({'AS'}, set()))
        self.assertEqual(self.expected('connect / as '), ({'SYSDBA', 'SYSDG'}, set()))

    def test_help_takes_a_command(self):
        self.assertEqual(self.expected('help '), (set(), {'command'}))

    def test_unknown_command(self):
        self.assertEqual(self.expected('frobnicate '), (set(), set()))

    def test_every_statement_is_read(self):
        for command, asts in GRAMMAR.syntax.items():
            for ast in asts:
                labels = []
                zk_dg.first(ast, labels)
                self.assertTrue(labels, command)


class SplitTyped(unittest.TestCase):
    def test_finished_words_and_the_word_being_typed(self):
        self.assertEqual(zk_dg.split_typed('show database DB1_S'), (['show', 'database'], 'DB1_S', False))
        self.assertEqual(zk_dg.split_typed('show database '), (['show', 'database'], '', False))
        self.assertEqual(zk_dg.split_typed(''), ([], '', False))

    def test_equals_sign_is_a_word(self):
        self.assertEqual(zk_dg.split_typed('edit database x set property a=b'),
                         (['edit', 'database', 'x', 'set', 'property', 'a', '='], 'b', False))

    def test_quotes(self):
        self.assertEqual(zk_dg.split_typed('sql "select 1 from'), (['sql'], '"select 1 from', True))
        self.assertEqual(zk_dg.split_typed("edit x set property p = 'a b' "), (['edit', 'x', 'set', 'property', 'p', '=', "'a b'"], '', False))

    def test_only_the_last_statement_counts(self):
        self.assertEqual(zk_dg.split_typed('show configuration; show da'), (['show'], 'da', False))


class Parsers(unittest.TestCase):
    def test_members(self):
        config, members = zk_dg.parse_members(ANSWERS['show configuration'])
        self.assertEqual(config, 'DG1')
        self.assertEqual(members, [('DB1_SITE1', 'Primary database'), ('DB1_SITE2', 'Physical standby database')])
        self.assertTrue(zk_dg.is_primary(members[0][1]))
        self.assertFalse(zk_dg.is_primary(members[1][1]))

    def test_not_logged_on(self):
        self.assertEqual(zk_dg.parse_members(data('dgmgrl_not_connected.txt')), ('', []))
        self.assertEqual(zk_dg.parse_properties(data('dgmgrl_not_connected.txt')), [])

    def test_properties_of_a_database(self):
        names = zk_dg.parse_properties(ANSWERS['show database verbose DB1_SITE1'])
        self.assertGreater(len(names), 30)
        for name in ('LogXptMode', 'StaticConnectIdentifier', 'DGConnectIdentifier', 'RedoRoutes'):
            self.assertIn(name, names)
        self.assertNotIn('Properties', names)

    def test_properties_of_the_configuration(self):
        names = zk_dg.parse_properties(ANSWERS['show configuration verbose'])
        self.assertIn('FastStartFailoverLagLimit', names)
        self.assertIn('ConfigurationSimpleName', names)

    def test_instances(self):
        self.assertEqual(zk_dg.parse_instances(ANSWERS['show database verbose DB1_SITE1']), ['DB1'])

    def test_target_database(self):
        self.assertEqual(zk_dg.target_database(['edit', 'database', 'X', 'set', 'property']), 'X')
        self.assertEqual(zk_dg.target_database(['show', 'database', 'verbose', 'Y']), 'Y')
        self.assertEqual(zk_dg.target_database(['show', 'database']), None)
        self.assertEqual(zk_dg.target_database(['show', 'configuration']), None)

    def test_tns_aliases_follow_ifile(self):
        with tempfile.TemporaryDirectory() as directory:
            other = os.path.join(directory, 'tnsnames_more.ora')
            with open(os.path.join(directory, 'tnsnames.ora'), 'w') as handle:
                handle.write('IFILE=%s\nDB1_SITE1 =\n  (DESCRIPTION=\n    (ADDRESS=(PROTOCOL=tcp)))\n'
                             'LISTENER_DB1 =\n  (ADDRESS = (PROTOCOL = TCP))\n' % other)
            with open(other, 'w') as handle:
                handle.write('db1_site2.example.com = (DESCRIPTION=(ADDRESS=(PROTOCOL=tcp)))\n# comment = x\n')
            self.assertEqual(zk_dg.tns_aliases([directory, '/nonexistent']),
                             ['db1_site2.example.com', 'DB1_SITE1', 'LISTENER_DB1'])


class Complete(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.session = Session(ANSWERS)
        self.provider = zk_dg_filter.Provider(self.session, GRAMMAR, tns_dirs=[], now=self.clock)

    def run_complete(self, line, prefix=None, completions=()):
        if prefix is None:
            prefix = zk_dg.split_typed(line)[1]
        return zk_dg_filter.complete(line, prefix, list(completions), GRAMMAR, self.provider)

    def test_commands(self):
        self.assertEqual(self.run_complete('sw'), ['switchover '])
        self.assertEqual(self.run_complete('SW'), ['SWITCHOVER '])
        self.assertIn('show ', self.run_complete(''))
        self.assertEqual(self.run_complete('xyz'), [])

    def test_words_after_the_command(self):
        result = self.run_complete('show ')
        self.assertIn('configuration ', result)
        self.assertIn('database ', result)
        self.assertEqual(self.run_complete('show con'), ['configuration ', 'connection '])

    def test_case_follows_the_typed_command(self):
        self.assertIn('DATABASE ', self.run_complete('SHOW '))
        self.assertIn('database ', self.run_complete('show '))
        self.assertIn('MaxProtection ', self.run_complete('edit configuration set protection mode as '))

    def test_names_of_the_members(self):
        self.assertEqual(sorted(self.run_complete('show database verbose ')), ['DB1_SITE1 ', 'DB1_SITE2 '])
        self.assertEqual(self.run_complete('show database DB1_SITE2'), ['DB1_SITE2 '])
        self.assertEqual(self.run_complete('show database db1_s'), ['DB1_SITE1 ', 'DB1_SITE2 '])

    def test_switchover_offers_the_standby_only(self):
        self.assertEqual(sorted(self.run_complete('switchover to ')), ['DB1_SITE2 ', 'pluggable '])
        self.assertEqual(self.run_complete('reinstate database '), ['DB1_SITE2 '])
        self.assertEqual(self.run_complete('convert database '), ['DB1_SITE2 '])

    def test_properties_of_the_database_that_was_typed(self):
        result = self.run_complete('edit database DB1_SITE2 set property Log')
        self.assertIn('LogXptMode ', result)
        self.assertTrue(all(item.startswith('Log') for item in result))
        self.assertIn('show database verbose DB1_SITE2', self.session.questions)

    def test_properties_of_the_configuration(self):
        result = self.run_complete('edit configuration set property FastStartFailoverLag')
        self.assertEqual(result, ['FastStartFailoverLagGraceTime ', 'FastStartFailoverLagLimit ', 'FastStartFailoverLagType '])

    def test_properties_of_all_members_come_from_the_primary(self):
        self.assertIn('LogXptMode ', self.run_complete('show all members Log'))
        self.assertIn('show database verbose DB1_SITE1', self.session.questions)

    def test_equals_sign_and_values(self):
        self.assertEqual(self.run_complete('edit database DB1_SITE1 set property LogXptMode '), ['= '])
        self.assertEqual(self.run_complete('edit database DB1_SITE1 set property LogXptMode = '),
                         ['SYNC ', 'ASYNC ', 'FASTSYNC '])
        self.assertEqual(self.run_complete('edit database DB1_SITE1 set property LogXptMode = AS'), ['ASYNC '])
        self.assertEqual(self.run_complete('edit database DB1_SITE1 set property Binding = '),
                         ['MANDATORY ', 'OPTIONAL '])

    def test_instances(self):
        self.assertEqual(self.run_complete('show instance '), ['DB1 '])
        self.assertEqual(self.run_complete('edit instance DB1 on database DB1_SITE1 set auto pfile = '), ['off '])

    def test_configuration_name(self):
        self.assertEqual(self.run_complete('enable configuration D'), ['DG1 '])

    def test_nothing_after_a_complete_statement(self):
        self.assertEqual(self.run_complete('show configuration verbose ' + 'x ' * 3), [])
        self.assertEqual(self.run_complete('exit '), [])

    def test_aliases_of_the_tnsnames(self):
        provider = zk_dg_filter.Provider(self.session, GRAMMAR, tns_dirs=[])
        provider.aliases = lambda: ['DB1_SITE1', 'DB1_SITE2', 'OTHER']
        result = zk_dg_filter.complete('connect sys/x@DB1', 'DB1', [], GRAMMAR, provider)
        self.assertEqual(result, ['DB1_SITE1 ', 'DB1_SITE2 '])
        result = zk_dg_filter.complete('add database X as connect identifier is O', 'O', [], GRAMMAR, provider)
        self.assertEqual(result, ['OTHER '])
        result = zk_dg_filter.complete('edit database X set property DGConnectIdentifier = O', 'O', [], GRAMMAR, provider)
        self.assertEqual(result, ['OTHER '])

    def test_file_names_come_from_rlwrap(self):
        self.assertIn('x.log', self.run_complete('spool x', 'x', ['x.log']))
        self.assertEqual(self.run_complete('import configuration from ', '', ['a.xml', 'b/']),
                         ['a.xml', 'b/'])
        self.assertEqual(self.run_complete('@scr', 'scr', ['script.dgs']), ['script.dgs'])
        self.assertEqual(self.run_complete('host ls ', '', ['f']), ['f'])
        self.assertEqual(self.run_complete('sql "select 1 f', 'f', ['f']), ['f'])

    def test_rlwrap_breaks_the_word_at_a_hyphen(self):
        # edit database X set state = transport-on: rlwrap completes only behind the hyphen
        provider = zk_dg_filter.Provider(self.session, GRAMMAR, tns_dirs=[])
        provider.member_names = lambda tokens: ['DB1-SITE1']
        result = zk_dg_filter.complete('show database DB1-S', 'S', [], GRAMMAR, provider)
        self.assertEqual(result, ['SITE1 '])

    def test_names_are_asked_once_for_a_while(self):
        self.run_complete('show database ')
        self.run_complete('show database DB1_')
        self.assertEqual(self.session.questions.count('show configuration'), 1)
        self.clock.value += 16
        self.run_complete('show database ')
        self.assertEqual(self.session.questions.count('show configuration'), 2)

    def test_forget_asks_again(self):
        self.run_complete('show database ')
        self.provider.forget()
        self.run_complete('show database ')
        self.assertEqual(self.session.questions.count('show configuration'), 2)

    def test_no_answer_from_the_session(self):
        provider = zk_dg_filter.Provider(Session({}), GRAMMAR, tns_dirs=[], now=self.clock)
        result = zk_dg_filter.complete('switchover to ', '', [], GRAMMAR, provider)
        self.assertEqual(result, ['pluggable '])
        asked = len(provider.ask.questions)
        zk_dg_filter.complete('switchover to ', '', [], GRAMMAR, provider)
        self.assertEqual(len(provider.ask.questions), asked)  # not asked again at once
        self.clock.value += 25
        zk_dg_filter.complete('switchover to ', '', [], GRAMMAR, provider)
        self.assertGreater(len(provider.ask.questions), asked)

    def test_not_logged_on(self):
        provider = zk_dg_filter.Provider(Session({'show configuration': 'not logged on\n'}), GRAMMAR, tns_dirs=[],
                                         now=self.clock)
        self.assertEqual(zk_dg_filter.complete('show database ', '', [], GRAMMAR, provider), ['verbose '])

    def test_a_session_that_fails(self):
        def broken(question):
            raise RuntimeError('timeout')

        provider = zk_dg_filter.Provider(broken, GRAMMAR, tns_dirs=[], now=self.clock)
        self.assertEqual(zk_dg_filter.complete('show database ', '', [], GRAMMAR, provider), ['verbose '])


if __name__ == '__main__':
    unittest.main()
