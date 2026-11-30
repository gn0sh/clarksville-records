"""Q2 tag probe: does a confirmed subscriber's re-submit of the public form ADD its `tag` values or REPLACE the
subscriber's tags? (architecture daylight-national, risk R-A: if it replaces, the morning-note `note-` tags are wiped.)

Run ONCE, on Brian's PC, against the LIVE `daylight` newsletter, with ONE team address that is already a confirmed
subscriber and holds at least one `note-` tag. The simplest way: double-click scripts\\pc\\digest-tag-probe.cmd. It
runs the real run with `--pick` once: it asks for the key typed hidden (getpass), picks the team inbox itself (below)
and, before it posts, prints what a dry run prints (the masked table, the matched subscriber, its tags) and waits for
a typed "yes", so nothing is typed but the key (once) and "yes". By hand: the key comes
from the environment variable BUTTONDOWN_API_KEY, or, when that is not set, is asked for typed hidden. Steps in
PowerShell, from the repository folder; the key and the address are typed hidden (the address once per run; press
Enter on it to let the probe pick) and never on a command line, so neither is in the shell history:
    python -m pip install -r requirements.txt          (once; into the Python itself, not --user: -I skips the user folder)
    $env:BUTTONDOWN_API_KEY = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString "Buttondown key")).Password
    python -I tools\\national\\tag_probe.py --dry-run      (finds the subscriber and reads its tags; changes nothing;
                                                      optional: the real run shows the same before its "yes")
    python -I tools\\national\\tag_probe.py
    Remove-Item Env:BUTTONDOWN_API_KEY

What it changes: it posts the public form (https://buttondown.com/api/emails/embed-subscribe/daylight) once with the
address and one `tag=req-probe` field, exactly the fields the national page posts (site/static/national.js: `email`,
then `tag`), with the page's Origin. This is a server-side post: it is not the browser's no-cors post, so a
NO-CHANGE here is inconclusive until R-B's post from the live page. It then re-reads the subscriber (a few reads, a
few seconds apart; on NO-CHANGE it offers one more check two minutes later), prints one verdict line (ADDS,
REPLACES, NO-CHANGE or UNCLEAR) and whether the metadata (the morning note's stamp) changed, and, if the tags differ
from before, PATCHes them back to exactly the original list. It reads the subscriber once more and prints RESTORED
only when tags, metadata and type all equal the snapshot taken before the post; else RESTORE FAILED or RESTORE
INCOMPLETE with the exact fix, and exits 3. `--restore-tags "a,b,c"` sets the tags to that list (the fix line prints it).
After any post it ends with "run --dry-run again in about 10 minutes; if req-probe shows, run the fix line" and the
fix line (a late change can land after the last read). Ctrl-C or an error during the restore check prints RESTORE FAILED
with the fix and exits 3.

Which addresses (national/tag-probe-hidden-typo): only the team's own inboxes. The typed address's bare form (below) is
hashed with sha256 and must be in TEAM_INBOX_SHA256, else it refuses before any request; the addresses themselves are
not in the repository. Bare form: lowercase, the "+part" of the local part dropped, and for gmail.com and
googlemail.com (counted as gmail.com) the dots of the local part dropped too: one inbox, one bare form.

Which subscriber (national/tag-probe-exact-match; Nov 29 a dry run with a team address typed showed the 3 req- tags
Buttondown had reported for that inbox's "+digest1" variant): the address is looked up by listing GET /v1/subscribers
?email_address=<address> and keeping only the rows whose `email_address` is exactly the typed address (the local part
byte for byte, the domain without regard to case; a "+tag" variant never counts). The filter may be ignored or loose:
only that exact comparison picks the row. Zero or more than one exact row: it refuses and changes nothing. Every later
read and write goes by that row's id, and each answer must still carry exactly that address, else it stops. Before
anything changes (and in the dry run) it prints the matched address masked (`gno***@gmail.com`, and whether it has a
"+" part) with the tag names, so a wrong record shows before "yes".
Variants (national/tag-probe/form-resolves-variant): the public form matches by address with a rule never seen, so it
may land on another record of the same inbox ("+" part, capitals, Gmail dots) and replace that one's note- tags while
the exact row reads NO-CHANGE. So before the confirmation (and in the dry run) it lists GET /v1/subscribers unfiltered
and refuses, nothing posted, when any row other than the exact one has the same bare form, or when that listing does
not show the exact row. The refusal names the reason and a count, never an address. `--restore-tags` posts nothing
and writes only by the exact row's id, so it skips this check.

Pick (national/tag-probe-pick; the first team inbox had a "+" variant and no note- tag, and Brian should not have to
guess which inbox to type): with `--pick`, or when the address prompt is left empty, it lists GET /v1/subscribers once,
unfiltered, keeps the rows whose bare form hashes into TEAM_INBOX_SHA256, reads each of them by id (GET
/v1/subscribers/{id}: that id and exactly the listed address, else the row does not qualify; only GETs, through the
read-only adapter) and prints one masked line per row: its exact row count, its variant count (same bare form, not
exactly it), whether the read by id has a note- tag ("(tags read by id)"), and its type. The listing's tags are never
used: on Nov 30 Brian's --inspect showed the listing answers `tags: []` for every row while the read by id holds the
real tags. A row
qualifies when it is the only exact row, has no variant, has a note- tag, is regular, and has no req-probe tag yet.
Exactly one: it is used. Several: the first in a fixed order (sorted by the hash, then the id) is used, and it says
so. None: it refuses with the table, nothing posted or changed. The chosen row's address then goes through the same
exact-match path as a typed one (the same checks, the masked confirmation and the typed "yes" before the post).
`--restore-tags` never picks (after a REPLACES the right row no longer qualifies): it needs the address typed.

Inspect (national/tag-probe-inspect; Nov 30 a --pick run showed "note- tag no" for every team row, while a read
of one team record by id earlier that day showed 7 tags with a note- tag): `--inspect` (scripts\\pc\\check-digest-
tags.cmd) is strictly read-only. It asks only for the key, never an address or a "yes", lists GET /subscribers
unfiltered and, for each row whose bare form hashes into TEAM_INBOX_SHA256 (masked, in the pick's fixed order),
prints whether the list row has a `tags` key and its type, the tag count, the note- and req- counts and the tag names;
then reads that row by id (GET /subscribers/{id}) and prints the same, with MATCH or DIFFERENT. It also prints the
key names (never values) of the listing's first row. So it tells apart tags really gone from a listing that omits
them (the morning sender reads tags from that same listing). Only GETs: the adapter refuses any other method and the
opener refuses any request that is not a GET to the API host, before it is sent. It ends with "read-only: nothing
was posted or changed". Both --inspect and --pick print a line when the read by id holds note- names a list row
lacks (the morning sender would not see them), and when a list row's `tags` is null or not a list of names (the
morning sender would fail on that listing). Ctrl-C during the reads by id stops the run.

It never prints, logs or writes the full address or the key and writes no file. It prints the address masked as above,
the subscriber's tag names (a team address: note- and req- names) and metadata key counts, never metadata values. The
API is reached through the sender's Buttondown adapter (sender/buttondown.py: https to api.buttondown.com only, no
proxy, no redirect followed, paced, fixed error text); the form post uses the adapter's opener with the host and path
pinned.
Assumed, not yet seen: that the listing rows and GET /v1/subscribers/{id} carry `email_address` (else it refuses), and
that PATCH /v1/subscribers/{id} with {"tags": [...]} sets the tags to exactly that list and echoes the subscriber;
also that GET /v1/subscribers filters by `email_address`, and that the list returns all subscriber types (not only
regular ones). Both are unverified; the code fails closed (only the exact comparison picks a row). Not
used any more: GET /v1/subscribers/{email}, whose match rule was never seen (it may normalize "+" parts).
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import http.client
import os
import re
import secrets
import sys
import time as time_mod
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sender.buttondown import (  # noqa: E402
    _ID, HOST as API_HOST, KEY_ENV, MAX_RESPONSE, TIMEOUT, Buttondown, _fail, _reduce_subscriber, make_opener,
)
from sender.deliver import ProviderError, RateLimited  # noqa: E402

FORM_HOST = "buttondown.com"
FORM_PATH = "/api/emails/embed-subscribe/daylight"
FORM_URL = f"https://{FORM_HOST}{FORM_PATH}"
# the national page's origin (config/site.yml alerts.site_url): a browser's no-cors POST sends it; no Referer
# (national.js posts with referrerPolicy no-referrer)
PAGE_ORIGIN = "https://daylight.gnoshcodes.com"
PROBE_TAG = "req-probe"
NOTE_PREFIX = "note-"
READS = 8                  # re-reads after the post, at most
READ_GAP = 4.0             # seconds before each re-read (eventual consistency)
RECHECK_WAIT = 120.0       # seconds before the one extra check offered on NO-CHANGE
MAX_WAIT = 120.0           # the longest Retry-After obeyed
RATE_TRIES = 3             # tries of one call when Buttondown answers 429
USER_AGENT = "daylight-tag-probe"
_KEY = re.compile(r"[!-~]{16,256}")
# one address: printable ASCII, no space, one "@", a dot in the domain; nothing that could leave a path segment
_EMAIL = re.compile(r"[A-Za-z0-9._+'-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63}){1,8}")
_NAME = re.compile(r"[a-z0-9-]{1,100}")            # a tag name printed as is (and usable in --restore-tags)
_SAFE_PATH = re.compile(r"/[A-Za-z0-9/._-]{0,200}")
_SEGMENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,39}")
KEY_STEP = f"$env:{KEY_ENV} = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString \"Buttondown key\")).Password"
RUN_STEP = "python -I tools\\national\\tag_probe.py"
STEPS = (f"Steps (PowerShell): python -m pip install -r requirements.txt (once); {KEY_STEP}; {RUN_STEP} --dry-run; "
         f"{RUN_STEP}; Remove-Item Env:{KEY_ENV}")

VERDICTS = {
    "ADDS": "ADDS (old tags kept + req-probe)",
    "REPLACES": "REPLACES (old tags gone)",
    "NO-CHANGE": "NO-CHANGE (the tags are as before; inconclusive until R-B's live-page post)",
    "UNCLEAR": "UNCLEAR (the tags changed in another way)",
}
METADATA_FIX = ("metadata fix: nothing to type; the next morning-note run stamps note_edition again before it sends "
                "(sender/deliver.py, stamp mode); the sender reads no other metadata key. Run this probe only when no "
                "morning note is scheduled: a note already scheduled reaches only subscribers that still hold its stamp")
TYPE_FIX = ("type fix: in Buttondown > Subscribers, open this subscriber and change its type back to Regular (or "
            "confirm again from Buttondown's confirmation email); until then it gets no morning note")
AFTER_POST = "run --dry-run again in about 10 minutes; if req-probe shows, run the fix line"
LATER_FIX = " (only if a later --dry-run shows req-probe)"
READ_ONLY_END = "read-only: nothing was posted or changed"
BY_ID = " (tags read by id)"
# national/tag-probe-hidden-typo: sha256 of the bare form (bare()) of each team inbox the probe may use; the
# addresses are not written here. Three: the team's two Gmail inboxes and the team domain's inbox.
TEAM_INBOX_SHA256 = frozenset({
    "328bcb8a5652cd93190c3ca3d229dfccd470f3c54fa3e062c56d2601eb42753f",
    "5bdf40af4776fcd9d4324f1e5d9d25219ce3a7b7009ba41786d9499af475c6ea",
    "a3b9911afd71c9ab1a27ac408c5c995f4b523c5454bc085c1fae83a422a3dd96",
})
_GMAIL = frozenset({"gmail.com", "googlemail.com"})


def bare(address: str) -> str:
    """One inbox's one form: lowercase, the local part's "+part" dropped, and for gmail.com / googlemail.com (both
    as gmail.com) its dots dropped. `a.b+x@GMail.com` and `ab@googlemail.com` are both `ab@gmail.com`. Lowercasing
    may fold a non-ASCII character into ASCII: that can only make more rows look alike, so more refusals."""
    local, _, domain = address.lower().rpartition("@")
    local = local.split("+", 1)[0]
    if domain in _GMAIL:
        local, domain = local.replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def team_inbox(address: str) -> bool:
    return hashlib.sha256(bare(address).encode("utf-8")).hexdigest() in TEAM_INBOX_SHA256


def same_address(said, typed: str) -> bool:
    """True only when `said` is exactly `typed`: the local part byte for byte (so "a+x@d" is never "a@d", and case
    counts), the domain without regard to case. No trimming."""
    if not (isinstance(said, str) and isinstance(typed, str)) or said.count("@") != 1 or typed.count("@") != 1:
        return False
    if not said.isascii():                         # e.g. the Kelvin sign U+212A lowercases to "k"
        return False
    s_local, s_domain = said.split("@")
    t_local, t_domain = typed.split("@")
    return bool(s_local) and s_local == t_local and s_domain.lower() == t_domain.lower()


def mask(address: str) -> str:
    """`gno***@gmail.com (no + part)`: at most the first 3 characters of the local part, never all of it, and the
    domain; and whether the local part has a "+" part. Never the full address."""
    local, _, domain = address.rpartition("@")
    keep = local[:min(3, max(len(local) - 1, 0))]
    plus = "has a + part" if "+" in local else "no + part"
    return f"{keep}***@{domain.lower()} ({plus})"


class ProbeButtondown(Buttondown):
    """The adapter plus the calls this probe needs, all through the adapter's own `_send` (pinned host, no redirect,
    paced, fixed error text); `sender/` itself is not changed. `address` is the typed address: every subscriber this
    class returns must carry exactly it (same_address), else it raises."""

    def __init__(self, key: str, address: str, **kw):
        super().__init__(key, **kw)
        self.__address = address

    def __repr__(self) -> str:      # never the key or the address
        return "ProbeButtondown(...)"

    def _checked(self, raw, method: str, t: str) -> dict:
        """The reduced row, only when it carries exactly the typed address."""
        if not isinstance(raw, dict):
            raise _fail(method, t, "a subscriber that is not an object")
        said = raw["email_address"] if "email_address" in raw else raw.get("email")
        if not same_address(said, self.__address):
            raise _fail(method, t, "another subscriber than the one asked for")
        return _reduce_subscriber(raw, method, t)

    def exact_matches(self) -> list[tuple[dict, str]]:
        """Every subscriber whose address is exactly the typed one, as (reduced row, its address), from the listing
        GET /subscribers?email_address=<address> (national/tag-probe-exact-match). The filter is only a narrowing
        hint: if Buttondown ignores it or matches loosely (a "+" variant), the exact comparison here still decides. Only
        the id is used from here: the tags come from the read by id (the listing answers `tags: []`)."""
        t = "/subscribers"                  # what an error may say: never the address
        address = self.__address
        if not (isinstance(address, str) and _EMAIL.fullmatch(address)) or ".." in address:
            raise _fail("GET", t, "an address that cannot go in a query")
        out = []
        for raw in self._listing(f"/subscribers?email_address={quote(address, safe='')}", t):
            if not isinstance(raw, dict):
                raise _fail("GET", t, "a subscriber that is not an object")
            said = raw["email_address"] if "email_address" in raw else raw.get("email")
            if same_address(said, address):     # the list row's tags are not read (they are not trusted)
                out.append((self._checked({k: v for k, v in raw.items() if k != "tags"}, "GET", t), said))
        return out

    def variants(self, exact_id: str) -> int:
        """How many subscribers other than `exact_id` have the typed address's bare form, from the whole listing
        GET /subscribers, unfiltered (national/tag-probe/form-resolves-variant). Raises when the listing does not
        show `exact_id`, or holds a row without an address: either way it cannot vouch that no variant exists."""
        t = "/subscribers"
        want, seen, n = bare(self.__address), False, 0
        for raw in self._listing("/subscribers", t):
            if not isinstance(raw, dict):
                raise _fail("GET", t, "a subscriber that is not an object")
            said = raw["email_address"] if "email_address" in raw else raw.get("email")
            if not isinstance(said, str) or said.count("@") != 1:
                raise _fail("GET", t, "a subscriber without an address")
            if raw.get("id") == exact_id:
                seen = True
            elif bare(said) == want:
                n += 1
        if not seen:
            raise _fail("GET", t, "a full listing without the matched subscriber")
        return n

    def subscriber(self, subscriber_id: str) -> dict | None:
        """GET /subscribers/{id}, reduced; raises unless it is that id and carries exactly the typed address."""
        t = "/subscribers/{id}"
        got = self._send("GET", self._path("GET", t, id=subscriber_id), t, allow_404=True)
        if got is None:
            return None
        row = self._checked(got.data, "GET", t)
        if row["id"] != subscriber_id:
            raise _fail("GET", t, "another subscriber than the one asked for")
        return row

    def set_tags(self, subscriber_id: str, tags: list[str], idempotency_key: str) -> dict:
        """PATCH exactly {"tags": [...]} (the PATCH replaces what it is sent, T4.0 probe: so nothing else is sent)
        and return the reduced echo. Raises unless the echo holds exactly these tags."""
        t = "/subscribers/{id}"
        if not (isinstance(tags, list) and all(isinstance(x, str) for x in tags)):
            raise _fail("PATCH", t, "tags that are not a list of names")
        got = self._send("PATCH", self._path("PATCH", t, id=subscriber_id), t, body={"tags": list(tags)},
                         idempotency_key=idempotency_key)
        row = self._checked(got.data if got else None, "PATCH", t)
        if row["id"] != subscriber_id or set(row.get("tags") or []) != set(tags):
            raise _fail("PATCH", t, "the stored tags are not what was sent")
        return row


def _said(raw: dict):
    return raw["email_address"] if "email_address" in raw else raw.get("email")


def _note_names(raw) -> set[str]:
    """The note- names of one read's `tags` (none when the key is missing, null or not a list)."""
    tags = raw.get("tags") if isinstance(raw, dict) else None
    return {t for t in tags if isinstance(t, str) and t.startswith(NOTE_PREFIX)} if isinstance(tags, list) else set()


def by_id(read, raw: dict) -> tuple[dict | None, str]:
    """The read by id of one listed row, reduced, or (None, why not). `read(id)` answers the raw by-id row (None
    for a 404). The same checks as the exact path: that id, exactly the listed address (same_address), a documented
    shape. KeyboardInterrupt and ReadOnlyViolation are never swallowed (they stop the whole run)."""
    sid, said = raw.get("id"), _said(raw)
    if not (isinstance(sid, str) and _ID.fullmatch(sid)):
        return None, "no usable id"
    try:
        got = read(sid)
    except (KeyboardInterrupt, ReadOnlyViolation):
        raise
    except Exception:                                # noqa: BLE001  fixed text only
        return None, "not read by id"
    if got is None:
        return None, "not found by id"
    if not isinstance(got, dict) or got.get("id") != sid or not same_address(_said(got), said):
        return None, "the read by id answered another subscriber"
    try:
        return _reduce_subscriber(got, "GET", "/subscribers/{id}"), ""
    except (ProviderError, ValueError):
        return None, "the read by id is not the documented shape"


def pick_rows(rows: list, read) -> list[dict]:
    """The team-inbox rows of one unfiltered listing, judged for the probe (national/tag-probe-pick), in a fixed order:
    by the bare form's hash, then by id. Each: {"address", "hash", "exact", "variants", "unread", "note", "type",
    "probe", "usable", "blind", "ok"}. The listing only finds the rows (address, id): its tags are never trusted,
    because Buttondown's listing answers `tags: []` for every row (Brian's --inspect, 2026-11-30), so note-, req-probe
    and type come from `read(id)`, the read by id (by_id); "unread" says why a row was not read ("" when it was; a
    read without a `tags` key counts as unread). "type" is the read by id's, "unknown" when it has none.
    "blind": the read by id holds note- names the list row lacks (the morning sender's blind spot). A row without an
    address fails the whole listing: it could hide a variant."""
    t = "/subscribers"
    groups: dict[str, list[tuple[str, dict]]] = {}
    for raw in rows:
        if not isinstance(raw, dict):
            raise _fail("GET", t, "a subscriber that is not an object")
        said = _said(raw)
        if not isinstance(said, str) or said.count("@") != 1:
            raise _fail("GET", t, "a subscriber without an address")
        h = hashlib.sha256(bare(said).encode("utf-8")).hexdigest()
        if h in TEAM_INBOX_SHA256:
            groups.setdefault(h, []).append((said, raw))
    out = []
    for h in sorted(groups):
        members = groups[h]
        for said, raw in sorted(members, key=lambda m: str(m[1].get("id"))):
            exact = sum(1 for s, _r in members if same_address(s, said))
            row, unread = by_id(read, raw)
            if row is not None and "tags" not in row:
                unread = "no tags in the read by id"          # unknown, never "no": an absent key says nothing
            tags = (row or {}).get("tags") or []
            type_ = (row or {}).get("type")
            if not isinstance(type_, str):
                type_ = "unknown"                             # never the list row's type: only the read by id counts
            note = any(x.startswith(NOTE_PREFIX) for x in tags)
            usable = bool(_EMAIL.fullmatch(said)) and ".." not in said
            item = {"address": said, "hash": h, "exact": exact, "variants": len(members) - exact, "unread": unread,
                    "note": note, "type": type_, "probe": PROBE_TAG in tags, "usable": usable,
                    "blind": bool(_note_names(row) - _note_names(raw))}
            item["ok"] = (exact == 1 and item["variants"] == 0 and not unread and note
                          and item["type"] == "regular" and not item["probe"] and usable)
            out.append(item)
    return out


def pick_line(i: int, item: dict) -> str:
    """One masked table line: never the address, only mask() of it. Its tags are the read by id's."""
    why = []
    if item["exact"] != 1:
        why.append(f"{item['exact']} exact rows")
    if item["variants"]:
        why.append(f"{item['variants']} variant{'s' if item['variants'] != 1 else ''}")
    if item["unread"]:
        why.append(item["unread"])
    elif not item["note"]:
        why.append("no note- tag")
    if item["type"] != "regular":
        why.append("type not regular")
    if item["probe"]:
        why.append(f"already has {PROBE_TAG}")
    if not item["usable"]:
        why.append("an address the probe cannot use")
    verdict_ = "qualifies" if item["ok"] else f"does not qualify ({', '.join(why)})"
    note = f"unknown ({item['unread']})" if item["unread"] else ("yes" if item["note"] else "no") + BY_ID
    return (f"  {i}. {mask(item['address'])}: exact rows {item['exact']}, variants {item['variants']}, note- tag "
            f"{note}, type {name(str(item['type']))} -> {verdict_}")


def sender_lines(rows: list, blind: int) -> list[str]:
    """What the morning sender would make of this same listing (sender/buttondown.py subscribers() reads the tags
    from it): it fails on a row whose `tags` is there but not a list of names (null included), and it misses the
    note- tags of `blind` team rows whose read by id holds note- names the list row lacks."""
    out = []
    bad = sum(1 for r in rows if isinstance(r, dict) and "tags" in r
              and not (isinstance(r["tags"], list) and all(isinstance(x, str) for x in r["tags"])))
    if bad:
        out.append(f"the listing has {bad} row{'s' if bad != 1 else ''} whose tags are null or not a list of names: "
                   "the morning sender (sender/buttondown.py subscribers()) would fail on this listing")
    if blind:
        out.append(f"the listing lacks note- tags on {blind} team row{'s' if blind != 1 else ''} whose read by id "
                   "shows them: the morning sender reads tags from this same listing (sender/buttondown.py "
                   "subscribers()), so it would not see them there")
    return out


def post_form(opener, address: str) -> tuple[int, str]:
    """POST the public form once: `email`, then one `tag` (the national page's fields and order), with the page's
    Origin and no Referer. Returns (HTTP status, the Location path or a placeholder): a 302 is Buttondown's answer for
    an existing address; no redirect is followed. The Location is shown as its path only, and not at all when it
    holds an "@", a query or any other character. Raises ProviderError with fixed text on a connection failure."""
    body = urlencode([("email", address), ("tag", PROBE_TAG)]).encode("ascii")
    req = urllib.request.Request(FORM_URL, data=body, method="POST", headers={
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8", "User-Agent": USER_AGENT,
        "Origin": PAGE_ORIGIN})
    u = urlsplit(req.full_url)
    if u.scheme != "https" or u.netloc != FORM_HOST or u.path != FORM_PATH or req.host != FORM_HOST:
        raise ProviderError("POST form: a URL off the pinned host")
    try:
        resp = opener.open(req, timeout=TIMEOUT)
    except urllib.error.HTTPError as exc:
        resp = exc
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        raise ProviderError("POST form: the connection failed") from None
    if resp is None:
        raise ProviderError("POST form: the connection failed")
    try:
        with resp:
            status = resp.status if isinstance(getattr(resp, "status", None), int) else resp.getcode()
            loc = resp.headers.get("Location") if getattr(resp, "headers", None) is not None else None
            resp.read(MAX_RESPONSE)          # read and drop: the body may hold the address
    except Exception:       # noqa: BLE001
        raise ProviderError("POST form: the answer could not be read") from None
    return int(status), location_path(loc)


def location_path(loc) -> str:
    """The first path segment of a clean Location ("/daylight"), else "(other path)"; "(none)" without one
    (national/tag-probe-location-token: a later segment could be a per-subscriber token)."""
    if not loc:
        return "(none)"
    if not isinstance(loc, str) or "@" in loc or "%40" in loc.lower() or "?" in loc or "#" in loc:
        return "(other path)"
    try:
        path = urlsplit(loc).path
    except ValueError:
        return "(other path)"
    if not _SAFE_PATH.fullmatch(path):
        return "(other path)"
    first = path.split("/")[1]
    return f"/{first}" if _SEGMENT.fullmatch(first) else "(other path)"


def verdict(old: list[str], new: list[str]) -> str:
    o, n = set(old), set(new)
    if n == o:
        return "NO-CHANGE"
    if PROBE_TAG in n and o <= n and n - o == {PROBE_TAG}:
        return "ADDS"
    if PROBE_TAG in n and o - n:
        return "REPLACES"
    return "UNCLEAR"


def name(t: str) -> str:
    """A tag name as printed: as is when it is plain lowercase, digits and "-", else its ascii() form."""
    return t if _NAME.fullmatch(t) else ascii(t)


def describe(tags: list[str]) -> str:
    names = sorted(set(tags))
    probe = "present" if PROBE_TAG in names else "absent"
    return f"{len(names)} tags ({', '.join(name(t) for t in names) or 'none'}; req-probe: {probe})"


def metadata_line(before, after) -> str:
    """`metadata: unchanged` or `metadata: CHANGED (n keys before, m after; note_edition kept/lost)`. No value."""
    b = before if isinstance(before, dict) else {}
    a = after if isinstance(after, dict) else {}
    if before == after or (not b and not a):
        return "metadata: unchanged"
    if "note_edition" not in b:
        ne = "none before"
    else:
        ne = "kept" if a.get("note_edition") == b["note_edition"] else "lost"
    return f"metadata: CHANGED ({len(b)} keys before, {len(a)} after; note_edition {ne})"


def _same_meta(before, after) -> bool:
    return metadata_line(before, after) == "metadata: unchanged"


def manual_fix(original: list[str], when: str = "") -> list[str]:
    """The exact fix: one copy-paste command (it asks for the key unless it is set) and the same list for the
    dashboard."""
    names = sorted(set(original))
    lines = []
    if all(_NAME.fullmatch(t) for t in names):
        lines.append(f"manual fix{when} (PowerShell, from the repository folder; type the key if asked, and the "
                     "address shown masked above, in full, when asked): "
                     f"{RUN_STEP} --restore-tags \"{','.join(names)}\"")
    lines.append(f"or in Buttondown, open this subscriber and set its tags to exactly these {len(names)}: "
                 f"{', '.join(name(t) for t in names)} (remove {PROBE_TAG} if it is there)")
    return lines


def _err(text: str, code: int = 1) -> int:
    print(f"error: {text}", file=sys.stderr)
    return code


def _api_error(e: BaseException, doing: str) -> str:
    if isinstance(e, KeyboardInterrupt):
        return "interrupted"
    if isinstance(e, RateLimited):
        return "Buttondown asked to slow down; try again in a minute"
    if isinstance(e, ProviderError) and str(e).endswith(("HTTP 401", "HTTP 403")):
        return "Buttondown refused the key (check it)"
    if not isinstance(e, (ProviderError, ValueError, OSError, http.client.HTTPException)):
        return f"could not {doing}: an unexpected error"
    return f"could not {doing}"


def _patient(call, sleep):
    """`call()`, waiting out a 429's Retry-After (at most MAX_WAIT) up to RATE_TRIES times."""
    for i in range(RATE_TRIES):
        try:
            return call()
        except RateLimited as e:
            if i == RATE_TRIES - 1:
                raise
            sleep(min(max(float(e.retry_after), 0.0), MAX_WAIT))


def _read(bd: ProbeButtondown, sub_id: str, sleep) -> dict:
    row = _patient(lambda: bd.subscriber(sub_id), sleep)
    if row is None:
        raise ProviderError("GET /subscribers/{id}: gone")
    return row


def _tags(row: dict) -> list[str]:
    return list(row.get("tags") or [])


def _ask_address(ask) -> str | None:
    """The address, typed once (hidden); None when nothing was typed. A typo cannot pick another record unnoticed:
    only an exact match is used, and it is shown masked before anything changes."""
    typed = (ask("Team test address (typed hidden, shown masked before anything changes; press Enter to let the "
                 "probe pick the team inbox): ") or "").strip()
    return typed or None


def _pick(bd: "ReadOnlyButtondown", sleep) -> tuple[str | None, str | None]:
    """(the chosen address, None) or (None, the refusal text). One unfiltered listing finds the team inbox rows, then
    each is read by id (only GETs: `bd` is the read-only adapter); prints the masked table and the choice."""
    try:
        rows = _patient(lambda: bd._listing("/subscribers", "/subscribers"), sleep)
        items = pick_rows(rows, lambda sid: _patient(lambda: bd.raw_subscriber(sid), sleep))
    except ReadOnlyViolation:
        raise
    except (Exception, KeyboardInterrupt) as e:      # noqa: BLE001  fixed text only
        return None, _api_error(e, "list the subscribers to pick a team inbox") + " (nothing was posted or changed)"
    for line in sender_lines(rows, sum(1 for item in items if item["blind"])):
        print(line)
    if not items:
        return None, ("the subscriber list shows no row at a team inbox; sign a team inbox up on the Alerts form "
                      "first (nothing was posted or changed)")
    print(f"team inbox rows in Buttondown ({len(items)}, in a fixed order):")
    for i, item in enumerate(items, 1):
        print(pick_line(i, item))
    good = [(i, item) for i, item in enumerate(items, 1) if item["ok"]]
    if not good:
        return None, ("no team inbox row qualifies (it needs exactly one row, no variant, a note- tag in the read by "
                      f"id, type regular and no {PROBE_TAG}); fix one in Buttondown or on the Alerts form, see the "
                      "table above (nothing was posted or changed)")
    (i, item) = good[0]
    if len(good) == 1:
        print(f"picked row {i}: the only one that qualifies")
    else:
        print(f"picked row {i}: {len(good)} rows qualify, so the first in the fixed order (sorted by hash) is used")
    return item["address"], None


class GetOnlyOpener:
    """The opener for --inspect: it passes on only a GET, with no body, to the API host; anything else raises before
    it is sent (national/tag-probe-inspect: read-only enforced at the transport, so the form post cannot go either)."""

    def __init__(self, opener):
        self._inner = opener

    def __repr__(self) -> str:
        return "GetOnlyOpener(...)"

    def open(self, req, timeout=None):
        if req.get_method() != "GET" or req.data is not None or urlsplit(req.full_url).netloc != API_HOST:
            raise ReadOnlyViolation("read-only: only a GET to the API host may be sent")
        return self._inner.open(req, timeout=timeout)


class ReadOnlyViolation(AssertionError):
    """A write was attempted in --inspect. Not a ProviderError, so no handler turns it into a soft line."""


class ReadOnlyButtondown(Buttondown):
    """The adapter for --inspect: `_send` refuses any method but GET (and any body) before it builds a request."""

    def __repr__(self) -> str:      # never the key
        return "ReadOnlyButtondown(...)"

    def _send(self, method, url, template, body=None, idempotency_key=None, **kw):
        if method != "GET" or body is not None or idempotency_key is not None:
            raise ReadOnlyViolation(f"read-only: {method} {template} refused")
        return super()._send(method, url, template, **kw)

    def raw_subscriber(self, subscriber_id: str):
        """GET /subscribers/{id} as Buttondown sent it (None for a 404); the caller prints counts and names only."""
        t = "/subscribers/{id}"
        got = self._send("GET", self._path("GET", t, id=subscriber_id), t, allow_404=True)
        return None if got is None else got.data


_KEY_NAME = re.compile(r"[A-Za-z0-9_]{1,64}")


def _key_name(k) -> str:
    return k if isinstance(k, str) and _KEY_NAME.fullmatch(k) else ascii(k)


def _kind(v) -> str:
    if v is None:
        return "null"
    return {list: "list", str: "text", dict: "object", bool: "true/false", int: "number",
            float: "number"}.get(type(v), "other")


def tag_summary(raw) -> tuple[str, tuple]:
    """(the printed counts and names of one read, what MATCH compares). Names go through name(); a name holding an
    "@" is not shown (it could be an address)."""
    if not isinstance(raw, dict) or "tags" not in raw:
        return "tags key no, 0 tags, note- 0, req- 0", ("missing",)
    tags = raw["tags"]
    if not isinstance(tags, list):
        return f"tags key yes ({_kind(tags)}, not a list), 0 tags, note- 0, req- 0", ("not a list", _kind(tags))
    text = [t for t in tags if isinstance(t, str)]
    other = len(tags) - len(text)
    note = sum(1 for t in text if t.startswith(NOTE_PREFIX))
    req = sum(1 for t in text if t.startswith("req-"))
    shown = [name(t) if "@" not in t else "(a name with an at sign, not shown)" for t in sorted(text)]
    extra = f", {other} not text" if other else ""
    line = (f"tags key yes (list), {len(tags)} tags{extra}, note- {note}, req- {req}: "
            f"{', '.join(shown) or 'none'}")
    return line, ("list", tuple(sorted(text)), other)


def inspect(bd: ReadOnlyButtondown, sleep) -> int:
    """--inspect: list the subscribers, then read each team inbox row by id, and print the masked comparison."""
    print("inspect (read-only): GET /subscribers unfiltered, then each team inbox row by id")
    try:
        rows = _patient(lambda: bd._listing("/subscribers", "/subscribers"), sleep)
    except ReadOnlyViolation:
        raise
    except (Exception, KeyboardInterrupt) as e:      # noqa: BLE001  fixed text only
        print(f"error: {_api_error(e, 'list the subscribers')}", file=sys.stderr)
        print(READ_ONLY_END)
        return 1
    dicts = [r for r in rows if isinstance(r, dict)]
    with_tags = sum(1 for r in dicts if "tags" in r)
    print(f"listing: {len(rows)} rows, {with_tags} with a tags key, {len(rows) - len(dicts)} not an object")
    first = rows[0] if rows else None
    if isinstance(first, dict):
        print(f"list row keys (first row, names only): {', '.join(sorted(_key_name(k) for k in first)) or 'none'}")
    else:
        print("list row keys (first row, names only): " + ("no rows" if not rows else "the row is not an object"))
    team = []
    for raw in dicts:
        said = raw["email_address"] if "email_address" in raw else raw.get("email")
        if isinstance(said, str) and said.count("@") == 1:
            h = hashlib.sha256(bare(said).encode("utf-8")).hexdigest()
            if h in TEAM_INBOX_SHA256:
                team.append((h, str(raw.get("id")), said, raw))
    team.sort(key=lambda m: (m[0], m[1]))
    if not team:
        print("no team inbox row in the listing")
        for line in sender_lines(rows, 0):
            print(line)
        print(READ_ONLY_END)
        return 0
    print(f"team inbox rows ({len(team)}, in a fixed order):")
    tally = {"MATCH": 0, "DIFFERENT": 0, "NOT COMPARED": 0}
    hidden = 0
    for i, (_h, sid, said, raw) in enumerate(team, 1):
        list_line, list_key = tag_summary(raw)
        print(f"  {i}. {mask(said)}, type {name(str(raw.get('type')))}")
        print(f"     list:  {list_line}")
        if not (isinstance(raw.get("id"), str) and _ID.fullmatch(raw["id"])):
            print("     by id: not read (the list row has no usable id)")
            tally["NOT COMPARED"] += 1
            continue
        try:
            got = _patient(lambda: bd.raw_subscriber(sid), sleep)
        except (ReadOnlyViolation, KeyboardInterrupt):  # Ctrl-C stops the run: no summary of rows not read
            raise
        except Exception as e:                           # noqa: BLE001  fixed text only
            print(f"     by id: not read ({_api_error(e, 'read it')})")
            tally["NOT COMPARED"] += 1
            continue
        if got is None:
            print("     by id: not found -> DIFFERENT")
            tally["DIFFERENT"] += 1
            continue
        g_said = got.get("email_address", got.get("email")) if isinstance(got, dict) else None
        if not isinstance(got, dict) or got.get("id") != sid or not same_address(g_said, said):
            print("     by id: answered another subscriber (not compared)")
            tally["NOT COMPARED"] += 1
            continue
        id_line, id_key = tag_summary(got)
        result = "MATCH" if id_key == list_key else "DIFFERENT"
        tally[result] += 1
        if _note_names(got) - _note_names(raw):     # note- names the list row lacks, whatever its tags look like
            hidden += 1
        print(f"     by id: {id_line} -> {result}")
    print(f"summary: {len(team)} team rows: {tally['MATCH']} MATCH, {tally['DIFFERENT']} DIFFERENT"
          + (f", {tally['NOT COMPARED']} not compared" if tally["NOT COMPARED"] else ""))
    for line in sender_lines(rows, hidden):
        print(line)
    print(READ_ONLY_END)
    return 0


def _confirm(confirm, text: str) -> bool:
    try:
        return (confirm(text) or "").strip().lower() == "yes"
    except (EOFError, KeyboardInterrupt):
        return False


def _restore_only(bd: ProbeButtondown, sub: dict, raw: str, confirm, sleep) -> int:
    """--restore-tags: set the tags to exactly the given list, check the echo and a fresh read."""
    wanted = [t.strip() for t in raw.split(",")]
    if not wanted or not all(_NAME.fullmatch(t) for t in wanted):
        return _err("--restore-tags takes tag names (a-z, 0-9, -) separated by commas (nothing was changed)", 2)
    wanted = sorted(set(wanted))
    print(f"now: {describe(_tags(sub))}")
    if not _confirm(confirm, f"Found the subscriber ({len(set(_tags(sub)))} tags now). Set its tags to exactly the "
                             f"{len(wanted)} given? Type yes to go on: "):
        print("stopped: nothing was changed")
        return 0
    try:
        key = secrets.token_hex(16)
        _patient(lambda: bd.set_tags(sub["id"], wanted, key), sleep)
        check = _read(bd, sub["id"], sleep)
    except (Exception, KeyboardInterrupt) as e:      # noqa: BLE001  fixed text only
        print(f"RESTORE FAILED ({_api_error(e, 'write the tags')})")
        for line in manual_fix(wanted):
            print(line)
        return 3
    if set(_tags(check)) != set(wanted):
        print("RESTORE FAILED (a fresh read shows other tags)")
        for line in manual_fix(wanted):
            print(line)
        return 3
    print(f"RESTORED (tags set to the {len(wanted)} given: {', '.join(wanted)})")
    if check.get("type") != "regular":
        print(f"type: {name(str(check.get('type')))}, not regular")
        print(TYPE_FIX)
        return 3
    return 0


def _settle(bd, sub_id, original, reads, sleep, gap):
    """Re-read up to `reads` times, `gap` seconds apart, until two reads agree on a change. The last row read."""
    last = row = None
    for _ in range(reads):
        sleep(gap)
        row = _read(bd, sub_id, sleep)
        if set(_tags(row)) != set(original) and last is not None and set(_tags(row)) == set(_tags(last)):
            break
        last = row
    return row


def main(argv: list[str] | None = None, env=None, opener=None, ask=None, confirm=None, sleep=time_mod.sleep,
         monotonic=time_mod.monotonic, ask_key=None) -> int:
    """`opener`, `ask(prompt)` (the hidden address prompt), `confirm(prompt)`, `sleep`, `monotonic` and
    `ask_key(prompt)` (the hidden key prompt, used only when the environment holds no key) are for tests."""
    ap = argparse.ArgumentParser(
        prog="tag_probe.py",
        description=("Q2 probe (risk R-A). Run ONCE on Brian's PC, against the LIVE daylight newsletter, with ONE team "
                     "address that is already a confirmed subscriber with at least one note- tag; never in Actions. "
                     f"Needs the key in the environment variable {KEY_ENV}. It posts the public form once, server-side, "
                     f"with that address and tag={PROBE_TAG}, re-reads the subscriber, prints ADDS, REPLACES, NO-CHANGE "
                     "or UNCLEAR and whether the metadata changed, and restores the original tags if they changed "
                     "(prints RESTORED, or RESTORE FAILED with the exact fix). A NO-CHANGE is inconclusive until R-B's "
                     "live-page post. The address is typed hidden, once per run; only a subscriber with exactly that "
                     "address is used, shown masked before anything changes; the address and the key are never "
                     "printed in full or written to a file. With --pick, or an empty address, it picks the team "
                     "inbox itself: it lists the team inbox rows masked, uses the one that qualifies (several: the "
                     "first by hash) and refuses when none does. The key comes from the environment or is typed "
                     "hidden when asked."),
        epilog=STEPS)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true",
                      help="find the subscriber and read its tags only: no form post, no change")
    mode.add_argument("--restore-tags", metavar="TAGS",
                      help="set the subscriber's tags to exactly this comma-separated list (the manual fix); no post")
    mode.add_argument("--inspect", action="store_true",
                      help="read-only: list the subscribers, read each team inbox row by id and compare the tags of "
                           "both reads (masked); no address asked, nothing posted or changed")
    ap.add_argument("--pick", action="store_true",
                    help="do not ask for an address: pick the one team inbox that qualifies (the default when the "
                         "address prompt is left empty); not with --restore-tags")
    args = ap.parse_args(argv)
    if args.pick and args.restore_tags is not None:
        return _err("--restore-tags needs the address typed, it never picks (nothing was sent)", 2)
    env = os.environ if env is None else env
    key = env.get(KEY_ENV, "")
    if not key:
        try:
            key = ((ask_key or getpass.getpass)("Buttondown API key (typed hidden, never shown or saved): ")
                   or "").strip()
        except (EOFError, KeyboardInterrupt):
            key = ""
    if not _KEY.fullmatch(key):
        return _err(f"set {KEY_ENV} to your Buttondown API key, or type it when asked (nothing was sent)", 2)
    if args.inspect:                                 # only GETs, enforced twice: the opener and the adapter
        ro = GetOnlyOpener(opener if opener is not None else make_opener())
        try:
            return inspect(ReadOnlyButtondown(key, opener=ro, sleep=sleep, monotonic=monotonic), sleep)
        except KeyboardInterrupt:
            return _err("interrupted (read-only: nothing was posted or changed)")
    ask = ask or getpass.getpass
    confirm = confirm or input
    address = None
    if not args.pick:
        try:
            address = _ask_address(ask)
        except (EOFError, KeyboardInterrupt):
            return _err("no address typed", 2)
    opener = opener if opener is not None else make_opener()
    last = None
    if address is None:
        if args.restore_tags is not None:
            return _err("--restore-tags needs the address typed, it never picks (nothing was sent)", 2)
        picker = ReadOnlyButtondown(key, opener=GetOnlyOpener(opener), sleep=sleep,
                                    monotonic=monotonic)    # the pick only reads, at the transport too
        address, why = _pick(picker, sleep)
        if address is None:
            return _err(why)
        last = picker._last
    if not _EMAIL.fullmatch(address) or ".." in address:
        return _err("that is not a usable email address (nothing was sent)", 2)
    if not team_inbox(address):
        return _err("that address is not one of the team inboxes this probe may use; check it for a typo "
                    "(nothing was sent)", 2)
    bd = ProbeButtondown(key, address, opener=opener, sleep=sleep, monotonic=monotonic)
    bd._last = last                                  # the pick's request counts for the pacing

    # 1. find exactly that address; refuse unless one subscriber has it, then read that one by its id
    try:
        found = _patient(bd.exact_matches, sleep)
    except (Exception, KeyboardInterrupt) as e:      # noqa: BLE001  fixed text only
        return _err(_api_error(e, "look the address up in Buttondown"))
    if not found:
        return _err("Buttondown's listing returned no subscriber with exactly that address (a +tag variant or "
                    "another spelling does not count); check the spelling and capitals, or look in Buttondown > "
                    "Subscribers (nothing was posted or changed)")
    if len(found) > 1:
        return _err(f"{len(found)} subscribers have exactly that address, so the probe cannot tell which to use "
                    "(nothing was posted or changed)")
    (row0, said), = found
    try:
        sub = _read(bd, row0["id"], sleep)          # by id from here on; the answer must carry the same address
    except (Exception, KeyboardInterrupt) as e:      # noqa: BLE001  fixed text only
        return _err(_api_error(e, "read the matched subscriber") + " (nothing was posted or changed)")
    print(f"matched exactly one subscriber: {mask(said)}")
    if args.restore_tags is not None:
        return _restore_only(bd, sub, args.restore_tags, confirm, sleep)
    # the form matches by its own rule: refuse while another record of the same inbox exists (it could land there)
    try:
        others = _patient(lambda: bd.variants(row0["id"]), sleep)
    except (Exception, KeyboardInterrupt) as e:      # noqa: BLE001  fixed text only
        return _err(_api_error(e, "list the subscribers to check for variants of that inbox")
                    + " (nothing was posted or changed)")
    if others:
        return _err(f"{others} other subscriber{'s share' if others != 1 else ' shares'} that inbox (the same address apart "
                    "from a + part, capitals or Gmail dots); the public form may land on one of them and replace its "
                    "tags while this one reads NO-CHANGE, so the probe will not post; use a team inbox with no such "
                    "variant (nothing was posted or changed)")
    if sub.get("type") != "regular":
        return _err("that subscriber is not confirmed (type is not regular); use a confirmed team address "
                    "(nothing was changed)")
    sub_id = sub["id"]
    original = _tags(sub)
    meta0 = sub.get("metadata")

    if args.dry_run:
        print(f"subscriber found: confirmed, {describe(original)}")
        print(f"metadata keys: {len(meta0) if isinstance(meta0, dict) else 0}")
        print("dry run: nothing was posted or changed")
        return 0
    if not original:
        return _err("that subscriber has no tags, so adding and replacing look the same; give the team address a "
                    "note- tag on the Alerts form first (nothing was changed)")
    if not any(t.startswith(NOTE_PREFIX) for t in original):
        return _err("that subscriber has no note- tag, so the probe cannot show what happens to them; sign the team "
                    "address up for one topic on the Alerts form first (nothing was changed)")
    if PROBE_TAG in original:
        return _err(f"that subscriber already has {PROBE_TAG} (an earlier run?); remove it in Buttondown first "
                    "(nothing was changed)")
    print(f"subscriber found: confirmed, {describe(original)}")       # the dry run's preview, before the "yes"
    print(f"metadata keys: {len(meta0) if isinstance(meta0, dict) else 0}")
    if not _confirm(confirm, f"Found a confirmed subscriber with {len(set(original))} tags. Post the live form once "
                             f"with tag={PROBE_TAG}, then restore its tags? Type yes to go on: "):
        print("stopped: nothing was posted or changed")
        return 0
    print(f"before: {describe(original)}")

    # 2. post the form; whatever happens from here (any exception, Ctrl-C), the subscriber is checked and restored
    final = None
    try:
        try:
            status, where = post_form(opener, address)
            posted = 200 <= status < 400
            print(f"form post (server-side): HTTP {status}, Location {where}"
                  + ("" if posted else " (Buttondown refused it)"))
        except ProviderError:
            print("form post (server-side): the connection failed (it may or may not have reached Buttondown)")
            posted = False
        del address
        # 3. re-read until two reads agree on a change, or the reads run out
        print(f"reading the subscriber again (up to {READS} reads, {READ_GAP:g} s apart)")
        row = _settle(bd, sub_id, original, READS, sleep, READ_GAP)
        if set(_tags(row)) == set(original) and _same_meta(meta0, row.get("metadata")):
            print("no change seen yet")
            if _confirm(confirm, f"Check once more in {RECHECK_WAIT / 60:g} minutes (and restore if the tags changed "
                                 "by then)? Type yes to wait: "):
                print(f"waiting {RECHECK_WAIT / 60:g} minutes")
                row = _settle(bd, sub_id, original, 2, sleep, RECHECK_WAIT / 2)
        final = row
        v = verdict(original, _tags(final))
        print(f"VERDICT (server-side post): {VERDICTS[v]}")
        print(f"after:  {describe(_tags(final))}")
        print(metadata_line(meta0, final.get("metadata")))
        if v == "NO-CHANGE" and not posted:
            print("the post was refused or failed, so this NO-CHANGE does not answer R-A at all")
    except KeyboardInterrupt:
        print("interrupted: restoring the original tags")
    except Exception as e:      # noqa: BLE001  code 6: the restore below must run whatever went wrong
        print(f"could not read the subscriber after the post ({_api_error(e, 'read the subscriber')}): restoring")

    # 4. restore and check; Ctrl-C or any error in there is a RESTORE FAILED with the fix (national/tag-probe/
    # restore-ctrl-c-gap). Whatever the end, it says to dry-run again later: a change may land after the last read
    try:
        code, fix_shown = _restore_and_check(bd, sub_id, original, meta0, final, sleep)
    except (Exception, KeyboardInterrupt) as e:      # noqa: BLE001  fixed text only
        print(f"RESTORE FAILED ({_api_error(e, 'check the restore')})")
        for line in manual_fix(original):
            print(line)
        code, fix_shown = 3, True
    print(AFTER_POST)
    if not fix_shown:
        for line in manual_fix(original, LATER_FIX):
            print(line)
    return code


def _restore_and_check(bd, sub_id, original, meta0, final, sleep) -> tuple[int, bool]:
    """Restore when the tags differ (or are unknown), then read once more and compare with the snapshot; a change
    that lands only by that read (late) is restored too, once. (exit code, whether the tags fix line was printed)"""
    failed, patched = None, False
    need = final is None or set(_tags(final)) != set(original)
    for _ in range(2):
        if need:
            patched = True
            try:
                idem = secrets.token_hex(16)
                echo = _patient(lambda: bd.set_tags(sub_id, original, idem), sleep)
                if not _same_meta(meta0, echo.get("metadata", meta0)):
                    print(f"{metadata_line(meta0, echo.get('metadata'))} (in the restore's echo)")
            except (Exception, KeyboardInterrupt) as e:      # noqa: BLE001  fixed text only
                failed = _api_error(e, "write the tags")
        try:
            if need:
                sleep(READ_GAP)      # let the write settle before the fresh read that judges it
            check = _read(bd, sub_id, sleep)
        except (Exception, KeyboardInterrupt) as e:      # noqa: BLE001
            print(f"RESTORE FAILED ({failed or _api_error(e, 'read the subscriber after the restore')})")
            for line in manual_fix(original):
                print(line)
            return 3, True
        if patched or set(_tags(check)) == set(original):
            break
        print("a late change showed in the last read: restoring")
        need = True
    tags_ok = set(_tags(check)) == set(original)
    meta_ok = _same_meta(meta0, check.get("metadata"))
    type_ok = check.get("type") == "regular"
    if not tags_ok:
        print(f"RESTORE FAILED ({failed or 'a fresh read shows other tags'}): now {describe(_tags(check))}")
        for line in manual_fix(original):
            print(line)
    elif failed:
        print(f"note: the restore call failed ({failed}), but a fresh read shows the original tags")
    if tags_ok and meta_ok and type_ok:
        if patched:
            print(f"RESTORED (tags, metadata and type equal the snapshot; {len(set(original))} tags)")
        else:
            print("UNCHANGED (tags, metadata and type equal the snapshot; nothing to restore)")
        return 0, False
    if tags_ok:
        print("RESTORE INCOMPLETE (the tags are the original ones; see below)")
    if not meta_ok:
        print(f"{metadata_line(meta0, check.get('metadata'))} (fresh read)")
        print(METADATA_FIX)
    if not type_ok:
        print(f"type: CHANGED to {name(str(check.get('type')))}, not regular")
        print(TYPE_FIX)
    return 3, not tags_ok


if __name__ == "__main__":
    sys.exit(main())
