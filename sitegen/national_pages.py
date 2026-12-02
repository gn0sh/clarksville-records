"""Daylight Digest, the page builder (docs/architecture/daylight-national.md 1a, 3.4, 3.5, 4.0, 4.3, 6, 7a, 11; task
B4): with config/site.yml `national.enabled: true` the build writes, under `digest/`,

- `index.html`      the entry page: the address card, the embedded page directory (`#digest-pagedir`, 3.4), the
                    lookup's fixed words (`#digest-strings`) and settings (`#digest-config`, with the two outside
                    links of config/national/links.yml), and the empty mount points the page wiring (task F2)
                    draws into. Its own CSP (section 6): script-src 'self', frame-src 'self', the email service in
                    form-action and connect-src, the counter's origin while analytics is on.
- `covered.html`    What we cover: covered and can't-cover governments by state, then name. Static, no script.
- `requested.html`  the request-confirmed page. Static.
- `how.html`        How Daylight Digest works: what the page keeps on a device, what the request and the count send.
                    Static; its page-visits paragraph prints only while the visit counter is on.
- `geo-frame.html`  the Census frame, exactly `national.geo_frame_html()` (its own meta CSP, 4.0).
- `<st>/<body id>.html` and `.json` per covered government: the coming-up page, printed from the JSON only (consumer 3
                    of section 11), and its `daylight-upcoming/1` feed (3.5), checked against the schema again here.

and `apply_site_fragments` adds the three fixed fragments to the pages that already exist (7a): the Menu group
"Daylight Digest" in the footer list of every page, the one front-page line under the address card, and on the Method
page the one sentence about what this site keeps in your browser, which names the digest pages' three keys and links
how.html (design 9a, AC9.3; QA national/method-page-claims). Nothing else
in an existing page changes; with the switch off this module is not called and the build is byte-identical.

Every digest page but the frame also links `static/digest.css` (design 0a), the digest pages' own stylesheet: no
other page links it, and like the two digest scripts it is copied into the build only while the switch is on.

Every fixed word on a digest page comes from config/national/page-labels.yml (or labels.yml's card labels); every
other word is source text from the directory or a feed (AC4.5, AC4.8). Labels mark their one link as `[text]` and
their data as `{name}`; `label_html` escapes both.

Invariant `national-isolation` (architecture 12): a national input (national-data bytes, the Clarksville files as the
adapter reads them) never stops the build. `run` has three phases:
- the load phase (`load_phase`): every load and config cross-check, from reviewed files alone. Its NationalBuildError
  is the only national exception sitegen/build.py turns into BuildError.
- tier 1, per government (`build_feeds`, then `build_national`'s per-government step): the copy step or the adapter,
  bind, schema, the date and instant checks, `meeting_view` and the page and JSON text run inside one `try`; any
  exception gives that government `stale_feed(entry)`, a fixed state word (DEGRADED_STATES) and one `::warning::`
  line (id, word, exception type name).
- tier 2, the whole data phase: anything else that raises after the load phase clears `digest/`, prints one
  `::error::` line (type name only) and builds the data phase again with no national root and no Clarksville inputs
  (every covered entry stale, state `missing`); the run is then DEGRADED. A raise in that rebuild stops the build.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import yaml
from markupsafe import Markup, escape

from tools.national import counting       # FLOOR and the requests.json reader (13.6; stdlib only)

from . import config, localdates, morning_page, views
from . import national as nat
from . import national_clarksville as ncl
from . import national_copy as ncopy
from .national_guards import BAD_TEXT_RE, BindCounts, GuardCounts, allowed_url, bind_feed, link_or_official
from .views import CSP_BASE

FOLDER = "digest"
PAGE_LABELS_PATH = nat.NATIONAL_DIR / "page-labels.yml"
PAGE_LABELS_SCHEMA = "daylight-pagelabels/1"

INDEX = f"{FOLDER}/index.html"
COVERED = f"{FOLDER}/covered.html"
REQUESTED = f"{FOLDER}/requested.html"
HOW = f"{FOLDER}/how.html"
FRAME = nat.GEO_FRAME_PAGE                         # digest/geo-frame.html
# site/static files only the digest pages use: copied into the build only while the switch is on (7a (d))
STATIC_ONLY = ("national.js", "us-count.js", "digest.css")
# The outside links the lookup's script prints (design section 3, "Outside links"): settings, never label text.
LINKS_PATH = nat.NATIONAL_DIR / "links.yml"
LINKS_SCHEMA = "daylight-links/1"
LINK_KEYS = ("election_url", "census_url")


# Page label keys: a group and a name, or a state's USPS code, or a time zone name.
PAGE_LABEL_KEY_RE = re.compile(
    r"^((digest|menu|front|method|crumb|index|lookup|form|count|share|covered|requested|how|body)\.[a-z0-9][a-z0-9-]*"
    r"|state\.[A-Z]{2}|tz\.[A-Za-z_]+(/[A-Za-z_+-]+){0,2})$")
SCRIPT_GROUPS = ("lookup.", "form.", "count.", "share.")   # embedded in digest/index.html for national.js (F2)
# A Most requested row's status word (architecture 13.6): the lookup card's own words
STATUS_LABELS = {"covered": "lookup.status-covered", "cant-cover": "lookup.status-cant",
                 "not-covered-yet": "lookup.status-not-yet"}
# Topic labels on a coming-up page (AC4.7; spec: "in M1 the morning note's lists"). Each pair is a morning note list
# (morning.LIST_KEYS) and the item type of config/site.yml `item_types` that decides it from an item's verbatim number
# and text (views.item_types: the one published word list, About page "How item types are decided", the same for
# every body; no AI). `budget` is the note's own rule (sitegen/morning.py); the note's zoning list goes by RPC case
# number, so on a page of verbatim items `zoning` is the word rule `rezoning`. `seats` is not a topic and `contracts`
# has no item word rule (the note's contracts are solicitations), so neither labels an item in M1. The label text is
# page label `body.topic-<list>` (AC4.8).
TOPICS = (("zoning", "rezoning"), ("budget", "budget"))
# The keys the templates and this module read (the script groups are F2's and are checked by F2's tests).
REQUIRED_PAGE_LABELS = (
    "digest.place", "menu.group", "menu.find", "menu.covered", "front.line", "method.keys", "crumb.home", "crumb.covered",
    "index.title", "index.h1", "index.lede", "index.who", "index.cover-link", "index.input-label",
    "index.placeholder", "index.find", "index.privacy", "index.privacy-detail", "index.toggle-summary",
    "index.toggle-body", "index.census-notice", "index.noscript",
    # digest-warmth (docs/design/digest-warmth.md sections 3 to 5): the warm entry page and the folded-form row
    "index.eyebrow", "index.h1-2", "index.steps-h", *(f"index.step-{n}{h}" for n in (1, 2, 3) for h in ("-h", "")),
    "index.why-h", "index.why-1", "index.why-2", "lookup.looked-up", "lookup.another",
    "covered.title", "covered.h1", "covered.count", "covered.count-one", "covered.how", "covered.lookup",
    "covered.h-covered", "covered.h-cant", "covered.row-link", "covered.checked", "covered.official",
    "covered.empty-cant", "covered.closing",
    # US13 (design addendum A2): Most requested and Added because you asked; the rows' status words are the lookup's
    "covered.h-most", "covered.most-what", "covered.most-note", "covered.most-asof", "covered.most-row-count",
    "covered.most-none-file", "covered.most-none", "covered.h-added", "covered.added-what", "covered.added-opened",
    "covered.added-none", "lookup.status-covered", "lookup.status-not-yet", "lookup.status-cant",
    "requested.title", "requested.h1", "requested.body", "requested.cant", "requested.back",
    "index.how-link", "covered.how-link",
    "how.title", "how.h1", "how.address", "how.device-intro", "how.key-list", "how.key-requested",
    "how.key-counted", "how.device-after", "how.requests", "how.requests-2", "how.requests-3", "how.count",
    "how.count-2", "how.visits", "how.back",
    "body.title", "body.eyebrow", "body.coming-up", "body.official-record", "body.newest", "body.no-records",
    "body.no-time", "body.tz", "body.as-posted", "body.agenda", "body.agenda-for",
    "body.not-posted", "body.incomplete", "body.withheld", "body.cut", "body.item-page", "body.no-meetings",
    "body.full", "body.morning", "body.topic-sr", "body.topic-note",
    "body.next", "body.later-h", "body.more", "body.no-time-all", "body.going-h", "body.going",
    # digest titles, Proposal A: the page-top summary and each meeting's "On this agenda" line (agenda_counts)
    "body.summary", "body.on-agenda", "body.on-topic",
    *(f"body.{k}{one}" for k in ("summary-meetings", "on-more", "on-items") for one in ("", "-one")),
    *(f"body.topic-{k}" for k, _type in TOPICS))

LINK_RE = re.compile(r"\[([^\[\]]+)\]")
FIELD_RE = re.compile(r"\{([a-z]+)\}")
# The data-triggered labels and the one field each must hold (check_load): filled only once counts (13.6) or an
# opened month exist, so their shape is checked at load rather than first on a build with data.
LABEL_FIELDS = {"covered.most-asof": "date", "covered.added-opened": "month", "covered.most-row-count": "n"}

# The three fragments added to existing pages (7a (b), (c); design 9a): fixed text but for the page's own `root` prefix.
MENU_ANCHOR = "    </ul>\n  </nav>\n</footer>"
# data-root: a run of "../", or "/" on the 404 page (served for any address, so its links start at the site root)
MENU_ROOT_RE = re.compile(r'<nav id="site-nav" class="site-nav" aria-label="All pages" data-root="((?:\.\./)*|/)"')
FRONT_PAGE = "index.html"
NOTE_INVITE_RE = re.compile(r'\s*<section class="note-invite".*?</section>', re.S)
FRONT_START = '<section class="find" aria-labelledby="find-h">'
SECTION_TAG_RE = re.compile(r"<section\b|</section>")
METHOD_PAGE = "method.html"
# The Method page's sentence that is true only with the switch off (site/templates/method.html.j2); the switch on
# puts method_fragment in its place.
METHOD_SENTENCE = "These two keys are all this site keeps in your browser."


class NationalBuildError(ValueError):
    """The national pages cannot be built as the contract says: the build stops. Raised for reviewed files only (the
    load phase, or the tier-2 rebuild that reads nothing else; architecture 12)."""


# --- state words (architecture 12; fixed: the run log, the build result and the annotations print only these) ------

OFF, BUILT, DEGRADED = "off", "built", "degraded"            # the national step as a whole (build result `national`)
# one government: BUILT (the adapter's feed) or ncopy.COPIED / ncopy.MISSING, else one of DEGRADED_STATES
ADAPTER_ERROR, RENDER_ERROR = "adapter-error", "render-error"
DEGRADED_STATES = (ncopy.WITHHELD_ITEMS, ncopy.BAD_DATE, ncopy.BAD_INSTANT, ncopy.BAD_FILE, ADAPTER_ERROR,
                   RENDER_ERROR)
WARNING = "::warning::National pages: "
ERROR = "::error::National pages: "

# S2b ruling 5 (architecture 6 "Observability", 12.2 D-ISO-9): the daily run opens a fixed-title issue when more than
# this share of the covered collected governments is `stale` in the page directory (3.4: no good check in
# STALE_AFTER). A daylight-platform government is never marked stale (M1 records no check run), so it is not counted:
# counting it would only dilute an outage. No national root or a timed-out lookup makes every collected page stale
# (code review nit 4, national-observability/no-root-silent), which this catches.
STALE_ALARM_PERCENT = 20


def stale_alarm(covered: int, stale: int) -> bool:
    """True when more than STALE_ALARM_PERCENT of `covered` collected governments are stale (whole numbers only)."""
    return covered > 0 and stale * 100 > covered * STALE_ALARM_PERCENT


def stale_report(covered: int = 0, stale_ids=()) -> dict:
    """The build result's and run log's `national_stale` (D-ISO-9 reads it): counts, the alarm and the stale ids."""
    ids = sorted(stale_ids)
    return {"covered": covered, "stale": len(ids), "alarm": stale_alarm(covered, len(ids)), "ids": ids}


def _warn(gov: Mapping, state: str, exc: BaseException) -> None:
    """The one annotation of a tier-1 degrade: the id, the fixed word and the exception's type name, never its text."""
    print(f"{WARNING}{ncopy.safe_gov(gov)}: {state} ({type(exc).__name__})", flush=True)


# --- the switch -----------------------------------------------------------------------------------------------------

def enabled(cfg: Mapping | None = None) -> bool:
    """config/site.yml `national: {enabled: true|false}` (and the optional `share_url`, below). Absent: off. Anything
    but a true/false `enabled` (or another key) stops the build, so a typo never turns the pages on or off silently."""
    cfg = config.SITE if cfg is None else cfg
    block = cfg.get("national")
    if block is None:
        return False
    if not isinstance(block, dict) or "enabled" not in block or not set(block) <= {"enabled", "share_url"} \
            or not isinstance(block["enabled"], bool):
        raise NationalBuildError("config/site.yml national: must be {enabled: true} or {enabled: false}"
                                 " (and optionally share_url)")
    return block["enabled"]


def static_ignore(on: bool):
    """The `ignore` for the build's copy of site/static: the digest-only scripts and stylesheet stay out while the
    switch is off."""
    def ignore(_dir, names):
        return [] if on else [n for n in names if n in STATIC_ONLY]
    return ignore


# --- page labels ------------------------------------------------------------------------------------------------------

def load_page_labels(path: Path = PAGE_LABELS_PATH) -> dict[str, str]:
    """page-labels.yml -> {key: text}; refuses an unknown key form, empty text, control or bidi characters, more than
    one link mark or unbalanced brackets, or a missing required key. Field names are not checked here: check_load
    checks the data-triggered labels' fields (LABEL_FIELDS), and any other label's unfilled field stops the build
    where it is rendered (_fill)."""
    path = Path(path)
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise NationalBuildError(f"{path}: cannot read: {e}") from e
    if not isinstance(doc, dict) or doc.get("schema") != PAGE_LABELS_SCHEMA or set(doc) - {"schema", "labels"}:
        raise NationalBuildError(f"{path}: must be {{schema: {PAGE_LABELS_SCHEMA}, labels: {{...}}}}")
    labels = doc.get("labels")
    if not isinstance(labels, dict) or not labels:
        raise NationalBuildError(f"{path}: labels: must be a mapping of label keys to text")
    out = {}
    for k, v in labels.items():
        if not isinstance(k, str) or not PAGE_LABEL_KEY_RE.fullmatch(k):
            raise NationalBuildError(f"{path}: labels: {k}: bad label key")
        if not isinstance(v, str) or not v.strip() or len(v) > 600 or BAD_TEXT_RE.search(v):
            raise NationalBuildError(f"{path}: labels: {k}: must be text of at most 600 characters with no control "
                                     "or bidi characters")
        if len(LINK_RE.findall(v)) > 1 or v.count("[") != v.count("]"):
            raise NationalBuildError(f"{path}: labels: {k}: at most one [link] mark")
        out[k] = v
    missing = [k for k in REQUIRED_PAGE_LABELS if k not in out]
    if missing:
        raise NationalBuildError(f"{path}: labels: {missing[0]}: missing")
    return out


# --- outside links ----------------------------------------------------------------------------------------------------

def load_links(path: Path = LINKS_PATH) -> dict[str, str | None]:
    """links.yml -> {election_url, census_url}, each an https URL or None. A key left out is None, and the script
    then leaves that line out whole; an unknown key, or a value that is not a plain https URL (national_guards.
    allowed_url: no user name, password or odd port), stops the build, so a typo never drops a line silently."""
    path = Path(path)
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise NationalBuildError(f"{path}: cannot read: {e}") from e
    if not isinstance(doc, dict) or doc.get("schema") != LINKS_SCHEMA or set(doc) - {"schema", "links"}:
        raise NationalBuildError(f"{path}: must be {{schema: {LINKS_SCHEMA}, links: {{...}}}}")
    links = doc.get("links")
    if not isinstance(links, dict) or set(links) - set(LINK_KEYS):
        raise NationalBuildError(f"{path}: links: must be a mapping with only the keys {', '.join(LINK_KEYS)}")
    out: dict[str, str | None] = {}
    for k in LINK_KEYS:
        v = links.get(k)
        if v is not None and not allowed_url(v):
            raise NationalBuildError(f"{path}: links: {k}: must be an https URL")
        out[k] = v
    return out


# The share button's address (architecture 13.5, 13.9): only these hosts, and only an address the script's own
# SHARE_RE (site/static/national.js) accepts: lowercase host, a folder path of [a-z0-9-] parts, no query or fragment.
SHARE_HOSTS = frozenset({"daylight.gnoshcodes.com", "daylightdigest.org"})
SHARE_RE = re.compile(r"https://[a-z0-9.-]+/([a-z0-9-]+/)*")


def share_url(site: Mapping | None = None) -> str | None:
    """The address the card's "Tell your neighbors" button shares: config/site.yml `national.share_url` of `site` (the
    site config; default config.SITE), e.g. https://daylight.gnoshcodes.com/digest/ now and https://daylightdigest.org/
    once its forwarding passes the 13.9 checks (task O-US13). None when the key is left out (the script then draws no
    share button). A value that is not an https address on SHARE_HOSTS of SHARE_RE's shape (lowercase host, a folder
    path of [a-z0-9-] parts ending in "/", no user, port, query or fragment: every address the build embeds is one
    national.js accepts) stops the build, so a typo never drops or redirects the button silently. Built from config,
    never from the page's own location, so nothing a reader's address bar holds can ride along."""
    block = (site if site is not None else config.SITE).get("national")
    if not isinstance(block, dict) or "share_url" not in block:
        return None
    url = block["share_url"]
    ok = isinstance(url, str) and SHARE_RE.fullmatch(url) and allowed_url(url) == url
    if ok:
        u = urlsplit(url)
        ok = u.hostname in SHARE_HOSTS and u.port is None and u.netloc == u.hostname
    if not ok:
        raise NationalBuildError("config/site.yml national.share_url: must be an https address on "
                                 + " or ".join(sorted(SHARE_HOSTS)) + " ending in \"/\", with no query or fragment")
    return url


def _fill(text: str, values: Mapping[str, object]) -> str:
    def one(m):
        if m.group(1) not in values:
            raise NationalBuildError(f"label {text!r}: no value for {{{m.group(1)}}}")
        return str(values[m.group(1)])
    return FIELD_RE.sub(one, text)


def label_text(text: str, **values) -> str:
    """A label as plain text: its link mark dropped, its fields filled (for titles and for tests)."""
    return _fill(LINK_RE.sub(lambda m: m.group(1), text), values)


def label_html(text: str, href: str | None = None, *, ext: bool = False, sr: str = "", **values) -> Markup:
    """A label as HTML: fields filled with escaped values, the `[text]` mark a link to `href` (outbound links get
    rel="noopener noreferrer"), `sr` an escaped screen-reader-only tail inside the link. A label with a link mark and
    no `href` prints its text plain."""
    m = LINK_RE.search(text)
    if m is None:
        return escape(_fill(text, values))
    before, inner, after = text[:m.start()], m.group(1), text[m.end():]
    if not href:                    # no link to give: the words, never href=""
        return escape(_fill(before + inner + after, values))
    rel = ' rel="noopener noreferrer"' if ext else ""
    tail = Markup('<span class="sr-only">{}</span>').format(sr) if sr else ""
    link = Markup('<a href="{}"{}>{}{}</a>').format(href, Markup(rel), _fill(inner, values), tail)
    return escape(_fill(before, values)) + link + escape(_fill(after, values))


# --- the three fragments on existing pages (7a) --------------------------------------------------------------------------

def menu_fragment(root: str, labels: Mapping[str, str]) -> str:
    """The Menu group, inserted as the last entry of the footer list that static/nav.js copies into the drawer.
    `root`: the page's prefix, a run of '../', or '/' on the 404 page (its links start at the site root)."""
    if root != "/" and not nat.ROOT_RE.fullmatch(root):
        raise NationalBuildError(f"root must be a run of '../' or '/', not {root!r}")
    g = escape(labels["menu.group"])
    return (f'      <li><span class="nav-group">{g}</span>\n'
            f'        <ul class="nav-years" aria-label="{g}">\n'
            f'          <li><a href="{root}{INDEX}">{escape(labels["menu.find"])}</a></li>\n'
            f'          <li><a href="{root}{COVERED}">{escape(labels["menu.covered"])}</a></li>\n'
            f'        </ul>\n'
            f'      </li>\n')


def front_fragment(labels: Mapping[str, str]) -> str:
    """The front page's one line, right after its address card (the `find` section)."""
    return f'\n  <p class="digest-line"><a href="{INDEX}">{escape(labels["front.line"])}</a></p>'


def method_fragment(labels: Mapping[str, str]) -> str:
    """The Method page's sentence with the switch on (design 9a): the two Clarksville keys, plus the digest pages'
    three, linked to how.html (the Method page sits at the site root)."""
    return str(label_html(labels["method.keys"], HOW))


def _with_method_line(html: str, labels) -> str:
    if html.count(METHOD_SENTENCE) != 1:
        raise NationalBuildError(f"{METHOD_PAGE}: no single sentence {METHOD_SENTENCE!r}")
    return html.replace(METHOD_SENTENCE, method_fragment(labels), 1)


def _with_menu(rel: str, html: str, labels) -> str:
    m = MENU_ROOT_RE.search(html)
    if m is None:
        return html                         # not a page of base.html.j2 (the geo frame): no footer list
    if html.count(MENU_ANCHOR) != 1 or len(MENU_ROOT_RE.findall(html)) != 1:
        raise NationalBuildError(f"{rel}: the footer list's end is not where base.html.j2 puts it")
    return html.replace(MENU_ANCHOR, menu_fragment(m.group(1), labels) + MENU_ANCHOR, 1)


def _with_front_line(html: str, labels) -> str:
    start = html.find(FRONT_START)
    if start < 0 or html.count(FRONT_START) != 1:
        raise NationalBuildError(f"{FRONT_PAGE}: no single address card ({FRONT_START})")
    depth = 0
    for m in SECTION_TAG_RE.finditer(html, start):
        depth += 1 if m.group(0) == "<section" else -1
        if depth == 0:
            end = m.end()
            invite = NOTE_INVITE_RE.match(html, end)    # the morning-note card comes first, so the page reads as it looks
            if invite:
                end = invite.end()
            return html[:end] + front_fragment(labels) + html[end:]
    raise NationalBuildError(f"{FRONT_PAGE}: the address card is not closed")


def fragment_bytes(rel: str, labels: Mapping[str, str]) -> int:
    """How many bytes apply_site_fragments adds to the page of base.html.j2 at `rel` (the Menu group; on the front
    page also its line, on the Method page the longer sentence). The build sizes its page parts with this added, so a
    part stays under config.PAGE_BYTES once the fragments are in (digest-switch/page-weight)."""
    root = "/" if rel == "404.html" else "../" * rel.count("/")
    n = len(menu_fragment(root, labels).encode("utf-8"))
    if rel == FRONT_PAGE:
        n += len(front_fragment(labels).encode("utf-8"))
    elif rel == METHOD_PAGE:
        n += len(method_fragment(labels).encode("utf-8")) - len(METHOD_SENTENCE.encode("utf-8"))
    return n


def apply_site_fragments(pages: Mapping[str, str], labels: Mapping[str, str]) -> dict[str, str]:
    """{site path: html} -> the same pages with the Menu group in every page's footer list and, on the front page,
    the one line under the address card, and on the Method page its browser-keys sentence. Pure; each fragment is
    fixed text and is added exactly once."""
    out = {}
    for rel, html in pages.items():
        html = _with_menu(rel, html, labels)
        if rel == FRONT_PAGE:
            html = _with_front_line(html, labels)
        elif rel == METHOD_PAGE:
            html = _with_method_line(html, labels)
        out[rel] = html
    return out


def apply_to_tree(out: Path, labels: Mapping[str, str]) -> int:
    """apply_site_fragments on every .html file under `out` (data/ excluded); returns how many files changed."""
    out = Path(out)
    changed = 0
    for p in sorted(out.rglob("*.html")):
        rel = p.relative_to(out).as_posix()
        if rel.split("/", 1)[0] == "data":
            continue
        html = p.read_text(encoding="utf-8")
        new = apply_site_fragments({rel: html}, labels)[rel]
        if new != html:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return changed


# --- CSP (section 6) --------------------------------------------------------------------------------------------------

# frame-src 'self' (from CSP_BASE) is what guards the typed address: the page sends it by postMessage only to the geo
# frame it opens, and frame-src keeps that frame our own digest/geo-frame.html. It must never widen (no Census or other
# origin here). national.js mount() also refuses to run when the page itself is framed (framed-parent).
def index_csp(counter: str | None, form_origin: str | None) -> str:
    """digest/index.html: script-src 'self' (the Census only in the frame's own CSP), frame-src 'self', the email
    service in form-action (beside 'self', which the Menu's search form needs) and connect-src, and the counter's
    origin in connect-src while analytics is on. The rest is the site's base policy."""
    connect = " ".join(o for o in (form_origin, counter) if o) or "'none'"
    rest = []
    for d in CSP_BASE[1:]:
        if d == "connect-src 'none'":
            d = f"connect-src {connect}"
        elif d == "form-action 'self'" and form_origin:
            d = f"form-action 'self' {form_origin}"
        rest.append(d)
    return "; ".join([CSP_BASE[0], "script-src 'self'", *rest])


# --- feeds -----------------------------------------------------------------------------------------------------------

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def newest_record_at(sources) -> datetime:
    """The newest record we hold for a feed (national-freshness/checked-at-is-first-fetch): the latest first fetch
    among its source records, the recorded instant when the manifests have it (localdates.instant), else noon UTC of
    the stored UTC day (so the site_timezone day printed is the stored day, as other pages print it). This is when the
    newest document was first collected, not when the source was last checked: M1 records no check run, so nothing
    here or on the page claims one (a true check time comes from the M2 collector's run stamp, task C3). No fetch day
    at all: EPOCH, which the page reads as "no records yet" (never a made-up date)."""
    best = EPOCH
    for s in sources or ():
        day = s.get("fetched_at") if isinstance(s, dict) else None
        if not isinstance(day, str) or len(day) < 10:
            continue
        when = localdates.instant(s.get("url"), s.get("sha256"), day)
        if when is None:
            try:
                when = datetime.combine(date.fromisoformat(day[:10]), time(12), tzinfo=timezone.utc)
            except ValueError:
                continue
        best = max(best, when)
    return best


def council_inputs(councils, fixture: bool) -> dict[str, tuple[dict, list]]:
    """{council.yml body_key: (facts, listing)} for the adapter, from the build's CouncilIndex list. A fixture build
    builds no council and reads no real council data: each configured council then has no facts and no listing (its
    page says no meetings are posted and that it could not check), never the real files beside fixture facts.

    A listing that cannot be read (not JSON, not UTF-8) is carried as its exception in place of the rows, and is
    raised in that council's own tier-1 step (`build_feeds`: its entry is ADAPTER_ERROR), so one bad file degrades one
    government, not the whole digest (architecture 12.3 #7)."""
    out = {}
    for c in councils:
        if c.cfg.get("body_key"):
            try:
                listing = ncl.load_listing(c.cfg)
            except Exception as exc:                # Clarksville data as the national step reads it (12, input 2)
                listing = exc
            out[c.cfg["body_key"]] = (c.facts, listing)
    if fixture:
        for cfg in config.COUNCILS:
            if cfg.get("body_key"):
                out.setdefault(cfg["body_key"], ({}, []))
    return out


def _adapter_feed(gov: dict, councils: Mapping[str, tuple[dict, list]], county_agendas: dict | None, today: date,
                  counts: dict[str, GuardCounts] | None) -> dict:
    """One covered daylight entry's feed from the Clarksville adapter (raises on anything; tier 1 catches it)."""
    key = (gov.get("daylight") or {}).get("body")
    inputs = councils.get(key)
    if inputs is not None and isinstance(inputs[1], BaseException):
        raise inputs[1]                                 # its listing could not be read (council_inputs)
    if key == ncl.COUNTY_BODY_KEY:
        at = newest_record_at((county_agendas or {}).get("sources"))
    else:
        at = newest_record_at(((inputs or ({}, []))[0] or {}).get("sources"))
    one = nat.Directory(govs=(gov,), alias={})
    feed = ncl.clarksville_feeds(one, councils, county_agendas, today, checked_at=at, counts=counts).get(gov["gov"])
    if feed is None:                                    # a code assert: the load phase checked every route
        raise NationalBuildError(f"{gov['gov']}: covered, but no feed is built for it")
    feed["last_ok_at"] = None           # schema: instant or null; no check time is recorded in M1
    return feed


def build_feeds(directory: nat.Directory, councils: Mapping[str, tuple[dict, list]], county_agendas: dict | None,
                today: date, counts: dict[str, GuardCounts] | None = None, *, national_root: Path | None = None,
                copy_counts: dict[str, ncopy.CopyCounts] | None = None, states: dict[str, str] | None = None,
                built_at: datetime | None = None) -> dict[str, dict]:
    """{body id: feed} for every covered entry, each with its own `checked_at` (the newest record, see
    newest_record_at) and `last_ok_at` null (M1 records no successful check run): the council's from its facts file's
    sources, the county's from the agendas file's sources (newest_record_at). `councils`: council_inputs(). The adapter
    (national_clarksville.clarksville_feeds) is called once per entry so each gets its own instant. A covered entry
    on a collected platform (Legistar) gets its feed from the D2 copy step (`national_copy.copy_feed`) under
    `national_root`, the attested national-data's `data/national` (None: none, every such page stale), checked against
    `built_at` (the build's instant); `copy_counts` receives what it did.

    Tier 1 (architecture 12): each entry's feed is made inside its own `try`. Any exception gives that entry
    `stale_feed(entry)`, state ADAPTER_ERROR (the copy step or the adapter raised) and one `::warning::` line;
    nothing raises out. `states` receives each covered entry's state word (BUILT, or the copy step's word)."""
    feeds: dict[str, dict] = {}
    states = states if states is not None else {}
    for gov in directory.govs:
        if gov["status"] != "covered":
            continue
        gid = gov["gov"]
        if gov.get("platform") in ncopy.COLLECTED:
            one_counts = ncopy.CopyCounts()
            try:
                feeds[gid] = ncopy.copy_feed(national_root, gov, one_counts, built_at=built_at)
                states[gid] = one_counts.state
            except Exception as exc:        # CopyError is a load-phase check (check_entry): here, a code fault
                _warn(gov, ADAPTER_ERROR, exc)
                feeds[gid], states[gid] = ncopy.stale_feed(gov), ADAPTER_ERROR
                one_counts.state = ADAPTER_ERROR
            if copy_counts is not None:
                copy_counts[gid] = one_counts
            continue
        try:
            feeds[gid] = _adapter_feed(gov, councils, county_agendas, today, counts)
            states[gid] = BUILT
        except Exception as exc:            # Clarksville data the national schema refuses (12.1 row 14, N4)
            _warn(gov, ADAPTER_ERROR, exc)
            feeds[gid], states[gid] = ncopy.stale_feed(gov), ADAPTER_ERROR
    return feeds


def feed_json(feed: dict) -> str:
    """The published JSON text of a feed, checked against the schema once more (no extra key, section 11)."""
    errors = ncl.feed_errors(feed)
    if errors:
        raise NationalBuildError(f"{feed.get('body', {}).get('id')}: feed does not match {ncl.UPCOMING_SCHEMA}:\n"
                                 + "\n".join(errors))
    return json.dumps(feed, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


# --- dates ------------------------------------------------------------------------------------------------------------

def build_instant(built_day: date, now: datetime | None = None) -> datetime:
    """The build's instant: now, unless the build is fixed to another day (RECORDS_TODAY, a test): then noon of that
    day in the site's zone, so a rebuild of a past day reads the same."""
    tz = ZoneInfo(config.SITE["site_timezone"])
    now = now or datetime.now(timezone.utc)
    if now.astimezone(tz).date() == built_day:
        return now
    return datetime.combine(built_day, time(12), tzinfo=tz)


# The site_timezone day of a feed's newest record (`checked_at`, see newest_record_at), or None for no record. It lives
# in national_copy (the copy step's B-ISO-13 check reads it), so neither module imports the other at call time.
newest_day = ncopy.newest_day


def long_day(iso: str) -> str:
    """"2026-12-14" -> "Monday, December 14, 2026" (the meeting heading: weekday first, design section 5)."""
    d = date.fromisoformat(iso)
    return f"{d.strftime('%A')}, {localdates.words(iso)}"


# --- the pages --------------------------------------------------------------------------------------------------------

def _host(url: str | None) -> str:
    return urlsplit(url).hostname or "" if url else ""


def _state_label(page_labels, st: str) -> str:
    key = f"state.{st}"
    if key not in page_labels:
        raise NationalBuildError(f"config/national/page-labels.yml: no label {key} (a directory entry is in {st})")
    return page_labels[key]


def _tz_label(page_labels, tz: str) -> str:
    key = f"tz.{tz}"
    if key not in page_labels:
        raise NationalBuildError(f"config/national/page-labels.yml: no label {key}")
    return page_labels[key]


def official_of(gov: Mapping) -> str | None:
    """The directory entry's official link, checked again at build against its platform's host allowlist
    (national_guards.allowed_url); None when it fails (no link is printed, never href="")."""
    return allowed_url(gov.get("official_url"), gov.get("platform") or "daylight",
                       (gov.get("legistar") or {}).get("client")) or None


# --- Most requested and Added because you asked (architecture 13.6; US13, AC13.4-13.10; ADR 0016) -------------------

REQUESTS_FILE = "requests.json"           # under the national root (RECORDS_NATIONAL_DATA), beside bodies/
# The fixed words of a requests.json annotation (13.6: one ::warning:: with a fixed word, never the file's bytes)
REQ_MISSING, REQ_NOT_FILE, REQ_TOO_LARGE, REQ_INVALID, REQ_UNREADABLE = (
    "missing", "not-a-file", "too-large", "invalid", "unreadable")
# The marker every printed count carries (`data-requests="<n>"`): the site check digest/request-floor reads it, and no
# page but digest/covered.html may hold it.
COUNT_ATTR = "data-requests"


def _req_warn(word: str) -> None:
    print(f"{WARNING}{REQUESTS_FILE}: {word}", flush=True)


def read_requests(root: Path | None, today: date | None = None) -> counting.RequestCounts | None:
    """The weekly counts (`requests.json` under the national root, 13.5), read with `counting.parse_requests` (the
    rule the counts job holds its previous file to), or None. D2's posture: never raises on the file. No root (no
    national-data checkout): None, silent. Otherwise a missing file, a link or anything not a regular file, over
    `counting.MAX_FILE`, unreadable, or any break of the file's rules (a `taken` after `today` included) gives None
    and one `::warning::` line with a fixed word. A count under the floor is dropped by the parser (defence in
    depth), never an error."""
    if root is None:
        return None
    try:
        path = Path(root) / REQUESTS_FILE
        if not os.path.lexists(path):
            _req_warn(REQ_MISSING)
            return None
        if path.is_symlink() or not path.is_file():
            _req_warn(REQ_NOT_FILE)
            return None
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as f:
            raw = f.read(counting.MAX_FILE + 1)
    except Exception:       # noqa: BLE001  never raises on the file
        _req_warn(REQ_UNREADABLE)
        return None
    if len(raw) > counting.MAX_FILE:
        _req_warn(REQ_TOO_LARGE)
        return None
    got = counting.parse_requests(raw, today.isoformat() if today is not None else None)
    if got is None:
        _req_warn(REQ_INVALID)
    return got


def most_requested(requested, counts: counting.RequestCounts | None, directory: nat.Directory,
                   page_labels: Mapping[str, str]) -> tuple[list[dict], int]:
    """(the Most requested rows, the number of ids at or above the floor waiting for review). One row per
    `requested.yml` id whose `n = max(count[id], count[a] for each `also` id a of its directory entry)` is at least
    `counting.FLOOR`: max, never a sum (a person tagged under a re-coded and the current id would otherwise count
    twice; it may undercount, never overcount). The floor is applied here again, whatever the file held. Order: n
    descending, then the state's name, then the name (AC13.4). Every row has the same fields (AC13.10): id, name,
    state (its page label), status (`covered`, `cant-cover` or `not-covered-yet`), the coming-up page of a covered
    entry, and n. An id at or above the floor that is neither a reviewed id nor an `also` id of one is not shown,
    only counted."""
    if counts is None:
        return [], 0
    entry = {g["gov"]: g for g in directory.govs}
    rows, used = [], set()
    for r in requested:
        g = entry.get(r.id)
        ids = [r.id, *(g["also"] if g else ())]
        used.update(ids)
        n = max((counts.counts.get(i, 0) for i in ids), default=0)
        if type(n) is not int or n < counting.FLOOR:
            continue
        status = g["status"] if g else "not-covered-yet"
        rows.append({"id": r.id, "name": r.name, "state": _state_label(page_labels, r.state), "status": status,
                     "page": nat.gov_page(g) if status == "covered" else None, "n": n})
    rows.sort(key=lambda x: (-x["n"], x["state"].casefold(), x["name"].casefold(), x["id"]))
    waiting = sum(1 for i, n in counts.counts.items() if n >= counting.FLOOR and i not in used)
    return rows, waiting


def added_after_requests(directory: nat.Directory, flags: nat.GovFlags, labels: Mapping[str, str],
                         page_labels: Mapping[str, str]) -> list[dict]:
    """The "Added because you asked" rows (AC13.9): each covered entry with `opened_after_requests` (YYYY-MM), newest
    month first, then the state's name, then the board name. A row holds the month and never a count or a day."""
    rows = [{"board": g["body_name"], "state": _state_label(page_labels, g["state"]),
             "slot": labels[f"slot.{nat.slot_of(g['gov'], flags)}"], "page": nat.gov_page(g),
             "month": g["opened_after_requests"],
             "month_words": _month_words(g["opened_after_requests"] + "-01")}
            for g in directory.govs if g["status"] == "covered" and g.get("opened_after_requests")]
    rows.sort(key=lambda x: (x["state"].casefold(), x["board"].casefold()))
    rows.sort(key=lambda x: x["month"], reverse=True)
    return rows


def label_time(text: str, field_name: str, iso: str, words: str) -> Markup:
    """A label with one field filled by a <time datetime="iso">words</time> (design A6); the rest escaped. The label
    has no link mark."""
    token = "{" + field_name + "}"
    before, sep, after = text.partition(token)
    if not sep:
        raise NationalBuildError(f"label {text!r}: no {token}")
    return escape(before) + Markup('<time datetime="{}">{}</time>').format(iso, words) + escape(after)


def item_topics(number: str | None, text: str) -> list[str]:
    """The topic label keys (`body.topic-<list>`, TOPICS order) of one shown item, from its verbatim number and text
    by the item type rule (views.item_types), the same rule for every body (AC4.7)."""
    types = views.item_types({"number": number, "title": text})
    return [f"body.topic-{key}" for key, item_type in TOPICS if item_type in types]


def count_label(page_labels, key: str, n: int) -> str:
    """A count label: `<key>-one` (the singular words) for exactly 1, else `<key>`, with {n} filled, as the
    covered.count and lookup.summary-found pairs pick their singular."""
    return label_text(page_labels[f"{key}-one" if n == 1 else key], n=n)


def agenda_counts(entries) -> dict:
    """What a list of shown item views holds, by topic (digest titles, Proposal A):
    - `topics`: [(label key, n)] in TOPICS order, only topics with n > 0. An item counts once under each topic it
      shows a chip for (the same chips the reader sees), so an item with two topics counts in both;
    - `more`: the items that show no topic chip. Each item is either in `more` or in at least one topic, never both,
      so `more` never double-counts;
    - `total`: every shown item."""
    keys = [f"body.topic-{k}" for k, _type in TOPICS]
    n = dict.fromkeys(keys, 0)
    more = 0
    for e in entries:
        for t in e["topics"]:
            n[t] += 1
        if not e["topics"]:
            more += 1
    return {"topics": [(k, n[k]) for k in keys if n[k]], "more": more, "total": len(entries)}


def _topic_parts(page_labels, counts: dict) -> list[str]:
    return [label_text(page_labels["body.on-topic"], topic=page_labels[k], n=n) for k, n in counts["topics"]]


def agenda_line(entries, page_labels) -> list[str] | None:
    """A meeting's "On this agenda:" parts, from labels and counts only (no AI text, AC4.8): each shown topic with its
    count, then "N more items" for the items with no topic; with no topic at all, "N items". None when the meeting
    shows no items (not posted, withheld, not final, or an empty agenda): the card keeps its current lines."""
    if not entries:
        return None
    c = agenda_counts(entries)
    if not c["topics"]:
        return [count_label(page_labels, "body.on-items", c["total"])]
    return [*_topic_parts(page_labels, c),
            *([count_label(page_labels, "body.on-more", c["more"])] if c["more"] else [])]


def page_summary(meetings: list[dict], page_labels) -> list[str] | None:
    """The coming-up page's top line parts (after `body.summary`, "Listed below:"). The line counts what the page
    lists (meetings from the build day on, _gov_files) and claims no period: how far ahead a source posts differs by
    platform (Legistar: today to 28 days on), and the page has no end date (AC4.1). Parts: the meeting
    count, then each topic with its count over every shown item on the page (folded meetings included); with no
    topic, the item count when any item is shown. None when the page has no meeting (the empty card says so)."""
    if not meetings:
        return None
    c = agenda_counts([e for m in meetings for e in m["entries"]])
    parts = [count_label(page_labels, "body.summary-meetings", len(meetings)), *_topic_parts(page_labels, c)]
    if not c["topics"] and c["total"]:
        parts.append(count_label(page_labels, "body.on-items", c["total"]))
    return parts


def meeting_view(m: dict, gov: Mapping, tz: str, page_labels) -> dict:
    """What the coming-up template prints for one meeting of the bound feed (section 11 consumer 3): items only when
    the agenda is final and the feed says they are not withheld. Links come from the meeting through the directory
    entry `gov`'s platform and client (re-checked here), falling back to the entry's official link; an empty link
    becomes None, so the page prints the words without a link."""
    platform, client = gov.get("platform") or "daylight", (gov.get("legistar") or {}).get("client")
    official = official_of(gov) or ""
    agenda_url = link_or_official(m["agenda"].get("url"), official, platform, client) or None
    state = m["agenda"]["state"]
    withheld = m["items_withheld"] is not False
    items = m["items"] if state == ncl.FINAL and not withheld else []
    view = {"id": m["id"], "date": m["date"], "day": long_day(m["date"]), "time": m["time"],
            "tz": _tz_label(page_labels, tz) if m["time"] else None,
            "title": m["title"], "title_ours": m["title_ours"], "state": state,
            "posted": state in (ncl.FINAL, ncl.NOT_READ), "agenda_url": agenda_url,
            "withheld": state == ncl.FINAL and withheld,
            "incomplete": state == ncl.FINAL and not withheld and m["may_be_incomplete"],
            "entries": [{"number": it.get("number"), "text": it["text"], "cut": it.get("cut", False),
                         "topics": item_topics(it.get("number"), it["text"]),
                         "page": (it.get("source") or {}).get("page"),
                         "url": link_or_official((it.get("source") or {}).get("url"), agenda_url or "", platform,
                                                 client) or None}
                        for it in items]}
    view["on"] = agenda_line(view["entries"], page_labels)        # the card's lead line (None: no items shown)
    return view


# digest-warmth section 5 item 3: meetings in the first OPEN_MONTHS calendar months that have a meeting print open;
# the rest sit in one closed native <details> on the same page (all of them stay page text, AC4.1).
OPEN_MONTHS = 3


def _month_key(iso: str) -> str:
    return iso[:7]


def _month_words(iso: str) -> str:
    """"2026-12-14" -> "December 2026" (a month heading and the fold's range)."""
    d = date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.year}"


def _by_month(meetings: list[dict]) -> list[dict]:
    """Consecutive meetings of one calendar month as one group, in the order given (never re-sorted)."""
    groups: list[dict] = []
    for m in meetings:
        key = _month_key(m["date"])
        if not groups or groups[-1]["key"] != key:
            groups.append({"key": key, "label": _month_words(m["date"]), "meetings": []})
        groups[-1]["meetings"].append(m)
    return groups


def meeting_layout(meetings: list[dict]) -> dict:
    """How the coming-up page lays out its meeting views (digest-warmth section 5): the same rule for every
    government (AC4.9), always in the feed's own order (B-ISO-14: nothing is re-sorted, so the page's data-feed spans
    stay an in-order subsequence of the JSON's).
    - `next`: the first meeting, drawn as the "Next meeting" card (None when there is none);
    - `months`: the meetings after it up to the end of the first OPEN_MONTHS calendar months that have a meeting
      (the first meeting's month counts), grouped by month;
    - `more`: the rest, in a closed toggle: {n, from, to, months}, or None. The toggle's one label ("Show {n} later
      meetings, {from} to {to}") reads right only for more than one meeting over two different months, so a rest of
      one meeting, or within one month, prints open in `months` instead;
    - `no_time_all`: no meeting on the page has a start time (the rows then say so once, under the list).
    Each view gains `dow` and `dom` (its date chip: "Thu", "3"), from the meeting's own date."""
    for m in meetings:
        d = date.fromisoformat(m["date"])
        m["dow"], m["dom"] = d.strftime("%a"), str(d.day)
    first, later = (meetings[0], meetings[1:]) if meetings else (None, [])
    seen: list[str] = []
    cut = len(later)
    for i, m in enumerate(meetings):
        key = _month_key(m["date"])
        if key not in seen:
            if len(seen) == OPEN_MONTHS:
                cut = i - 1                     # where, in `later`, the first meeting past the open months sits
                break
            seen.append(key)
    shown, rest = later[:cut], later[cut:]
    more = None
    if len(rest) > 1 and _month_key(rest[0]["date"]) != _month_key(rest[-1]["date"]):
        more = {"n": len(rest), "from": _month_words(rest[0]["date"]), "to": _month_words(rest[-1]["date"]),
                "months": _by_month(rest)}
    else:
        shown = later
    return {"next": first, "months": _by_month(shown), "more": more,
            "no_time_all": bool(meetings) and not any(m["time"] for m in meetings)}


class Pages:
    """Renders the digest pages with the build's Jinja environment and the site context (switch off: no "Show records
    from" on digest pages, 7a)."""

    def __init__(self, env, site: dict, labels: Mapping[str, str], page_labels: Mapping[str, str]):
        self.env = env
        # digest pages print the digest notice wherever the site prints its notice (config/site.yml
        # unofficial.digest_notice): the site covers every government, not only the four the Clarksville notice names.
        # No digest template prints `short` (the landing's first-screen line), so it is left as it is.
        u = dict(site["unofficial"], notice=site["unofficial"]["digest_notice"])
        self.site = dict(site, switch=None, unofficial=u)
        self.labels = labels
        self.L = page_labels

    def html(self, template: str, rel: str, page_name: str, *, csp: str | None = None, crumbs=(),
             report: bool = True, own_crumbs: bool = False, **ctx) -> str:
        """`own_crumbs`: the template prints the "where am I" line itself (`head_crumbs`: the same markup, still above
        its h1), so base.html.j2 prints none. The coming-up page puts the line at the top of its own head."""
        root = "../" * rel.count("/")
        return self.env.get_template(template).render(
            site=self.site, root=root, page_name=page_name, body_current="", report_page=report,
            crumbs=[] if own_crumbs else list(crumbs), head_crumbs=list(crumbs) if own_crumbs else [],
            official_record=None, csp=csp or self.site.get("csp_digest") or self.site["csp"], digest_header=True,
            digest_place=self.L["digest.place"], L=self.L, card=self.labels, lh=label_html, lt=label_text, **ctx)

    def crumbs(self, *keys: str) -> list[dict]:
        hrefs = {"crumb.home": INDEX, "crumb.covered": COVERED}
        return [{"href": hrefs[k], "label": self.L[k]} for k in keys]


def built_page(out_dir: Path, path: str) -> bool:
    """True when the Clarksville build wrote the page at site path `path` ("city/" is city/index.html). A Clarksville
    body's "full Daylight pages" link (daylight.full_url) is printed only then, so a build without that body's pages
    (no city data, no county agendas: the fixture build) never links a missing file (the site checks' links)."""
    rel = path + "index.html" if path.endswith("/") else path
    return (out_dir / rel).is_file()


def _gov_files(pages: "Pages", g: Mapping, feed: dict, flags: nat.GovFlags, labels: Mapping[str, str],
               morning: str | None, today: date, out_dir: Path) -> tuple[str, str, str, str]:
    """(page path, page HTML, JSON path, JSON text) of one covered government, from its bound feed only. The page
    prints only meetings dated `today` (the build day in the site's zone) or later, so a feed that has gone stale (a
    copied M2 file, an old run) never shows a past meeting as "coming up" or "Next meeting" (AC4.1); the JSON is the
    bound feed as it is."""
    L = pages.L
    rel = nat.gov_page(g)
    daylight = g.get("platform") == ncl.PLATFORM          # Clarksville's own bodies (AC4.5, AC8.3)
    official = official_of(g)
    day0 = today.isoformat()
    meetings = [meeting_view(m, g, feed["body"]["tz"], L) for m in feed["meetings"] if m["date"] >= day0]
    html = pages.html(
        "digest/body.html.j2", rel, label_text(L["body.title"], name=g["body_name"]),
        crumbs=pages.crumbs("crumb.home", "crumb.covered"), own_crumbs=True,
        name=g["body_name"], official=official, state_name=_state_label(L, g["state"]),
        slot=labels[f"slot.{nat.slot_of(g['gov'], flags)}"], host=_host(official),
        newest=newest_day(feed.get("checked_at")),
        meetings=meetings, layout=meeting_layout(meetings), summary=page_summary(meetings, L),
        topic_note=any(e["topics"] for m in meetings for e in m["entries"]),
        full_href=g["daylight"]["full_url"] if daylight and built_page(out_dir, g["daylight"]["full_url"]) else None,
        morning=morning if daylight else None)
    return rel, html, rel[:-len(".html")] + ".json", feed_json(feed)


def build_national(out_dir: Path, env, site: dict, directory: nat.Directory, flags: nat.GovFlags,
                   labels: Mapping[str, str], page_labels: Mapping[str, str], feeds: Mapping[str, dict], *,
                   built_at: datetime, counter: dict | None,
                   bind_counts: dict[str, BindCounts] | None = None,
                   links: Mapping[str, str | None] | None = None,
                   states: dict[str, str] | None = None,
                   stale_out: dict[str, bool] | None = None,
                   requested=(), requests: counting.RequestCounts | None = None,
                   most_rows: list[dict] | None = None) -> list[str]:
    """Writes the digest pages (module docstring) and returns their site paths, the HTML pages first. `counter`: the
    build's analytics settings (analytics.settings()) or None; `site`: the build's site context. `links`: load_links()
    (None: no outside link, both settings null). `requested`: the reviewed Most requested rows (`nat.load_requested`);
    `requests`: `read_requests()` (None: no counts, "Counts are not available yet."); `most_rows`: the caller's
    `most_requested(requested, requests, ...)` rows, so the data phase computes them once (None: computed here).

    Architecture 11.1 row 15: every feed passes `national_guards.bind_feed(feed, entry)` with its covered directory
    entry first, and the .json and .html are written only from that bound object (a feed for no covered entry is not
    written). `bind_counts`, if given, receives what each bind stripped (counts only).

    Tier 1 (architecture 12): each covered government's bind, `meeting_view` and page and JSON text run inside one
    `try`; any exception (a feed for another body, a missing feed, a schema error, an unprintable value) gives that
    government the bound `stale_feed(entry)` instead, state RENDER_ERROR in `states` and one `::warning::` line. The
    stale page depends on reviewed config only (an exception there is not caught here). The page directory is made
    after, from the feeds actually written; `stale_out`, if given, receives each covered government's `stale` flag
    in it (for the run log's `national_stale`, S2b ruling 5)."""
    out = Path(out_dir)
    pages = Pages(env, site, labels, page_labels)
    L = page_labels
    morning = (site.get("morning_note") or {}).get("signup_href") if site.get("morning_note") else None
    today = built_at.astimezone(ZoneInfo(config.SITE["site_timezone"])).date()   # the build day: no past meeting
    written: dict[str, str] = {}
    files: dict[str, str] = {}

    covered = [g for g in directory.govs if g["status"] == "covered"]
    feeds_out: dict[str, dict] = {}
    gov_files: dict[str, tuple[str, str, str, str]] = {}
    for g in covered:
        gid = g["gov"]
        try:
            feed, n = bind_feed(feeds[gid], g)
            gov_files[gid] = _gov_files(pages, g, feed, flags, labels, morning, today, out_dir)
        except Exception as exc:
            _warn(g, RENDER_ERROR, exc)
            if states is not None:
                states[gid] = RENDER_ERROR
            feed, _n = bind_feed(ncopy.stale_feed(g), g)
            gov_files[gid] = _gov_files(pages, g, feed, flags, labels, morning, today, out_dir)
        else:
            if bind_counts is not None:
                bind_counts[gid] = n
        feeds_out[gid] = feed
    feeds = feeds_out
    last_ok = {gid: f.get("last_ok_at") for gid, f in feeds.items()}

    # the entry page: the page directory relative to digest/ (its own data-root), the script strings and settings
    pagedir = nat.page_directory(directory, flags, labels, built_at=built_at, last_ok_at=last_ok, root="../",
                                 is_built=lambda path: built_page(out_dir, path))
    # M1 records no check run (national-freshness/checked-at-is-first-fetch): a daylight-platform government is never
    # marked stale, because nothing says when its source was last checked. The M2 collector's run stamp (task C3)
    # brings `last_ok_at`, and with it the stale flag, for the Legistar governments.
    for g in covered:
        if g.get("platform") == ncl.PLATFORM:
            pagedir["govs"][g["gov"]]["stale"] = False
    if stale_out is not None:
        stale_out.update({g["gov"]: pagedir["govs"][g["gov"]]["stale"] is True for g in covered})
    form_origin = morning_page.form_origin()
    note = morning_page.settings() or {}
    settings = {"schema": "daylight-digest-config/1", "frame": "geo-frame.html", "covered": "covered.html",
                "requested": "requested.html",
                "form_action": note.get("form_action") if form_origin else None,
                "privacy_url": note.get("privacy_url") if form_origin else None,
                "morning": morning, "share_url": share_url(site["cfg"]),
                **{k: allowed_url((links or {}).get(k)) or None for k in LINK_KEYS}}
    strings = {k: v for k, v in L.items() if k.startswith(SCRIPT_GROUPS)}
    written[INDEX] = pages.html(
        "digest/index.html.j2", INDEX, label_text(L["index.title"]),
        csp=index_csp(counter["origin"] if counter else None, form_origin), report=True,
        pagedir_json=Markup(nat.embed_json(pagedir)), strings_json=Markup(nat.embed_json(strings)),
        config_json=Markup(nat.embed_json(settings)), counter=counter)

    # What we cover: by state (its name), then board name
    def by_state(status):
        rows = sorted((g for g in directory.govs if g["status"] == status),
                      key=lambda g: (_state_label(L, g["state"]), g["body_name"].casefold()))
        groups: list[dict] = []
        for g in rows:
            st = _state_label(L, g["state"])
            if not groups or groups[-1]["state"] != st:
                groups.append({"state": st, "rows": []})
            groups[-1]["rows"].append({
                "board": g["body_name"], "slot": labels[f"slot.{nat.slot_of(g['gov'], flags)}"],
                "page": nat.gov_page(g) if status == "covered" else None,
                "reason": labels.get(f"reason.{g.get('reason')}"), "checked": g["checked"].isoformat(),
                "source": allowed_url(g.get("reason_url") or g.get("checked_url")) or None,
                "official": official_of(g),
                "official_label": labels.get(f"official.{g.get('official_label')}") or L["covered.official"]})
        return groups
    n_cov = len(covered)
    # Most requested and Added because you asked (13.6): same fields for every government (AC13.10)
    if most_rows is None:
        most_rows = most_requested(requested, requests, directory, L)[0]
    most = None
    if requests is not None:
        most = {"asof": label_time(L["covered.most-asof"], "date", requests.taken, localdates.words(requests.taken)),
                "rows": [dict(r, eyebrow=label_text(L["body.eyebrow"], state=r["state"],
                                                    slot=L[STATUS_LABELS[r["status"]]]),
                              count=label_text(L["covered.most-row-count"], n=r["n"])) for r in most_rows]}
    added = [dict(r, eyebrow=label_text(L["body.eyebrow"], state=r["state"], slot=r["slot"]),
                  opened=label_time(L["covered.added-opened"], "month", r["month"], r["month_words"]))
             for r in added_after_requests(directory, flags, labels, L)]
    written[COVERED] = pages.html(
        "digest/covered.html.j2", COVERED, label_text(L["covered.title"]), crumbs=pages.crumbs("crumb.home"),
        covered=by_state("covered"), cant=by_state("cant-cover"), n_covered=n_cov, share=None, most=most,
        added=added)

    written[REQUESTED] = pages.html("digest/requested.html.j2", REQUESTED, label_text(L["requested.title"]),
                                    crumbs=pages.crumbs("crumb.home"), report=False)

    # How Daylight Digest works: the method text for the digest pages (the Clarksville Method page is not touched)
    written[HOW] = pages.html("digest/how.html.j2", HOW, label_text(L["how.title"]), crumbs=pages.crumbs("crumb.home"),
                              buttondown_privacy=settings["privacy_url"], counter=counter)

    # one coming-up page and its JSON per covered government (made in tier 1 above)
    for g in covered:
        rel, html, json_rel, json_text = gov_files[g["gov"]]
        written[rel] = html
        files[json_rel] = json_text

    files[FRAME] = nat.geo_frame_html()
    for rel, text in [*written.items(), *files.items()]:
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return [*written, *files]


@dataclass(frozen=True)
class Loaded:
    """The reviewed files the national step reads, loaded and cross-checked (the load phase)."""
    directory: nat.Directory
    flags: nat.GovFlags
    labels: dict[str, str]
    page_labels: dict[str, str]
    links: dict[str, str | None]
    requested: tuple[nat.RequestedPlace, ...] = ()      # config/national/requested.yml (13.5)


def zone_of(gov: Mapping) -> str:
    """The time zone a covered entry's feed carries (`national_guards.bind_feed` writes `body.tz` from it): its
    platform block's `tz`, else config.SITE `site_timezone`."""
    keys = gov.get(gov.get("platform")) if isinstance(gov.get("platform"), str) else None
    return (keys.get("tz") if isinstance(keys, dict) else None) or config.SITE["site_timezone"]


def check_load(directory: nat.Directory, flags: nat.GovFlags, labels: Mapping[str, str],
               page_labels: Mapping[str, str], requested=()) -> None:
    """The load phase's cross-checks (architecture 12 "Allowed raises"): every config fact a page or feed of any
    government needs, decided from reviewed files before any national input is read, so a defect fails the PR's own
    checks and is never first triggered by data. Raises NationalBuildError (or the adapter's FeedError, the copy
    step's CopyError, the loader's NationalConfigError, each a reviewed-file problem):
    - every entry's state has a `state.<st>` page label and its slot a `slot.<slot>` label;
    - every covered entry has a safe page path (`gov_page`) and a feed source: a collected platform's entry passes
      `national_copy.check_entry` (R5: client and host_ok; B-ISO-1), a daylight entry the adapter's route checks
      (`national_clarksville.route_checks`; B-ISO-5), and any other platform has none;
    - every covered entry's zone (`zone_of`) has a `tz.<zone>` page label (12.1 row 13, N3; B-ISO-4);
    - every reviewed Most requested row's state has a `state.<st>` page label (13.6: its row prints the state's
      name), so a counts file can never be the first thing to need one;
    - each US13 label filled only once counts or an opened month exist (LABEL_FIELDS) holds exactly its one field,
      so an edit that drops or adds a field fails here, not on the first build with data."""
    ncl.route_checks(directory)
    for key, want in LABEL_FIELDS.items():
        if FIELD_RE.findall(page_labels.get(key, "")) != [want]:
            raise NationalBuildError(f"{PAGE_LABELS_PATH.name}: labels: {key}: must hold exactly the field {{{want}}}")
    for r in requested:
        _state_label(page_labels, r.state)
    for g in directory.govs:
        _state_label(page_labels, g["state"])
        slot = f"slot.{nat.slot_of(g['gov'], flags)}"
        if slot not in labels:
            raise NationalBuildError(f"config/national/labels.yml: no label {slot} (directory entry {g['gov']})")
        if g["status"] != "covered":
            continue
        nat.gov_page(g)
        if g.get("platform") in ncopy.COLLECTED:
            ncopy.check_entry(g)
        elif g.get("platform") != ncl.PLATFORM:
            raise NationalBuildError(f"{g['gov']}: covered, but no feed is built for platform "
                                     f"{str(g.get('platform'))[:40]!r}")
        _tz_label(page_labels, zone_of(g))


def load_phase(folder: Path = nat.NATIONAL_DIR) -> Loaded:
    """Every load and config cross-check of the national step (architecture 12): its NationalBuildError is the only
    national exception the build turns into BuildError."""
    try:
        directory, flags, labels = nat.load_all(folder)
        page_labels = load_page_labels(Path(folder) / "page-labels.yml")
        links = load_links(Path(folder) / "links.yml")
        requested = nat.load_requested(Path(folder) / "requested.yml", directory)
        check_load(directory, flags, labels, page_labels, requested)
    except (nat.NationalConfigError, ncl.FeedError, ncopy.CopyError) as exc:
        raise NationalBuildError(str(exc)) from exc
    return Loaded(directory, flags, labels, page_labels, links, requested)


@dataclass
class NationalRun:
    """What the national step did: the HTML pages written (for static/pages.js), the step's state (BUILT, or
    DEGRADED after a tier-2 rebuild) and each covered government's state word; `measured`: the covered collected
    (not daylight-platform) governments, and `stale` the ids of those marked stale in the page directory (S2b ruling
    5)."""
    pages: list[str]
    state: str = BUILT
    govs: dict[str, str] = field(default_factory=dict)
    measured: int = 0
    stale: tuple[str, ...] = ()

    @property
    def stale_report(self) -> dict:
        """The `national_stale` of the build result and run log (stale_report())."""
        return stale_report(self.measured, self.stale)

    @property
    def degraded(self) -> dict[str, str]:
        """{body id: state} of every covered government in one of DEGRADED_STATES (for the run log and D-ISO-9)."""
        return {g: s for g, s in sorted(self.govs.items()) if s in DEGRADED_STATES}


def _data_phase(out_dir: Path, env, site: dict, loaded: Loaded, *, councils, county_agendas: dict | None,
                built_day: date, built_at: datetime, counter: dict | None, fixture: bool,
                national_root: Path | None, no_data: bool = False) -> NationalRun:
    """Make the feeds (tier 1 per government) and write the digest/ files. `no_data`: the tier-2 rebuild, every
    covered entry `stale_feed` (no national root, no Clarksville inputs: reviewed files only, so no request counts)."""
    d = loaded.directory
    counts: dict[str, GuardCounts] = {}
    copied: dict[str, ncopy.CopyCounts] = {}
    states: dict[str, str] = {}
    if no_data:
        feeds = {g["gov"]: ncopy.stale_feed(g) for g in d.govs if g["status"] == "covered"}
        states = dict.fromkeys(feeds, ncopy.MISSING)
    else:
        feeds = build_feeds(d, council_inputs(councils, fixture), county_agendas, built_day, counts,
                            national_root=national_root, copy_counts=copied, states=states, built_at=built_at)
    for gid, n in sorted(counts.items()):
        if n.any():
            print(f"sitegen: national: {gid}: guards changed the feed: {n.summary()}", flush=True)
    for gid, c in sorted(copied.items()):
        print(f"sitegen: national: {gid}: national-data {c.summary()}", flush=True)
    binds: dict[str, BindCounts] = {}
    stale: dict[str, bool] = {}
    requests = None if no_data else read_requests(national_root, built_day)
    listed, waiting = most_requested(loaded.requested, requests, d, loaded.page_labels)
    print(f"sitegen: national: most-requested: {len(listed)} listed, {waiting} waiting for review", flush=True)
    written = build_national(out_dir, env, site, d, loaded.flags, loaded.labels, loaded.page_labels, feeds,
                             built_at=built_at, counter=counter, bind_counts=binds, links=loaded.links, states=states,
                             stale_out=stale, requested=loaded.requested, requests=requests,
                             most_rows=listed)
    for gid, n in sorted(binds.items()):
        if n.withheld_stripped or n.review_mismatch:
            print(f"sitegen: national: {gid}: bind_feed stripped items: {n.summary()}", flush=True)
    collected = [g["gov"] for g in d.govs if g["status"] == "covered" and g.get("platform") != ncl.PLATFORM]
    return NationalRun(pages=[r for r in written if r.endswith(".html") and r != FRAME],
                       state=DEGRADED if no_data else BUILT, govs=states, measured=len(collected),
                       stale=tuple(sorted(g for g in collected if stale.get(g))))


def _clear(folder: Path) -> None:
    if folder.is_symlink() or folder.is_file():
        folder.unlink()
    elif folder.is_dir():
        shutil.rmtree(folder)


def run(out_dir: Path, env, site: dict, *, councils, county_agendas: dict | None, built_day: date,
        counter: dict | None, fixture: bool, folder: Path = nat.NATIONAL_DIR) -> NationalRun:
    """The build's one call (sitegen/build.py, only when `enabled()`), in three phases (module docstring; architecture
    12): the load phase (reviewed files; NationalBuildError stops the build), then the data phase with tier 1 per
    government, inside tier 2. Nothing a national input holds raises out of here. The guards' counts go to the run
    log as one line per government that had any."""
    loaded = load_phase(folder)
    built_at = build_instant(built_day)
    phase = dict(councils=councils, county_agendas=county_agendas, built_day=built_day, built_at=built_at,
                 counter=counter, fixture=fixture)
    try:
        return _data_phase(out_dir, env, site, loaded, national_root=ncopy.data_root(), **phase)
    except Exception as exc:                # tier 2: anything after the load phase
        print(f"{ERROR}built with no data ({type(exc).__name__})", flush=True)
    _clear(Path(out_dir) / FOLDER)
    try:
        return _data_phase(out_dir, env, site, loaded, national_root=None, no_data=True, **phase)
    except Exception as exc:                # reviewed files only: a config or code fault, never hidden
        raise NationalBuildError(f"the national pages cannot be built even with no data: {type(exc).__name__}: "
                                 f"{exc}") from exc


def fragment_labels(folder: Path = nat.NATIONAL_DIR) -> dict[str, str]:
    """The page labels apply_site_fragments reads (for the build and for B5's golden test)."""
    return load_page_labels(Path(folder) / "page-labels.yml")
