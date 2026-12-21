"""Query installed localization data locally without copying it into the repository."""
from __future__ import annotations

import re
import struct
from . import GameError
from .ocr import normalized


def catalog(data):
    if len(data) < 28 or data[:4] not in (b"\xde\x12\x04\x95", b"\x95\x04\x12\xde"):
        raise GameError("localization_format", "Expected a GNU MO file.")
    endian = "<" if data[0] == 0xde else ">"
    _, _, count, ids, strings = struct.unpack_from(endian+"5I", data)
    if max(ids, strings) + count*8 > len(data):
        raise GameError("localization_format", "Truncated string table.")

    def entry(offset, i):
        size, start = struct.unpack_from(endian+"2I", data, offset+8*i)
        if start+size > len(data):
            raise GameError("localization_format", "Invalid string range.")
        return data[start:start+size].decode("utf-8", "replace")

    for i in range(count):
        key = entry(ids, i)
        if key:
            yield key, entry(strings, i)


def lookup(game, term, limit, details):
    query = normalized(term)
    if not query:
        raise GameError("empty_text", "Enter an item name or localization key.")
    data = (game / "Language" / "ZH" / "ZH.MO").read_bytes()
    collection = dict(catalog(data))
    matches = []
    for key, val in collection.items():
        title = re.sub(r"\^[\w]$", "", val)
        if query in normalized(key):
            score = 2
        elif not details and len(val) > 48:
            continue
        elif query == normalized(title):
            score = 0
        elif query in normalized(title):
            score = 1
        else:
            continue
        matches.append((score, len(val), key, val))
    result = []
    for _, _, key, val in sorted(matches)[:limit]:
        row = {"key": key, "text": val[:600]}
        if details and key.endswith(("@NAME", "@TITLE")):
            prefix = key.rsplit("@", 1)[0]
            desc = collection.get(prefix + "@DESCRIPTION")
            if desc:
                row["description"] = desc[:800]
        result.append(row)
    return {"total": len(matches), "matches": result, "source": "Language/ZH/ZH.MO"}
