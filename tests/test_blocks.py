"""Pages read by their blocks for Left Alt and the arrows, as recorded on 2026-12-26."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform import cuts
from native.scaleform.blocks import page_around, page_lines
from native.scaleform.models import UISessionCache
from reader_calls import read
from scaleform_tree import Tree
from unittest.mock import patch


class BlockTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(use_language('en'))
        cuts.take_limit_notes()
        cuts._noted.clear()
        self.tree = Tree()

    def box(self, *kids, cls='core.components::VBox', name=None):
        """Between a container and its parts stands one more part without a class."""
        return self.tree.part(name, [self.tree.part(None, kids)], cls)

    def label(self, text, name=None):
        return self.box(self.tree.text(None, text), cls='core.components::Label', name=name)

    def rank(self, title, rank, progress, locked=False, bar=True):
        t = self.tree
        return t.part(None, [
            t.part('progressBar', visible=bar), t.part('odysseyContent', visible=locked),
            t.part(None, [t.text('rankLabel', rank)], visible=not locked), t.text('titleLabel', title),
        ], 'components.home::RankIndicator', _progress=progress, _locked=locked)

    def static(self, label, value, *more):
        """The value is drawn before its label."""
        t = self.tree
        return t.part(None, [t.part('info', [t.text('info', value)]), *more, t.part('label', [t.text('label', label)])],
                      'components.home::StaticInfo')

    def home(self, *more):
        t = self.tree
        coins = t.part('mercCoinsBalance', [t.text('mercCoinsLabel', '| 0')])
        button = self.box(t.text('labelField', 'Squadrons'), cls='components::ButtonWithNotification')
        return self.box(
            self.box(self.label('CMDR'), self.label('JAMESON', 'pilotName')),
            self.box(self.rank('Combat rank', 'Harmless', 0.0), self.rank('Trade rank', 'Peddler', 0.97206),
                     self.rank('Explorer rank', 'Aimless', 0.3199999928474426), self.rank('CQC Rank', 'Elite', 1.0, bar=False),
                     self.rank('Mercenary rank', 'Defenceless', 0.0, locked=True)),
            self.box(self.static('Balance', '915,572 Cr', coins), self.static('Rebuy cost', '377 Cr')),
            self.box(self.label('Sidewinder', 'shipField1'), button), *more, cls='components.home::HomePanel')

    LINES = ('CMDR: JAMESON', 'Combat rank: Harmless, 0%', 'Trade rank: Peddler, 97%', 'Explorer rank: Aimless, 32%',
             'CQC Rank: Elite', 'Mercenary rank: locked, Odyssey content', 'Balance: 915,572 Cr, 0 Merc Coins',
             'Rebuy cost: 377 Cr', 'Sidewinder')

    def test_home_is_read_in_the_order_it_is_drawn_and_without_its_buttons(self):
        self.assertEqual(page_lines(self.tree, self.home()), self.LINES)

    def test_equal_values_stay_with_their_own_labels(self):
        t = self.tree
        faction = [t.part(None, [
            t.part('reputation', [t.text('title', 'Reputation'), t.part('bar', [t.text('percent', '0%')]),
                                  t.part('status', [t.text('text', 'Neutral')])], 'components.status::FactionInfoBlock'),
            t.text('factionName', name)], 'components.status::FactionInfo') for name in ('Federation', 'Empire')]
        self.assertEqual(page_lines(t, self.box(*faction)), (
            'Federation', 'Reputation: 0%, Neutral', 'Empire', 'Reputation: 0%, Neutral'))

    def test_texts_without_names_start_with_the_label(self):
        t = self.tree
        stats = [t.part(None, [t.text(None, text) for text in texts], 'components::Statistic')
                 for texts in (('Systems visited', '7'), ('Nothing yet',))]
        self.assertEqual(page_lines(t, self.box(*stats)), ('Systems visited: 7', 'Nothing yet'))

    def test_a_page_with_an_unknown_block_is_left_alone_and_noted(self):
        strange = self.tree.part(None, [self.tree.text(None, 'Influence')], 'components.status::SystemFaction')
        self.assertEqual(page_lines(self.tree, self.home(strange)), ())
        self.assertEqual(cuts.take_limit_notes(), [{'reader': 'unknown_block', 'part': 'SystemFaction', 'limit': 0}])

    def around(self, page, texts=('Squadrons',), cache=None, **given):
        return read(page_around, self.tree, {'address': 1}, 'ButtonWithNotification', ((page, 'components.home::HomePanel'),),
                    texts, cache=cache, **given)

    def test_the_spoken_line_stays_and_the_arrows_get_the_page(self):
        reading = self.around(self.home())
        self.assertEqual((reading.texts, reading.lines), (('Squadrons',), self.LINES))

    def test_the_title_that_was_just_spoken_is_not_repeated(self):
        page = self.box(self.label('Finance', 'title'), self.static('Rebuy cost', '377 Cr'))
        self.assertEqual(self.around(page, ('Finance',)).lines, ('Rebuy cost: 377 Cr',))

    def test_lines_of_other_readers_come_first(self):
        self.assertEqual(self.around(self.home(), lines=('One',)).lines, ('One',))
        self.tree.cut_texts = ('A', 'B')
        self.assertEqual(self.around(self.home()).lines, ())

    def test_the_line_is_spoken_before_the_page_is_read(self):
        page, cache, now = self.home(), UISessionCache(0x1000), [10.0]
        with patch('time.monotonic', lambda: now[0]):
            self.assertEqual(self.around(page, cache=cache).lines, ('No details shown yet',))
            now[0] += 0.25
            self.assertEqual(self.around(page, cache=cache).lines, self.LINES)

    def test_other_pages_are_left_alone(self):
        self.assertEqual(read(page_around, self.tree, {}, 'Button', ((self.home(), 'x::OtherPanel'),), ('Back',)).lines, ())


if __name__ == '__main__':
    unittest.main()
