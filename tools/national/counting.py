"""Counting "Request it" tags, shared by the weekly counts job (`request_counts.py`) and Brian's report
(`request_report.py`); and the one reader and writer of `data/national/requests.json` (architecture
daylight-national 13.4 and 13.5, ADR 0016; security review docs/reviews/security-us13-request-counts-design.md).

Standard library only, and no `sitegen` import: the counts job runs under `python -I -S` and installs nothing.
The id rule is a copy of `sitegen.national_guards.id_layer`'s (a test keeps the two equal). The builder
(`sitegen/national_pages.py` `read_requests`, B-US13-4) reads the file with `parse_requests` and the counts job
validates the previous file with it too (13.12 q4), so the two cannot drift.

Counting rules (AC5.5; 13.10):
- only subscribers whose `type` is "regular" count, each once per id, whatever else it tagged;
- a `req-` tag counts only when the rest is a well-formed id (the layer's exact GEOID length); any other `req-` tag
  is only a number ("ignored"), never kept, printed or stored;
- a subscriber with valid ids for more than MAX_IDS_PER_SUBSCRIBER distinct governments counts for none of them
  (us13-counts/tag-stuffing): its valid ids are added to "ignored". Governments, not tags: in the report an entry's
  `also` ids are one government, so aliases never push a real subscriber over the cap;
- with `known` (the report: every directory id and `also` id mapped to its entry's id) a known id counts under its
  entry; a valid id not in the directory goes to `others` (13.11), and the cap applies to both together.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from collector.safe_json import parse_json

PREFIX = "req-"
SCHEMA = "daylight-requests/1"
FLOOR = 5                       # no id under this many requests is written, printed or shown (AC13.8)
MAX_IDS_PER_SUBSCRIBER = 20     # more valid req- ids on one subscriber: counted for none (us13-counts/tag-stuffing)
MAX_IDS = 5_000                 # more distinct ids in one read: the counts job is held (exit 3)
MAX_FILE = 262_144              # bytes of requests.json (256 KB)
MAX_COUNT = 10_000_000          # a count larger than this is not one a 1,000-subscriber read can give

# A copy of sitegen.national_guards (3.1): `<layer>-<GEOID>`, the GEOID's digit count fixed per layer.
GEOID_DIGITS = {"place": 7, "county": 5, "cousub": 10, "sdu": 7, "sds": 7, "sde": 7}
ID_RE = re.compile(r"^(place|county|cousub|sdu|sds|sde)-([0-9]{5,10})$")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def id_layer(gov_id) -> str | None:
    """The layer of a well-formed id (`place-4715160` -> "place"), else None: the prefix and the layer's GEOID
    length (`fullmatch`, so no final newline either)."""
    m = ID_RE.fullmatch(gov_id) if isinstance(gov_id, str) else None
    if not m or len(m.group(2)) != GEOID_DIGITS[m.group(1)]:
        return None
    return m.group(1)


@dataclass
class Tally:
    counts: Counter = field(default_factory=Counter)    # id (or the entry's id, with `known`) -> subscribers
    others: Counter = field(default_factory=Counter)    # with `known` only: valid ids not in the directory
    ignored: int = 0            # req- tags that are not a valid id, plus every id of a capped subscriber
    subscribers: int = 0        # regular subscribers read
    capped: int = 0             # subscribers over MAX_IDS_PER_SUBSCRIBER


def tally(rows, known: dict[str, str] | None = None) -> Tally:
    """Counts over the adapter's reduced subscribers ({"id", "type", "tags", "metadata"})."""
    t = Tally()
    for row in rows:
        if not isinstance(row, dict) or row.get("type") != "regular":
            continue
        t.subscribers += 1
        tags = row.get("tags")
        names = {x for x in tags if isinstance(x, str)} if isinstance(tags, list) else set()
        govs, others, valid = set(), set(), 0
        for name in names:
            if not name.startswith(PREFIX):
                continue
            gid = name[len(PREFIX):]
            if known is not None and gid in known:
                govs.add(known[gid])
                valid += 1
            elif id_layer(gid) is None:
                t.ignored += 1
            else:
                (others if known is not None else govs).add(gid)
                valid += 1
        if len(govs | others) > MAX_IDS_PER_SUBSCRIBER:      # distinct governments, not tags
            t.capped += 1
            t.ignored += valid
            continue
        t.counts.update(govs)
        t.others.update(others)
    return t


def at_floor(counts) -> dict[str, int]:
    """Only the ids with FLOOR or more, in id order."""
    return {k: int(n) for k, n in sorted(counts.items()) if n >= FLOOR}


@dataclass(frozen=True)
class RequestCounts:
    taken: str
    counts: dict


def _day_ok(value) -> bool:
    if not (isinstance(value, str) and _DAY.fullmatch(value)):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def parse_requests(raw, today: str | None = None) -> RequestCounts | None:
    """`requests.json` bytes -> RequestCounts, or None when the file breaks any rule: over MAX_FILE, unreadable
    (`collector.safe_json`), not exactly {schema, taken, floor, counts}, another schema or floor, `taken` not a real
    YYYY-MM-DD day (or after `today`, when given), counts not an object of at most MAX_IDS ids, an id failing the id
    rule, or a count that is not an integer. A count under FLOOR is dropped (defence in depth), never an error.
    Never raises."""
    try:
        if not isinstance(raw, (bytes, bytearray)) or len(raw) > MAX_FILE:
            return None
        doc = parse_json(bytes(raw))
        if not isinstance(doc, dict) or set(doc) != {"schema", "taken", "floor", "counts"}:
            return None
        if doc["schema"] != SCHEMA or type(doc["floor"]) is not int or doc["floor"] != FLOOR:
            return None
        taken, counts = doc["taken"], doc["counts"]
        if not _day_ok(taken) or (today is not None and taken > today):
            return None
        if not isinstance(counts, dict) or len(counts) > MAX_IDS:
            return None
        out = {}
        for gid, n in counts.items():
            if id_layer(gid) is None or type(n) is not int or n > MAX_COUNT:
                return None
            if n >= FLOOR:
                out[gid] = n
        return RequestCounts(taken=taken, counts=dict(sorted(out.items())))
    except Exception:       # noqa: BLE001  never raises: any surprise is "not valid"
        return None


def dump_requests(taken: str, counts: dict[str, int]) -> bytes:
    """The file's bytes (13.5). Raises ValueError on anything the reader would refuse or drop: so what is written is
    always read back whole."""
    if not _day_ok(taken) or not isinstance(counts, dict) or len(counts) > MAX_IDS:
        raise ValueError("requests.json: not writable")
    for gid, n in counts.items():
        if id_layer(gid) is None or type(n) is not int or not FLOOR <= n <= MAX_COUNT:
            raise ValueError("requests.json: a count that is not writable")
    raw = json.dumps({"schema": SCHEMA, "taken": taken, "floor": FLOOR, "counts": dict(sorted(counts.items()))},
                     ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n"
    if len(raw) > MAX_FILE:
        raise ValueError("requests.json: over the size limit")
    return raw


def held_by_drop(previous: dict[str, int], new: dict[str, int]) -> bool:
    """The zero-out guard (13.4 step 5): the previous file held an id and the new set is empty, or the new sum is
    under half the previous sum."""
    if not previous:
        return False
    return not new or 2 * sum(new.values()) < sum(previous.values())


def changes(previous: dict[str, int], new: dict[str, int]) -> list[str]:
    """`new <id> <n>` for each id absent from `previous`; `jump <id> <prev> -> <n>` for each id that rose by at least
    max(5, prev). Ids in id order. Both maps hold only validated ids at or above the floor."""
    lines = []
    for gid, n in sorted(new.items()):
        if gid not in previous:
            lines.append(f"new {gid} {n}")
        elif n - previous[gid] >= max(5, previous[gid]):
            lines.append(f"jump {gid} {previous[gid]} -> {n}")
    return lines
