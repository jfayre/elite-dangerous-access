"""Reading the game's lists of components, which every reader of things around the ship and the SRV needs. Read-only."""
from __future__ import annotations

import struct
from typing import Any

from elite_access.native_client import NativeReadError
from native.menu_watch_probe import PacketAnchorChanged
from native.sensor_transforms import _discard_packet, _end_packet, _is_plausible_user_ptr, _read_batch_chunked

Row = tuple[int, int, bytes, int, int, int]  # entity, address and bytes of a component, and the slot, start and size of its block

_MOST_ENTRIES = 1024  # of one list of components
_MOST_PARTS = 32  # blocks of one list
_READ_ERRORS = (NativeReadError, OSError, RuntimeError, ValueError, KeyError, struct.error)


def packet(session: Any, work: Any, commands: int = 4000, ms: int = 1500) -> Any:
    """Run some reads that belong together. None if anything moved meanwhile."""
    if getattr(session, 'closed', False) or getattr(session, 'connection_failed', False) or getattr(session, 'packet_id', None) is not None:
        return None
    is_open = False
    try:
        session.begin(commands, ms, fast=True)
        is_open = True
        found = work()
        valid = _end_packet(session)
        is_open = False
        return found if valid else None
    except PacketAnchorChanged:
        is_open = False
        return None
    except _READ_ERRORS:
        return None
    finally:
        if is_open:
            _discard_packet(session)


def pointer(raw: bytes, at: int = 0) -> int:
    value = struct.unpack_from('<Q', raw, at)[0] if at + 8 <= len(raw) else 0
    return value if _is_plausible_user_ptr(value) else 0


def entries(session: Any, place: tuple[int, int]) -> list[Row]:
    """Each component of a list as entity, address, bytes, and the slot, start and size of its block.

    A full list goes on in further blocks. The newest one is at +0x40 of the list, and each leads to the one before it at +0x20."""
    list_at, size = place
    head = session.module_read(list_at + 0x30, 0x18)
    slot, block = session.module_base + list_at + 0x30, pointer(head)
    out: list[Row] = []
    seen: set[int] = set()
    left = _MOST_ENTRIES
    while block and block not in seen and left > 0 and len(seen) < _MOST_PARTS:
        raw = session.read(block, 0x50, slot, block, 0x50)
        length = struct.unpack_from('<Q', raw, 0x48)[0]
        if pointer(raw) != block or not 0x100 <= length <= 0x400000:
            break
        count = min((length - 0x80) // size, left)
        left -= count
        heads = _read_batch_chunked(session, [(block + 0x80 + i * size, 0x40, slot, block, length) for i in range(count)])
        for i, entry in enumerate(heads):
            entity, kind = pointer(entry, 0x38), pointer(entry)
            if entity and session.module_base <= kind:
                out.append((entity, block + 0x80 + i * size, entry, slot, block, length))
        if seen:
            slot, following = block + 0x20, pointer(raw, 0x20)
        else:
            slot, following = session.module_base + list_at + 0x40, pointer(head, 0x10)
        seen.add(block)
        block = following
    return out
