"""Codex: the numbers beside the groups of the stats screen, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.screens.codex_reading import empty_archive, session_log, stats_lines
from scaleform_tree import Tree


class _Stats(Tree):
    def __init__(self, *grids):
        super().__init__()
        pane = self.part('mainContent', [self.part(None, [self.part(None, [self.part(None, [
            self.grid(*grid) for grid in grids])], 'core.components::Box')])], 'core.components::VDataPane')
        page = self.part('contentContainer', [self.part(None, [self.part(None, [self.part(None, [pane])], 'x::VBox')])], 'x::Canvas')
        menu = self.part('menu', [self.part(None, [self.text('labelField', 'Balance')])], 'x::VList')
        self.screen = self.part(None, [self.part(None, [self.part(None, [self.part(None, [menu, page])], 'x::HBox')])],
                                'screens::StatsScreen')

    def grid(self, heading, *stats):
        rows = [self.part(None, [self.text('labelField', label), self.text('valueField', value)], 'x::Statistic')
                for label, value in stats]
        left = self.part('headingLeft', [self.part(None, [self.text('textField', heading)])], 'x::Label')
        grid = self.part('grid', [self.part(None, [self.part('_itemRendererContainer', rows)])], 'x::VGridList')
        return self.part(None, [self.part(None, [self.part('headingContainer', [self.part(None, [left])], 'x::HBox'), grid])],
                         'x::StatisticsGrid')

    def lines(self, group, short_cls='ArticleToggleButton'):
        return stats_lines(self, short_cls, ((self.screen, 'screens::StatsScreen'),), (group,), None)


class CodexStatsTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))
        self.stats = _Stats(('Balance\r', ('Current assets\r', '974,105 Cr\r'), ('Insurance claims\r', '0\r')),
                            ('Ships\r', ('Total Ships Owned\r', '1\r')))

    def test_every_number_is_a_line(self):
        self.assertEqual(self.stats.lines('Balance'), (
            'Current assets: 974,105 Cr', 'Insurance claims: 0', 'Ships', 'Total Ships Owned: 1'))

    def test_the_numbers_of_the_group_before_are_not_read(self):
        self.assertEqual(self.stats.lines('Combat'), ('No stats shown yet',))

    def test_the_arrows_stay_with_the_mod_only_on_this_screen(self):
        self.assertEqual(self.stats.lines('Back', 'Button'), ('Nothing more to read here',))
        self.assertEqual(stats_lines(self.stats, 'CodexButton', (), ('Stats',), None), ())


class _Log(Tree):
    """The details are those of 'Travel to Matet' at 19:13."""

    def __init__(self):
        super().__init__()
        event = self.part(None, [self.text('activityLabel', 'Docked at station'), self.text('timeLabel', '19:13'),
                                 self.text('subActivityLabel', 'Coelho Station')], 'x::SessionLogBreakdownEntry')
        stat = self.part('stat0', [self.text('labelField', 'Total Jumps\r'), self.text('valueField', '0\r')], 'x::Statistic')
        details = self.part(None, [self.part(None, [
            self.part(None, [self.part(None, [self.part('actionLabel', [self.text('textField', 'Travel to Matet\r')])])], 'x::HBox'),
            self.part('breakdownList', [self.part(None, [self.part(None, [self.part(None, [event])], 'x::Box')])], 'x::VDataPane'),
            self.part('statisticContainer', [self.part(None, [self.part(None, [stat])])], 'x::VBox')])], 'x::VBox')
        self.screen = self.part(None, [self.part(None, [self.part('logsPane'), details])], 'screens::SessionLogScreen')

    def read(self, *texts, short_cls='SessionLogMainEntry', marked=False):
        obj = {'values': {'_toggled': marked}, 'class': 'x'}
        return session_log(self, obj, short_cls, ((self.screen, 'screens::SessionLogScreen'),), texts, None)


class SessionLogTests(unittest.TestCase):
    LINES = ('19:13, Docked at station, Coelho Station', 'Total Jumps: 0')

    def setUp(self):
        self.enterContext(use_language('en'))
        self.log = _Log()

    def test_the_open_entry_says_so_and_reads_its_details(self):
        row = ('Travel to Matet', '1 Hours Ago', '19:13')
        # The entry that is open from the start has no mark.
        self.assertEqual(self.log.read(*row), (row, self.LINES))
        self.assertEqual(self.log.read(*row, marked=True), ((*row, 'open'), self.LINES))

    def test_another_entry_does_not_read_the_details_of_the_open_one(self):
        for row in (('Travel to Matet', '1 Hours Ago', '19:09'), ('Discoveries at Matet', '1 Hours Ago', '19:13')):
            self.assertEqual(self.log.read(*row), (row, ('Press Space to open this entry',)))

    def test_the_details(self):
        self.assertEqual(self.log.read('Travel to Matet', short_cls='VBox'), (('Travel to Matet', *self.LINES), self.LINES))

    def test_other_screens_are_left_alone(self):
        self.assertIsNone(session_log(self.log, None, 'VBox', (), ('Text',), None))


class ArchiveTests(unittest.TestCase):
    NOTE = 'There are no entries to display.'

    def setUp(self):
        self.tree = Tree()

    def read(self, short_cls, *texts, empty=True):
        warning = self.tree.part('missingDataWarning', [self.tree.part(None, [self.tree.text('textField', self.NOTE)])], visible=empty)
        page = self.tree.part('contentContainer', [self.tree.part(None, [warning])])
        menu = self.tree.part('menu', [self.tree.text('labelField', 'Thargoid')])
        screen = self.tree.part(None, [self.tree.part(None, [self.tree.part(None, [self.tree.part(None, [menu, page])])])], 'screens::ArchiveScreen')
        return empty_archive(self.tree, short_cls, ((screen, 'screens::ArchiveScreen'),), texts, None)

    def test_an_empty_group(self):
        self.assertEqual(self.read('ArticleToggleButton', 'Thargoid'), (('Thargoid',), (self.NOTE,)))
        self.assertEqual(self.read('Box'), ((self.NOTE,), (self.NOTE,)))

    def test_a_group_with_entries_is_left_alone(self):
        self.assertEqual(self.read('ArticleToggleButton', 'Thargoid', empty=False), (('Thargoid',), ()))
        self.assertIsNone(self.read('Box', empty=False))


if __name__ == '__main__':
    unittest.main()
