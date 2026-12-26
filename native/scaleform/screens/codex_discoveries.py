"""Codex, Discoveries: the map of regions, the kinds of discoveries and the window about one of them.

Build b1e9c86c, recorded on 2026-12-26. Each kind has a count for confirmed and one for reported discoveries,
and some have rumoured ones, each beside an icon. The page names the selected region for every focus, also while
the player is on another one. The name of a region on the map fades in after the focus, so it is read hidden.
Space on a region selects it and moves the focus to its counts.
In the window each variety is a row that opens. Its facts are there while it is closed.
"""
from __future__ import annotations

from typing import Any, NamedTuple

from elite_access.line_reader import split_lines
from native.scaleform._i18n import _pick
from native.scaleform.dom import _collect_named_texts, _find_ancestor
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_field_fast
from native.scaleform.models import UISessionCache
from native.scaleform.screens._batch import _batch_from_display, _children, _class_of
from native.scaleform.screens.outfitting_reading import panel_details

_COUNTS = (('confirmedLabel', '확인됨', 'confirmed'), ('rumouredLabel', '소문', 'rumoured'), ('reportedLabel', '보고됨', 'reported'))
_SUMS = (('discoveriesValue', '확인됨', 'Confirmed'), ('rumouredValue', '소문', 'Rumoured'), ('reportedValue', '보고됨', 'Reported'))
_LISTS = ('menu', 'mainContent', 'collectionMenu', 'regionMap', 'datapane', '_skinContainer')
_COUNT_CLASSES = ('GalacticRegionsCategoryButton', 'CollectionButton')

Ancestors = tuple[tuple[dict, str | None], ...]


class Reading(NamedTuple):
    texts: tuple[str, ...]
    lines: tuple[str, ...]
    popup_label: str | None
    section: tuple[str, str] | None = None  # said when the player comes to another part of the page


def _named(graph: Any, node: dict | None) -> dict[str, str]:
    """The visible texts below a part by their names, the first of each name."""
    out: dict[str, str] = {}
    for name, raw in _collect_named_texts(graph, node) if node is not None else ():
        text = _clean_text_token(raw)
        if text:
            out.setdefault(name, text)
    return out


def _text(graph: Any, node: dict | None) -> str:
    return ' '.join(_named(graph, node).values())


def _any_part(graph: Any, node: dict, name: str, depth: int) -> dict | None:
    """A part below ``node`` by name, hidden or not."""
    level = [node]
    for _step in range(depth):
        level = [kid for part in level if part.get('kind') == 'container' for kid in _children(graph, part)]
        for kid in level:
            if kid.get('name') == name:
                return kid
    return None


def _count_texts(graph: Any, node: dict) -> tuple[str, ...]:
    """'Astronomical Bodies', '2 confirmed', '87 reported'. No rumours is not worth a number."""
    drawn = _named(graph, node)
    if 'labelField' not in drawn:
        return ()
    counts = [f'{drawn[field]} {_pick(ko, en)}' for field, ko, en in _COUNTS
              if field in drawn and not (field == 'rumouredLabel' and drawn[field] == '0')]
    return (drawn['labelField'], *counts)


def _visible_parts(graph: Any, node: dict, names: tuple[str, ...], depth: int = 14) -> dict[str, dict]:
    """The visible parts with these names, found in one pass that leaves out the lists and the map."""
    found: dict[str, dict] = {}
    level = [node]
    for _step in range(depth):
        kids = [kid for part in level for kid in _children(graph, part) if kid.get('own_visible') is not False]
        found.update((kid['name'], kid) for kid in kids if kid.get('name') in names)
        level = [kid for kid in kids if kid.get('kind') == 'container' and kid.get('name') not in (*names, *_LISTS)]
        if not level or len(found) == len(names):
            break
    return found


def _page_lines(graph: Any, screen: dict) -> tuple[str, ...]:
    """The region that the page is about, and its sums."""
    parts = _visible_parts(graph, screen, ('regionLabel', 'regionStat', *(field for field, _ko, _en in _SUMS)))
    lines: list[str] = []
    region = _text(graph, parts.get('regionLabel'))
    if region:
        lines.append(f"{_pick('선택한 지역', 'Selected region')}: {region}")
    if 'regionStat' in parts:
        texts = [_clean_text_token(raw) for _name, raw in _collect_named_texts(graph, parts['regionStat'])]
        lines.append(': '.join(text for text in texts if text))
    lines += [f'{_pick(ko, en)}: {value}' for field, ko, en in _SUMS if (value := _text(graph, parts.get(field)))]
    return tuple(line for line in lines if line)


def _region_texts(graph: Any, node: dict, selected: str) -> tuple[str, ...]:
    label = _any_part(graph, node, 'locationField', 4)
    name = _clean_text_token(graph.menu.text(label)) if label is not None else None
    if not name:
        return ()
    marker = _any_part(graph, node, 'locationMarker', 3)
    out = [name]
    if marker is not None and marker.get('own_visible') is not False:
        out.append(_pick('현재 위치', 'your location'))
    if name.casefold() == selected.casefold():
        out.append(_pick('선택됨', 'selected'))
    return tuple(out)


def _fact_lines(graph: Any, node: dict, cache: UISessionCache | None, depth: int = 14) -> list[str]:
    """The facts and texts of an open or closed row, or of the top of the window, in drawing order."""
    lines: list[str] = []
    kids = [kid for kid in _children(graph, node) if kid.get('kind') == 'container' and kid.get('name') != 'toggleButton']
    for kid, obj in zip(kids, _batch_from_display(graph, kids) if kids else ()):
        cls = _class_of(graph, obj, cache)
        if cls == 'InfoValueButton':
            drawn = _named(graph, kid)
            lines.append(': '.join(drawn[name] for name in ('labelField', 'valueField') if name in drawn))
        elif cls == 'TextSectionItemRenderer':
            lines.extend(split_lines(_text(graph, kid)))
        elif depth > 1 and cls != 'InfoDropDownItem' and not cls.endswith('Skin'):
            lines.extend(_fact_lines(graph, kid, cache, depth - 1))
    return [line for line in lines if line]


def _window(graph: Any, node: dict, obj: dict | None, short_cls: str, ancestors: Ancestors, popup: dict,
            texts: tuple[str, ...], cache: UISessionCache | None) -> Reading:
    parts = _visible_parts(graph, popup, ('title', 'varietiesValue'))
    title, varieties = _text(graph, parts.get('title')), _text(graph, parts.get('varietiesValue'))
    label = ', '.join(part for part in (title, f"{_pick('종류', 'Varieties')}: {varieties}" if varieties else '') if part)
    if short_cls == 'InfoValueButton':
        drawn = _named(graph, node)
        fact = ': '.join(drawn[name] for name in ('labelField', 'valueField') if name in drawn)
        texts = (fact,) if fact else texts
    elif short_cls == 'DropDownButton' and texts:
        is_open = obj is not None and _read_field_fast(graph, obj, '_toggled', 'boolean', cache) is True
        texts = (*texts, _pick('열림', 'open') if is_open else _pick('닫힘', 'closed'))
    row = _find_ancestor(ancestors, classes=('InfoDropDownItem',))
    page = panel_details(cache, ('codex_window', title, texts), quick=dict, full=lambda: {
        'lines': (_fact_lines(graph, row[0], cache) if row is not None else []) + _fact_lines(graph, popup, cache)})
    return Reading(texts, tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),), label or None)


def discoveries(graph: Any, node: dict, obj: dict | None, short_cls: str, ancestors: Ancestors, texts: tuple[str, ...],
                popup_label: str | None, cache: UISessionCache | None) -> Reading | None:
    """What to say on the Discoveries pages, and the lines for Left Alt and the arrows. None on other screens."""
    popup = _find_ancestor(ancestors, classes=('CollectionPopup',), names=('collectionPopup',))
    if popup is not None:
        return _window(graph, node, obj, short_cls, ancestors, popup[0], texts, cache)
    screen = _find_ancestor(ancestors, classes=('GalacticRegionsScreen', 'CollectionScreen'))
    if screen is None:
        return None
    section = None
    region = _text(graph, _visible_parts(graph, screen[0], ('regionLabel',)).get('regionLabel'))
    if short_cls in _COUNT_CLASSES:
        texts = _count_texts(graph, node) or texts
        if short_cls == 'GalacticRegionsCategoryButton' and region:
            section = f'codex_region:{region}', region
    elif _find_ancestor(ancestors, classes=('GalacticRegionsContainer',), names=('regionMap', 'regionContainer')):
        texts = _region_texts(graph, node, region) or texts
        section = 'codex_map', _pick('지역 지도', 'Map of regions')
    page = panel_details(cache, ('codex_discoveries', region, texts), quick=dict,
                         full=lambda: {'lines': _page_lines(graph, screen[0])})
    return Reading(texts, tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),), popup_label, section)
