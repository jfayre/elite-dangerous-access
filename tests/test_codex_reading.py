"""Codex: the numbers beside the groups of the stats screen, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.screens.codex_reading import stats_lines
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


if __name__ == '__main__':
    unittest.main()
