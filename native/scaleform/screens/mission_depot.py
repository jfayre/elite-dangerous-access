"""MissionDepotButton paired AS3 count reader and slider deduplication helper."""
from __future__ import annotations

import math
import re

from native.menu_discovery import DiscoveryPacket
from native.scaleform._i18n import _pick
from native.scaleform.dom import (
    _find_ancestor,
    _merge_desc,
    _read_ref_or_child_node,
    _safe_from_display,
)
from native.scaleform.focus_format import _clean_text_token
from native.scaleform.memory import (
    _read_fields_fast,
    _read_string_field_fast,
)
from native.scaleform.models import UISessionCache
from native.scaleform.reading import Focus
from native.scaleform.screens._batch import _read_string_fields_fast, parts_by_name, text_below, texts_by_name
from native.scaleform.screens.widgets import _read_numeric_stepper_texts


_DEPOT_RAW_RATIO_RE = re.compile(r'^\d[\d,]*(?:\.\d+)?\s*/\s*\d[\d,]*(?:\.\d+)?$')


def _fmt_depot_int(val: object) -> str | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        return None
    return str(int(round(float(val))))


def _as_depot_float(val: object) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        return None
    return float(val)


def _read_depot_nums_batch(
    graph: DiscoveryPacket,
    obj: dict | None,
    names: tuple[str, ...],
    cache: UISessionCache | None,
    *,
    extra_specs: tuple[tuple[str, str], ...] = (),
) -> tuple[dict[str, float | None], dict[str, object]]:
    """Batch-read AS3 numeric slots (number -> int32 -> uint32 fallback) plus optional extra scalar slots."""
    nums: dict[str, float | None] = {n: None for n in names}
    extras: dict[str, object] = {n: None for n, _k in extra_specs}
    if obj is None:
        return nums, extras
    raw = _read_fields_fast(graph, obj, extra_specs + tuple((n, 'number') for n in names), cache)
    for n, _k in extra_specs:
        extras[n] = raw.get(n)
    missing: list[str] = []
    for n in names:
        val = _as_depot_float(raw.get(n))
        if val is not None:
            nums[n] = val
        else:
            missing.append(n)
    for fallback_kind in ('int32', 'uint32'):
        if not missing:
            break
        fb = _read_fields_fast(graph, obj, tuple((n, fallback_kind) for n in missing), cache)
        still_missing: list[str] = []
        for n in missing:
            val = _as_depot_float(fb.get(n))
            if val is not None:
                nums[n] = val
            else:
                still_missing.append(n)
        missing = still_missing
    return nums, extras


def _depot_bars(graph: DiscoveryPacket, ancestors: tuple[tuple[dict, str | None], ...], cache: UISessionCache | None) -> list[tuple[str, str, str]]:
    """The two bars of the page, where the goods come from and where they go. Each has its place, its units and its limit."""
    panel = _find_ancestor(ancestors, classes=('MissionDepotPanel',), names=('missionDepotPanel',))
    panel_obj = _safe_from_display(graph, panel[0]) if panel is not None else None
    bars = []
    for field in ('pickup', 'delivery') if panel_obj is not None else ():
        _obj, node = _read_ref_or_child_node(graph, panel_obj, panel[0], field, cache, max_depth=2)
        shown = texts_by_name(graph, node)

        def pair(label: str, value: str, between: str = ' ') -> str:
            return f'{shown[label].capitalize() if shown[label].isupper() else shown[label]}{between}{shown[value]}' \
                if shown.get(label) and shown.get(value) else ''

        bars.append((pair('depotType', 'locationName', ': '), pair('keySquareDescription', 'keySquareValue'),
                     pair('keyThresholdDescription', 'keyThresholdValue')))
    return bars


def _free_space(space: float | None) -> str:
    amount = _fmt_depot_int(space)
    return f"{_pick('남은 화물칸', 'Available Cargo Space')} {amount}" if amount is not None else ''


def depot_lines(focus: Focus) -> tuple[str, ...]:
    """The page for Left Alt and the arrows, while the focus is on its button."""
    lines = [', '.join(filter(None, bar)) for bar in _depot_bars(focus.graph, focus.ancestors, focus.cache)]
    nums, extras = _read_depot_nums_batch(focus.graph, focus.obj, ('_cargoSpace',), focus.cache, extra_specs=(('_pickUp', 'boolean'),))
    if extras['_pickUp'] is True:
        lines.append(_free_space(nums['_cargoSpace']))
    return tuple(filter(None, lines))


def _format_mission_depot_button(
    graph: DiscoveryPacket,
    mdb_node: dict,
    mdb_obj: dict | None,
    ancestors: tuple[tuple[dict, str | None], ...],
    texts: tuple[str, ...],
    description: str | None,
    cache: UISessionCache | None,
) -> tuple[tuple[str, ...], str | None]:
    """The name of the button with the counts that belong to it.

    A pick-up says the units that the page shows and the free cargo space. The amount is chosen on the next step, so it is not said here.
    """
    if mdb_obj is None:
        return texts, description
    nums, extras = _read_depot_nums_batch(
        graph,
        mdb_obj,
        ('_itemsInCargo', '_maxDeliveryItems', '_cargoSpace'),
        cache,
        extra_specs=(('_pickUp', 'boolean'),),
    )
    pick_up = extras['_pickUp']
    if not isinstance(pick_up, bool):
        return texts, description

    str_vals = _read_string_fields_fast(
        graph, mdb_obj, ('_baseTitle', '_baseButtonLabel', '_baseDescription'), cache,
    )
    base_title = _clean_text_token(str_vals.get('_baseTitle'))
    base_btn_lbl = _clean_text_token(str_vals.get('_baseButtonLabel'))
    base_desc = _clean_text_token(str_vals.get('_baseDescription'))

    if pick_up:
        # The other texts of the button are the placeholders of the next step, such as 'Items Delivering' and '23'.
        title = text_below(graph, parts_by_name(graph, mdb_node, ('baseButtonLabel',), depth=4).get('baseButtonLabel'))
        units = (units for _place, units, _limit in _depot_bars(graph, ancestors, cache))
        out = tuple(filter(None, (title, *units, _free_space(nums['_cargoSpace']))))
        return (out, _merge_desc(description, [base_desc]) if base_desc else description) if out else (texts, description)

    items_in_cargo = nums['_itemsInCargo']
    max_delivery = nums['_maxDeliveryItems']

    st_obj, _st_node = _read_ref_or_child_node(graph, mdb_obj, mdb_node, '_stepper', cache, max_depth=2)
    step_nums, _ = _read_depot_nums_batch(graph, st_obj, ('_currValue', '_maxValue'), cache)
    step_curr = step_nums['_currValue']
    step_max = step_nums['_maxValue']

    if all(v is None for v in (items_in_cargo, max_delivery, step_curr, step_max)):
        return texts, description

    curr_s = _fmt_depot_int(step_curr)
    step_max_s = _fmt_depot_int(step_max) if (step_max is not None and step_max > 0) else None
    counts: list[str] = []
    max_d_s = _fmt_depot_int(max_delivery) if (max_delivery is not None and max_delivery > 0) else step_max_s
    if curr_s is not None:
        amt = f'{curr_s} / {max_d_s}' if max_d_s is not None else curr_s
        counts.append(f"{_pick('납품 수량', 'Items Delivering')} {amt}")
    cargo_s = _fmt_depot_int(items_in_cargo)
    if cargo_s is not None:
        counts.append(f"{_pick('화물칸 잔여', 'Items Remaining in Cargo')} {cargo_s}")

    if not counts:
        return texts, description

    title = base_title or base_btn_lbl
    if not title:
        for t0 in texts:
            if t0 and any(ch.isalpha() for ch in t0):
                title = t0
                break
    out: list[str] = ([title] if title else []) + counts
    if base_desc:
        description = _merge_desc(description, [base_desc])
    return tuple(out), description


def _peek_mission_depot_context(
    graph: DiscoveryPacket,
    node: dict,
    short_cls: str,
    ancestors: tuple[tuple[dict, str | None], ...],
    texts: tuple[str, ...],
    description: str | None,
    cache: UISessionCache | None,
) -> tuple[bool, tuple[str, ...], str | None]:
    """Handle MissionDepotButton and its Confirm/Cancel children; returns (handled, texts, description)."""
    mdb = (node, short_cls) if short_cls == 'MissionDepotButton' else _find_ancestor(ancestors, classes=('MissionDepotButton',))
    if mdb is None:
        return False, texts, description
    mdb_node, _ = mdb
    mdb_obj = _safe_from_display(graph, mdb_node)
    if short_cls == 'MissionDepotButton':
        out_texts, out_desc = _format_mission_depot_button(graph, mdb_node, mdb_obj, ancestors, texts, description, cache)
        return True, out_texts, out_desc
    if (node.get('name') or '') == 'cancel':
        return True, texts, description
    st_obj, st_node = _read_ref_or_child_node(graph, mdb_obj, mdb_node, '_stepper', cache, max_depth=2)
    step_txts: tuple[str, ...] = ()
    if st_obj is not None:
        step_nums, _ = _read_depot_nums_batch(graph, st_obj, ('_currValue', '_maxValue'), cache)
        curr_s = _fmt_depot_int(step_nums['_currValue'])
        max_val = step_nums['_maxValue']
        max_s = _fmt_depot_int(max_val) if (max_val is not None and max_val > 0) else None
        if curr_s is not None:
            step_txts = (f'{curr_s} / {max_s}' if max_s is not None else curr_s,)
    if not step_txts and st_node is not None:
        step_txts = _read_numeric_stepper_texts(graph, st_node, st_obj, cache)
    merged = [t0 for t0 in texts if not _DEPOT_RAW_RATIO_RE.match(t0.strip())] if step_txts else list(texts)
    if not merged and mdb_obj:
        base_title = _clean_text_token(_read_string_field_fast(graph, mdb_obj, '_baseTitle', cache))
        if base_title:
            merged.append(base_title)
    for st in step_txts:
        if st not in merged:
            merged.append(st)
    return True, tuple(merged), description
