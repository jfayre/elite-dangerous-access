"""Reads any page of the game by the blocks it is built from, one line for each block, in the order they are drawn.

The game puts its pages together from a small set of parts, and the class of a part says what it is. ``ROWS`` are a label with its
values, ``GROUPS`` a name with rows below it, ``DRAWN`` rows that also say something with a picture. A ``Label`` stands alone, and one
without a name is the caption of the next one. Buttons are left out, because the player reaches them with the focus. Everything else
only arranges other parts. Text anywhere else means a block that is not known yet. Then the page has no lines at all, so that nothing
is said wrongly, and the session log gets its class as ``ui_read_limit``.

``_collect_structured_texts`` in ``dom.py`` is older. It does not look at classes, so it has to guess what belongs together.
To read a new page, add the class around it to ``PAGES`` and the blocks it lacks to the lists. Build b1e9c86c, recorded on 2026-12-26.
"""
from __future__ import annotations

from typing import Any

from native.scaleform._i18n import _pick, _t
from native.scaleform.cuts import note_limit
from native.scaleform.dom import _find_ancestor
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import _read_fields_fast
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import _batch_from_display, _children, _class_of, named_texts, texts_below, texts_by_name
from native.scaleform.screens.outfitting_reading import panel_details

PAGES = ('HomePanel', 'StatusPanel', 'CommanderScreen')
LABELS = frozenset({'Label', 'TextArea'})
ROWS = frozenset({'StaticInfo', 'TableRow', 'TableRowLarge', 'TableRowText', 'Heading', 'FactionInfoBlock', 'Statistic'})
GROUPS = frozenset({'FactionInfo'})
EMPTY = frozenset({'Asset', 'Image', 'HRule', 'Spacer'})  # pictures, lines and gaps
_ROW_LABELS = ('label', 'title', 'labelField')
_MAX_PARTS = 1500  # Home has about 170


class _NotKnown(Exception):
    """A page that can't be read whole."""


def _row(graph: Any, node: dict) -> str:
    """'Rebuy cost: 377 Cr'. The label can be drawn after its values."""
    label, values = '', []
    for name, text in named_texts(graph, node):
        if name in _ROW_LABELS and not label:
            label = text
        elif name == 'mercCoinsLabel':  # a number behind a line, with a coin beside it
            values.append(_t('{} 머크 코인', '{} Merc Coins', text.lstrip('| ')))
        else:
            values.append(text)
    if not label and len(values) > 1:  # where the texts have no names, the label comes first
        label = values.pop(0)
    return ': '.join(part for part in (label, ', '.join(values)) if part)


def _rank(graph: Any, node: dict, obj: dict, cache: UISessionCache | None) -> str:
    """'Trade rank: Peddler, 97%'. The progress is a bar, and a locked rank has a picture in place of both."""
    drawn = texts_by_name(graph, node)
    parts = {kid.get('name') for kid in _children(graph, node) if kid.get('own_visible') is not False}
    fields = _read_fields_fast(graph, obj, (('_locked', 'boolean'), ('_progress', 'number')), cache)
    values = [drawn.get('rankLabel')]
    if fields.get('_locked') is True:
        values.append(_pick('잠김', 'locked'))
        if 'odysseyContent' in parts:
            values.append(_pick('오디세이 콘텐츠', 'Odyssey content'))
    elif 'progressBar' in parts and isinstance(progress := fields.get('_progress'), float) and 0 <= progress <= 1:
        values.append(f'{int(progress * 100 + 0.001)}%')  # rounded down like in the journal, but 0.32 is stored as 0.3199999
    return f"{drawn.get('titleLabel', '')}: {', '.join(value for value in values if value)}"


DRAWN = {'RankIndicator': _rank}


def _lines(graph: Any, node: dict, cls: str, cache: UISessionCache | None, count: list[int]) -> list[str]:
    kids = [kid for kid in _children(graph, node) if kid.get('own_visible') is not False]
    count[0] += len(kids)
    if count[0] > _MAX_PARTS:
        note_limit('page_blocks', node, _MAX_PARTS)
        raise _NotKnown
    boxes = [kid for kid in kids if kid.get('kind') == 'container']
    objects = {box['address']: obj for box, obj in zip(boxes, _batch_from_display(graph, boxes))}
    own: list[str] = []
    lines: list[str] = []
    caption = ''
    for kid in kids:
        if kid.get('kind') == 'text':
            text = _clean_text_token(graph.menu.text(kid))
            if text and cls not in GROUPS:
                note_limit('unknown_block', {'name': cls}, 0)
                raise _NotKnown
            own.append(text or '')
        if kid['address'] not in objects:
            continue
        obj = objects[kid['address']]
        kind = _class_of(graph, obj, cache)
        if kind in EMPTY or 'Button' in kind:
            continue
        if kind in LABELS:
            text, name = ' '.join(texts_below(graph, kid)), kid.get('name') or ''
            if text and (not name or name.startswith('instance')):
                lines.append(caption)
                caption = text
            elif text:
                lines.append(f'{caption}: {text}' if caption else text)
                caption = ''
            continue
        lines.append(caption)
        caption = ''
        if kind in DRAWN:
            lines.append(DRAWN[kind](graph, kid, obj, cache))
        elif kind in ROWS:
            lines.append(_row(graph, kid))
        else:
            lines += _lines(graph, kid, kind or cls, cache, count)
    return [line for line in (*own, *lines, caption) if line]


def page_lines(graph: Any, page: dict, cache: UISessionCache | None = None) -> tuple[str, ...]:
    """All blocks below ``page``, or nothing if one of them is not known."""
    try:
        return tuple(_lines(graph, page, '', cache, [0]))
    except _NotKnown:
        return ()


def page_around(focus: Focus, reading: Reading) -> None:
    """The page around the focus for Left Alt and the arrows, where no other reader has anything for them."""
    if reading.lines or getattr(focus.graph, 'cut_texts', ()) or getattr(focus.graph, 'cut_lines', ()):
        return
    page = _find_ancestor(focus.ancestors, classes=PAGES)
    if page is None:
        return
    found = panel_details(
        focus.cache, ('page', page[0]['address'], focus.node.get('address'), reading.texts),
        quick=lambda: {'lines': (_pick('아직 정보 없음', 'No details shown yet'),)},
        full=lambda: {'lines': page_lines(focus.graph, page[0], focus.cache)},
    )
    lines = tuple(found['lines'])
    if lines and reading.texts and lines[0].casefold() == reading.texts[0].casefold():
        lines = lines[1:]  # the title of the page, which was just spoken
    reading.lines = lines
