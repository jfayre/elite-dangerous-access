"""Codex: the page beside a list, one fact a line.

Build b1e9c86c, recorded on 2026-12-26. ``contentContainer`` holds the page of the group under the focus.
On the stats screen it is made of ``StatisticsGrid`` parts, each with a heading and a grid of ``Statistic``.
The Session Log shows the details of the entry that Space opened, wherever the focus is. The game marks that entry
as toggled, but not the one that is open from the start. Its title and its last time are those of the details.
The Knowledge Base, the Pilot's Handbook and the Archive have a page of titles, texts and captioned pictures.
``missingDataWarning`` stands in for an empty page. An Archive with entries has not been seen yet.
"""
from __future__ import annotations

from typing import Any

from elite_access.line_reader import split_lines
from native.scaleform._i18n import _pick
from native.scaleform.cuts import spoken_part
from native.scaleform.dom import _collect_named_texts, _find_ancestor, _find_visible_child
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_field_fast
from native.scaleform.models import UISessionCache
from native.scaleform.screens._batch import _batch_from_display, _children, _class_of, _find_class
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


def _named_parts(graph: Any, screen: dict, names: tuple[str, ...], around: tuple[str, ...]) -> dict[str, dict]:
    """Visible parts by name, found in one pass that leaves out the lists named in ``around``."""
    found: dict[str, dict] = {}
    level = [screen]
    for _depth in range(12):
        kids = [kid for part in level for kid in _children(graph, part)
                if kid.get('kind') == 'container' and kid.get('own_visible') is not False]
        found.update((kid['name'], kid) for kid in kids if kid.get('name') in names)
        level = [kid for kid in kids if kid.get('name') not in (*names, *around, '_skinContainer', '_backButton')]
        if not level or len(found) == len(names):
            break
    return found


def _log_details(graph: Any, screen: dict, cache: UISessionCache | None) -> tuple[str, str, tuple[str, ...]]:
    """The title of the open entry, the time of its last event, and its events and sums as lines."""
    parts = _named_parts(graph, screen, ('actionLabel', 'breakdownList', 'statisticContainer'), ('logsPane', 'logIcon'))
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


def _paragraphs(graph: Any, node: dict) -> list[str]:
    """The sentences below a part. The game breaks lines inside a text, as between a name and its kind."""
    return [line for _name, raw in _collect_named_texts(graph, node) for piece in raw.replace('\r', '\n').split('\n')
            for line in split_lines(_clean_text_token(piece))]


def _article(graph: Any, screen: dict, cache: UISessionCache | None) -> tuple[str, tuple[str, ...]]:
    """The title of the page beside the list, and its captions and sentences in reading order."""
    parts = _named_parts(graph, screen, ('mainContent', 'missingDataWarning', 'pageLabel'), ('menu', 'sidePanelContainer'))
    title, lines = '', []
    for box, _box in _find_class(graph, parts['mainContent'], 'Box', cache, skip=_SKINS, depth=4) if 'mainContent' in parts else ():
        rows = [row for holder in _children(graph, box) for row in _children(graph, holder)
                if row.get('kind') == 'container' and row.get('own_visible') is not False]
        for row, obj in zip(rows, _batch_from_display(graph, rows) if rows else ()):
            cls = _class_of(graph, obj, cache)
            if cls == 'TitleInfoItem' and not title:
                title = ' '.join(_texts(graph, row))
            elif cls == 'ImageSectionItemRenderer':
                captions = _texts(graph, row)
                if captions:
                    lines.append(f"{_pick('그림', 'Picture')}: {', '.join(captions)}")
            else:
                lines.extend(_paragraphs(graph, row))
    lines += _texts(graph, parts.get('missingDataWarning'))
    if 'pageLabel' in parts:  # the lines are those of one page
        lines.append(f"{_pick('쪽', 'Page')} {' '.join(_texts(graph, parts['pageLabel']))}")
    return title, tuple(lines)


def codex_article(graph: Any, short_cls: str, ancestors: Ancestors, texts: tuple[str, ...],
                  cache: UISessionCache | None) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """Knowledge Base, Pilot's Handbook and Archive: a title on the list, and its text for the arrows.

    The page follows the focus. Going right to it reads all of it in one go.
    """
    screen = _find_ancestor(ancestors, classes=('ArticleScreen', 'ArchiveScreen'))
    if screen is None:
        return None
    if short_cls == 'Box':
        title, lines = _article(graph, screen[0], cache)
        # A heading has no full stop, and without one it would run into the text below it.
        page = ' '.join(f'{line}.' if line[-1].isalnum() or line[-1] == ')' else line for line in lines)
        return (tuple(part for part in (title, page) if part) or texts), lines or texts
    if short_cls != 'ArticleToggleButton' or not texts:
        return texts, (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)
    page = panel_details(cache, ('codex_article', texts), quick=dict,
                         full=lambda: {'lines': _article(graph, screen[0], cache)[1]})
    return texts, tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No text shown yet'),)


def codex_topic(graph: Any, short_cls: str, ancestors: Ancestors, texts: tuple[str, ...],
                cache: UISessionCache | None) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """The topics of the Knowledge Base and the Pilot's Handbook, with what a topic is about for the arrows."""
    screen = _find_ancestor(ancestors, classes=('GuideSubjectScreen',))
    if screen is None:
        return None
    if short_cls != 'GuideSubCategoryButton' or not texts:
        return texts, texts or (_pick('더 읽을 내용 없음', 'Nothing more to read here'),)
    if len(texts) > 1 and texts[0] == 'Odyssey Content':  # a badge that is drawn above the name
        texts = (*texts[1:], texts[0])

    def about() -> dict[str, Any]:
        parts = _named_parts(graph, screen[0], ('sectionLabel', 'subSectionDescription'), ('grid',))
        shown = ' '.join(_texts(graph, parts.get('sectionLabel')))
        same = shown.casefold() == texts[0].casefold()
        return {'lines': tuple(_paragraphs(graph, parts['subSectionDescription'])) if same and len(parts) == 2 else ()}

    page = panel_details(cache, ('codex_topic', texts), quick=dict, full=about)
    return texts, tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No text shown yet'),)
