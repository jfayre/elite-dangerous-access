"""Codex: the page beside a list, one fact a line.

Build b1e9c86c, recorded on 2026-12-26. ``contentContainer`` holds the page of the group under the focus.
On the stats screen it is made of ``StatisticsGrid`` parts, each with a heading and a grid of ``Statistic``.
"""
from __future__ import annotations

from typing import Any

from native.scaleform._i18n import _pick
from native.scaleform.dom import _collect_named_texts, _find_ancestor, _find_visible_child
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.models import UISessionCache
from native.scaleform.screens._batch import _find_class
from native.scaleform.screens.outfitting_reading import panel_details

_SKINS = ('AbstractContainerSkin', 'ScrollPaneSkin', 'NoBackgroundScrollPaneSkin', 'TextAreaSkin')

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
