"""The deliver stage: guards, the day claim and the per-edition delivery (architecture "T4 sender", Deliver stage;
ADR 0004, decisions 2 to 4). Standard library only, and no `sitegen` import: this is what runs in the job that
holds the mail key.

This module never opens a connection. It talks to a `Provider`: the real adapter is `buttondown.py` (the one module
that opens a connection; `python -m sender deliver --live` builds it only when the config enables the sender and the
key is set), and the tests also use an in-memory fake. Without `live=True` and a provider, run() prints what it
would do and calls nothing.

Order of work, each check stopping before the first write:
 0. not live: say what would happen; no provider call.
 1. `morning_note.sender.enabled` is not true (read from the repository, not from the plan): nothing.
 2. `plan.send` is false (a quiet day, a backfill day, a disabled or rehearsal plan): nothing.
 3. the plan's date is not today in the site's zone ("wrong-date", exit 2), or now is past `latest_send`
    ("missed", exit 3): nothing.
 4. day claim, read from the provider's own emails since yesterday (`metadata.note_date` and `note_plan`, the
    plan's claim digest: what subscribers get, note-claim/recovery-green-no-send): a day claimed by a plan that
    selects differently sends nothing and fails the run ("claimed", exit 3, so a person sees the rest of the day
    was not sent); a plan with the same selection continues with the editions not yet created, even when the note
    was rebuilt in between, but in `stamp` mode only before `send_at` (after it, "published": the day's emails have
    gone out, and a stamp the form overwrote since can no longer show who got one); an edition of ours whose email
    is not scheduled or sent (a draft: taken back) is not created again and fails the run at the end ("held", exit
    2); a listing that fails sends nothing and fails the run (fail closed).
 5. recipients: confirmed (`type == "regular"`) subscribers only, each reduced at once to Recipient (id, and the
    lists and seats its "note-" tags name); the address, every other tag and the metadata stop there. Confirmed
    subscribers of whom none carries a "note-" tag end the run non-zero ("no-tags", sender/tags-silent-zero): the
    form's tags did not arrive, and a green run would hide it. With
    `canary_only`, only the subscriber ids listed in the note job's environment (`MORNING_NOTE_CANARY_IDS`); with
    no list, nobody and no provider call. Never subscriber metadata or tags for that: a subscriber writes both
    through the public form. Confirmed recipients of whom none selects an edition of the plan, with nothing of
    this plan created today, end the run green with its own status ("none-due", exit 0; the receipt says NOTHING
    NEW, receipt/sent-zero-false-failed): new records, none on anyone's lists. That holds only when at least one of
    them carries a list tag: recipients with seat tags only end it non-zero ("no-list-tags", exit 2,
    receipt/none-due-masks-tag-loss; the receipt says FAILED), since seats alone never select an edition. "sent"
    with 0 emails stays a failure on the receipt.
 6. per edition, in key order, by `mode` (`stamp` or `ids`). The email the provider says it stored must echo the
    status, claim metadata and filter that were sent (`ids`: no filter), or it is taken back to a draft and the run
    fails before anything else is sent (audience/provider-echo).

Privacy: nothing here prints a subscriber id, an address, a signature, a per-edition count or any text that came
back from the provider. A provider error is reported by the name of the step only. The summary line has totals.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time as time_mod
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import unicodedata
from html import unescape

from .common import (ADDRESS, AUTHORITY, BODY_BUDGET, CONTAINERS, CREDIT_LINE, DATE_RE, EMPTY, INLINE, KEY_RE, LINKS, MARKUP,
                     COMING_N, PLAN_SCHEMA, REASONS, REFS, SIGNATURE_RE, SUBJECT_CAP, SUBJECT_KEYS, TAG,
                     exact_url_ok, link_ok, read_tags, seat_tag_prefix, signature, subject_line, subject_parse)
from .settings import Settings

NAMESPACE = uuid.UUID("6f1d2c1e-8b0a-5d3e-9c47-2a1b7e5d4c30")     # fixed: the idempotency keys must not change
PUBLISH_MARGIN = timedelta(minutes=5)   # a stamp email is scheduled at least this far ahead of the run's clock
MISSED_EXIT = 3            # "missed" (past latest_send): its own non-zero code, so the job fails and opens the issue
CLAIMED_EXIT = 3           # "claimed" by a plan that selects differently: the rest of the day is not sent; a person looks
# note-claim/draft-counts-done (F3): in `stamp` mode an email of ours counts as created (its edition done) only in one
# of these statuses (Buttondown's EmailStatus: going or gone). Any other (a draft taken back, paused, errored, ...)
# is not created again (never twice) and fails the run, so a person looks at it.
SENDING = frozenset({"about_to_send", "scheduled", "in_flight", "sent", "partially_sent", "resending"})
TRIES = 3                  # a rate-limited call is tried this many times, then the run stops
MAX_WAIT = 120              # seconds: the longest Retry-After that is obeyed in one wait
MAX_LIST_VALUES = 16        # more of our tags (lists and seats) on one subscriber: not a picker's output, ignored
MAX_BODY = 500_000
MAX_SUBJECT = 300
STAMP_FIELD = "subscriber.metadata.note_edition"
# "<day>.<edition key>.<mac>": the mac is HMAC-SHA256(secret, "<day>.<key>")[:16] with the provider's API key as the
# secret, so nobody can compute a stamp from the public note (audience/stamp-self-set-race)
STAMP_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.[0-9a-f]{12}\.[0-9a-f]{16}")
_SHA_RE = re.compile(r"[0-9a-f]{64}")
# audience/canary-self-set: the canary list lives in the note job's environment (a `morning-note` environment
# secret), never in the repository and never in subscriber metadata, which subscribers write themselves.
CANARY_ENV = "MORNING_NOTE_CANARY_IDS"
_CANARY_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
# note-job/mask-unicode-ws: the ids are split on exactly the characters the workflow's mask step splits on (its IFS:
# the comma and ASCII whitespace, \x1c to \x1f included), never on Unicode whitespace such as NBSP, which bash does
# not split on. An id holding one then fails _CANARY_ID, so nothing is sent with an id the mask step did not mask.
_CANARY_WS = " \t\n\r\v\f\x1c\x1d\x1e\x1f"
_CANARY_SPLIT = re.compile(f"[,{re.escape(_CANARY_WS)}]+", re.ASCII)
_CANARY_EMPTY = re.compile(f",[{re.escape(_CANARY_WS)}]*,", re.ASCII)


class ProviderError(Exception):
    """A provider call failed. Its text is never printed: it may carry what the provider answered."""


class RateLimited(ProviderError):
    """HTTP 429. `retry_after`: the seconds the provider asked for."""

    def __init__(self, retry_after: float = 1.0):
        super().__init__("rate limited")
        self.retry_after = retry_after


class EchoMismatch(ProviderError):
    """The provider stored an email other than the one deliver sent. `email_id`: its id, when one came back."""

    def __init__(self, email_id: str | None):
        super().__init__("email check")
        self.email_id = email_id


class PlanInvalid(Exception):
    """The plan file is not what the plan stage writes. The text names a field, never its content."""


def canary_ids(text: str | None) -> frozenset | None:
    """The canary subscriber ids from the environment's text (comma or whitespace separated): None when unset.
    A malformed entry is an error, so a typo never widens or silently empties the canary list."""
    if text is None:
        return None
    body = text.strip(_CANARY_WS)
    parts = [p for p in _CANARY_SPLIT.split(body) if p] if body else []
    if body and (_CANARY_EMPTY.search(text) or not all(_CANARY_ID.fullmatch(p) for p in parts)):
        raise PlanInvalid(f"{CANARY_ENV} must be subscriber ids separated by commas")
    return frozenset(parts)


class Provider:
    """What the deliver stage needs from a mail provider. Implementations: the real adapter (buttondown.Buttondown,
    the only module allowed to open a connection) and the tests' in-memory fake. Every method raises ProviderError when the
    call failed or its answer could not be read in full; a listing that is cut short must raise, never return less."""

    def emails(self, since: str) -> list[dict]:
        """Every email created on or after day `since` (YYYY-MM-DD; deliver asks for yesterday, so every email of
        today is in it): [{"id", "status", "metadata": {...}, "archival_mode"}]. A provider that cannot filter
        returns more, never less (sender/claim-listing-unbounded)."""
        raise NotImplementedError

    def subscribers(self) -> list[dict]:
        """Every subscriber as the provider returns it. deliver reduces each to Recipient at once."""
        raise NotImplementedError

    def subscriber(self, subscriber_id: str) -> dict | None:
        """One subscriber as the provider holds it now (None when there is no such subscriber)."""
        raise NotImplementedError

    def set_metadata(self, subscriber_id: str, metadata: dict, idempotency_key: str) -> None:
        """Replace one subscriber's metadata with `metadata` (the whole object). Nothing else may change."""
        raise NotImplementedError

    def create_email(self, payload: dict, idempotency_key: str) -> dict:
        """Create one email; returns it as the provider stored it: {"id", "status", "metadata", "filters" (when it
        has one)}, read back from the provider's answer, never copied from `payload`."""
        raise NotImplementedError

    def unschedule(self, email_id: str, idempotency_key: str) -> dict:
        """Take one email back to a draft (it then goes to nobody). Used when its stored form is not what was sent.
        Returns the email as the provider now stores it ({"id", "status", ...}); deliver checks it is a draft."""
        raise NotImplementedError

    def send_draft(self, email_id: str, subscriber_ids: list[str], idempotency_key: str) -> None:
        raise NotImplementedError


@dataclass(frozen=True)
class Recipient:
    """All that is kept of a subscriber: the id and the shape its tags name. The address, the other tags and the
    metadata are not kept (a `stamp` write replaces the metadata with the stamp alone, so it never needs them)."""
    id: str
    lists: tuple
    district: int | None
    ward: int | None

    def __repr__(self) -> str:      # never the id or the shape, should one ever reach a traceback
        return "Recipient(...)"


@dataclass(frozen=True)
class Outcome:
    code: int               # the process exit code
    status: str             # dry-run | disabled | no-send | wrong-date | missed | claimed | published | held |
    #                         no-tags | no-list-tags | none-due | reread-mismatch | sent | failed | ...
    editions: int = 0       # emails created by this run
    recipients: int = 0     # recipients of those emails, in total


# ------------------------------------------------------------------------------------------------ the plan file
# plan-untrusted/body-unchecked (M3), note/sunrise (2026-11-22; architecture "Email body forms"): the body is held
# to the exact tags render.body_html writes, not parsed as HTML. Every opening tag must be one of common.TAG's
# strings character for character (with its fixed inline style), or a link: `<a href="` + a checked URL + one of
# common.LINKS' fixed endings. No attribute or style is parsed. The sets are made here once, at import, so changing
# common.TAG later widens nothing. Text is any character but a markup one, a newline and "&", which stands only in a
# reference render writes.
_CHAR = "[^" + re.escape(MARKUP) + "\\n]"
_REF = "&(?:#[0-9]{1,7}|middot);"
_TEXT = re.compile(f"(?:{_CHAR}|{_REF})+")
_NAME_OF = {s: re.match(r"<([a-z0-9]+)", s).group(1) for s in TAG.values()}     # exact opening tag -> its name
_CONTAINER = frozenset(TAG[k] for k in CONTAINERS)
_INLINE_TAGS = frozenset(TAG[k] for k in INLINE)
_EMPTY_TAGS = frozenset(TAG[k] for k in EMPTY)
_BLOCK = frozenset(v for k, v in TAG.items() if k not in CONTAINERS and k not in INLINE)
_FIRST, _H1 = TAG["page"], TAG["h1"]
_LINK = re.compile('<a href="([^"<>\\s]*)(?:' + "|".join(re.escape(v) for v in LINKS.values()) + ")")
_CLOSE = re.compile(r"</([a-z0-9]+)>")
_TOKEN = re.compile(r"<[^<>]*>|[^<>]+|[<>]")
_TAG = re.compile(r"<[^<>]*>")


def _href_ok(href: str, hosts, urls) -> bool:
    """render writes "&" in a URL as "&amp;" and nothing else as a reference; the URL is on one of `hosts` or
    exactly one of `urls`."""
    url = href.replace("&amp;", "&")
    return not re.search(r"&(?!amp;)", href) and (link_ok(url, hosts) or (url in urls and exact_url_ok(url)))


def _block_ok(line: str, hosts, urls) -> bool:
    """One line holding one block, as render writes it: an opening tag from TAG that is not a container or an inline
    tag, then text, references, <br>, TAG's inline tags and links (text only inside a link), every one closed in
    order, the block's own close last. No text inside the sun or the name's mark (EMPTY)."""
    tokens = _TOKEN.findall(line)
    if not tokens or tokens[0] not in _BLOCK:
        return False
    open_ = [(_NAME_OF[tokens[0]], tokens[0] in _EMPTY_TAGS)]
    for tok in tokens[1:]:
        if not open_:
            return False                                # something after the block closed
        in_link, empty = open_[-1][0] == "a", any(e for _, e in open_)
        if not tok.startswith("<"):
            if empty or not _TEXT.fullmatch(tok):
                return False
            continue
        close = _CLOSE.fullmatch(tok)
        if close:
            if open_.pop()[0] != close.group(1):
                return False
        elif in_link:
            return False                                # a link holds text only
        elif tok == "<br>":
            if empty:
                return False
        elif tok in _INLINE_TAGS:
            open_.append((_NAME_OF[tok], tok in _EMPTY_TAGS))
        else:
            link = _LINK.fullmatch(tok)
            if not link or empty or not _href_ok(link.group(1), hosts, urls):
                return False
            open_.append(("a", False))
    return not open_


def _line_ok(line: str, hosts, urls=()) -> bool:
    """A line that is not a lone container tag: one block (_block_ok), only render's references, and no text a mail
    client could link (common.ADDRESS) once the references are read. The footer credit (common.CREDIT_LINE,
    note/credit-logo) is the one line with an image, accepted exactly as render writes it: any other <img>, or that
    image with another URL, size or alt, is refused."""
    if line == CREDIT_LINE:
        return True
    if "  " in line or not _block_ok(line, hosts, urls):
        return False
    if any(int(n) not in REFS for n in re.findall(r"&#([0-9]+);", line)):
        return False
    raw = _TAG.sub("", line)
    if any(unicodedata.category(c) in ("Cc", "Cf") or (c.isspace() and c != " ") for c in raw):
        return False
    shown = unescape(_TAG.sub("", line.replace("<br>", "\n")))         # what a reader (and a mail client) sees
    return not ADDRESS.search(shown)


def body_ok(body: str, hosts, urls=()) -> bool:
    """True when `body` could have come from render.body_html with these link hosts: the page's own <div> first,
    then one construct per line (a lone container tag from TAG, its lone closing tag, or one block, _line_ok), the
    containers closed in order and nothing after the last, exactly one <h1>, and the body ending in a newline.
    Anything else (an attribute or style not in TAG, a tag left open, a comment, a raw bracket, a bare address, a
    blank or indented line) is refused."""
    if not (isinstance(body, str) and body.endswith(">\n")):
        return False
    lines = body[:-1].split("\n")
    if lines[0] != _FIRST:
        return False
    stack: list[str] = []
    h1 = 0
    for i, line in enumerate(lines):
        if i and not stack:
            return False                                # anything before the page opens or after it closes
        if line in _CONTAINER:
            stack.append(_NAME_OF[line])
            continue
        close = _CLOSE.fullmatch(line)
        if close:
            if not stack or stack.pop() != close.group(1):
                return False
            continue
        if not _line_ok(line, hosts, urls):
            return False
        h1 += line.startswith(_H1)
    return not stack and h1 == 1


def expected_subject(settings: Settings, day: str) -> str | None:
    """The subject every edition of `day` must carry, rebuilt from the repository's config (site_name and
    text.subject) the way render writes it; None when the settings or the day cannot give one."""
    if not (settings.site_name and settings.subject_template):
        return None
    try:
        return subject_line(settings.subject_template, settings.site_name, day)
    except (TypeError, ValueError):
        return None


def subject_ok(settings: Settings, day: str, subject: str, entries: int) -> bool:
    """True when `subject` is one render can write for an edition of `day` with `entries` entries, from the
    repository's config alone (sender/plan-untrusted/subject-unchecked; note-titles): the day's template exactly
    (expected_subject), or a topics subject read back into the config's own phrases (common.subject_parse) within
    SUBJECT_CAP, whose numbers the edition can hold: each topic's items and their sum at most its entries, a
    "{n} new records" form exactly its entries, at most COMING_N meetings today. So the plan, which comes from the
    job that parses untrusted PDFs, can choose a count but never a word. Never one AUTHORITY matches."""
    if AUTHORITY.search(subject or ""):         # sender/subject-config-trust: even from the repository's own config
        return False
    if subject == expected_subject(settings, day):
        return True
    text = dict(settings.subject_text)
    if not set(SUBJECT_KEYS) <= set(text) or len(subject) > SUBJECT_CAP or not settings.place:
        return False
    try:
        got = subject_parse(subject, text, settings.place)
    except (TypeError, ValueError, KeyError):
        return False
    if got is None:
        return False
    counts, meetings = got
    if meetings > COMING_N:
        return False
    if counts[0][0] == "records":
        return counts[0][1] == entries
    return sum(n for _, n in counts) <= entries


def check_plan(plan, link_hosts=(), link_urls=(), subject=None) -> dict:
    """The plan as the plan stage writes it, or PlanInvalid. The file crosses from the job that parses untrusted
    documents to the job that holds the key, so every field deliver reads is checked here first, each body
    against the tags render writes and `link_hosts` (from the repository's config, not the plan), and, when
    `subject` is given, each subject against it (sender/plan-untrusted/subject-unchecked): exactly that text, or,
    when it is a callable (subject, number of entry ids) -> bool, one it accepts (subject_ok)."""
    if not isinstance(plan, dict) or plan.get("schema") != PLAN_SCHEMA:
        raise PlanInvalid("schema")
    if not (isinstance(plan.get("date"), str) and DATE_RE.fullmatch(plan["date"])):
        raise PlanInvalid("date")
    if not isinstance(plan.get("send"), bool) or not isinstance(plan.get("timezone"), str):
        raise PlanInvalid("send or timezone")
    # plan-untrusted/log-injection: the dry run prints the reason and each subject into a public Actions log, so
    # the reason is one of common.REASONS' words and a subject one printable line (no Cc, Cf, Zl, Zp: no newline, NEL,
    # U+2028, escape or bidi control that could start a log line such as "::error ...")
    if plan.get("reason") not in REASONS or (plan["reason"] == "ok") != plan["send"]:
        raise PlanInvalid("reason")
    editions, sigs = plan.get("editions"), plan.get("signatures")
    if not isinstance(editions, list) or not isinstance(sigs, dict):
        raise PlanInvalid("editions or signatures")
    keys = []
    for ed in editions:
        if not isinstance(ed, dict) or sorted(ed) != ["body", "entry_ids", "key", "subject"]:
            raise PlanInvalid("an edition's fields")
        if not (isinstance(ed["key"], str) and KEY_RE.fullmatch(ed["key"])):
            raise PlanInvalid("an edition's key")
        if not (isinstance(ed["subject"], str) and 0 < len(ed["subject"]) <= MAX_SUBJECT and ed["subject"].isprintable()
                and ed["subject"] == ed["subject"].strip()):
            raise PlanInvalid("an edition's subject")
        # note-sunrise/budget-unenforced: an edition over common.BODY_BUDGET bytes is clipped by Gmail, hiding the
        # notice and the provider's unsubscribe link; render never writes one (render.layout), so it is refused
        if not (isinstance(ed["body"], str) and 0 < len(ed["body"]) <= MAX_BODY
                and len(ed["body"].encode("utf-8")) <= BODY_BUDGET and body_ok(ed["body"], link_hosts, link_urls)):
            raise PlanInvalid("an edition's body")
        if not (isinstance(ed["entry_ids"], list) and ed["entry_ids"]
                and all(isinstance(i, str) for i in ed["entry_ids"])):
            raise PlanInvalid("an edition's entry_ids")
        if subject is not None and not (subject(ed["subject"], len(ed["entry_ids"])) if callable(subject)
                                        else ed["subject"] == subject):
            raise PlanInvalid("an edition's subject is not one the config gives")
        keys.append(ed["key"])
    if len(set(keys)) != len(keys):
        raise PlanInvalid("an edition key is used twice")
    for sig, key in sigs.items():
        if not SIGNATURE_RE.fullmatch(sig) or key not in keys:
            raise PlanInvalid("a signature")
    if plan["send"]:
        if not (isinstance(plan.get("note_sha256"), str) and _SHA_RE.fullmatch(plan["note_sha256"])):
            raise PlanInvalid("note_sha256")
        if not editions or not sigs:
            raise PlanInvalid("send is true with no edition")
    return plan


# ------------------------------------------------------------------------------------------------ recipients
def _one_seat(values: list, most: int) -> int | None:
    """The seat a subscriber's tags name: exactly one in-range number, else not set. Two district (or ward) tags are
    not a picker's output (anyone can add a tag to an existing address through the public form), so neither
    counts: the person then gets less zoning, never someone else's (sender/tags-ambiguous-seat)."""
    got = {v for v in values if 1 <= v <= most}
    return next(iter(got)) if len(got) == 1 and len(values) == 1 else None


SEAT_LISTS = ("zoning", "seats")    # the lists a stored seat narrows (sitegen.morning._seat_match)
_SEAT_PREFIXES = (seat_tag_prefix("district"), seat_tag_prefix("ward"))


def _seat_tagged(tags) -> bool:
    """True when any tag starts with one of our seat prefixes ("note-district-", "note-ward-"), usable or not."""
    return isinstance(tags, (list, tuple)) and any(isinstance(t, str) and t.startswith(_SEAT_PREFIXES) for t in tags)


def recipient(raw, settings: Settings) -> Recipient | None:
    """One subscriber as the provider returned it, reduced to what the sender may know: None unless it is a
    confirmed (`type == "regular"`) subscriber with an id. The address and every field but the id and the tags
    are dropped here. Lists, district and ward come from the sender's own tags (common.read_tags: "note-zoning",
    "note-district-5"); every other tag is ignored, and metadata is never read for an audience (the public form
    can write it; only held_stamps reads its note_edition). More than MAX_LIST_VALUES of our tags: not a picker's
    output, so no lists. Out-of-range or repeated seats: not set.
    audience-reach/ambiguous-seat-widens (security review PR #107 L1): only a subscriber with no seat tag at all
    gets every "zoning" and "seats" entry (sitegen.morning._seat_match with no seat). Seat tags that name no usable
    district and no usable ward (two districts, out of range, malformed) drop "zoning" and "seats" from the lists:
    less, never everyone's. One usable seat of the two is kept, as before."""
    if not isinstance(raw, dict) or raw.get("type") != "regular":
        return None
    sid = raw.get("id")
    if not isinstance(sid, str) or not sid:
        return None
    lists, districts, wards = read_tags(raw.get("tags"))
    if len(lists) + len(districts) + len(wards) > MAX_LIST_VALUES:
        lists, districts, wards = (), [], []
    district, ward = _one_seat(districts, settings.district_count), _one_seat(wards, settings.ward_count)
    if district is None and ward is None and _seat_tagged(raw.get("tags")):
        lists = tuple(k for k in lists if k not in SEAT_LISTS)
    return Recipient(id=sid, lists=lists, district=district, ward=ward)


# ------------------------------------------------------------------------------------------------ provider calls
def idempotency_key(day: str, key: str, step: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"daylight-note/{day}/{key}/{step}"))


SLUG_RE = re.compile(r"note-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9a-f]{12}")


def edition_slug(day: str, key: str) -> str:
    """"note-<day>-<edition key>": unique per email (one email per edition per day), within Buttondown's slug
    pattern [a-zA-Z0-9_-]{1,100}, and naming nobody (an edition key is a hash of entry ids)."""
    slug = f"note-{day}-{key}"
    if not SLUG_RE.fullmatch(slug):
        raise PlanInvalid("an edition's slug")
    return slug


MIN_SECRET = 32         # bytes (security Low (b)): a shorter HMAC key could make a stamp guessable


def secret_ok(secret) -> bool:
    """True for a stamp secret deliver may use: bytes, at least MIN_SECRET of them. Nothing else stands in."""
    return isinstance(secret, bytes) and len(secret) >= MIN_SECRET


def stamp_value(day: str, key: str, secret: bytes) -> str:
    """"<day>.<key>.<mac>". Deterministic for one secret, so a re-run writes and filters the same value."""
    if not secret_ok(secret):
        raise PlanInvalid("the stamp secret")
    base = f"{day}.{key}"
    value = f"{base}.{hmac.new(secret, base.encode('utf-8'), hashlib.sha256).hexdigest()[:16]}"
    if not STAMP_RE.fullmatch(value):
        raise PlanInvalid("an edition's stamp")
    return value


def stamp_filter(day: str, key: str, secret: bytes) -> dict:
    """The one audience of a `stamp` email: subscribers whose `note_edition` is exactly its stamp. The value carries
    the day, so a stamp from an earlier day can never match, and the mac, so nobody can set it on themselves."""
    return {"filters": [{"field": STAMP_FIELD, "operator": "equals", "value": stamp_value(day, key, secret)}],
            "groups": [], "predicate": "and"}


def _check_audience(mode: str, payload: dict, day: str, key: str, secret: bytes | None) -> None:
    """The last check before an email is created. An empty or malformed filter means everyone, so a `stamp` email
    must carry exactly its edition's filter; an `ids` email is a draft with no audience of its own."""
    if mode == "stamp":
        f = payload.get("filters")
        rules = f.get("filters") if isinstance(f, dict) else None
        ok = isinstance(rules, list) and len(rules) == 1 and rules[0] == {
            "field": STAMP_FIELD, "operator": "equals", "value": stamp_value(day, key, secret)} \
            and f.get("groups") == [] and f.get("predicate") == "and" and payload.get("status") == "scheduled"
    else:
        ok = payload.get("status") == "draft" and "filters" not in payload
    if not ok:
        raise ProviderError("audience check")


def held_stamps(rows) -> list[tuple[str, object]]:
    """(id, metadata.note_edition) for every row of a subscriber listing, whatever its `type` (L3: the provider's
    filter may also reach paying, gifted or trial subscribers, who are never recipients here)."""
    out = []
    for raw in rows:
        meta = raw.get("metadata") if isinstance(raw, dict) else None
        if isinstance(meta, dict) and "note_edition" in meta:
            out.append((raw.get("id"), meta["note_edition"]))
    return out


def _strays(held: list, by_key: dict, expected: dict, done: set) -> list[tuple[str, str]] | None:
    """audience/stamp-self-set: in `stamp` mode the provider mails whoever holds an edition's stamp. A stray holds
    exactly one of today's stamps (`expected`: {stamp: edition key}) and is not in that edition's audience now.
    - its edition is in `done` (an earlier run of this plan created that email, and stamped them while they were in
      its audience; they changed lists since): nothing this run does changes who that email reaches, so it is
      skipped (audience/stamp-rerun-false-stray);
    - its edition has nobody to mail this run: its email is not created, so the stamp reaches nothing;
    - otherwise its email is still to be created. When the stray is in another edition's audience this run that is
      not created yet, it is returned as (id, that edition's key): run() writes that stamp over the stray one before
      any email is created. Else None: the run stops before any write.
    Any other value is ignored: the filter does not match it, and it must not let one subscriber stop every send
    (audience/stamp-self-set-race)."""
    members = {key: {m.id for m in to} for key, to in by_key.items()}
    now_in = {m.id: key for key, to in by_key.items() for m in to}
    out = []
    for sid, value in held:
        if not (isinstance(value, str) and value in expected):
            continue
        key = expected[value]
        if sid in members.get(key, ()) or key in done or key not in by_key:
            continue
        new = now_in.get(sid)
        if new is None or new in done:
            return None
        out.append((sid, new))
    return out


def _check_echo(mode: str, payload: dict, stored) -> str:
    """audience/provider-echo: the email as the provider stored it decides who gets it, so it must carry exactly
    the status, claim metadata and (in `stamp` mode) filter deliver sent, and an `ids` draft no filter at all. Its
    archival mode, when it carries one, must be the one sent ("disabled": off the public archive); that the create
    answer carries it at all is unverified (render/archival-not-echoed, platform-facts). Its slug is not checked
    (render/slug-echo-unverified): the slug decides no audience, and nothing on record shows the create answer
    echoes it (platform-facts "Unverified: slug echo"); run() counts a different one instead (slug_differs).
    Returns its id; raises EchoMismatch (with the id when one came back) otherwise."""
    sid = stored.get("id") if isinstance(stored, dict) else stored if isinstance(stored, str) else None
    sid = sid if isinstance(sid, str) and sid else None
    ok = isinstance(stored, dict) and sid is not None and stored.get("status") == payload["status"] \
        and stored.get("metadata") == payload["metadata"] \
        and ("archival_mode" not in stored or stored["archival_mode"] == payload["archival_mode"])
    if ok and mode == "stamp":
        ok = stored.get("filters") == payload["filters"]
    elif ok:
        ok = stored.get("filters") is None          # a draft for send-draft carries no audience of its own
    if not ok:
        raise EchoMismatch(sid)
    return sid


def slug_differs(payload: dict, stored) -> bool:
    """render/slug-echo-unverified: True when the stored email carries a slug key whose value (null included) is not
    the one sent. Recorded as a count in the run's output, never a failure: the slug decides no audience."""
    return isinstance(stored, dict) and "slug" in stored and stored["slug"] != payload.get("slug")


def _call(sleep, fn, *args):
    """One provider call, obeying Retry-After on a rate limit: TRIES tries, then the run stops."""
    for attempt in range(1, TRIES + 1):
        try:
            return fn(*args)
        except RateLimited as exc:
            if attempt == TRIES:
                raise ProviderError("rate limited") from None
            wait = exc.retry_after if isinstance(exc.retry_after, (int, float)) else 1
            sleep(min(max(float(wait), 0.0), MAX_WAIT))


def plan_digest(plan: dict) -> str:
    """The day claim's identity (`metadata.note_plan`): sha256 over what subscribers get, and nothing else: the day,
    every edition's key and entry ids, and the signature map (which shape gets which edition). An edition key is
    itself sha256 over the day and its (entry id, list heading) rows (plan.edition_key).
    note-claim/recovery-green-no-send: it was over the whole note digest, subjects and bodies too, so a recovery run,
    which always collects and rebuilds the note (one moved href, one more record in the window), read as another
    plan and the editions the first run never reached went to nobody, green. Two plans with this digest give every
    shape the same edition, so a re-run that creates only the editions not created yet sends nobody two emails
    (the bodies of those editions are the newer build's). Two plans that select differently differ here
    (sender/claim-plan-identity): neither takes the other's created editions as its own."""
    canon = {"date": plan["date"], "signatures": plan["signatures"],
             "editions": sorted([e["key"], list(e["entry_ids"])] for e in plan["editions"])}
    return hashlib.sha256(json.dumps(canon, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                          .encode("ascii")).hexdigest()


def _claim(emails, plan: dict, digest: str, mode: str = "stamp") -> tuple[str, set, set]:
    """("free" | "ours" | "other", the edition keys this plan has created and are going or gone, the edition keys of
    ours whose email is in any other status) from the provider's emails. An email of the day is ours only when it
    carries this plan's claim digest (`digest`, plan_digest). In `stamp` mode a created edition counts as done only
    in a SENDING status (note-claim/draft-counts-done); in `ids` mode the draft is the claim (send-draft leaves it a
    draft on the fake, and a draft whose send failed must not be sent again), so every status counts as done."""
    if not isinstance(emails, list):
        raise ProviderError("email listing")
    done, held, state = set(), set(), "free"
    for em in emails:
        if not isinstance(em, dict) or "metadata" not in em:
            raise ProviderError("email listing")     # a row without metadata cannot say whether it claims the day
        meta = em["metadata"]
        if meta is None or meta == {}:
            continue
        if not isinstance(meta, dict):
            raise ProviderError("email listing")
        if meta.get("note_date") != plan["date"]:
            continue
        if meta.get("note_plan") != digest:
            return "other", set(), set()
        state = "ours"
        edition = meta.get("note_edition")
        if isinstance(edition, str) and edition.startswith(plan["date"] + "."):
            key = edition[len(plan["date"]) + 1:].split(".")[0]
            (done if mode != "stamp" or em.get("status") in SENDING else held).add(key)
    return state, done, held


# ------------------------------------------------------------------------------------------------ run
def describe(plan: dict, settings: Settings) -> list[str]:
    """What a live run would do, for the dry run. It names no subscriber: none has been read."""
    lines = [f"morning note {plan['date']}: dry run, no connection opened, nothing sent",
             f"sender enabled in config: {'yes' if settings.enabled else 'no'}; mode {settings.mode}; "
             f"canary only: {'yes' if settings.canary_only else 'no'}",
             f"plan: send {'true' if plan['send'] else 'false'} ({plan.get('reason', '')}); "
             f"{len(plan['editions'])} edition(s); {len(plan['signatures'])} subscriber shape(s) would get one"]
    lines += [f"edition {ed['key']}: {len(ed['entry_ids'])} entr{'y' if len(ed['entry_ids']) == 1 else 'ies'}; "
              f"subject: {ed['subject']}" for ed in plan["editions"]]
    return lines


def run(plan, settings: Settings, provider: Provider | None = None, live: bool = False,
        now: datetime | None = None, sleep=time_mod.sleep, out=print, canary_ids: frozenset | None = None,
        stamp_secret: bytes | None = None, clock=None) -> Outcome:
    """Deliver one plan. Returns the outcome; prints the dry run's description or one summary line of totals.
    `stamp_secret`: the HMAC key of the stamps (the provider's API key, passed by the adapter), needed in `stamp`
    mode. `clock`: a callable giving the current time (default: `now` when given, else the system clock)."""
    try:
        day = plan.get("date") if isinstance(plan, dict) else None
        if not (isinstance(day, str) and DATE_RE.fullmatch(day)) or expected_subject(settings, day) is None:
            raise PlanInvalid("date, or the config's site_name and text.subject")
        plan = check_plan(plan, settings.link_hosts, settings.link_urls,
                          subject=lambda s, n: subject_ok(settings, day, s, n))
    except PlanInvalid as exc:
        out(f"morning note: the plan file is not valid ({exc}); nothing sent")
        return Outcome(2, "bad-plan")
    day = plan["date"]

    slugs = {"other": 0}       # render/slug-echo-unverified: emails stored under another slug (or none) than sent

    def end(code: int, status: str, editions: int = 0, recipients: int = 0, why: str = "") -> Outcome:
        if slugs["other"]:      # a count only, never the slug that came back (it is provider text)
            out(f"note: {slugs['other']} email(s) came back with another slug than the one sent (or none); not a "
                f"failure, the slug decides no audience (docs/platform-facts.md, Unverified: slug echo)")
        out(f"morning note {day}: {status}{' (' + why + ')' if why else ''}; "
            f"emails created {editions}; recipients in total {recipients}")
        return Outcome(code, status, editions, recipients)

    if not live:
        for line in describe(plan, settings):
            out(line)
        return Outcome(0, "dry-run")
    if not settings.enabled:
        return end(0, "disabled", why="morning_note.sender.enabled is false")
    if not plan["send"]:
        return end(0, "no-send", why="the plan says send false")
    if provider is None:
        return end(2, "no-provider", why="no provider adapter was given")
    if plan["timezone"] != settings.timezone:
        return end(2, "bad-plan", why="the plan's time zone is not the site's")
    try:
        zone = ZoneInfo(settings.timezone)
    except (ZoneInfoNotFoundError, ValueError):     # an unknown name, or one that is not a plain zone key
        return end(2, "failed", why="site_timezone is not a known time zone")
    if clock is None:
        clock = (lambda: now) if now is not None else (lambda: datetime.now(timezone.utc))
    now = clock()
    if now.tzinfo is None:
        return end(2, "failed", why="the clock has no time zone")
    local = now.astimezone(zone)
    if local.date().isoformat() != day:     # F9: non-zero, so a re-run of an old note job is not a green no-op
        return end(2, "wrong-date", why="the plan is not for today; nothing sent")
    the_day = local.date()

    def at(hhmm: str) -> datetime:
        return datetime.combine(the_day, time(int(hhmm[:2]), int(hhmm[3:])), zone)

    if now > at(settings.latest_send):
        return end(MISSED_EXIT, "missed", why="now is past latest_send; a note is never sent late")
    if settings.canary_only and not canary_ids:
        return end(0, "no-canary", why=f"canary_only is true and {CANARY_ENV} names nobody")
    if settings.mode == "stamp" and not secret_ok(stamp_secret):
        return end(2, "no-secret", why=f"stamp mode needs the stamp secret (the provider key), at least {MIN_SECRET} bytes")
    sent = people = 0
    step = "email listing"

    def checked(payload: dict, stored, key: str) -> str:
        """The stored email's id once its echo matches; otherwise it is taken back to a draft (when an id came
        back) and the run fails at "email check" before the next edition. A failed take-back is named as such:
        that email may still be scheduled, so a person must look at it."""
        nonlocal step
        try:
            sid = _check_echo(settings.mode, payload, stored)
            slugs["other"] += slug_differs(payload, stored)
            return sid
        except EchoMismatch as exc:
            stuck = "email check failed and an email may still be scheduled"
            if exc.email_id is None:
                step = f"{stuck}: no email id came back, so it could not be taken back"
                raise
            step = f"{stuck}: taking it back to a draft failed"
            back = _call(sleep, provider.unschedule, exc.email_id, idempotency_key(day, key, "unschedule"))
            if not (isinstance(back, dict) and back.get("id") == exc.email_id and back.get("status") == "draft"):
                step = f"{stuck}: the provider did not confirm it is a draft"
                raise
            step = "email check (the email was taken back to a draft)"
            raise

    try:
        digest = plan_digest(plan)
        state, done, held_back = _claim(_call(sleep, provider.emails, (the_day - timedelta(days=1)).isoformat()),
                                        plan, digest, settings.mode)
        if state == "other":
            return end(CLAIMED_EXIT, "claimed", why="today's emails came from a plan that selects differently; "
                                                    "nothing more is sent today, so nobody gets two")
        # security/stamp-cleared-after-publish: once send_at has passed, this plan's emails of the day have gone out
        # and the provider's filter has been applied. A form post can overwrite a recipient's stamp after that, and
        # then nothing shows they were mailed, so a new edition (a shape that had no email yet) could mail them a
        # second time. With several armed runs a day, a run of the same plan after send_at creates nothing.
        if state == "ours" and settings.mode == "stamp" and clock() >= at(settings.send_at):
            return end(0, "published", why="the day's emails are already published")
        # an edition whose email is ours but not going (a draft taken back) is never created again: its readers hold
        # its stamp and get nothing; the run ends non-zero below (note-claim/draft-counts-done)
        created = done | held_back
        step = "subscriber listing"
        raw = _call(sleep, provider.subscribers)
        if not isinstance(raw, (list, tuple)):
            raise ProviderError("subscriber listing")
        held = held_stamps(raw)          # every row, before the type, dedupe and canary filters
        audience, seen = [], set()
        for r in (recipient(x, settings) for x in raw):
            if r is not None and r.id not in seen:      # a listing that repeats a row (paging overlap): once each
                seen.add(r.id)
                audience.append(r)
        del seen
        del raw
        if audience and not any(r.lists or r.district is not None or r.ward is not None for r in audience):
            return end(2, "no-tags", why="confirmed subscribers, and none carries a note- tag: the sign-up form's "
                                         "tags did not arrive")
        if settings.canary_only:
            audience = [r for r in audience if r.id in canary_ids]
        if len(audience) > settings.max_recipients:
            return end(2, "over-limit", why="more recipients than max_recipients")
        # The invariant "one stamp, one email a day" (architecture; audience/stamp-rerun-false-stray): whoever holds
        # the stamp of an edition already created today is in no audience this run, so is never re-stamped into
        # another edition; they get the email they hold, or nothing.
        expected = {stamp_value(day, ed["key"], stamp_secret): ed["key"] for ed in plan["editions"]} \
            if settings.mode == "stamp" else {}
        holds_created = {sid for sid, value in held if isinstance(value, str) and expected.get(value) in created}
        by_key: dict[str, list[Recipient]] = {}
        for r in audience:
            if r.id in holds_created:
                continue
            key = plan["signatures"].get(signature(r.lists, r.district, r.ward)) if r.lists else None
            if key is not None:
                by_key.setdefault(key, []).append(r)
        # max_editions bounds the emails a run creates: the editions that have a recipient (the plan holds every
        # edition any shape could get), counted before the first write
        if len(by_key) > settings.max_editions:
            return end(2, "over-limit", why="more editions with a recipient than max_editions")
        reread = {"asked": 0, "kept": 0}

        def stamp(r: Recipient, key: str, value: str) -> bool:
            """Re-read one subscriber just before the write (L2), then stamp them; False (no write) when their type
            or tags changed since the listing: they get nothing today."""
            nonlocal step
            step = "subscriber re-read"
            reread["asked"] += 1
            raw = _call(sleep, provider.subscriber, r.id)
            fresh = recipient(raw, settings)
            if fresh is None or fresh.id != r.id or not fresh.lists or \
                    signature(fresh.lists, fresh.district, fresh.ward) != signature(r.lists, r.district, r.ward):
                return False
            reread["kept"] += 1
            # sender/stamp-idem-replay: the key carries the stamp held now, so a replay after someone changed it (the
            # form can write metadata) is a new write, not the provider's remembered answer to an old one
            meta_now = raw.get("metadata") if isinstance(raw, dict) else None
            held_now = meta_now.get("note_edition") if isinstance(meta_now, dict) else None
            if isinstance(held_now, str) and expected.get(held_now) in created:
                return False        # took a created edition's stamp since the listing: keep it (the invariant)
            was = hashlib.sha256(repr(held_now).encode("utf-8")).hexdigest()[:16]
            step = "subscriber stamp"
            _call(sleep, provider.set_metadata, r.id, {"note_edition": value},
                  idempotency_key(day, key, f"stamp/{r.id}/{was}"))
            return True

        stamped_early = set()
        if settings.mode == "stamp":
            strays = _strays(held, by_key, expected, created)
            if strays is None:
                return end(2, "stray-stamp", why="a subscriber holds a stamp for today outside that edition's audience, "
                                                 "and no stamp of theirs is written over it; the provider's filter "
                                                 "would mail them")
            who = {m.id: m for to in by_key.values() for m in to}
            for sid, key in strays:     # their stamp of today is written over before any email is created
                if not stamp(who[sid], key, stamp_value(day, key, stamp_secret)):
                    return end(2, "stray-stamp", why="a subscriber holding a stamp for today outside that edition's "
                                                     "audience changed again before it could be written over")
                stamped_early.add(sid)
        # audience/none-due-skips-stray-check: the stray check above runs before this return in stamp mode, so a
        # stamp of today held outside its edition's audience is judged on a none-due day too (today, with no edition
        # to mail, _strays finds none: such a stamp reaches nothing; the order keeps it so if that rule changes).
        # receipt/sent-zero-false-failed: confirmed recipients, and no edition of this plan selects any of them (their
        # lists and seats have no new record today), with nothing of the plan created earlier today: a quiet day for
        # these readers, not a failure. Its own status (not "sent" with 0 emails, which the receipt calls FAILED).
        if audience and not by_key and not created:
            # receipt/none-due-masks-tag-loss: none-due only when someone carries a list tag. Seat tags alone select
            # no edition ever (an edition is a list), so a form that dropped the list tags would read NOTHING NEW
            # every day; it fails instead, under its own status (the seats arrived, unlike "no-tags").
            if not any(r.lists for r in audience):
                return end(2, "no-list-tags", why="confirmed recipients, and none carries a note- list tag (seat tags "
                                                  "only): the sign-up form's list tags did not arrive")
            return end(0, "none-due", why="no recipient's lists and seats select an edition of today's plan")
        del held
        send_at, latest = at(settings.send_at), at(settings.latest_send)
        for ed in sorted(plan["editions"], key=lambda e: e["key"]):
            key, to = ed["key"], by_key.get(ed["key"], [])
            if key in created or not to:
                continue        # already created by an earlier run of this plan, or nobody to mail: no email
            edition_id = stamp_value(day, key, stamp_secret) if settings.mode == "stamp" else f"{day}.{key}"
            meta = {"note_date": day, "note_edition": edition_id, "note_sha256": plan["note_sha256"], "note_plan": digest}
            # F4: a slug of our own per edition (Buttondown's EmailInput.slug, [a-zA-Z0-9_-]{1,100}). Left out, the
            # provider makes it from the subject, which editions share (and the topics subject repeats across days),
            # and refuses a second email "with the same identifiers" (EmailCreationErrorCode email_duplicate).
            payload = {"subject": ed["subject"], "body": ed["body"], "archival_mode": "disabled", "metadata": meta,
                       "slug": edition_slug(day, key)}
            if settings.mode == "stamp":
                # The T4.0 probe (2026-11-16) showed a metadata PATCH replaces the whole object, and the lists and
                # seats now live in tags, so the write is exactly {"note_edition": <stamp>}: any other key (one the
                # public form wrote, a forged note_edition, an old stamp) is dropped by it (sender/stamp-write-
                # replaces). Each subscriber is read again just before the write (L2): someone whose type or tags
                # changed since the listing is not stamped and gets nothing today.
                stamped = [r for r in to if r.id in stamped_early or stamp(r, key, meta["note_edition"])]
                if not stamped:
                    continue
                to = stamped
                # never "now": the stored email is checked (and taken back if wrong) before it can leave. Worked
                # out from the clock per edition, after the stamps, which can take minutes (L1).
                publish = max(send_at, clock() + PUBLISH_MARGIN)
                if publish > latest:
                    return end(2, "late", sent, people, why="this edition could not be scheduled a margin ahead "
                                                            "before latest_send; it and the rest are not sent")
                payload.update(status="scheduled", publish_date=publish.astimezone(zone).isoformat(timespec="seconds"),
                               filters=stamp_filter(day, key, stamp_secret))
                step = "email create"
                _check_audience("stamp", payload, day, key, stamp_secret)
                stored = _call(sleep, provider.create_email, payload, idempotency_key(day, key, "email"))
                step = "email check"
                checked(payload, stored, key)
            else:
                # sender/ids-no-invariant: this branch relies on two provider facts: a draft has no audience of its
                # own (stored with no filter), and send_draft delivers it to exactly the listed subscriber ids. On
                # Buttondown neither holds (T4.0 probe 2026-11-16, docs/platform-facts.md: send-draft mails only a
                # "[PREVIEW]" to the account owner and the draft stays a draft; a draft comes back with an empty
                # filters object). So `mode: ids` is not usable with Buttondown: config/site.yml keeps `stamp`, and
                # ids may be switched on only for a provider whose probe shows both facts.
                # Never twice before never missed: a run that dies between the draft and its send leaves the
                # edition claimed (the draft carries the metadata), so a re-run does not send it again. That
                # edition is then not mailed today; its records are on the site and the feeds.
                # sender/never-late/ids-no-recheck: `ids` sends at once, so the clock is read again before each
                # write; past latest_send the rest of the day is not sent (a draft already made stays a draft).
                if clock() > latest:
                    return end(2, "late", sent, people, why="past latest_send before this edition's draft; it and "
                                                            "the rest are not sent")
                payload.update(status="draft")
                step = "email create"
                _check_audience("ids", payload, day, key, None)
                stored = _call(sleep, provider.create_email, payload, idempotency_key(day, key, "email"))
                step = "email check"
                email_id = checked(payload, stored, key)
                if clock() > latest:
                    return end(2, "late", sent, people, why="past latest_send before this edition's send; its draft "
                                                            "is not sent, nor the rest")
                step = "draft send"
                _call(sleep, provider.send_draft, email_id, [r.id for r in to], idempotency_key(day, key, "send"))
            sent += 1
            people += len(to)
        # sender-silent-zero/reread-mismatch: recipients were due, and the one-subscriber read of every one of them
        # disagreed with the listing (no tags in it, a 404): a provider shape problem, not people changing their
        # picks, and a green run would hide it, as "no-tags" does for the listing
        if reread["asked"] and not reread["kept"]:
            return end(2, "reread-mismatch", sent, people,
                       why="recipients were due, and the re-read of every one of them did not match the listing "
                           "(its tags missing, or not found)")
        if held_back:
            return end(2, "held", sent, people, why="an email of today carrying this plan's claim is not scheduled or "
                                                     "sent (taken back to a draft?); it is not created again, so its "
                                                     "readers get nothing today: a person must look at it")
    except PlanInvalid:
        return end(2, "bad-plan", sent, people, why="an edition's stamp")
    except Exception:       # noqa: BLE001  a provider's error text may carry personal data: only the step is named
        return end(1, "failed", sent, people, why=f"the provider call failed at: {step}")
    return end(0, "sent", sent, people)
