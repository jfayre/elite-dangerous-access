"""Starport Services: what stands around the buttons about the station, its faction, the player and the ship.

Build b1e9c86c, recorded on 2026-12-26 at a station in normal operation. The arrows read it. Only an operational status other than
'Normal' is spoken when the screen opens, and that has not been seen yet.
"""
from __future__ import annotations

from typing import Any

from native.scaleform._i18n import _pick, _t
from native.scaleform.reading import Focus, Reading
from native.scaleform.screens._batch import parts_by_name, text_below
from native.scaleform.screens.outfitting_reading import panel_details

_LISTS = ('navigation', 'newsCycler', 'topButtons', 'bottomButtons', 'welcomeContainer')  # the player reaches these with the focus
_FACTS = (
    'repLabel', 'repQuoteLabel', 'operationalStatusHeading', 'statusValueField', 'locationNameLabel', 'locationSubLabel',
    'locationAdditionalInfoLabel', 'infoLabel', 'factionStateLocLabel', 'factionStateValueLabel', 'systemInfluenceLocLabel',
    'influenceValueLabel', 'localRepHeadingLabel', 'localRepValueLabel', 'landingPadLabel', 'shipNameLabel', 'shipIDLabel',
    'repairStatusComp', 'fuelStatusComp', 'creditsLabel', 'arxLabel', 'mercCoinsLabel')
_NORMAL = ('normal', '정상')


def _percent(graph: Any, part: dict | None) -> str:
    """A copy of the number stands behind it."""
    return text_below(graph, parts_by_name(graph, part, ('valueLabel',), depth=3).get('valueLabel')) if part is not None else ''


def _header_lines(focus: Focus) -> tuple[str, ...]:
    graph = focus.graph
    parts = parts_by_name(graph, focus.ancestors[0][0], _FACTS, skip=_LISTS, depth=24)
    drawn = {name: text_below(graph, part) for name, part in parts.items()}

    def pair(label: str, value: str) -> str:
        return ': '.join(text for text in (drawn.get(label), drawn.get(value)) if text) if drawn.get(value) else ''

    def together(*names: str) -> str:
        return ', '.join(drawn[name] for name in names if drawn.get(name))

    def named(words: str, value: str | None) -> str:
        return f'{words}: {value}' if value else ''

    money = ', '.join(text for text in (
        drawn.get('creditsLabel'), _t('{} 아크', '{} Arx', drawn['arxLabel']) if drawn.get('arxLabel') else '',
        _t('{} 머크 코인', '{} Merc Coins', drawn['mercCoinsLabel']) if drawn.get('mercCoinsLabel') else '') if text)
    lines = (
        pair('repLabel', 'repQuoteLabel'), pair('operationalStatusHeading', 'statusValueField'),
        together('locationNameLabel', 'locationSubLabel', 'locationAdditionalInfoLabel'), named(_pick('세력', 'Faction'), drawn.get('infoLabel')),
        pair('factionStateLocLabel', 'factionStateValueLabel'), pair('systemInfluenceLocLabel', 'influenceValueLabel'),
        pair('localRepHeadingLabel', 'localRepValueLabel'), (drawn.get('landingPadLabel') or '').capitalize(),
        named(_pick('함선', 'Ship'), together('shipNameLabel', 'shipIDLabel')), named(_pick('수리 상태', 'Repair'), _percent(graph, parts.get('repairStatusComp'))),
        named(_pick('연료', 'Fuel'), _percent(graph, parts.get('fuelStatusComp'))), named(_pick('잔액', 'Balance'), money))
    return tuple(line for line in lines if line)


def station_header(focus: Focus, reading: Reading) -> None:
    """The arrows read the header from every button of the main screen. Runs last, so a window with lines of its own keeps them."""
    if reading.lines or reading.popup_label or not focus.ancestors:
        return
    graph = focus.graph
    found = parts_by_name(graph, focus.ancestors[0][0], ('statusValueField', 'operationalStatusHeading'), skip=_LISTS, depth=24)
    status = text_below(graph, found.get('statusValueField'))
    if not status:
        return  # another page of the station menu
    if status.casefold() not in _NORMAL and not reading.section_label:
        reading.section_name = 'station_status'
        reading.section_label = ': '.join(text for text in (text_below(graph, found.get('operationalStatusHeading')), status) if text)
    page = panel_details(focus.cache, ('station_header', focus.node.get('address')), quick=dict, full=lambda: {'lines': _header_lines(focus)})
    reading.lines = tuple(page.get('lines') or ()) or (_pick('아직 정보 없음', 'No details shown yet'),)
