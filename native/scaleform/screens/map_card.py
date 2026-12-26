"""Galaxy Map and System Map: the card on the right about the chosen system or body, one fact a line.

Build b1e9c86c, recorded on 2026-12-26. ``rightHandPanel.panelsContainer`` holds the open card. Its header has the
kind of card (``containerLabel``) and the name (``systemLabel``), and the facts sit up to 20 levels below it, as
labels that end with a colon and the values after them.
"""
from __future__ import annotations

from typing import Any

from native.scaleform._i18n import _pick
from native.scaleform.cuts import note_limit, spoken_part
from native.scaleform.dom import _find_ancestor, _find_visible_child
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.models import UISessionCache
from native.scaleform.screens._batch import _children
from native.scaleform.screens.outfitting_reading import panel_details

_SKIPPED = frozenset({'_skinContainer', 'vScrollbar', 'hScrollbar', 'focusIndicator', 'background'})
_MAX_PARTS = 700  # a card of a system has about 180
_SPOKEN_FACTS = 8

Ancestors = tuple[tuple[dict, str | None], ...]


def _card_texts(graph: Any, card: dict) -> list[tuple[str, str]]:
    """The visible texts in drawing order, each with the name of the part it belongs to."""
    found: list[tuple[str, str]] = []
    stack, count = [(card, '')], 0
    while stack:
        node, owner = stack.pop()
        count += 1
        if count > _MAX_PARTS:
            note_limit('map_card', card, _MAX_PARTS)
            break
        name = node.get('name') or ''
        if name and name != 'textField' and not name.startswith('instance'):
            owner = name
        if node.get('kind') == 'text':
            text = _clean_text_token(graph.menu.text(node))
            if text:
                found.append((owner, text))
        elif node.get('kind') == 'container':
            stack.extend((kid, owner) for kid in reversed(_children(graph, node))
                         if kid.get('own_visible') is not False and (kid.get('name') or '') not in _SKIPPED)
    return found


def card_lines(graph: Any, card: dict | None) -> tuple[str, ...]:
    """'Madngela', 'Distance: 169.98Ly', 'Allegiance: Empire' and so on, without the kind of card."""
    texts = _card_texts(graph, card) if card is not None else []
    kind = next((text for owner, text in texts if owner == 'containerLabel'), None)
    lines: list[str] = [text for owner, text in texts if owner == 'systemLabel'][:1]
    label = ''
    for owner, text in texts:
        if text == kind or owner in ('containerLabel', 'systemLabel'):
            continue
        if text.endswith(':'):
            if label:
                lines.append(label)
            label = text
            continue
        line = f'{label} {text}' if label else text
        label = ''
        if line not in lines:
            lines.append(line)
    return tuple(lines)


def spoken_card(graph: Any, card: dict | None) -> tuple[str, ...]:
    """The first facts for the spoken line. Left Alt with the arrows reads all of them."""
    return spoken_part(graph, card_lines(graph, card), _SPOKEN_FACTS)


def tab_lines(graph: Any, ancestors: Ancestors, texts: tuple[str, ...], cache: UISessionCache | None) -> tuple[str, ...]:
    """The open card, for the arrows, while the focus is on the buttons beside it."""
    side = _find_ancestor(ancestors, names=('rightHandPanel',))
    if side is None:
        return ()

    def read() -> dict[str, Any]:
        return {'lines': card_lines(graph, _find_visible_child(graph, side[0], ('panelsContainer',), max_depth=4))}

    page = panel_details(cache, ('map_card', texts), quick=dict, full=read)
    return tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),)
