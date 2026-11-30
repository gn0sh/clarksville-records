"""`python -m sender audience-check`: who a live run would find, read-only, as counts (sender/listing-tags-empty).

Run on Brian's PC with the key in the variable deliver reads (buttondown.KEY_ENV), never in a cloud session. It reads
the subscriber list through the real adapter (sender/buttondown.py, built with read_only=True: every method but GET
is refused before any request) exactly as the deliver stage does, `subscribers()` then deliver.recipient() for each
row, and prints counts only: no address, no id, no tag other than the sender's own note- list keys, no metadata.
It writes nothing and sends nothing; it reads no plan and no email.

The last line is the verdict, as deliver would decide it:
    RESULT: OK        confirmed subscribers, and at least one carries a note- list tag (deliver can build an audience)
    RESULT: NO-TAGS   confirmed subscribers, and none carries a note- tag (deliver would end "no-tags")
    RESULT: NO-LIST-TAGS  confirmed subscribers with seat tags only, none with a list tag (deliver would end
                      "no-list-tags", receipt/none-due-masks-tag-loss: seats alone select no edition)
    RESULT: EMPTY     no confirmed subscriber at all
Exit 0 for OK, 2 for NO-TAGS, NO-LIST-TAGS, EMPTY or a usage error (no key, a bad config), 1 when a read failed.
"""
from __future__ import annotations

from collections import Counter

from .common import LIST_KEYS, list_tag, signature
from .deliver import recipient
from .settings import Settings


def summary(rows, settings: Settings, listing_counts: dict | None = None) -> tuple[list[str], int]:
    """(lines, exit code) for the rows subscribers() returned. Counts only."""
    rows = list(rows)
    confirmed, seen = [], set()
    for r in (recipient(x, settings) for x in rows):
        if r is not None and r.id not in seen:          # once each, as deliver dedupes
            seen.add(r.id)
            confirmed.append(r)
    tagged = [r for r in confirmed if r.lists or r.district is not None or r.ward is not None]
    per_list = Counter(k for r in confirmed for k in r.lists)
    lc = listing_counts or {}
    lines = ["audience check: read-only (GET only), nothing written and nothing sent",
             f"listing rows: {lc.get('rows', '?')} (carrying any tag in the listing itself: {lc.get('tagged', '?')})",
             f"gone between the listing and the read by id: {lc.get('gone', '?')}",
             f"rows read by id: {len(rows)}; confirmed (type regular): {len(confirmed)}",
             f"confirmed with a note- tag (read by id): {len(tagged)}",
             "per list: " + ", ".join(f"{list_tag(k)} {per_list.get(k, 0)}" for k in LIST_KEYS),
             f"with a district: {sum(1 for r in confirmed if r.district is not None)}; "
             f"with a ward: {sum(1 for r in confirmed if r.ward is not None)}; "
             f"distinct shapes (signatures) with a list: "
             f"{len({signature(r.lists, r.district, r.ward) for r in confirmed if r.lists})}"]
    if not confirmed:
        return lines + ["RESULT: EMPTY"], 2
    if not tagged:
        return lines + ["RESULT: NO-TAGS"], 2
    if not any(r.lists for r in confirmed):
        return lines + ["RESULT: NO-LIST-TAGS"], 2
    return lines + ["RESULT: OK"], 0


def check(provider, settings: Settings, out=print) -> int:
    """Read the subscribers through `provider` (a read-only adapter) and print the summary. Only the adapter's own
    error text is printed (method, path template and status: never a body, an id or an address)."""
    from .deliver import ProviderError, RateLimited
    if getattr(provider, "read_only", False) is not True:
        out("audience check: refused: the provider client is not read-only")
        return 2
    try:
        rows = provider.subscribers()
    except RateLimited:
        out("audience check: failed: Buttondown asked to slow down; try again in a minute")
        return 1
    except ProviderError as exc:
        out(f"audience check: failed: {exc}")
        return 1
    except Exception:       # noqa: BLE001  anything else: its text could hold what came back, so it is not printed
        out("audience check: failed: the subscriber list could not be read")
        return 1
    lines, code = summary(rows, settings, getattr(provider, "listing_counts", None))
    for line in lines:
        out(line)
    return code
