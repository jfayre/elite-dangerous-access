"""The card about a system on the Galaxy Map, as recorded on 2026-12-26 with its real depth."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from elite_access.i18n import use_language
from native.scaleform.cuts import more_and_lines
from native.scaleform.screens.map_card import card_lines, spoken_card, tab_lines
from scaleform_tree import Tree


class _Card(Tree):
    def deep(self, part, levels):
        for _level in range(levels):
            part = self.part(None, [part])
        return part

    def fact(self, label, value):
        return self.part(None, [self.part(None, [
            self.part('headerLabel', [self.deep(self.text('textField', label), 2)]),
            self.part('valueContainer', [self.part('valueLabel', [self.deep(self.text('textField', value), 2)])])])])

    def heading(self, text):
        return self.deep(self.text('textField', text), 3)

    def system(self):
        header = self.part('rhsHeader', [self.part(None, [
            self.part('containerLabel', [self.text('textField', 'System Information')]),
            self.part('systemLabel', [self.text('textField', 'Madngela')]),
            self.text('textField', 'Distance: '), self.part('distanceLabel', [self.text('textField', '169.98Ly')])])])
        facts = [self.heading('System Information'), self.fact('Allegiance: ', 'Empire'), self.fact('Population: ', '4.7 billion'),
                 self.fact('Government: ', 'Patronage'), self.fact('State: ', 'None'), self.fact('Economies: ', 'Agriculture'),
                 self.fact('Security Level: ', 'High Security'), self.heading('Astronomical Information'),
                 self.fact('Distance: ', '169.98Ly'), self.fact('Star type: ', 'K0 Vab')]
        pane = self.part('contentScrollPane', [self.deep(self.part(None, facts), 14)])
        return self.part(None, [self.part(None, [header, pane])], 'x::GMSystemSummaryComponentRHS')


class MapCardTests(unittest.TestCase):
    LINES = ('Madngela', 'Distance: 169.98Ly', 'Allegiance: Empire', 'Population: 4.7 billion', 'Government: Patronage',
             'State: None', 'Economies: Agriculture', 'Security Level: High Security', 'Astronomical Information', 'Star type: K0 Vab')

    def setUp(self):
        self.enterContext(use_language('en'))
        self.tree = _Card()
        self.card = self.tree.system()

    def test_every_fact_with_its_label(self):
        self.assertEqual(card_lines(self.tree, self.card), self.LINES)

    def test_the_line_says_how_much_is_left(self):
        texts = spoken_card(self.tree, self.card)
        self.assertEqual(texts, self.LINES[:8])
        self.assertEqual(more_and_lines(self.tree, texts, None), (2, self.LINES))

    def test_the_buttons_beside_the_card_read_it_too(self):
        side = self.tree.part('rightHandPanel', [self.tree.part(None, [self.tree.part('panelsContainer', [self.card])])])
        self.assertEqual(tab_lines(self.tree, ((side, None),), ('Add to bookmarks',), None), self.LINES)
        self.assertEqual(tab_lines(self.tree, (), ('Bookmarks',), None), ())


if __name__ == '__main__':
    unittest.main()
