"""Shipyard: what the screen shows about the ship under the focus, one fact a line.

Build b1e9c86c, recorded on 2026-12-26. ``shipText`` has the description and ``shipDetails`` the vessel bay,
the seats and the landing pad. ``shipStats`` is a page that the game's own key ('Show details') brings up. It
follows the focused ship while it is hidden too: it held the numbers of the Cobra without having been opened.
An icon in front of a number compares it with the ship the player flies now.
"""
from __future__ import annotations

import re
from typing import Any

from elite_access.line_reader import split_lines
from native.scaleform._i18n import _pick, _t
from native.scaleform.dom import (
    _collect_named_texts, _find_ancestor, _find_visible_child, _read_ref_or_child_node, _safe_from_display,
)
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_dynamic_object_strings, _read_fields_fast
from native.scaleform.models import UISessionCache
from native.scaleform.screens._batch import _batch_from_display, _children, _class_of, _find_class
from native.scaleform.screens.outfitting_reading import panel_details

_SKINS = ('AbstractContainerSkin', 'ScrollPaneSkin', 'TextAreaSkin')
_ARROW_RE = re.compile(r'^\[Arrow(Up|Down)?\w*\]\s*')

Ancestors = tuple[tuple[dict, str | None], ...]


def _named_part(graph: Any, area: dict, name: str) -> dict | None:
    """A part right inside the screen's area, hidden or not. Its container has no name of its own."""
    for holder in _children(graph, area):
        for part in (holder, *(_children(graph, holder) if holder.get('kind') == 'container' else ())):
            if part.get('name') == name:
                return part
    return None


def _texts(graph: Any, node: dict | None) -> list[str]:
    if node is None:
        return []
    cleaned = (_clean_text_token(raw) for _name, raw in _collect_named_texts(graph, node))
    return [text for text in cleaned if text]


def _value(text: str) -> str:
    arrow = _ARROW_RE.match(text)
    if not arrow:
        return text
    text = text[arrow.end():]
    if arrow[1] == 'Up':
        return _t('{}, 현재 함선보다 높음', '{}, more than your ship', text)
    if arrow[1] == 'Down':
        return _t('{}, 현재 함선보다 낮음', '{}, less than your ship', text)
    return text


def _fact_lines(graph: Any, panel: dict | None, cache: UISessionCache | None) -> list[str]:
    """'Top speed: 282m/s, more than your ship' for each row of a list, without the headings between them."""
    lines: list[str] = []
    for box, _obj in _find_class(graph, panel, 'Box', cache, skip=_SKINS, depth=8) if panel is not None else ():
        rows = [row for holder in _children(graph, box) for row in _children(graph, holder)
                if row.get('kind') == 'container' and row.get('own_visible') is not False]
        for row, obj in zip(rows, _batch_from_display(graph, rows)):
            texts = _texts(graph, row)
            if len(texts) >= 2:
                lines.append(f'{texts[0]}: {_value(" ".join(texts[1:]))}')
            elif texts and _class_of(graph, obj, cache) == 'ShipSliderStat':
                bar, _node = _read_ref_or_child_node(graph, obj, row, 'valueBar', cache, max_depth=2)
                size = _read_fields_fast(graph, bar, (('_current', 'int32'), ('_max', 'int32')), cache) if bar else {}
                if type(size.get('_current')) is int and type(size.get('_max')) is int:
                    lines.append(_t('{0}: {2} 중 {1}', '{}: {} of {}', texts[0], size['_current'], size['_max']))
    return lines


def _ship_facts(graph: Any, area: dict, ship: str, cache: UISessionCache | None) -> dict[str, Any]:
    about = _named_part(graph, area, 'shipText')
    shown = {name: _clean_text_token(raw) for name, raw in _labelled_texts(graph, about)}
    if (shown.get('shipModelName') or '').casefold() != ship.casefold():
        return {}  # the panels still belong to the ship before
    details = _find_visible_child(graph, area, ('shipDetails',), max_depth=7, max_nodes=64)
    return {'lines': (
        *_texts(graph, _named_part(graph, area, 'shipStatus')),
        *_fact_lines(graph, details, cache),
        *_fact_lines(graph, _named_part(graph, area, 'shipStats'), cache),
        *split_lines(shown.get('shipDescription')),
    )}


def _labelled_texts(graph: Any, node: dict | None) -> list[tuple[str, str]]:
    """The text of each named label. The text itself has no name."""
    found: list[tuple[str, str]] = []
    for holder in _children(graph, node) if node is not None else ():
        for label in _children(graph, holder) if holder.get('kind') == 'container' else ():
            if label.get('name') in ('shipModelName', 'shipDescription') and label.get('own_visible') is not False:
                found.extend((label['name'], raw) for _name, raw in _collect_named_texts(graph, label, max_nodes=8))
    return found


def ship_row_texts(graph: Any, obj: dict | None, texts: tuple[str, ...], cache: UISessionCache | None) -> tuple[str, ...]:
    """Say with the price that a ship can't be bought here. The first line for the arrows says why."""
    row = _read_dynamic_object_strings(graph, obj, '_data', ('shipAvailable',), cache, scalars=True)
    if texts and row.get('shipAvailable') is False:
        return (*texts, _pick('구매 불가', 'unavailable'))
    return texts


def ship_shop_lines(graph: Any, short_cls: str, ancestors: Ancestors, texts: tuple[str, ...],
                    description: str | None, cache: UISessionCache | None) -> tuple[str, ...]:
    """Lines for Left Alt and the arrows. There is always one, or the game would take the arrow and move the focus."""
    if short_cls != 'ShipMenuItem' or not texts:
        return (description,) if description else (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)
    area = _find_ancestor(ancestors, classes=(), names=('screenArea',))
    if area is None:
        return (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)
    details = panel_details(cache, ('shipyard', texts), quick=dict,
                            full=lambda: _ship_facts(graph, area[0], texts[0], cache))
    return tuple(details.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),)
