"""Codex: the page beside a list, one fact a line.

Build b1e9c86c, recorded on 2026-12-26. ``contentContainer`` holds the page of the group under the focus.
On the stats screen it is made of ``StatisticsGrid`` parts, each with a heading and a grid of ``Statistic``.
The Session Log shows the details of the entry that Space opened, wherever the focus is. The game marks that entry
as toggled, but not the one that is open from the start. Its title and its last time are those of the details.
The Archive shows ``missingDataWarning`` while a group is empty. A page with entries has not been seen yet.
"""
from __future__ import annotations

from typing import Any

from native.scaleform._i18n import _pick
from native.scaleform.cuts import spoken_part
from native.scaleform.dom import _collect_named_texts, _find_ancestor, _find_visible_child
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_field_fast
from native.scaleform.models import UISessionCache
from native.scaleform.screens._batch import _children, _find_class
from native.scaleform.screens.outfitting_reading import panel_details

_SKINS = ('AbstractContainerSkin', 'ScrollPaneSkin', 'NoBackgroundScrollPaneSkin', 'TextAreaSkin')
_LOG_PARTS = ('actionLabel', 'breakdownList', 'statisticContainer')

Ancestors = tuple[tuple[dict, str | None], ...]


def _texts(graph: Any, node: dict | None) -> list[str]:
    if node is None:
        return []
    cleaned = (_clean_text_token(raw) for _name, raw in _collect_named_texts(graph, node))
    return [text for text in cleaned if text]


def _stats_page(graph: Any, screen: dict, group: str, cache: UISessionCache | None) -> dict[str, Any]:
    page = _find_visible_child(graph, screen, ('mainContent',), max_depth=8, max_nodes=96, skip_names=frozenset({'menu'}))
    lines: list[str] = []
    headings: list[str] = []
    for grid, _obj in _find_class(graph, page, 'StatisticsGrid', cache, skip=_SKINS, depth=6) if page is not None else ():
        heading = ' '.join(_texts(graph, _find_visible_child(graph, grid, ('headingLeft',), max_depth=4)))
        headings.append(heading.casefold())
        if heading and heading.casefold() != group.casefold():
            lines.append(heading)
        for stat, _stat_obj in _find_class(graph, grid, 'Statistic', cache, skip=_SKINS, depth=6):
            lines.append(': '.join(_texts(graph, stat)))
    # The page names its group, so numbers of the group before are noticed.
    return {'lines': tuple(line for line in lines if line)} if group.casefold() in headings else {}


def stats_lines(graph: Any, short_cls: str, ancestors: Ancestors, texts: tuple[str, ...],
                cache: UISessionCache | None) -> tuple[str, ...]:
    """The numbers of the focused group for Left Alt and the arrows. Nothing outside the stats screen."""
    screen = _find_ancestor(ancestors, classes=('StatsScreen',))
    if screen is None:
        return ()
    if short_cls != 'ArticleToggleButton' or not texts:
        return (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)
    page = panel_details(cache, ('codex_stats', texts), quick=dict,
                         full=lambda: _stats_page(graph, screen[0], texts[0], cache))
    return tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No stats shown yet'),)


def _log_parts(graph: Any, screen: dict) -> dict[str, dict]:
    """The title, the events and the sums of the open entry, found in one pass around the list."""
    found: dict[str, dict] = {}
    level = [screen]
    for _depth in range(9):
        kids = [kid for part in level for kid in _children(graph, part)
                if kid.get('kind') == 'container' and kid.get('own_visible') is not False]
        found.update((kid['name'], kid) for kid in kids if kid.get('name') in _LOG_PARTS)
        level = [kid for kid in kids if kid.get('name') not in (*_LOG_PARTS, 'logsPane', '_skinContainer', 'logIcon', '_backButton')]
        if not level or len(found) == len(_LOG_PARTS):
            break
    return found


def _log_details(graph: Any, screen: dict, cache: UISessionCache | None) -> tuple[str, str, tuple[str, ...]]:
    """The title of the open entry, the time of its last event, and its events and sums as lines."""
    parts = _log_parts(graph, screen)
    last, lines = '', []
    if 'breakdownList' in parts:
        for event, _obj in _find_class(graph, parts['breakdownList'], 'SessionLogBreakdownEntry', cache, skip=_SKINS):
            texts = [(name, _clean_text_token(raw)) for name, raw in _collect_named_texts(graph, event)]
            last = next((text for name, text in texts if name == 'timeLabel' and text), last)
            order = ('timeLabel', 'activityLabel', 'subActivityLabel')
            lines.append(', '.join(text for wanted in order for name, text in texts if name == wanted and text))
    if 'statisticContainer' in parts:
        lines += [': '.join(_texts(graph, stat))
                  for stat, _obj in _find_class(graph, parts['statisticContainer'], 'Statistic', cache, skip=_SKINS)]
    return ' '.join(_texts(graph, parts.get('actionLabel'))), last, tuple(line for line in lines if line)


def session_log(graph: Any, obj: dict | None, short_cls: str, ancestors: Ancestors, texts: tuple[str, ...],
                cache: UISessionCache | None) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """What to say on the Session Log, and its lines for Left Alt and the arrows. None on other screens."""
    screen = _find_ancestor(ancestors, classes=('SessionLogScreen',))
    if screen is None:
        return None
    if short_cls not in ('SessionLogMainEntry', 'VBox') or not texts:
        return texts, (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)
    if short_cls == 'VBox':
        title, _last, lines = _log_details(graph, screen[0], cache)
        return ((title, *spoken_part(graph, lines, 8)) if title and lines else texts), lines or texts
    marked = obj is not None and _read_field_fast(graph, obj, '_toggled', 'boolean', cache) is True

    def details() -> dict[str, Any]:
        title, last, lines = _log_details(graph, screen[0], cache)
        is_open = title.casefold() == texts[0].casefold() and (marked or last in texts[1:])
        return {'lines': lines if is_open else (_pick('스페이스로 열기', 'Press Space to open this entry'),)}

    # An entry can have many events, so the row is spoken before they are read. 'Open' comes from the row itself.
    page = panel_details(cache, ('codex_log', texts, marked), quick=dict, full=details)
    return ((*texts, _pick('열림', 'open')) if marked else texts,
            tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),))


def empty_archive(graph: Any, short_cls: str, ancestors: Ancestors, texts: tuple[str, ...],
                  cache: UISessionCache | None) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """The game's note that a group of the Archive is empty, for the arrows and for the page itself."""
    screen = _find_ancestor(ancestors, classes=('ArchiveScreen',))
    if screen is None:
        return None

    def note() -> dict[str, Any]:
        part = _find_visible_child(graph, screen[0], ('missingDataWarning',), max_depth=7, max_nodes=64,
                                   skip_names=frozenset({'menu', 'sidePanelContainer'}))
        return {'lines': tuple(_texts(graph, part))}

    if short_cls == 'ArticleToggleButton' and texts:
        return texts, tuple(panel_details(cache, ('codex_archive', texts), quick=dict, full=note).get('lines') or ())
    if short_cls in ('Box', 'VBox'):
        lines = note()['lines']
        return (lines, lines) if lines else None
    return None
