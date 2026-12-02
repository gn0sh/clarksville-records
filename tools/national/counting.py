"""Counting "Request it" tags, for the weekly counts job (`request_counts.py`: `count_reviewed`) and for Brian's report
(`request_report.py`: `tally`); and the one reader and writer of `data/national/requests.json` (architecture
daylight-national 13.4, 13.5 and 13.14, ADR 0016; security reviews docs/reviews/security-us13-request-counts-design.md
and docs/reviews/security-us13-b5-delta.md).

Standard library only, and no `sitegen` import: the counts job runs under `python -I -S` and installs nothing.
The id rule is a copy of `sitegen.national_guards.id_layer`'s (a test keeps the two equal). The builder
(`sitegen/national_pages.py` `read_requests`, B-US13-4) reads the file with `parse_requests` and the counts job
validates the previous file with it too (13.12 q4), so the two cannot drift.

The counts job's rules (`count_reviewed`; I-counts part B, architecture 13.14, B1 and B2):
- only subscribers whose `type` is "regular" count, each once per reviewed id it tagged, whatever else it tagged;
- a `req-` tag counts only when the rest is a reviewed id (a row in requested.yml, so it passed the id rule); any
  other tag (an unreviewed or invalid id, hostile text) is skipped before anything else: never kept, counted or stored;
- no cap and no "ignored" number (B1): adding tags to a subscriber never lowers a count and changes no other id's
  count (us13-counts/membership-oracle, cap-decrement); and no unreviewed tag can change the job's outputs (B2).

Brian's report's rules only (`tally`; AC5.5, 13.10; I-counts B3: they can lower or reveal a count through other
ids, so the job never runs them):
- regular subscribers only, each once per id; a `req-` tag that is not a well-formed id (the layer's exact GEOID
  length) is only a number ("ignored"), never kept, printed or stored;
- a subscriber with valid ids for more than MAX_IDS_PER_SUBSCRIBER distinct governments counts for none of them
  (us13-counts/tag-stuffing): its valid ids are added to "ignored". Governments, not tags: in the report an entry's
  `also` ids are one government, so aliases never push a real subscriber over the cap;
- with `known` (every directory id and `also` id mapped to its entry's id) a known id counts under its entry; a
  valid id not in the directory goes to `others` (13.11), and the cap applies to both together.
So a reviewed id's published count can exceed the report's count of it (the job has no cap).

Invariant I-counts (architecture 13.14): only reviewed ids (a row in config/national/requested.yml) at FLOOR or more
ever leave the counts job. `reviewed_ids` is the job's strict reader of that file (the builder's `load_requested`
runs the same `parse_reviewed` on the same text and refuses any file where the two disagree); `dump_requests` and
`changes` take the reviewed set and raise on any id outside it, so a caller's slip cannot write or print one.
"""
from __future__ import annotations

import json
import os
import re
import stat
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from collector.safe_json import parse_json

PREFIX = "req-"
SCHEMA = "daylight-requests/1"
FLOOR = 5                       # no id under this many requests is written, printed or shown (AC13.8)
MAX_IDS_PER_SUBSCRIBER = 20     # Brian's report only (`tally`): more valid req- ids on one subscriber count for none
MAX_IDS = 5_000                 # most ids in requests.json, and most rows the counts job accepts in requested.yml
MAX_FILE = 262_144              # bytes of requests.json (256 KB)
MAX_COUNT = 10_000_000          # a count larger than this is not one a 1,000-subscriber read can give

# A copy of sitegen.national_guards (3.1): `<layer>-<GEOID>`, the GEOID's digit count fixed per layer.
GEOID_DIGITS = {"place": 7, "county": 5, "cousub": 10, "sdu": 7, "sds": 7, "sde": 7}
ID_RE = re.compile(r"^(place|county|cousub|sdu|sds|sde)-([0-9]{5,10})$")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

# requested.yml in canonical form (I-counts; 13.4 step 0b). The only lines allowed, in this order, besides blank lines
# and full-line comments: `schema: daylight-requested/1`, then `places: []` or `places:` followed by rows, each row
# one `  - id: <id>` line (two spaces, unquoted; a trailing comment allowed) and then `    <key>: <plain value>` lines.
# A value is never quoted, a block scalar, an anchor, an alias, a tag or flow style, so no line of one row can be read
# as another row's id. Anything else (a tab, `id :`, a quoted id, a flow-style row, a stray line) is refused.
REQUESTED_SCHEMA = "daylight-requested/1"
MAX_REQUESTED_FILE = 1_048_576
REQUESTED_ROW_KEYS = ("name", "state", "checked", "checked_url")
_REQ_ID_LINE = re.compile(r"  - id: (\S+)(?: +#.*)?")
_REQ_KEY_LINE = re.compile(r"    (" + "|".join(REQUESTED_ROW_KEYS) + r"): ([^\"'|>&*!{}\[\]%@`#,?:\- ].*)")
_REQ_BAD_CHARS = re.compile("[\t\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x85\u2028\u2029\ufeff]|\r(?!\n)")


def id_layer(gov_id) -> str | None:
    """The layer of a well-formed id (`place-4715160` -> "place"), else None: the prefix and the layer's GEOID
    length (`fullmatch`, so no final newline either)."""
    m = ID_RE.fullmatch(gov_id) if isinstance(gov_id, str) else None
    if not m or len(m.group(2)) != GEOID_DIGITS[m.group(1)]:
        return None
    return m.group(1)


class RequestedFormError(ValueError):
    """requested.yml is not in the canonical form `parse_reviewed` reads. Fixed text: never a line or an id."""


def parse_reviewed(text: str) -> tuple[str, ...]:
    """The ids of requested.yml's rows, in file order, from its text in canonical form (see REQUESTED_SCHEMA above).
    Raises RequestedFormError on anything else, and on a duplicate id or an id failing the id rule."""
    if not isinstance(text, str) or _REQ_BAD_CHARS.search(text):
        raise RequestedFormError("requested.yml: not in canonical form")
    ids: list[str] = []
    state = "schema"            # -> "places" -> "rows" (after `places:`) or "empty" (after `places: []`)
    for line in text.split("\n"):
        if line.endswith("\r"):
            line = line[:-1]
        if not line.strip(" ") or line.lstrip(" ").startswith("#"):
            continue
        if state == "schema" and line == f"schema: {REQUESTED_SCHEMA}":
            state = "places"
        elif state == "places" and line in ("places:", "places: []"):
            state = "rows" if line == "places:" else "empty"
        elif state == "rows" and (m := _REQ_ID_LINE.fullmatch(line)):
            gid = m.group(1)
            if id_layer(gid) is None or gid in ids:
                raise RequestedFormError("requested.yml: not in canonical form")
            ids.append(gid)
        elif state == "rows" and ids and _REQ_KEY_LINE.fullmatch(line):
            continue
        else:
            raise RequestedFormError("requested.yml: not in canonical form")
    if state not in ("rows", "empty"):
        raise RequestedFormError("requested.yml: not in canonical form")
    return tuple(ids)


def reviewed_ids(path) -> tuple[str, ...]:
    """The counts job's reader of `--requested` (13.4 step 0b): the file must be a regular file (not a link, read with
    O_NOFOLLOW), at most MAX_REQUESTED_FILE bytes, UTF-8, in canonical form. Raises RequestedFormError (fixed text)
    on anything else; reads nothing but that file."""
    try:
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_REQUESTED_FILE:
            raise OSError
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with open(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise OSError
            raw = f.read(MAX_REQUESTED_FILE + 1)
        if len(raw) > MAX_REQUESTED_FILE:
            raise OSError
        text = raw.decode("utf-8")
    except (OSError, TypeError, ValueError):
        raise RequestedFormError("requested.yml: not a readable regular file") from None
    return parse_reviewed(text)


@dataclass
class Tally:
    counts: Counter = field(default_factory=Counter)    # id (or the entry's id, with `known`) -> subscribers
    others: Counter = field(default_factory=Counter)    # with `known` only: valid ids not in the directory
    ignored: int = 0            # req- tags that are not a valid id, plus every id of a capped subscriber
    subscribers: int = 0        # regular subscribers read
    capped: int = 0             # subscribers over MAX_IDS_PER_SUBSCRIBER


def count_reviewed(rows, reviewed) -> Counter:
    """The counts job's count (I-counts part B: B1 monotone, B2 blind to unreviewed data), over the adapter's reduced
    subscribers ({"id", "type", "tags", "metadata"}): for each `type == "regular"` subscriber and each distinct tag
    name `req-r` with r in `reviewed`, +1 to r. Any other tag is skipped before any other step, so it is never kept,
    counted or stored. No cap, no "ignored", no other key: the keys are a subset of `reviewed` (and an entry of
    `reviewed` failing the id rule is never one)."""
    reviewed = frozenset(r for r in reviewed if id_layer(r) is not None)
    counts: Counter = Counter()
    for row in rows:
        if not isinstance(row, dict) or row.get("type") != "regular":
            continue
        tags = row.get("tags")
        if not isinstance(tags, list):
            continue
        hit = set()
        for name in tags:
            if isinstance(name, str) and name.startswith(PREFIX) and name[len(PREFIX):] in reviewed:
                hit.add(name[len(PREFIX):])
        counts.update(hit)
    return counts


def tally(rows, known: dict[str, str] | None = None) -> Tally:
    """Brian's report only (`request_report.py`; I-counts B3): the counts job must never call it, because its cap
    lowers a subscriber's counts when other ids are added. Counts over the adapter's reduced subscribers ({"id",
    "type", "tags", "metadata"})."""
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


def dump_requests(taken: str, counts: dict[str, int], *, reviewed) -> bytes:
    """The file's bytes (13.5). Raises ValueError on anything the reader would refuse or drop, so what is written is
    always read back whole, and on an id outside `reviewed` (I-counts: only reviewed ids are ever written)."""
    if not _day_ok(taken) or not isinstance(counts, dict) or len(counts) > MAX_IDS:
        raise ValueError("requests.json: not writable")
    reviewed = frozenset(reviewed)
    for gid, n in counts.items():
        if id_layer(gid) is None or type(n) is not int or not FLOOR <= n <= MAX_COUNT:
            raise ValueError("requests.json: a count that is not writable")
        if gid not in reviewed:
            raise ValueError("requests.json: an id with no requested.yml row")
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


def changes(previous: dict[str, int], new: dict[str, int], *, reviewed) -> list[str]:
    """`new <id> <n>` for each id absent from `previous`; `jump <id> <prev> -> <n>` for each id that rose by at least
    max(5, prev). Ids in id order. Both maps hold only validated ids at or above the floor, and only ids in `reviewed`:
    any other id in either map raises ValueError (fixed text; I-counts), so no line is ever printed for one."""
    reviewed = frozenset(reviewed)
    if any(gid not in reviewed for gid in (*previous, *new)):
        raise ValueError("request counts: an id with no requested.yml row")
    lines = []
    for gid, n in sorted(new.items()):
        if gid not in previous:
            lines.append(f"new {gid} {n}")
        elif n - previous[gid] >= max(5, previous[gid]):
            lines.append(f"jump {gid} {previous[gid]} -> {n}")
    return lines
