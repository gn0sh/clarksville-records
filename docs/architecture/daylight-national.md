# Architecture: daylight-national (national address lookup, statuses, requests, coming-up pages)

Status: draft v2 (software-architect, 2026-11-19; v1 was written before the UX draft, v2 reconciles with
`docs/design/daylight-national.md` draft v1 sections 2-4, 10, 11). Decisions and alternatives:
`docs/adr/0013-daylight-national.md` (deltas this version needs are listed in section 10). Tasks:
`docs/tasks/daylight-national.md`. Spec: `docs/specs/daylight-national.md` (v2.1 assumed: request by email is the main
path; weekly email and feeds are M4). Contracts below are data contracts, not layouts; the UX draft owns labels.
User-facing words say "government", never "body"; "body id" stays the internal and URL name.

## 1. Context
One national entry page at `/digest/`: the person types an address, the browser asks the US Census geocoder, and the
result is drawn on that same page (URL and title never change) as a list of every local government at that spot with
a status read from a directory shipped inside the page. Daylight receives nothing about the address. Covered
governments get a coming-up page. Uncovered ones get "Request it": an in-card email form at Buttondown, one `req-<id>`
tag per government, several per post. An optional anonymous "Just count me" tap sends one GoatCounter event named for
the government, no address and no email. Clarksville and Montgomery County stay the full Daylight and are the M1
covered governments.

## 1a. Pages and URLs (the contract the frontend, builder and checks share)
All under the existing Pages site; `digest/` is the folder (UX D4). Links are relative with the site's `root` prefix, as
every page does today (`../` per folder depth); `/digest/` below means `digest/index.html`.
| Page | File | Notes |
|---|---|---|
| Entry and lookup result | `digest/index.html` | The lookup result is drawn here; `location` and `document.title` are never written (no pushState, no hash, no query). |
| What we cover | `digest/covered.html` | Static, no script needed, no storage (AC12.1). Optional share sentence from `config/national/share.yml` when it exists. |
| Coming-up page | `digest/<st>/<body id>.html` | `<st>` = lowercase USPS code from the directory entry (`tn`). Static. |
| Per-government data | `digest/<st>/<body id>.json` | `daylight-upcoming/1` (3.5), the page's own data, published; linked from Method in M4. |
| Request confirmed | `digest/requested.html` | Static thank-you (UX section 3). Reached only if Buttondown can redirect after confirmation (Q-A below); built either way. |
| M3 / M4 (not built in M1) | `digest/letter.html`, `digest/signup.html`, `digest/<st>/<body id>.ics`, `.xml` | Names reserved so M1 links never move. |
The Menu drawer (the footer list on every page) gains one group, "Daylight Digest": two links (entry, What we
cover). Clarksville's front page gains the one line "Not in Clarksville?..." under its address card. Nothing else on
existing pages changes (see 7a for what "byte-identical" means with the switch on).

## 2. Components
| Component | Where | Responsibility | Milestone |
|---|---|---|---|
| Directory | `config/national/directory.yml` (curated, reviewed) | Government id -> board, state, status, reason, sources, reader keys | M1 |
| Gov flags | `config/national/gov-flags.yml` (curated) | Show or hide a returned unit regardless of FUNCSTAT; the fixed lines (consolidated, independent city) | M1 |
| Labels | `config/national/labels.yml` (card labels, embedded in the pagedir) and `config/national/page-labels.yml` (every other fixed string; B4) | Every fixed string on digest pages (AC4.5, AC4.8), in "government" words | M1 |
| Coverage share | `config/national/share.yml` (optional) | `{pct, k, date}` for the What we cover sentence; absent = sentence omitted | M1.5 |
| National builder | `sitegen/national.py` (loaders, pagedir, frame) + `sitegen/national_pages.py` and `site/templates/digest/` (pages; B4) | Writes `digest/` pages and per-government JSON from directory + data; the header variant, Menu group and front-page line | M1 |
| Shared guards | `sitegen/national_guards.py` (imports only `sitegen.config`; the builder and `collector/national/` both import it) | `allowed_url` (https_link + no credentials/port + platform host allowlist), `link_or_official`, `checked_id`/`checked_meeting_id`, `clean_text`, `clean_feed` (3.5 caps, stripping, URL nulling; returns counts for the run log) | M1 (B14) |
| Geo frame | `digest/geo-frame.html` (static, built; own meta CSP) | The only page that may load the Census JSONP; sandboxed (`allow-scripts`, no `allow-same-origin`); gets the address by `postMessage`, answers by `postMessage` | M1 |
| Lookup script | `site/static/national.js` (+ the `address.js` message checks) | Drives the frame, classify, render list, picker, in-card request form, device list | M1 |
| Counter script | `site/static/us-count.js` (digest pages only) | The anonymous "Just count me" event; exposes `window.DaylightCount` | M1 |
| Header variant | `site/templates/_header.html.j2` (one switch) + `qa/site_checks.py` (two checks) | The digest plate and date line; scoped checks (7a) | M1 |
| Request report | `tools/national/request_report.py` | Counts `req-<id>` tags from Buttondown's API; runs on Brian's PC with his key, never in Actions | M1 |
| Request counts | `tools/national/request_counts.py`, job `counts` in `national-update.yml` (environment `request-counts`) | Daily: confirmed `req-` counts at 5 or more, ids and counts only, to `national-data` `data/national/requests.json` (section 13) | US13 |
| Clarksville adapter | inside `sitegen/national.py` | Clarksville council and county commission meetings -> the feed shape | M1 |
| Tenant rule | `collector/fetch.py` | Per-tenant block state on shared hosts | M2 |
| National collector | `collector/national/` (`run.py`, `legistar_upcoming.py`) | Read covered Legistar bodies within a budget; write feeds, health, proposals | M2 |
| National workflow | `.github/workflows/national-update.yml` (devops) | Schedule, concurrency, budget, push `national-data`, attest | M2 |
| Weekly sender | `sender/` (weekly edition mode) | Editions from `wk-` tags; merged metadata stamp | M4 |

## 3. Data model

### 3.1 Ids
`<layer>-<GEOID>`; layers `place`, `county`, `cousub`, `sdu`, `sds`, `sde`. Body id = government id (one body per
government until A13 changes; then `<gov id>.<slug>`). Ids appear in URLs, tags (`req-<id>`, `wk-<id>`) and feeds and
never change. A government whose GEOID changes (Census re-codes) keeps its id; the new GEOID goes in `also`.

### 3.2 `config/national/directory.yml`
```yaml
schema: daylight-directory/1
govs:
  - gov: place-4715160
    also: []                       # other <layer>-<GEOID> naming the same government
    body_name: Clarksville City Council
    state: TN                      # USPS code; names the folder digest/tn/ (lowercased)
    status: covered                # covered | cant-cover
    official_url: https://www.clarksvilletn.gov/
    checked: 2026-11-19
    checked_url: https://www.clarksvilletn.gov/...   # https page where the status was checked (or `checked_doc:`)
    items: shown                   # shown | withheld; DEFAULT withheld (security finding 5; invariant in section 11)
    platform: daylight             # daylight | legistar | (later) boarddocs, escribe, civicclerk
    daylight: {body: city, full_url: city/}           # platform keys; legistar: {client, body_id, tz, final_statuses?}
    # non-daylight platforms also require (finding 7, enforces Brian's R5 host OK):
    # host_ok: {date: 2026-12-01, link: <the thread message or PR where Brian said yes>}
  - gov: sdu-4703030
    body_name: Clarksville-Montgomery County School System Board of Education
    status: cant-cover
    reason: blocks-readers         # blocks-readers | robots-disallow | scanned-only | not-posted | token-required | api-not-enabled | terms
    reason_url: https://www.cmcss.net/
    official_url: https://www.cmcss.net/
    checked: 2026-11-19
    checked_doc: docs/research/rpc-cmcss-sources.md   # a repo file, instead of `checked_url` (which is https only)
```
The slot label (CITY OR TOWN, COUNTY, TOWNSHIP OR TOWN, SCHOOL DISTRICT) comes from the id's layer, not the file,
except where a gov-flags `slots` entry moves a layer for a state (3.3; AC2.11: New England towns outside Connecticut
show as CITY OR TOWN; `national.slot_of(id, flags)`). A
government not in this file is "Not covered yet" (AC2.8); it has no entry and no page.
Build checks (refuse to build): unknown key; bad id; duplicate id across `gov` and `also`; missing or unknown `state`;
`cant-cover` without `reason`, `reason_url`, `checked`; `covered` without `platform` keys; any URL not https; a
`reason` with no label in `labels.yml`. Added by security review (findings 5, 7), all by `yaml.safe_load` and strict
regex, each with a test:
- `items: shown` is refused unless `SHOWN_REVIEWED` in `sitegen/national.py` has a row for that `gov` whose
  `entry` (the readable canonical entry, every key; 11.2) equals the entry's `norm_entry`, so any edit to a shown
  entry is refused until a reviewed code change updates the row (the error prints the changed keys and the whole new
  row). The loaded entry carries `review` (`review_digest` of that canonical entry when shown, else null). Two
  covered entries with one source (`daylight:<body>`, `legistar:<client>:<body_id>`) are refused; a can't-cover
  entry carries no `platform`, platform keys or `host_ok`, and `host_ok` is refused on a daylight entry. Only plain
  YAML values load (text, whole numbers, true/false, null, dates as values, lists, mappings with text keys). See section 11. A missing `items` means `withheld`.
- a non-`daylight` platform without `host_ok: {date, link}` is refused (build and collector both).
- `daylight.full_url` and the pagedir `page` match `^[a-z0-9][a-z0-9/_.-]*$` (no scheme, no `..`, no leading slash);
  `legistar.client` matches `^[a-z0-9-]{2,40}$`; `tz` is a name in `zoneinfo.available_timezones()`;
  `final_statuses` is an exact list of strings from a fixed set; `state` is one of the USPS codes.
- every URL host on a non-daylight entry is on that platform's host allowlist (`config.https_link`, finding 4).
- Also refused (B1, 2026-11-19): a `state` that does not match the id's GEOID state code (it names the folder); a
  `reason`/`reason_url` on a covered entry; both `checked_url` and `checked_doc` (the doc must be an existing
  `docs/*.md` file); a URL with a user name, password or a port other than 443; a body name with control or bidi
  characters; an unknown `platform` (boarddocs, escribe, civicclerk join with their own key checks). Legistar's hosts
  are `webapi.legistar.com` and `<client>.legistar.com`. A reviewed `shown` entry must also pass a fail-closed
  guard (`shown_refusal`): no `sd*` id, a `place`, `county` or `cousub` id, an ASCII-only `body_name`, and no school,
  youth, child, mock, model, shadow, pension or similar stem unless the row says `denylist_ok=True` (a place-name hit
  such as College Station; `privacy-withhold/body-name-word-check`, `privacy-withhold/body-name-false-refusal`). An `also` id must
  be in the same layer as `gov` (a re-coded GEOID; `privacy-withhold/also-cross-layer`). A list or mapping where a
  word belongs is refused. `load_all` refuses a directory `gov` or `also` id that gov-flags hides. A gov-flags
  state rule only hides (`show: true` is refused; use an id-level `show`).
- Architect to confirm (code review, `contract/legistar-official-url`): a Legistar entry's `official_url`,
  `checked_url` and `reason_url` must today be on `<client>.legistar.com` or `webapi.legistar.com`; a government whose
  official agenda page is on its own site cannot be listed until this is decided.

### 3.3 `config/national/gov-flags.yml`
```yaml
schema: daylight-govflags/1
hide: [{id: county-25017, why: "Middlesex County, MA: no county government (H4|N)", source: <url>},
       {id: place-4752006, why: "Nashville (balance): same government as county-47037 (C8|F)", source: <url>},
       {id: county-51760, why: "Richmond city, VA: independent city (C7|F)", source: <url>}]   # by id
show: [{id: county-47037, why: "Nashville-Davidson metropolitan government (H6|C)", source: <url>}]
rules: [{state: "09", layer: county, show: false, why: ..., source: <url>},
        {state: "44", layer: county, show: false, why: ..., source: <url>}]
lines: [{id: place-4752006, line: consolidated, why: ..., source: <url>},    # "The city and county here are one government."
        {id: county-51760, line: independent-city, why: ..., source: <url>}] # "This city is not part of any county."
slots: [{state: "25", layer: cousub, slot: place, why: ..., source: <url>}]   # AC2.11; also 23, 33, 44, 50
```
`slots` (added 2026-11-19, QA `national/new-england-town-slot`): in a listed state, every card of `layer` shows in
`slot`: label `slot.<slot>`, ordered as that slot (4.1 step 7), and a kept unit in slot `place` counts as the city
or town for `no-city`. Only `cousub` -> `place` is accepted (`SLOT_MOVES`; anything else, a duplicate state or a
non-FIPS state stops the build). Seeded for ME, MA, NH, RI and VT; Connecticut is not listed. The pagedir carries it
as `slots: [{state, layer, slot}]`.
Seeded in B2; codes (class code|FUNCSTAT) verified 2026-11-19 from the Census 2020 code files (`docs/platform-facts.md`
"Census TIGER/Line codes"). A `line` needs the label `note.<line>` in `labels.yml`. A `lines` entry applies when the
Census returns its id for the address, whether the id is kept or dropped (by FUNCSTAT at step 1 or by gov-flags), so
a line rides on a dropped duplicate: an independent city's county-equivalent copy is C7|F, dropped at step 1 (the
place, C7|A, is the one card), and carries `independent-city`; Nashville's "(balance)" place is C8|F, dropped at
step 1, and carries `consolidated`; Metro is `county-47037`, H6|C, which step 1 would drop, so `show` keeps it. An
address in Belle Meade (its own city inside Metro) gets Belle Meade and Metro and no line. The `hide` entries for
those F copies and for the N counties (MA) are redundant with step 1 and stay as a second guard against a later
vintage changing a FUNCSTAT. Step 1 keeps FUNCSTAT A or B (4.1). `rules` only hide: the browser ignores a
`show: true` rule (fail closed; only an id-level `show` keeps a unit step 1 drops). Coextensive town and city
duplicates go by class code (COUSUBCC T5, C2, C5, C7), never by name (4.1 step 5).
The other fixed lines (no city or town, no county government listed) are computed, not flagged (4.1).

### 3.4 Embedded page directory (built from 3.2 and 3.3; the browser's only data)
```json
{"schema": "daylight-pagedir/1", "built": "2026-11-19", "root": "../",
 "govs": {"place-4715160": {"board": "Clarksville City Council", "status": "covered", "page": "digest/tn/place-4715160.html",
                            "full": "city/", "stale": false},
          "sdu-4703030": {"board": "Clarksville-Montgomery County School System Board of Education",
                          "status": "cant-cover", "reason": "blocks-readers", "checked": "2026-11-10",
                          "reason_url": "https://www.cmcss.net/", "official_url": "https://www.cmcss.net/"}},
 "alias": {},
 "hide": ["county-25017", "place-4752006", "county-51760"], "show": ["county-47037"],
 "rules": [{"state": "09", "layer": "county", "show": false}, {"state": "44", "layer": "county", "show": false}],
 "lines": {"place-4752006": "consolidated", "county-51760": "independent-city"},
 "slots": [{"state": "25", "layer": "cousub", "slot": "place"}, "..."],
 "labels": {"reason.blocks-readers": "Its records site blocks automated readers.", "...": "..."}}
```
`stale` is computed at build time from the government's JSON `last_ok_at` (more than 3 days before the build).
`page` and `full` are relative to `root` (the page's own `data-root`), never absolute (so `page` starts with
`digest/`). `alias` maps an `also` id to its entry's id, same layer only (3.2). Label keys are `slot.<layer>`, `reason.<reason>` and `note.<key>` (`config/national/labels.yml`). The card's title is the Census
name from the lookup; `board` is the directory's board name on the next line (UX P4). A government with no `govs`
entry has no `board` line, status "not-covered-yet", and the "no official link" copy (the Census answer has none).
If the embedded directory passes about 60 KB, it moves to same-origin `digest/pagedir.json` fetched on first lookup
(`connect-src 'self'`); the shape is unchanged.

### 3.5 Per-government data `digest/<st>/<body id>.json` (schema `daylight-upcoming/1`)
The contract the coming-up page, the M4 ICS and Atom, the future app and the weekly email read. Written by the national
builder (M1, Clarksville) or copied from `national-data` (M2+). The M1 builder writes this JSON and the page only; the
ICS and Atom writers are M4 (spec v2.1).
```json
{"schema": "daylight-upcoming/1", "review": "<64 hex: the entry's review digest, or null>",
 "body": {"id": "county-47125", "name": "Montgomery County Commission", "tz": "America/Chicago",
          "official_url": "https://montgomerytn.gov/commission/agenda", "platform": "daylight",
          "full_url": "meetings/agendas.html"},
 "checked_at": "2026-11-19T14:02:00Z", "last_ok_at": "2026-11-19T14:02:00Z",
 "meetings": [
   {"id": "2026-12-14-formal", "date": "2026-12-14", "time": null, "title": "Formal Session",
    "title_ours": true, "meeting_url": "https://...",
    "agenda": {"state": "final", "url": "https://mcgtn.org/...pdf", "status_as_posted": null},
    "may_be_incomplete": false, "items_withheld": false, "item_count": 11,
    "items": [{"seq": 1, "number": "CZ-12-2026", "text": "Application of Chris Blackwell from AG to E-1",
               "source": {"url": "https://mcgtn.org/...pdf#page=1", "page": 1}}]}]}
```
**M1 (Clarksville, B4 review `national-freshness/checked-at-is-first-fetch`):** no check run is recorded, so
`checked_at` is the newest source record's first fetch (manifest instant, else noon UTC of its stored day; 1970 when
there is none) and `last_ok_at` is null; the page prints "Newest record we have: {date}." (or "We have no records for
this government yet."), no stale line, and the pagedir marks daylight entries `stale: false`. A true `checked_at`
comes from the M2 collector's run stamp (task C3).
Field rules: `meetings` from today (body's time zone) on, soonest first. `agenda.state`: `final` (items may be
shown), `not-final` (Legistar status not final: no items), `not-read` (posted, items not read by us: Clarksville City
Council in M1), `not-posted`. `items` is empty unless `state == final` and `items_withheld == false`.
`review` (required) is the directory entry's review digest when it is shown, else null; null forces every meeting
withheld (schema `allOf`), and every write goes through `national_guards.bind_feed` (section 11.2).
`items_withheld` is true unless `national_guards.is_shown(entry)` (default withheld; never allowed for `sd*` ids;
invariant in section 11), and `item_count` is then null (Clarksville feeds may carry a count they
already store; M2 withheld bodies do not). `text` is the source's words,
whitespace joined, nothing else changed, capped at 2,000 characters per item (longer is cut at the cap and marked
`"cut": true`, the page then links the official agenda for the rest), at most 150 items per meeting and 60 meetings per
government, bidi-override and other control characters stripped and counted in the run log (finding 12). Every URL in
the file (`official_url`, `meeting_url`, `agenda.url`, `items[].source.url`) must pass `config.https_link` and, off
Daylight, the platform's host allowlist, at collection and again at build; a bad URL is dropped (field null) and the
page falls back to the directory's `official_url` (finding 4). A meeting `id` matches `^[a-z0-9][a-z0-9-]{0,79}$` (a meeting that does not is dropped and
counted); every id and path rule is a full match (no trailing newline). `date` and the instants take ASCII digits
only (schema `[0-9]`, never `\d`, which takes any Unicode digit); the copy step also requires each `date` to be a
calendar day and each instant to lie from the epoch to one day after the build (section 12, B-ISO-2). Whitespace controls (tab, CR, LF, VT, FF) are
word breaks, not stripped characters; any other text field read from outside is stripped the same way and capped at
2,000 characters without a `cut` mark (B14). `time` is the posted time string or null. `title_ours` marks
a title built from fixed labels (Clarksville meetings have a kind, not a posted title). No vote, outcome, tally,
attendance, motion or person's name field exists in this schema (AC4.4); a test fails on any extra key.

### 3.6 ICS and Atom (M4; contract fixed now so M1 ids and URLs hold)
- `digest/<st>/<body id>.ics`: one VEVENT per meeting. `UID: <body id>/<meeting id>@daylight.gnoshcodes.com`; `DTSTART;VALUE=DATE`
  when `time` is null, else a UTC `DTSTART:<yyyymmdd>T<hhmmss>Z` from the parsed time in `<tz>` (C4, 2026-11-19: RFC 5545 3.2.19 requires a VTIMEZONE for every TZID, which the writer does not emit); a timed event carries `DURATION:PT1H`, since a posting gives no end (unparseable: all-day, time in the summary as
  posted); `SUMMARY` = body name + meeting title; `URL` = the coming-up page; `DESCRIPTION` = agenda link and a fixed
  label (no item text: keeps calendar entries small and avoids clipping verbatim text). `SEQUENCE` bumps when the
  agenda state or URL changes. **Written in Python by our own writer** (never a template), with RFC 5545 3.3.11 text
  escaping (backslash, semicolon, comma, newline), control characters removed first (`feeds.clean`), lines folded at 75
  octets, and a fixture whose title holds `\r\nBEGIN:VEVENT` that must come out as one escaped line (finding 3, gates
  H1; M4 for shipping, but the writer and its test are built when the first non-Clarksville text could reach it).
- `digest/<st>/<body id>.xml`: Atom, one entry per meeting agenda posted, id `<feed id><body id>/meeting/<meeting id>/agenda`, built
  with `sitegen/feeds.py`'s rules (ids never change; `updated` when the agenda was first seen).

### 3.7 Collector output on `national-data` (M2)
`data/national/bodies/<body id>.json` (3.5 minus `full_url`), `data/national/health.json`
(`{"<body id>": {"last_attempt_at", "last_ok_at", "consecutive_failures", "last_error": "tenant-blocked |
host-stopped | rate-limited | robots | budget-skipped | server-error | not-enabled-suspected | token-suspected |
collector-error", "failure_streak": {"kind", "count"} | null}}`; `last_error` and `failure_streak` null after a good
read; `collector-error` (C3): the reader refused its own output or cache, e.g. `cache-confine/put-error-kind`;
`budget-skipped`, `host-stopped` and `rate-limited` are not the body's failure: `consecutive_failures` and the streak
of runs failing with one kind stay as they were; `last_attempt_at`, `last_ok_at` and the body file's `checked_at`
move only per 4.4.5),
`data/national/proposals.json` (`[{"body", "kind": "status" | "agenda-status-name", "observed", "evidence_url",
"first_seen", "count"}]`). Cache: `data/national/cache/<body id>/<event id>.json` (items keyed by
`EventAgendaLastPublishedUTC`). Body files and cache files carry `review`; rules in section 11.1 rows 16, 18-19 (M2).

### 3.8 Device storage (`localStorage`, digest pages only; the whole list of what this site keeps on a device)
| Key | Value | Written when | Read by |
|---|---|---|---|
| `daylight.us.list` | `{"v":1,"govs":[{"id":"place-4715160","name":"Clarksville city"}, ...]}` (max 20) | a lookup shows a list | entry page: "Your saved list" |
| `daylight.us.requested` | `{"v":1,"ids":["sdu-4703030", ...]}` | the email form was sent for those governments | cards: "Request sent from this device" |
| `daylight.us.counted` | `{"v":1,"ids":[...]}` | "Just count me" succeeded for that government | cards: the done state |
Never stored: the typed address, the Census matched line, the email, the time. `name` is the Census's name for the id
(public data tied to the id, no address); it is stored because a government not in the directory has no name anywhere
else (decision N2). Reads validate every value (id regex `^(place|county|cousub|sdu|sds|sde)-[0-9]{2,14}$`, name at
most 120 characters, at most 20 entries, bad entry dropped) and names are drawn with `textContent`. "Forget this list"
removes all three keys and redraws; the line under the list says so. The Census request, the page URL and the title
never hold an address (F3 asserts it). `/digest/covered.html` and coming-up pages read and write no key.

### 3.9 Counter event (the one thing `us-count.js` sends)
`GET https://<code>.goatcounter.com/count?p=count-<gov id>&e=true&rnd=<random>`, `mode: no-cors`, `credentials: omit`,
`referrerPolicy: no-referrer`, the same transport as `count.js` (ADR 0008). Sent only on a tap of "No email? Just count
me" for one government; one request per tap. No address, no email, no screen size, no referrer, no path. What
GoatCounter sees: the event name (a government id the person chose from a list), and what any request shows (IP,
browser) which it states it does not keep. Same opt-outs as `count.js` (Do Not Track, Global Privacy Control, automated
browsers, non-https) plus: if the analytics code is empty or an opt-out is on, the button is not shown at all, so the
page never says "Counted" for something not sent. A blocked request (an ad blocker) rejects the `fetch`, which shows
the design's "We couldn't count that. Try again." The counter is a lower bound and can be inflated by anyone with a
script; the report labels it "anonymous taps, unverifiable, never added to email requests" (R8).
Event name is a new namespace `count-<id>` (ADR 0013 decision 5 named it `request-<id>`; see section 10).
Mechanism choice: a second small script (not an edit to `count.js`) so every Clarksville page's `count.js` stays
byte-identical; its opt-out guard is a copy of `count.js`'s, and a node test asserts both files hold the same guard
lines.

## 4. Function contracts

### 4.0 Geo frame (security finding 1, `national/csp-jsonp-gadget`; supersedes the srcdoc frame of ADR 0013 decision 2)
- `digest/geo-frame.html` is a static file the builder writes once. Its `<meta http-equiv="Content-Security-Policy">`
  allows only: `default-src 'none'; script-src 'sha256-<hash of its one inline script>'
  https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress`. Parent pages never list the Census in
  `script-src` (it stays `'self'`); the parent's `frame-src` is `'self'`. No other page, and no `digest/<st>/*`,
  `covered.html` or `requested.html`, names the Census in its CSP or carries the frame.
- The parent creates `<iframe sandbox="allow-scripts" src="geo-frame.html" referrerpolicy="no-referrer">` per lookup.
  The frame posts `"ready"`; the parent replies `{address}` (string, at most 200 characters) to `"*"` (origin is `null`),
  the frame builds the JSONP script tag with a fixed callback name and `encodeURIComponent(address)`, and posts the
  Census answer back as a string. The parent accepts a message only if `e.source === frame.contentWindow`,
  `e.origin === "null"`, `typeof e.data === "string"`, length at most `MAX_ANSWER` (sized for 20 matches x 6 layers,
  Q1-check), and `JSON.parse` succeeds: the checks `address.js` already makes. The frame is removed after each lookup.
- As built (F5, 2026-11-19): `sitegen/national.py` `geo_frame_html()` returns the whole file from
  `site/templates/_geo_frame.js`; its CSP also closes `base-uri 'none'; form-action 'none'` (default-src does not
  cover them; nothing more is allowed). Every message the frame posts is JSON text: `"ready"`, the answer object,
  `"blocked"` (script error) or `"loaded"` (loaded, no object passed to the callback). The parent posts
  `{address}` (an object) once, after "ready"; national.js `frameMessage(e, frameWindow)` makes the four checks, and a
  string over `MAX_ANSWER` from the frame is `too-big` (not parsed; the "more than 20 matches" tips), anything else
  failing a check is ignored. `lookup(env, address, done)` creates and removes the frame and runs the 15 s timeout.
  Callback name: the frame's is the fixed `crGeocode`, and the address is URL-encoded into the one `address`
  parameter, so no Census-side callback check is needed for this design (see F5 note in the PR).
  Sandbox check (code review, `national/csp-jsonp-gadget`): a meta CSP cannot set `frame-ancestors` or `sandbox` and
  Pages sends no headers, so any site could embed geo-frame.html unsandboxed and drive the JSONP in our origin. The
  frame script's first statement is `if (self.origin !== "null" || parent === self) { return; }`: unless it runs
  sandboxed (opaque origin) inside a frame, it posts nothing, listens to nothing and loads no script.
- Follow-up outside M1 (so Clarksville pages stay byte-identical): move the existing landing-page address box to the
  same static frame (task F7).

### 4.1 Lookup script (`site/static/national.js`, node-testable like `address.js`)
- `jsonpUrl(address) -> string`: the geographies URL of ADR 0013 decision 2; `address` is the only variable part. Used
  by the frame's script (the frame file is built from the same function so a test holds one URL shape).
- Hardening (finding 9, `national/postmessage-hardening`): GEOIDs must match `^\d{5,10}$` (state part `^\d{2}$`)
  before they become ids; lookups into the directory, `alias`, `hide` and flag tables use null-prototype objects or
  `Map` (so an id of `__proto__` or `constructor` finds nothing); the pagedir is written into the page with `|tojson`,
  never string-built; every Census string is drawn with `textContent`.
- `classify(answer) -> {kind: "error" | "nomatch" | "pick", matches: [{label, units}]} | {kind: "one", units}`.
  `units` = `[{id, layer, name, funcstat, state}]` from the six layers, read by exact layer name; any other layer is
  ignored. More than 20 matches: "add the city and ZIP".
- `governments(units, pagedir) -> {govs: [{id, name, slot, status, board?, reason?, checked?, reason_url?, page?, full?,
  official_url?}], notes: [<label key>]}`; `notes` holds the fixed lines the list needs (each drawn from label
  `note.<key>`): `no-city` (no place kept: unincorporated), `no-county` (the Census returned a county and it was
  dropped for any reason: FUNCSTAT at step 1, as for the H4|N counties of CT, RI and MA, or `hide`/`rules` at step 2),
  and the `lines` flag of each returned unit, kept or dropped (`consolidated`, `independent-city`; the independent
  city's line rides on its dropped C7|F county copy); neither `no-city` nor `no-county` is added when one of those two
  lines is (3.3). `govs` empty -> the "nothing listable" state. Apply in order
  (1) drop units by FUNCSTAT (place, county, cousub: keep A or B, B being partially consolidated with its own
  officials; C, F, N, S and the rest dropped; school districts: keep A or E; manager, 2026-11-19, codes verified in
  B2), (2) gov-flags: `hide` by id drops, else `show` by id keeps (whatever the FUNCSTAT), else a `rules` entry with
  `show: false` drops; state rules only ever hide (a `show: true` rule is ignored, so a rule can never bring back an
  N, F or S unit: fail closed), (3) drop school district "not defined" units (GEOID ending 99999), (4) map through
  `alias`, then dedupe by id, (5) when a place is kept, drop a county subdivision whose COUSUBCC is T5, C2, C5 or C7
  (the class code says it is the same area as an incorporated place; names are not compared),
  (6) status from `govs`, else `not-covered-yet`, (7) order: place, county, cousub, then school districts
  elementary, secondary, unified (sde, sds, sdu; UX section 3).
  Pure; unit-tested with recorded answers.
  digest-warmth (2026-11-22): it also returns `place`, the one name the result heading greets
  (`lookup.greet`, else `lookup.greet-none` when it is ""), by `docs/design/digest-warmth.md` section 4 over the
  kept units: the unit in the city-or-town slot, else the first county subdivision, each by the answer's own
  `BASENAME` read as given (cleaned like NAME; "" unless it holds a letter and is part of that unit's NAME; the page
  never trims a NAME itself), else the county's full NAME, else "". `BASENAME` is the only field added to what the
  script reads from an answer. `place` is drawn with `textContent` and goes nowhere else: not into the device list
  (still `{id, name}`), the URL, the title, a count or a request.
- Device list (3.8): `loadList(storage) -> [{id, name}]` (validates, drops bad), `saveList(storage, govs)`,
  `forget(storage)` (removes the three keys), `markRequested(storage, ids)`, `markCounted(storage, id)`. All take the
  storage object as an argument so node tests use a fake; every call is wrapped so a blocked or full storage never
  breaks the page (the list is then simply not saved).
- Rendering order and focus follow the UX states table: one focus move after each result. The Census matched line is
  page text only. No `history`, `location` or `document.title` writes anywhere in the script (F3 asserts).
- Errors: no answer in 15 s -> "The Census lookup is not answering" + Retry; iframe blocked -> the same, plus the
  official Census lookup link. Never a guessed place.
- As built (F1, 2026-11-19; additive): `classify` "one" also returns `matched` (the Census matched line, page text
  only), and more than 20 matches is `{kind: "nomatch", many: true}` (the not-found tips); each unit also carries `cc`
  (PLACECC, COUNTYCC or COUSUBCC). `slot` is the layer name (the card draws label `slot.<slot>`), or the pagedir
  `slots` entry's `slot` for that unit's state and layer (3.3, AC2.11; to wire in national.js: step 7 orders by
  slot, and `no-city` is not added when a kept unit's slot is `place`; step 5 still compares real layers); `notes` holds full
  label keys (`note.no-city`). Bad pagedir (wrong schema): every kept unit is "not covered yet" with no flags. Storage also has `loadRequested`, `loadCounted` and `storageOf(win)`;
  `markRequested` keeps at most 200 ids; a stored value over 8,192 characters is not read.

### 4.2 Request form (in-card, several governments, one post)
- One form element is drawn inside the card whose "Request it" was tapped (the list itself needs script, so the form
  does too). Fields: `email` (type=email), a hidden `tag` = `req-<this card's id>`, and
  one checkbox named `tag` per other Not covered yet or Can't cover government in the current list, value
  `req-<id>`, unticked. The browser sends one `tag` field per ticked box, so one post carries several tags. Nothing
  else is posted. Values are built from ids that passed the id regex; a hand-edited form can only add a junk tag to
  that person's own subscription, and the report ignores unknown ids.
- Transport: `fetch(action, {method: "POST", mode: "no-cors", credentials: "omit", referrerPolicy: "no-referrer",
  body: new URLSearchParams(form)})` to `https://buttondown.com/api/emails/embed-subscribe/daylight` (a simple
  request: no preflight). The response is opaque, so "Sent" means "the post left the browser"; a rejected `fetch`
  shows the design's Failed state with the text kept. A Buttondown refusal (a 400, as seen for metadata on 2026-11-17)
  would look like success, and no email would arrive: this is risk R-B below and what Q2 tests.
  Fallback (if Q2 says the no-cors post does not subscribe): the same form as a plain `method=post` that navigates to
  Buttondown's own page, as the morning-note form already does; the device list means nothing is lost on return.
  The form is a real `<form method=post action=...>`, so if `fetch` is missing the browser posts it natively.
- On Sent: every government ticked in that form flips to the Sent state and its id goes to `daylight.us.requested`;
  the email stays only in a page variable so a second card's form is prefilled. The email is never written anywhere
  by us. The success text is the same for a new and an existing address (the page cannot tell).
- Confirmation landing: `digest/requested.html` if Buttondown's confirmation redirect can point there, else the
  newsletter-wide confirmation email carries the AC5.2 label (UX section 3). Which one is Q-A, tested in Q2. Both are
  settings in Brian's Buttondown dashboard, not code.
- Unverified before M1 goes live (Q2): that an existing confirmed subscriber's re-submit adds the new `req-` tags
  (platform-facts says a re-submit changes metadata, tags unrecorded); the no-cors post is accepted; the redirect.
- As built (F2, 2026-11-19; additive): the wiring is `national.js` `mount(env)` (no new static file), run on load
  when the page has `#digest-form`. The body is built from the page's own card ids (`email`, then `tag` = own id, then
  each ticked id), not from the form's DOM values, so a hand-edited checkbox value is not sent. "Request it" shows
  only when `#digest-config` has an https `form_action` and `privacy_url` (else the card has no form; the counter can
  still show). With no `fetch` the real form posts natively and its ids are marked requested before it leaves (the
  device list then holds them on return). If Q2 says the no-cors post does not subscribe, the switch to native post
  is one line in `mount` (`post = null`). Saved-list ids pass `layerOf` (the layer's exact GEOID length) before a card.

### 4.2a Counter button
- `window.DaylightCount = {available: boolean, send(govId) -> Promise<void>}` from `us-count.js` (3.9). `national.js`
  draws "No email? Just count me." in a card only when `available`; on success it calls `markCounted` and shows the
  Done text; on rejection the Failed text and the button stays. `us-count.js` loads before `national.js`; if it fails to
  load, `window.DaylightCount` is undefined and no button shows.
- Button and form are separate: the tap sends no email; the form sends no event. A person who does both is
  counted once as an email request (Buttondown) and once as a tap (GoatCounter); the report never adds them.

### 4.3 National builder (`sitegen/national.py`)
- `load_directory(path) -> Directory` (raises `NationalConfigError` naming the entry and key).
- `clarksville_feeds(directory, councils, county_agendas, today, *, checked_at, counts=None, bind_counts=None)
  -> dict[body_id, UpcomingFeed]` (B3: `sitegen/national_clarksville.py`): council meetings with `agenda.state =
  not-read` (or `not-posted`), county agenda-only meetings with items as stored. `councils` is `{council.yml body_key:
  (facts, listing)}`. `directory` supplies each feed's body and its `items` field (section 11); an entry gets the
  county feed or that council's feed by its `daylight.body` key, not its id, and a covered daylight entry whose key is
  neither the county's nor a council with inputs and a council.yml stops the build (`FeedError`). `checked_at`
  (aware) is when the inputs were collected (both `checked_at` and `last_ok_at`); `counts` receives the guards'
  counts per body for the run log. The inputs are loaded by the caller with the build's loaders; listing rows pass
  `sitegen/days.py calendar_rows` (the day page's rule). A posted council agenda whose link `allowed_url` refuses is
  `not-read` with a null `agenda.url`; a facts meeting whose only listing rows are called off is left out. Stored
  items are read only when `is_shown(entry)` and only on the county route (`COUNTY_BODY_KEY = "county"`, fixed in
  code; `FeedError` unless `config.SITE["county_key"]` equals it and no council's `body_key` does); each feed carries
  `review` and passes `bind_feed` before the schema check (section 11). Titles are
  the body's kind labels, or the fixed `Meeting` for an unlabelled kind (`title_ours` stays true). Each feed is
  checked against `schema/daylight-upcoming.schema.json` (`FeedError`). `meeting_url` is null for both bodies (no
  per-meeting source page; the page uses `official_url`).
- `build_national(out_dir, directory, feeds, labels, share, counter_on) -> list[path]`: writes each `.json` and
  `.html` only from `bind_feed(feed, entry)` output, only for a feed whose `body.id` is a covered directory entry, and
  prints items only from that bound object (section 11.1 row 15). Writes `digest/index.html`,
  `digest/covered.html` ("What we cover": covered and can't-cover entries by state, then name; share sentence only if
  `share` is given), `digest/requested.html`, and per covered government `digest/<st>/<body id>.html` and `.json`.
  Called from `sitegen.build` only when `national.enabled`. Pages render with the header variant (7a); the pages
  that load scripts are `digest/index.html` only (`national.js`, `us-count.js` when analytics is on); the others load
  none beyond the header's and `count.js`.
- `apply_site_fragments(pages) -> pages`: the three edits to existing pages, each a fixed string, each present only
  when `national.enabled`: the Menu group (footer list), the front-page line, and on `method.html` the browser-keys
  sentence swapped for label `method.keys` (design 9a, linking `digest/how.html`; QA national/method-page-claims).
  Anything else in an existing page is a bug.
- As built (B4, 2026-11-19), in `sitegen/national_pages.py`: `run(...)` is the build's one call;
  `build_national(out_dir, env, site, directory, flags, labels, page_labels, feeds, *, built_at, counter)`;
  `apply_site_fragments(pages, labels)` (pure) with `menu_fragment(root, labels)` and `front_fragment(labels)` for
  B5; the switch is `config/site.yml national: {enabled: false}`. Each feed's `checked_at` is its newest record
  (`newest_record_at`, see the M1 note in 3.5) and `last_ok_at` null; coming-up pages take the name and links from
  the directory entry (links re-checked on its platform's hosts; none usable: words with no link), and the full
  Daylight and morning-note links only for daylight-platform entries. Topic labels (AC4.7, QA
  `national/topic-labels-missing`, 2026-11-19): each shown item gets page label `body.topic-<list>` for each pair of
  `national_pages.TOPICS` (morning note list `zoning` by item type `rezoning`, `budget` by `budget`) whose item type
  `views.item_types` gives its verbatim number and text (config/site.yml `item_types`, published on the About page);
  a page with any label prints `body.topic-note` once, linked to `about.html#item-types`. Withheld meetings have no
  items, so no labels. Not in the JSON (derived, page only). `digest/index.html` embeds `#digest-pagedir`, `#digest-strings` (page labels `lookup.*`, `form.*`,
  `count.*`) and `#digest-config` (`frame`, `covered`, `requested`, `form_action`, `privacy_url`, `morning`, and the
  two outside links `election_url` and `census_url` from `config/national/links.yml`: each an https URL or null, and
  the script leaves a line out whole when its link is null; UX section 3 "Outside links"), and
  has the mounts `#digest-form`, `#digest-result`, `#digest-list`, `#digest-saved`, `#digest-noscript` for F2.
- As built (B-ISO, 2026-11-20; section 12): `run(...)` returns a `NationalRun` (`pages`, `state` `built` or
  `degraded`, `govs`) in three phases. `load_phase(folder)` loads and runs `check_load` (state, slot and `tz.` labels,
  `gov_page`, `national_copy.check_entry` for collected entries, `national_clarksville.route_checks` for daylight
  ones); its `NationalBuildError` is the only national exception `build.py` turns into `BuildError`. Tier 1:
  `build_feeds` (copy step or adapter per entry) and `build_national`'s per-government bind and render each run in a
  `try`; any exception gives `stale_feed(entry)`, a word of `DEGRADED_STATES` and `::warning::National pages: <id>:
  <state> (<type name>)`. Tier 2: anything else clears `digest/`, prints `::error::National pages: built with no data
  (<type name>)` and rebuilds all stale; a raise there stops the build. `council_inputs` carries an unreadable
  listing as its exception, raised in that council's tier-1 step. The build result and `build/run-log.json` carry
  `national` (`off`, `built`, `degraded`) and `national_states` ({body id: `withheld-items` | `bad-date` |
  `bad-instant` | `adapter-error` | `render-error`}, degraded governments only; D-ISO-9 reads both).

### 4.4 Fetcher tenant rule (`collector/fetch.py`, M2)
- `SHARED_HOSTS = {"webapi.legistar.com": re.compile(r"^/v1/([a-z0-9-]{2,40})/")}`.
- `tenant_key(url) -> str | None`; the client path segment is lowercased before it is matched or stored (finding 10,
  `national/tenant-key-normalize`). `_blocked` gains tenant keys; `_raw_get` checks host and tenant blocks.
- On 403: robots.txt or non-tenant path or non-JSON body or second distinct tenant -> host block; else tenant block.
  On 429: host block. Exceptions: `TenantBlocked(HostBlocked)` so existing `except HostBlocked` callers still stop.
- `limit_tenant(url, n)`: per-tenant cap inside the host cap.

#### 4.4.1 Invariant: one tenant key per server-side client (`national/tenant-block-escape`, stated after the 2nd hit)
**Invariant.** For a shared host, every URL the fetcher sends either has a tenant key equal to that of every other
spelling the server may treat as the same client, or is refused before any request. A blocked or capped tenant is
then unreachable by any spelling, because no un-keyed spelling of it is ever sent.

**Design: refuse anything not already canonical; never rewrite.** One parser, `shared_path(url) -> (site, tenant |
None)`, run on the raw path exactly as it will be sent (urllib sends `Request(url)`'s path unchanged; the proxy is a
CONNECT tunnel). On a shared host the raw path must match `^/(SEG(/SEG)*/?)?$` with
`SEG = [A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*` (empty path counts as `/`); else `TenantPathRefused`. That one grammar
closes every family member at once: no `%` (so no `%73`, `%2f`, `%2e`, double encoding), no empty segment (`//v1/`),
no dot segment or leading/trailing dot (`..`, IIS `salem.`), no backslash, `;`, `+` or non-ASCII. Then, if segment 1
case-folds to `v1`: segment 2 must fullmatch `[A-Za-z0-9-]{2,40}` (else refused) and the tenant is
`site + "/" + seg2.lower()`, with or without further segments (`/v1/salem` is salem's too). Case is the only variation
mapped rather than refused: it is ASCII-only by the grammar, and Legistar (IIS) treats it as one client. The query is
not part of the key (the client comes from the route). Why refuse rather than canonicalise and send the canonical
form: we cannot know every normalisation the server does, sending a URL other than the one asked for changes what a
redirect meant, and our own readers (4.5 `events_url`) only ever build canonical paths, so refusal costs nothing
legitimate. `ambiguous_tenant_path` and the split/regex in `tenant_key` are replaced by `shared_path`;
`tenant_key(url)` returns its tenant, None for a non-shared host or a malformed URL, and raises `TenantPathRefused`
for a non-canonical shared path (None must only ever mean "host-level and allowed").

**Every consumer in `collector/fetch.py` and how it uses the key** (all through `tenant_key`, never their own parse):
1. `check_url`: calls `shared_path` on every URL and every hop (`get`, `_raw_get`, `_location`); refused = no request,
   log `refused` with the raw URL.
2. `_raw_get` block check: `tenant_key` after `check_url`; looked up in `_tenant_blocked`; with `_tenant_ok=False` a
   hit is a host block (unchanged).
3. `_raw_get` cap check and count: `remaining_tenant(url)` and `_tenant_sent[tenant]` use that same key; retries
   re-enter `_raw_get`, so they are re-checked and counted.
4. `limit_tenant` / `remaining_tenant`: same key; a non-canonical URL raises `TenantPathRefused`, a non-tenant
   URL `ValueError` (unchanged).
5. `check_tenant_redirect`: origin and target keys; the target has already passed `check_url` in `_location`.
6. `robots()`: robots.txt has tenant None (host-level); every hop goes through `_raw_get(_tenant_ok=False)`. Any
   `HostRefused` (`TenantPathRefused` included) or `RequestCapReached` on the first request or a hop caches
   `disallow_all` for that exact host for the run and logs `robots_refused` (reviewer nit 6). Caps only ever lower,
   so nothing would become fetchable later; without the cache every `get()` re-asks.
7. `_tenant_only_block` (403 classifier): gets the key from `_raw_get`; "second distinct tenant" compares keys by the
   `site + "/"` prefix, so spellings of one client never count as two tenants.
8. Log: `blocked` and `cap` events carry `tenant` as the canonical key, so health and C3 group by it.

#### 4.4.2 Invariant: classify fails closed (`fetch/403-body-*`, stated after the 2nd hit)
software-architect, 2026-11-19. Hits: `fetch/403-body-read-escapes` (C1 code review: a failing `e.read()` escaped),
`fetch/403-body-parse-escapes` (S2a security finding 1: a nested JSON 403 body raised RecursionError in
`_json_object`). Both are one gap: the refusal branch assumed it knew every error type its own steps can raise.

**Invariant.** When the site answers a request with a refusal (HTTP 403 or 429, on any URL, robots.txt and redirect
hops included), the fetcher leaves `_raw_get` only by raising `TenantBlocked`, `HostBlocked` or `ProxyRefused`, and
for the first two the block is already recorded (`_tenant_blocked[tenant]` or `_blocked[site]`) before the raise.
Any error of any type (`Exception` and every subclass: OSError, ValueError, UnicodeDecodeError, RecursionError,
MemoryError, TypeError, AttributeError, KeyError) raised while reading, decoding, parsing or classifying that answer
(body read, body decode, JSON parse, header read, proxy attribution, the tenant-or-host decision) makes the answer a
**host block** for the run (`_blocked[site]`, reason `HTTP <code> from the site on <url> (answer not classifiable:
<type name>)`, a `blocked` log event, `HostBlocked`). It never escapes the classifier with no block recorded, and it
never yields a tenant block: a tenant block needs positive evidence (a 403 on a tenant path whose body parsed as a
JSON object, no other tenant of the site blocked), and an error is the absence of evidence. Consequence: after any
refusal answer, no further request goes to that host (or, for a clean tenant block, to that tenant) this run,
whatever the answer's bytes or headers are.

**Design (owner backend-engineer, opus/high).** One method decides and one place records. `_refusal_decision(e,
host, key, tenant, url, started, tenant_ok) -> ("proxy" | "tenant" | "host", reason)` does every read, decode, parse
and the decision inside `try: ... except Exception as x: return "host", <not-classifiable reason>`; it raises
nothing. The 403/429 branch of `_raw_get` then records the block for the decision and raises, outside that `try`
(so the guard can never swallow the `TenantBlocked`/`HostBlocked` it is meant to raise). Nothing that can raise sits
between the decision and the record: the dict write is the first statement, then `log.append`, then the raise
(`from None`, so the body never rides along as `__context__`). `BaseException` that is not an `Exception`
(KeyboardInterrupt, SystemExit) is not caught: the run stops and writes nothing.

**Every site in `collector/fetch.py` that reads or classifies an error answer** (lines at 20c073d):
1. `:490-492` proxy attribution, `_proxy_said_403` (`:432-441`): catches only ValueError from `fromisoformat`; a
   non-dict entry (AttributeError) or a `ts` without a zone compared with the aware `since` (TypeError) escapes. Must:
   inside the decision guard; any error = not attributed to the proxy, so the answer is the site's (block).
2. `:493-495` body read `e.read(BLOCK_BODY_BYTES)`: catches OSError and HTTPException; a ValueError (read on a
   closed response) or any other type escapes, because the sibling `except` clauses at `:514`/`:528` do not cover
   code inside an `except` block. Must: any error -> body `b""` (not JSON, so host block).
3. `:496` snippet decode (`errors="replace"`): cannot fail today; inside the guard anyway.
4. `:497-498` header read `e.headers.get('Server')`: AttributeError when `e.headers` is None (`:513` already allows
   for None). Must: inside the guard; read through `(e.headers or {})`.
5. `:499` and `:536-542` `_tenant_only_block` -> `_json_object` (`:255-259`): catches UnicodeDecodeError and
   ValueError only; RecursionError (finding 1) or MemoryError escapes. Must: `_json_object` returns False on any
   `Exception` (defence in depth), and the call is inside the guard.
6. `:500-506` record and raise: already in the right order (dict write, log, raise); must stay so, outside the guard.
7. `:507-509` 5xx retry: re-enters `_raw_get`, so a 403/429 on the retry goes through 1-6; no rule of its own.
8. `:513` every other error answer (4xx other than 403/429, a 5xx after its retry, 304): not a refusal, so outside
   this invariant, but the same shape. Must (finding 3, `fetch/error-body-unbounded`): `e.read(self.max_bytes + 1)`
   with the same size trip as `:484-487`, and any error reading it -> `FetchFailed` (logged `error`), never a raw
   exception.
9. `robots()` `:544-584`: robots.txt goes through `_raw_get(_tenant_ok=False)`, so its 403/429 is 1-6 and always a
   host block (`HostBlocked` is not a `HostRefused`, so it leaves `robots()` uncached, but `_blocked` already stops
   the host). A 200 robots.txt: `rp.parse` (`:575`) and the crawl delay (`:581-583`) must treat any error as
   unreadable: cache `disallow_all`, set `_robots_unreadable[exact] = "unparseable"`, log `robots_refused` (as a
   server error does), never leave `_robots[exact]` unset so every `get()` re-asks. Other `_raw_get` failures on
   robots.txt (`FetchFailed`, `ProxyRefused`) are not refusals and keep today's behaviour.
10. `get()` `:618-635` and `_location` `:592-616`: redirect hops are requested through `_raw_get` (so 1-6 apply);
    Location parsing already maps to `SchemeRefused`/`FetchFailed`. No change.
11. Caller, `collector/national/run.py` `_read_one` `:286`: keeps `except Exception` (one body's failure is never
    the run's) and tests `TenantBlocked` before `HostBlocked`; with this invariant the classifier can no longer hand
    it an unclassified error after a refusal.

**Tests (C1 follow-up):** for each of a nested 403 body (`[` * 60000), a 403 whose `e.read` raises ValueError, a 403
with `e.headers` None, a proxy status entry that is not a dict and one with a zone-less `ts`, and a 429: the call
raises `HostBlocked`, `_blocked[site]` is set, and a following `get()` to another tenant of the same host sends zero
requests (opener call count). A table test patches the decision's helpers to raise each of the exception types named
above and asserts the same. A 200 robots.txt whose parse raises (patched) caches `disallow_all` and is not re-asked.

#### 4.4.3 Invariant: outside or on-disk JSON that fails to parse is unreadable (`collector-input/json-depth-recursion`)
**Invariant.** Every parse of JSON that came from outside (an answer) or from disk (`national-data` files, the cache)
treats any `Exception` from read, decode or `json.loads` (RecursionError included) as "unreadable", with that site's
existing unreadable outcome; the same holds for any later recursive walk of a value so parsed (`copy.deepcopy`,
`bind_feed`, `clean_feed`, schema validation), because `json.loads` accepts nesting that `deepcopy` cannot copy
(checked: 500 levels parse and then make `copy.deepcopy` raise RecursionError at the default limit). Recommended
shape: one helper, `parse_json(raw) -> object | None`, that catches `Exception` and refuses a value nested deeper
than 32 levels (an iterative check; our deepest real document is about 6), so later walks never see deep values.
**Sites** (lines at 20c073d):
1. `collector/fetch.py:255-259` `_json_object`: 4.4.2 site 5.
2. `collector/national/legistar_upcoming.py:350-353` `_get_json`: any error -> `ReadError("not-enabled-suspected")`
   (today a RecursionError becomes `collector-error` via `_read_one`; harmless but the wrong kind).
3. `legistar_upcoming.py:268-271` `_sweep`: any error -> `doc = None` (the file is deleted as a miss).
4. `legistar_upcoming.py:288-291` `_cache_get`: any error -> a miss and the file deleted (today one nested file
   fails that body on every run).
5. `collector/national/run.py:406-409` `_load_json` (`read_previous`: `bodies/`, `health.json`, `proposals.json`):
   any error -> None (today a nested `health.json` aborts `collect()`).
6. `run.py:184-189` `_kept_feed`: `copy.deepcopy` and `bind_feed` of a previous feed that parsed but nests deeply:
   any error -> None (page stale) and the body keeps its real outcome; today `_record` raises and the run loop
   (`:377`) records `collector-error` instead. Covered by the depth cap in the helper.
7. D2 copy step (4.6, not built yet): reading each `national-data` body file -> any error = file missing (page stale),
   per 11.1 row 16.
8. Not in scope, recorded: `fetch.py:275` (the local proxy status page; already `except Exception`),
   `sitegen/national_clarksville.py:80` (a listing committed in this repo; an error fails the build, which is the
   closed outcome there) and `:233` (our own schema file).
Tests: a nested document (`[` * 60000 and `{"a":` * 500) at each of sites 2-6 gives that site's unreadable outcome,
and `collect()` completes and writes its outputs.

#### 4.4.4 Invariant: nothing is sent at or after the run deadline (`national-budget/*`, stated after the 2nd hit)
Family hits: `max-no-margin`, `no-wall-deadline`, `post-deadline-request` (docs/reviews/code-review-daylight-national-cli.md).
**Invariant.** With a deadline `D`, no request (an answer request, robots.txt, a 5xx or reset retry, a redirect hop)
is sent at or after `D`, and no wait is slept that would end at or after `D`. At most one request is in flight at
`D` (the fetcher is single-threaded), so the overrun past `D` is that one request's duration, bounded by
**X = max(T_open, A) + T = 360 s**: `T` = 120 s, the fetcher's per-operation socket `timeout`; `T_open` (connect, TLS,
status line and headers) is at most 2T = 240 s for a server that sends each within one socket timeout; `A` = 120 s,
the new total-answer cap below, checked between body chunks, so one more blocking read of at most T can follow it.
Retries and redirect hops are new requests, so they do not add to X: each goes back through `_raw_get` and is refused.

**Why today's guard breaks it.** `_deadline_sleep` wraps `sleep`, which `_wait` calls only when `gap < delay`. When
an answer takes 10 s or more, the gap is already past the delay, nothing sleeps and nothing checks: the body in
flight goes on sending up to its tenant cap (12 x up to 120 s), past the 15 min margin. The reviewer's probe shows 5
requests sent at 30-90 s against a 20 s deadline. The check also uses `>`, so a wait ending exactly at `D` is sent.

**Decision: a default-off hook on PoliteFetcher, not a run-scoped wrapper.**
- `PoliteFetcher.past_deadline: Callable[[float], bool] | None = None`: "would a request sent `pause` seconds from
  now be at or after the deadline?" `_wait` (the one function every request goes through: `_raw_get` calls it after
  the block and cap checks, and robots.txt, retries and redirect hops all go through `_raw_get`) becomes: compute
  `pause` (0, or `delay - gap`) exactly as today; if the hook is set and `past_deadline(pause)` -> log
  `{"event": "deadline", "host", "url"}` and raise `DeadlineReached` (moved to `fetch.py`, still a
  `RequestCapReached`; `run.py` re-exports it) before sleeping and before `_last`, `_sent` or `_tenant_sent` change;
  sleep; if the hook is set and `past_deadline(0)` (a sleep that overshot) -> the same raise; then set `_last`. With
  the hook `None` the calls to `clock()` and `sleep` are exactly today's, so Clarksville is byte-identical.
- `run()` installs `fetcher.past_deadline = lambda pause: clock() + timedelta(seconds=pause) >= deadline` (one time
  source: the run's own `clock`, the same one `_read_one` checks the body start against) and restores the previous
  value in `finally`. `_deadline_sleep` and the `fetcher.sleep` swap are deleted. `deadline` without `clock` raises
  `ValueError` before any fetcher call or file access (`frozen-clock-deadline`); so does a naive `deadline` (today).
- Why not the wrapper: a run-scoped wrapper has to patch two public methods on the instance (`remaining` to read 0
  past `D` and `sleep` to refuse a crossing wait) and relies on `_raw_get` calling `remaining()` before `_wait` and
  never sending between the two. A later fetch.py edit can break that silently, which is how this hit happened. The
  hook sits in the one place a request is sent, and costs one `is not None` test on the Clarksville path.
- **Total-answer cap** (`PoliteFetcher.max_answer_seconds: float | None = None`; the national CLI passes 120.0 and the
  4.6 fetcher-kwargs test is updated). Without it a server that drips its body one segment just under `T` apart keeps
  one request open far past `D` (5 MiB at that pace would take days), and urllib's `timeout` is per operation, not per
  request. When set, every body read in `_raw_get` (the 200 answer, the error answer, and `_refusal_decision`'s 64 KiB
  block read, which fails closed to a host block) reads in 64 KiB chunks and raises `FetchFailed` ("answer slower
  than A s", the body's `server-error`) once `clock()` minus the request's start passes `A`. `None` keeps today's
  single `read(max_bytes + 1)`.
- Residual (accepted, recorded in 8): a server that drips its TLS handshake or headers can stretch `T_open` beyond
  2T; the job timeout is the backstop (nothing written, the pages show stale). Legistar is an approved API, not a
  hostile one; the D1 job flags a run killed by its timeout so a repeat is seen. The same holds for **chunked
  framing** (`national-budget/chunked-framing-drip`): on `Transfer-Encoding: chunked`, `read1` also reads the
  chunk-size lines (with extensions, up to 64 KiB) and the trailer with `readline`, many socket reads each up to `T`,
  which the per-read check cannot cut short. The reader checks `clock() - t0 > A` once more after its last read, so
  such an answer fails the fetch (never accepted), but only after the drip ends: X = 360 s does not bound it. The job
  timeout is the backstop; enforcing `A` below http.client (a raw reader, or a per-request watchdog that shuts the
  socket) is in the backlog.

**Margin check (the 15 of 75 min).** The deadline is `start + RUN_SECONDS` where `start` is taken inside the CLI, so
the margin covers: job setup before the CLI starts (checkout of `national-data`, Python, install: at most 3 min, D1
step timeouts), X = 6 min, the writes (about 100 small files, under 1 min), and commit, attest and push after (at
most 3 min, D1 step timeouts). 3 + 6 + 1 + 3 = 13 <= 15, so **`MARGIN_MINUTES = 15`, `RUN_SECONDS = 3600` and
`MAX_BUDGET = 360` hold**. The deadline, not the budget, now bounds time; `MAX_BUDGET` only keeps a full-spend run at
the 10 s floor from always ending on the deadline. D1 requirement: those step timeouts are set (setup <= 3 min, after
<= 3 min); if D1 cannot keep them, the CLI's margin grows by the difference, never the other way.

**Consumers (11).** `fetch.py`: `_wait` (the check), `_raw_get` (calls `_wait` after the cap checks, so a capped or
blocked host never consults the hook; the three body reads take the cap), `robots()` (a `DeadlineReached` on
robots.txt is a `RequestCapReached`: robots cached as capped for the run, later `get()`s raise the cap), `get()`
(redirect hops), the reset and 5xx retries. `run.py`: `run()` (installs and restores the hook; `clock` required),
`_read_one` (body-start check `when >= deadline`; `_classify` maps `DeadlineReached` to `budget-skipped` and stops
the host for the rest of the run), `collect()` (passes both through). `__main__.py`: `_main` (passes `clock=_wall`
and `deadline=start + RUN_SECONDS`), `build_fetcher` (adds `max_answer_seconds=120.0`), and the module docstring
(margin items as above, "the body in flight" bounded by X).

#### 4.4.5 Invariant: freshness stamps move only when a request for that body was sent (`national-freshness/*`)
Family hits: `checked-at-is-first-fetch` (M1), `deadline-stamp-without-request` (CLI delta review).
**Meanings.** Each is the run stamp `s` of one body's read: `clock()` when that read starts (before its first wait).
- `last_attempt_at` (health): `s` of the last read in which at least one request to the body's **tenant** was sent
  (any outcome, including a reset, a 5xx, a 403, or a retry refused by the deadline). robots.txt is a host request,
  not one for the body, so it does not count.
- `checked_at` (feed): the same condition and the same value as `last_attempt_at` ("when we last asked this
  government's source"). The page's "last checked" line (AC4.6) shows it.
- `last_ok_at` (feed and health): `s` of the last read whose outcome is `ok` (every answer the read needed came back
  and the feed bound). Always `<= checked_at`. The stale flag (`STALE_AFTER`, 3 days) is computed from it: data age,
  not check age.
**Rule.** A read sent a tenant request iff `fetcher.remaining_tenant(url)` after the read is lower than before it
(public API; `run()` always caps every tenant first, so neither is None). `_read_one` returns stamp `s` only then,
and `None` otherwise, on every path: the cap pre-check, the deadline before the read, a first wait refused by the
deadline, `RobotsDisallowed`, `HostRefused`/`ProxyRefused` before sending, `TenantBlocked` raised before sending, a
reader refusal before its first `get` (`host_ok`, cache), and `collector-error`. With stamp `None` all three values
stay byte-equal to the last run's (health carried over, kept feed's `checked_at` untouched); outcome, failure count
and streak still follow 3.7 (so `robots` counts as a failure while its stamps do not move: the stale line then
tells the truth that the source was not asked). An `ok` outcome with no tenant request is a bug: recorded
`collector-error`. A previous stamp that is not a valid instant is dropped (`_old_instant`), which is not a change.

**Consumers (17), file:function.**
Writers: (1) `collector/national/legistar_upcoming.py:read_body` writes `checked_at = last_ok_at = s` on `ok` only;
(2) `run.py:_read_one` decides `s` or `None` (the rule above; today it stamps before the read, the bug);
(3) `run.py:_record` `ok` branch (both health stamps = `s`) and failure branch (`last_attempt_at = s or previous`,
`last_ok_at` previous, else the previous feed's); (4) `run.py:_kept_feed` sets `checked_at` only when `s` is not
None; (5) `run.py:run` bare `collector-error` fallback record: must carry each previous valid stamp (`_old_instant`,
each in its own guard) instead of `None`, which today erases a good `last_ok_at` without a request;
(6) `run.py:write_outputs`/`body_file` (pass-through); (7) `sitegen/national_clarksville.py:clarksville_feeds` and
`sitegen/national_pages.py:build_feeds` (M1 Clarksville: `checked_at` is the newest record, `last_ok_at` null; 3.5,
unchanged).
Readers: (8) `run.py:read_previous`; (9) `run.py:budget_order` (health `last_ok_at`: never read or oldest first, so a
body the deadline cut keeps its place at the front); (10) `run.py:_record` / `merge_proposals` (`first_seen = s or
now`, earliest kept); (11) D2 copy step (4.6, not built): copies `checked_at`/`last_ok_at` through `clean_feed`,
`bind_feed` and the schema, never restamps; (12) `sitegen/national_guards.py:bind_feed` and
`schema/daylight-upcoming.schema.json` (instant format, `last_ok_at` nullable); (13) `sitegen/national_pages.py:
build_national` (`last_ok` map -> page directory; forces `stale: false` for daylight only); (14)
`sitegen/national.py:page_directory` (`stale` from `last_ok_at`); (15) `site/static/national.js` card loader
(`g.stale`); (16) `sitegen/national_pages.py:newest_day` + `site/templates/digest/body.html.j2` (`body.newest` from
`checked_at`): **gap for M2**: on a Legistar page `checked_at` is a check time, not the newest record, so D2's page
work (owner frontend-engineer, label from ux-designer) shows "last checked {date}" from `checked_at` and the AC4.6
stale line from `last_ok_at` for non-daylight bodies; Clarksville keeps `body.newest`; (17)
`sitegen/national_feeds.py:render_ics` (DTSTAMP), `atom_entries` (fallback `updated`) and `render_atom` (feed
`updated`), all from `checked_at`, which now moves only when the source was asked.

#### 4.4.6 Tests the fix must add (owner backend-engineer, opus/high: data integrity)
1. Slow answers, one body, several requests: a fake net where each answer advances the wall 15 s and a 20 s deadline
   (the reviewer's probe as a test; the fetcher built with `wall`/`clock` from the same fake): every request starts
   before `D`, at most one ends after it, the body records `budget-skipped`, later bodies too, outputs written.
   Parametrised so the deadline falls before robots.txt, between a 5xx and its retry, between a reset and its retry,
   and between a 3xx and its hop: none of those is sent.
2. A wait that would end exactly at `D` (`>=`) and one that would cross it (Crawl-delay 30 s): `sleep` never called,
   no request, `_sent` and `_tenant_sent` unchanged.
3. Refused first wait keeps stamps: a body with previous health and feed whose first wait is refused: health
   `last_attempt_at`/`last_ok_at`, failures and streak, and the kept feed (`checked_at` included) equal the last
   run's. Same for the cap pre-check, `robots` (failure count +1, stamps unchanged) and a `collector-error` raised
   before any `get`.
4. First tenant request sent, its retry refused by the deadline: `last_attempt_at` and `checked_at` = the read's start,
   `last_ok_at` unchanged, outcome `budget-skipped`.
5. `ok` read: all three equal the read's start stamp, not the run's `now`.
6. `_record` raising: the fallback record keeps the previous valid `last_ok_at` and `last_attempt_at`.
7. `run()` and `collect()` with `deadline` and no `clock` raise `ValueError` before any fetcher call or file access;
   the hook is restored after `run()` returns and after it raises.
8. Slow body: with `max_answer_seconds` set, a fake answer whose chunks each advance the clock 50 s raises
   `FetchFailed` (body `server-error`); with it `None` the same answer is read whole.
9. Clarksville unchanged: every non-national test that uses the fetcher (`grep -l "collector.fetch\|PoliteFetcher"
   tests/`, e.g. test_cities, test_days, test_rpc_daily, test_rpc_backfill, test_county_committees, test_daylight,
   test_round2_polish) passes with no edits; a spy test shows that with both new fields `None`, `_wait` makes the
   same `clock()` and `sleep` calls as before and the body is read with one `read(max_bytes + 1)`; the full suite
   passes; the reviewer's probe (`probe2.py`) shows no request at or after 20 s.

### 4.5 Legistar upcoming reader (`collector/national/legistar_upcoming.py`, M2)
- `events_url(client, body_id, start, end) -> str` (`$filter=EventBodyId eq N and EventDate ge ... lt ...`).
- `agenda_state(event, final_statuses) -> "final" | "not-final" | "not-posted"`.
- `meeting(event, items, tz) -> dict` in 3.5's shape; `items` only for final agendas of a government whose entry says
  `items: shown`; for any other the items request is never made and `item_count` is null (a count would need the same request; if the
  spec wants counts for school boards that is a separate decision, not a default). `may_be_incomplete = true`.
- `run(directory, fetcher, budget, now) -> (feeds, health, proposals)`; never raises on one body's failure.
- Items only when `is_shown(entry)`, only for the entry's `client`/`body_id` (events with another `EventBodyId`
  dropped and counted), `review` stamped, `bind_feed` before writing; cache rules in section 11.1 rows 18-19 (M2).
- As built (C2, 2026-11-19): `read_body(entry, fetcher, now, cache_root) -> BodyRead(feed, proposals, counts)` reads
  one body and raises (`ReadError.kind` is a 3.7 `last_error` value; fetcher exceptions pass through); `run` (budget
  order, health, never raising) is C3's, around it. `prune_cache(directory, cache_root)` is row 19's first step.
  `final` is an exact match of `EventAgendaStatusName` against `final_statuses` (default all of
  `LEGISTAR_FINAL_STATUSES`), not ADR 0013's `^final\b` regex: fail closed. Proposals for a name that is neither
  final nor `Draft`. Meeting id `<date>-e<EventId>`; `title` is `EventComment` or the fixed `Meeting`. Cache file
  `{schema: daylight-legistar-cache/1, review, body, event_id, last_published, items}`, written only from the bound
  feed.
- As built (C3, 2026-11-19): `collector/national/run.py`. `run(directory, fetcher, budget, now, *, previous_feeds,
  previous_health, previous_proposals, cache_root, clock, tenant_budget=12) -> RunResult(feeds, health, proposals,
  outcomes)` (`outcomes`: body id -> `ok` or its `last_error`, the run log); `collect(data_root, ...)` reads the last
  outputs, runs and writes `bodies/`, `health.json`, `proposals.json`. `prune_cache` runs first. Each read is stamped
  by `clock()` as it starts (default `now`): `checked_at`, and on success `last_ok_at`, but only when the read sent a
  request to the body's tenant (4.4.5); a failed read keeps its last good feed rebound to the current entry with the
  new `checked_at`; a body not read, or read without a tenant request, keeps its stamps and feed unchanged. A
  `TenantBlocked` (tested before `HostBlocked`) stops its tenant and denies `<client>.legistar.com` for the run;
  another `HostBlocked`, or robots.txt that could not be read (`robots_refused` in the log), marks the rest
  `host-stopped`, as does robots.txt answering a server error (fetcher `robots_unreadable(host)`); a cap marks them
  `budget-skipped`, as does the run's wall-clock `deadline` (4.6, invariant 4.4.4). After 3 failures in a row of the same one of
  `not-enabled-suspected` / `token-suspected` / `robots` (`failure_streak`), a `status` proposal names the `cant-cover` reason it suggests; a good read clears it. Proposals
  read back are re-checked (status name pattern, `allowed_url` for the body's client). `collect` refuses a symlinked
  data root, `bodies/` or `cache/` before reading anything; body files drop `body.full_url`. The directory is never
  written.

### 4.6 M2 workflow requirements (D1 `national-update.yml`, D2 copy step; from security review S2a)
These were "needs verification in D1/D2" in `docs/reviews/security-review-daylight-national-s2a.md`; they are
requirements, and S2's D1/D2 review checks each.
- **D1 fetcher.** The collect job builds the fetcher as `PoliteFetcher(allowed_hosts=("webapi.legistar.com",),
  max_bytes=lu.MAX_RESPONSE_BYTES, ...)`. The defaults (`ALLOWED_HOSTS`, `MAX_BYTES` = 200 MiB, 40 times
  `MAX_RESPONSE_BYTES`) are the Clarksville collector's and must not reach the national job.
- **D1 logs.** Never print `fetcher.log`, an exception's `str(err)`/`repr(err)` or a traceback of a fetcher or reader
  exception to the public CI log, a step summary or an artifact, and never commit them: they carry up to 200
  characters of a 403 body and the Server and Location headers (4.4.2's block reason). The job prints only
  `RunResult.outcomes` (body ids and 3.7 kinds) and counts; its entry point catches `Exception` and prints only the
  exception's type name and the body id.
- **As built (D1 entry point, 2026-11-19):** `python -m collector.national DATA_ROOT [--budget N] [--directory
  PATH]` (`collector/national/__main__.py`; no option abbreviations). Budget default 300, 1 to 360: the job's 75
  min timeout less a 15 min margin (setup, the body in flight, writes, commit and attest) is 60 min, at the 10 s
  floor (`national-budget/max-no-margin`). **Deadline** (`national-budget/no-wall-deadline`): the run stops reading
  60 min after it starts by the wall clock, whatever the request count (a robots.txt Crawl-delay above 10 s
  stretches every wait): `run`/`collect(..., deadline=)` record the bodies not read, and a body whose fetcher wait
  would end past it (`DeadlineReached`, a `RequestCapReached`, raised before the request is sent), `budget-skipped`,
  and the outputs are still written. **Superseded in part by 4.4.4** (`post-deadline-request`): the check moves from
  a `sleep` wrapper into the fetcher's `_wait` (hook `past_deadline`, every request), `>=` not `>`, `clock` required
  with `deadline`, and `max_answer_seconds=120` bounds the request in flight; margin and 360 cap re-checked there. stdout: `body <id> <kind>` per body and one `counts ...` line; a failed run
  prints `failed: <type name>` (plus `body <id>` for `HostNotApproved`, which carries a checked `gov`) to stderr and
  exits 1. Exit 0 a completed run with a body read `ok` (or none to read); **3** a completed run, outputs written,
  with any `collector-error` or no body `ok` (`cli-exit/silent-all-failed`: D1 commits the outputs and flags the
  run); 2 bad arguments; 130 interrupted.
- **D1 data path.** The job checks `national-data` out at a path it creates itself (a fresh `actions/checkout` with
  `path:` into a new directory), never through an existing `data/` tree, because `check_data_root` checks the data
  root, `bodies/` and `cache/` but not their parent `data/`.
- **D2 copy step.** For each kept body file: parse per 4.4.3 (any error = file missing), then `clean_feed`, then
  `bind_feed` against the current directory entry, then the schema; only that output is written to `digest/`. The
  collector's files are not trusted as cleaned: `_kept_feed` (`run.py:178-191`) rebinds but does not re-run
  `clean_feed` or `allowed_url`. The copy step never raises on data (section 12): after `bind_feed`,
  `withheld_stripped > 0` gives `withheld-items`, a bad `date` `bad-date`, a bad instant `bad-instant` (each
  `stale_feed`, one `::warning::` with id, word and count); only the reviewed entry's R5 keys raise `CopyError`, and
  those are checked in the load phase. It runs inside tier 1 of the three phases (4.3 "As built (B-ISO)").
- **M4 writers.** The ICS and Atom writers trust their input, so M4 passes them only feeds that came out of the D2
  step above (bound feeds).
- **As built (D1, D2; devops-engineer, 2026-11-20).** `.github/workflows/national-update.yml`: `gate` (contents
  and attestations read: national-data's head N is the pinned seed or attested by `national-update.yml@refs/heads/main`;
  no branch yet = clean no-op), `collect` (main only, contents read, no token; code and N in new folders `code/` and
  `national/`; step timeouts 1+1+1 before the CLI, 69 for it, 2 after, job 75 = `JOB_MINUTES`; the CLI runs with
  workflow commands stopped and without GITHUB_OUTPUT/ENV/PATH/STEP_SUMMARY), `push` (the only writer: one commit on
  N, data/national/** only, attest, then fast-forward push), `report` (one fixed-title issue on failure, timeout or
  exit 3). One tree helper (`national_check`) in both jobs and in `daily-update.yml`. D2: the daily gate's soft step
  "Find the newest attested national-data" (first-parent, at most 10 commits, same pinned identity; the seed is never
  read) feeds `national_sha`; the update job checks N out into `.national-data`, moves `data/national` to
  `$RUNNER_TEMP/national` (never into `data/`), and passes it as `RECORDS_NATIONAL_DATA` to the two build steps;
  `sitegen/national_copy.py` is the copy step, called by `national_pages.build_feeds` only while the switch is on.
  Tests: `tests/test_national_workflow.py`, `tests/test_national_copy.py`.

## 5. Key flows
1. **Lookup (M1):** `/digest/` loads (directory embedded; a page-view count if counting is on, path only; the saved
   list is drawn from `daylight.us.list` if present) -> submit -> sandboxed `geo-frame.html` (4.0) JSONP to Census -> answer posted
   to the page -> `classify` -> (pick if several) -> `governments` -> list drawn on the same page (URL and title unchanged) ->
   `saveList`. Requests carrying the address: one, to `geocoding.geo.census.gov`.
2. **Request it (M1):** "Request it" on a card opens the in-card form -> email (+ optional ticked others) -> one
   no-cors POST to Buttondown with `email` and one `req-<id>` per government -> Sent state on each ticked card,
   `markRequested` -> Buttondown's confirmation email -> person taps the link -> (`digest/requested.html` or the
   email's own label) -> confirmed subscriber with `req-` tags. The morning note ignores them (B7).
2a. **Just count me (M1, only if `DaylightCount.available`):** tap -> one GoatCounter event `count-<id>` -> Done
   state, `markCounted`. No email, no address, no Buttondown call.
2b. **Forget this list:** removes the three storage keys, redraws the entry page empty.
3. **Coming-up page (M1):** static page built from the government's JSON; "last checked" line from `checked_at`; stale
   line when `last_ok_at` is more than 3 days old (UX has a second wording past 7 days: both are build-time).
4. **Collection (M2):** `national-update.yml` -> fetcher with tenant rule and budget -> per body: events -> state ->
   items if final and changed -> feeds, health, proposals -> push `national-data` -> attest. Daily deploy reads the
   newest attested `national-data`.
5. **Weekly email (M4):** sender plan reads feeds + subscribers' `wk-`/`wkt-` tags -> editions -> merged stamp ->
   one filtered email per edition. Brian approves the sample and first send.

## 6. Non-functional
- **Privacy:** AC1.2 to AC1.3 are tested in a browser test (the existing `tests/address_browser.js` pattern) for the
  seven spec addresses plus CT, MA, NY, PA and VA ones: request log has the address only in the Census request; the
  page URL and title never hold it; storage holds only the three keys of 3.8 with the shapes there (no address text);
  after a form send the Buttondown post holds exactly `email` and `tag` fields; after a count tap the GoatCounter
  request holds exactly `p`, `e`, `rnd`. Outbound links use `rel="noopener noreferrer"`. The Method page's section
  "Daylight Digest" lists the three keys, the counter event and what GoatCounter sees (UX section 9).
- **CSP on `digest/index.html`** (delta to ADR 0013 decision 2): `script-src 'self'` (the Census is not in it),
  `frame-src 'self'`, `form-action 'self' https://buttondown.com` ('self' for the Menu drawer's search form, as on
  every page; Buttondown only while the morning note's form is enabled, its origin), `connect-src https://buttondown.com
  https://<code>.goatcounter.com` (the second only while analytics is on). `digest/geo-frame.html` carries the
  frame CSP of 4.0. Static digest pages carry the site's normal CSP (`connect-src 'none'` or GoatCounter only, as
  `count.js` needs). A site check (`digest/csp`) holds each of these per file.
- **Performance:** digest pages under 100 KB with the directory embedded in M1; one Census request per lookup.
- **Politeness and scale:** ADR 0013 decision 6 budget; capacity about 100 bodies a run, 200 a day.
- **Observability:** `health.json` and `proposals.json`; a fixed-title issue when more than 20% of covered bodies are
  stale (devops, M2). Census outages show in the browser only (we can't see them; accepted).
- **Security:** CSP per page (above); verbatim text escaped (Jinja autoescape) and `{{`/`{%` neutralised in anything
  an email template will hold (as the morning sender does); ICS by our own escaping writer (3.6); every outside URL
  through `https_link` plus a host allowlist (3.5); every id that becomes a path or tag matches the id regex first,
  in collector and builder; item text only for `items: shown` governments (section 11). M2 workflow
  (`national-update.yml`, finding 6, `national/writer-token-scope`): the collect job has `contents: read` and no
  token; a separate push job holds `contents: write`, writes only `data/national/**` to `national-data`, and the
  deploy gate pins `--cert-identity` per workflow and branch. Tag consent (finding 2): anyone can post any tag for a
  known email, so `req-` counts are advisory input to Brian's decision, never an entitlement; `wk-` tags need their
  own consent design before M4.

## 7. Clarksville checks (done 2026-11-19, from code and data on this branch)
- County Commission: `data/county-agendas/agendas.json` meetings hold `items[].title` as printed, whitespace joined,
  hyphenated line-end words joined (`collector/county_agenda.py` lines 365-393, 451), with `number`, `printed`,
  `section`, `page`, and `sources[].url`. Usable as is for AC4.2.
- City Council: `facts.json` meetings carry `agenda_url` and `agenda_source_id`, but `item_events` come from minutes
  only (1,759 motions and 2,405 roll calls, 0 events from agenda sources). Upcoming council items are **not** stored.
- Neither stores a meeting time. `time` is null for both in M1 ("Time not listed here").
- Data on this branch was last collected 2026-11-10; the live `records-data` copy is newer.

## 7a. The header, the switch and "Clarksville stays byte-identical"
Facts read from `site/templates/_header.html.j2` and `qa/site_checks.py` (`check_header` line 2242, `check_switch` line
2159): the header is one template, identical on every page except for a `root` prefix; `header/same-on-every-page`
fails any page whose header differs from the most common one, and requires the moon (`sky_place`), the date line and
the `sky-in` "in <place>" text; `switch/on-every-page` requires exactly one "Show records from" switch between the
header and `<main>` on every page, with options from `config/site.yml`.
**Digest header variant (UX D1).** `_header.html.j2` reads one optional variable, `digest_header` (default false; set
only by the national builder's templates). When true: the plate place reads the label `digest.place` ("United States");
the moon frame is omitted; the date line prints the date with no " in <place>" span. When false the template renders
exactly as today (the new code sits inside `{% if %}` tags written so Clarksville output is unchanged byte for byte;
B13's golden test proves it).
**Check changes, scoped by path prefix `digest/` (task B13), never a blanket skip:**
- `header/same-on-every-page`: pages outside `digest/` are checked exactly as now. Pages under `digest/` must each hold
  one header equal to the usual header after three named substitutions (plate place -> `digest.place`; moon frame
  removed; the `sky-in` span removed). A digest page with the Clarksville header, or with any other difference, fails;
  the `want` list for digest pages drops only the moon. The two scripts and the date link rule still apply to all.
- `switch/on-every-page`: pages outside `digest/` keep exactly one switch and the same options (no Digest option is
  added: the switch lists Clarksville bodies, and its all-pages comparison is unchanged). Pages under `digest/` must
  have zero switches. The "coming cards" and hub loop reads only non-digest targets.
- Any other `qa/site_checks.py` check that flags a digest page when the build runs with `national.enabled` is listed by
  B13 with a proposed scoped exemption in the PR; the manager decides, and each exemption names the prefix.
**What "byte-identical" means.** `national.enabled: false`: every output file equals a build of `main` at the same data.
`national.enabled: true`: the diff from the off build is exactly (a) new files under `digest/`, (b) the one front-page
line, (c) the Menu group, which is in the footer list that `nav.js` copies into every page's drawer, so it changes the
footer of every existing page by the same fixed fragment (decision N1), (d) `site/static/` gains `national.js`,
`us-count.js` and `digest.css` (off, the build does not copy them; `digest.css` is the digest pages' own stylesheet,
linked after `style.css` by the pages under `digest/` only and never by the Census frame or an existing page, so
`style.css` is the same file either way; it names no URL, so the pages' `style-src-elem 'self'` covers it), and (e) `static/pages.js` also lists the digest pages (so a report
from a digest page names it). The golden test removes (b) and (c) by their exact strings and requires the rest to be equal.

## 8. Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| FUNCSTAT or class codes behave differently than assumed outside TN | medium | B2 confirms from TIGER docs; hand table; QA addresses in 6 states |
| Census layer names change with a new vintage | low-medium | read by exact name; a browser test with a recorded answer; the page shows the error state, never a guess |
| Buttondown re-submit does not add tags for existing subscribers (R-A) | medium | Q2 tests before M1 live (gates R1). If a re-submit ADDS tags: security finding 2 stays medium (anyone can tag a known email; counts advisory). If it REPLACES tags: high, blocks R1, and the morning-note subscribers' `note-` tags are at risk; then M1 ships the counter only, or requests use a second Buttondown newsletter (a Brian decision, check cost first, hard stop 3) |
| The no-cors form post looks sent but Buttondown refused it (R-B) | medium | Q2 posts from the live page with a team address and checks the email and tag arrive; fallback is the plain native post (4.2) |
| Confirmation cannot redirect to `digest/requested.html` (R-C) | medium | the newsletter-wide confirmation email carries the label; Brian sets it in his dashboard |
| `count-<id>` taps inflated by a script, blocked by ad blockers (R-D) | certain | report labels them "anonymous taps, unverifiable, a lower bound in one way and inflatable in the other"; never added to email counts; Brian's R8 judgment only |
| One newsletter's confirmation email reads wrong for requests | medium | ux-designer rewrites the newsletter-wide confirmation text to fit both |
| Menu group changes the footer of every Clarksville page (N1) | certain | fixed fragment, exact-string golden test; or drop the group in M1 and keep the front-page line only |
| Legistar 403 body shapes unknown | high | first contact for a new body runs alone (probe mode) and is recorded as a fixture |
| Shared `national-data` provenance doubles ADR 0011 surface | medium | security review of D1 and D2 |
| Metadata clobber between morning and weekly senders | high if built separately | one sender package, merged object, shared concurrency (ADR 0013 decision 8) |
| City Council shows no items in M1 | certain | plain label and agenda link; B9 later |
| `national-update.yml` collect job: code execution there (a parser bug on a hostile Legistar answer) could read `ACTIONS_RUNTIME_TOKEN` and save a main-scoped Actions cache that `daily-update.yml`'s update job later restores (security S2b finding 6, `national-ci/collect-runtime-token-cache`) | low | **accepted residual** (S2b): the collect job has no repository token and contents read only; the update job's own PDF parsing carries the same exposure today; `national-update.yml` saves no cache (test 12.3 #10 keeps it so); revisit if a cache step is ever added to either workflow |
| A national step degrades every day and nobody looks (section 12 tier 1 and 2 turn failures into stale pages) | medium | each degrade prints a fixed `::warning::`/`::error::` line; before the switch goes on with a collected entry, the daily run opens one fixed-title issue on `national: degraded` or any degraded government state (task D-ISO-9, with S2b ruling 5's >20% stale issue) |
| A server drips its TLS handshake, headers or chunked framing (chunk-size lines, extensions, trailer), stretching the request in flight past X = 360 s (4.4.4) | low (Legistar is an approved API) | job timeout is the backstop (nothing written, pages go stale); a dripped chunked answer still fails the fetch by the reader's final `A` check; D1 flags a run killed by its timeout so a repeat is seen; then the margin grows or `A` is enforced below http.client (backlog). **Accepted residual** (`max_answer_seconds` is checked above http.client, between reads, not inside one; S2b re-confirmed): it can only fail a national run, never a Clarksville one (section 12 row 23) |

## 9. Assumptions
- AS1. Spec v2's M1 scope is as the manager's brief states (lookup, statuses, Request it, What we cover, Clarksville and
  Montgomery County covered, coming-up pages); national email waits.
- AS2. Brian's capacity decision (manager relay, 2026-11-18 11:32 PM CT) holds; the upgrade itself stays his action.
- AS3. The pages live under `digest/` on the existing Pages site and domain (UX D4). The security review's `/us/`
  names (`/us/geo-frame.html`, `/us/b/*`) map to `digest/geo-frame.html` and `digest/<st>/*`.
- AS4. CMCSS stays "can't cover" in M1 (AC2.4). Note for the PM: Daylight already lists CMCSS board meetings with
  agenda links and line counts from the county's page; a "covered, meetings only" status is possible later.
- AS5. Counter event name `count-<gov id>`, sent only by the no-email tap (not by the email form, which Buttondown
  already counts by tag). Chosen so the two signals are never added together.
- AS6. M1 writes the per-government JSON and the page; ICS and Atom are M4 (UX header, spec v2.1).
- AS7. The state folder is the lowercase USPS code from a `state` field in the directory.

## 10. Decisions and deltas this version needs (owner: manager unless named)
- N1. **Menu group on every existing page.** The design's D3 adds a "Daylight Digest" group to the Menu, which is the
  footer list on every page. With the switch on, every Clarksville page's footer changes by one fixed fragment.
  Recommended: accept (the exact-string golden test keeps it honest). Alternative: no Menu group in M1, front-page
  line only; zero change to other pages. Default if no answer: accept.
- N2. **Device storage holds id and Census name, not ids only.** Design Q3 says ids only, but a government with no
  directory entry (most of them) has no name anywhere else, so the saved list could not be redrawn. The name is the
  public name of the id; no address is kept. Recommended: accept; the Method page says "the names and IDs of the
  governments". Needs the ux-designer's copy check ("only that list of governments is kept" stays true).
- N3. **ADR 0013 deltas (the ADR is not edited here; PM or manager records them).** Decision 2: the lookup frame is the
  static `digest/geo-frame.html` with its own CSP, parent `script-src 'self'` (security finding 1), and the Buttondown
  post adds `connect-src https://buttondown.com`. Decision 5: the counter is in M1 (not "after M1"), the event is
  `count-<id>` from the no-email tap, and it is built as `us-count.js` rather than a `count.js` edit. Decision 9/C2:
  withheld is a directory field, not an `sd*` rule (section 11).
- N4. **Copy note for the ux-designer.** The counter's Done text "Counted, with nothing about you" is stronger than 3.9
  supports (the government's name is sent, and GoatCounter sees the request's IP). Suggested: "Counted. Only the name of
  the government was sent."
- Q-A (needs Brian's Buttondown dashboard, free if the setting exists): can the confirmation redirect point to
  `digest/requested.html`, and can the newsletter-wide confirmation text be edited? Recommended: yes, Q2 checks both;
  default if not possible: the label goes in the confirmation email or the page says nothing more than the design's
  "Check your email" text.
- Security note (finding 11): Q2 also confirms Buttondown's firewall and IP filtering are on (free), and
  `tools/national/request_report.py` ignores `req-` ids not in the directory.

## 11. Invariant: item text is published only for governments we have said so for (`privacy-withhold/national-prefix`)
v3, software-architect, 2026-11-19: loop-limit re-plan after the fourth hit in family `privacy-withhold` (id prefix;
body-name heuristic; cross-layer `also`; reviewed pair with an unbound source, `privacy-withhold/reviewed-pair-unbound-
source` and `privacy-withhold/alias-on-shown`, `docs/reviews/code-review-daylight-national-m1.md`). Where 3.2, 3.5, 3.7,
4.3 or 4.5 differ from this section, this section wins; 11.5 lists the edits they need.

**Invariant.** A person's or child's name reaches published bytes (a page, a JSON file, a feed, an email, the
`national-data` branch) only through item text (`items[].text`, `items[].number`). Item text is read, stored or
published for a government only when (a) its directory entry says `items: shown`, (b) that whole entry, normalized,
has the digest pinned for that government in `SHOWN_REVIEWED` by a reviewed code change, and (c) the text was read
from the source that entry names, under that digest. Everything else is withheld, and `shown` stays refused for every
`sd*` id. Consequence, true by construction: **an edit to `directory.yml`, `gov-flags.yml`, `labels.yml`, `site.yml`,
`council.yml` or `data/` alone can narrow what is published, never widen it.** Why the earlier fixes failed: each
pinned one field (prefix, name, then the (gov, name) pair) while the meaning of `shown` depended on other fields
(`platform`, source keys, `also`, the `daylight.body` mapping). The digest pins every field, including ones added later.

### 11.1 Every input and consumer, config to published bytes
| # | Input or consumer | Decides or carries | Bound by (v3) | Checked at |
|---|---|---|---|---|
| 1 | `directory.yml` `items` | decides | `shown` needs a `SHOWN_REVIEWED` row whose `entry` equals the entry's canonical form; missing = withheld; `withheld` needs no review (narrowing) | load |
| 2 | `gov`, `body_name`, `state`, `status` | whose page | in the digest; `shown_refusal` still runs (no `sd*`, a general layer, ASCII, stem denylist unless `denylist_ok`) | load |
| 3 | `also` | attaches other Census ids' cards to this entry (pagedir `alias`, read by `national.js`) | in the digest (sorted); same layer; unique across `gov` and `also` | load |
| 4 | `platform`, `daylight.{body,full_url}`, `legistar.{client,body_id,tz,final_statuses}`, `host_ok` | which source | in the digest; one covered entry per source key (`daylight:<body>`, `legistar:<client>:<body_id>`) | load |
| 5 | `official_url`, `checked`, `checked_url`, `checked_doc` | links only | in the digest (cost: re-checking a shown entry needs a digest update; accepted, shown entries are few) | load |
| 6 | any key added later | unknown | in the digest automatically (every key is hashed; unknown keys stay refused) | load |
| 7 | `SHOWN_REVIEWED` (`sitegen/national.py`) | decides | a code change reviewed by `code-reviewer`; checklist: read the row's own `entry` text in the diff (every field it vouches for, above all `platform`, `daylight.body` or `legistar.client`/`body_id`, and `also`), whatever earlier PRs did to the YAML, and its source comment (one source per `also` id); one row per `gov` (security `privacy-withhold/review-row-opaque`) | review, test |
| 8 | `gov-flags.yml` hide, show, rules, lines | only whether a Census unit makes a card | never maps a unit to an entry and never names `items`: closed key sets (`_unknown`); pagedir `alias` is built only from directory `also` | load, test |
| 9 | `labels.yml`, `body_name` text | curated words, not item text | reviewed as text in their own PR; outside this invariant | - |
| 10 | `site.yml` `county_key`, `council.yml` `body_key`, `calendar` | map `daylight.body` to stored data | items flow only by the county route: the adapter fixes `COUNTY_BODY_KEY = "county"` in code and raises `FeedError` unless `config.SITE["county_key"]` equals it and no council's `body_key` equals it; council feeds never carry items (`not-read`) | adapter |
| 11 | `data/county-agendas/agendas.json`, council facts and listing | carry text | already published by Clarksville's own pages; national republishes the stored titles byte for byte (B3 test) for the entry bound by 1-4 and 10 | adapter |
| 12 | `sitegen/national_clarksville.py clarksville_feeds` | reads text | reads stored items only when `is_shown(gov)`; stamps `review` (11.2) | adapter |
| 13 | `sitegen/national_guards.py` | the shared gate | `is_shown(entry)` is the one predicate every consumer calls; `bind_feed(feed, entry)` is the last gate before any write; `clean_feed` cleans and never decides | build, collect |
| 14 | `schema/daylight-upcoming.schema.json` | shape | top-level `review` required, null or `^[0-9a-f]{64}$`; `allOf`: `review` null means every meeting has `items_withheld: true`, `items: []`, `item_count: null` (existing `allOf`s stay) | every write |
| 15 | builder B4 `build_national` (`sitegen/national_pages.py`) | writes | `.json` and `.html` only from `bind_feed` output, only for a feed whose `body.id` is a covered directory entry; the page prints items only from that bound object | build |
| 16 | M2 copy step (`national-data` to `digest/`) | carries text, untrusted | `bind_feed` strips items unless the entry is shown now and the file's `review` equals the current digest (covers the runs between a reviewed source change and the next collect); a `body.id` or `platform` mismatch makes the file missing (page stale) | build |
| 17 | embedded page directory, `national.js` | no text; card mapping | `alias` only from row 3; `national.js` maps a unit only through pagedir `alias` | build, test |
| 18 | M2 Legistar collector (`collector/national/`) | reads text | loads only through `load_directory`; items request only when `is_shown` and only to the entry's `client` and `body_id`; drops (counts) any event whose `EventBodyId` is not `body_id`; stamps `review`; `bind_feed` before writing `bodies/<id>.json` | collect |
| 19 | `national-data` cache `data/national/cache/<id>/` | stores text | each file records `review`; a file with another `review` is a miss and is deleted; each run first deletes `cache/<id>/` for every body not shown | collect |
| 20 | `national-data` git history | stores text | a body shown under a review later found wrong keeps its old text in branch history; removal is a history rewrite (hard stop 2, Brian). Accepted residual: the review is the gate | - |
| 21 | M4 ICS; M4 Atom, weekly email, future app, exports | publish | ICS carries no item text (3.6); the others read only the bound published JSON | test |
| 22 | Clarksville morning note | not a consumer | reads Clarksville data and `note-` tags only (AC3.7, B7); must stay so: the sender imports no `sitegen.national*` module | test |
| 23 | run logs, errors, health, proposals | ids, fixed kinds (3.7), instants and counts; a proposal also carries `observed`, which may be a source status name (`STATUS_NAME_RE`: at most 60 characters, `[A-Za-z0-9 ._()/&-]`, per 3.7), and `evidence_url` (an `allowed_url` for the body's client, capped at `MAX_URL`, security S2a finding 6) | no other answer text, never item text (B3 review holds); the fetcher's in-process `log` and exception text do hold a 403 body snippet and headers, so they never reach `national-data`, a commit or a public CI log (4.6) | test |
| 24 | integrity of `national-data` files | forged text with a correct digest (the digest is public, not a MAC) | D1/D2 attestation, not this invariant | deploy |

### 11.2 The fix (owner backend-engineer, opus/high per the data-integrity rule)
- `sitegen/national.py`: `ShownReview(gov: str, entry: dict, denylist_ok: bool = False)`, one row per `gov`, `entry`
  the readable canonical entry (`norm_entry`, so the row's own diff shows every field it vouches for; security
  `privacy-withhold/review-row-opaque`), `digest` a property (`review_digest(entry)`), each row commented with its
  source link, the source for each `also` id, and the review date. `review_digest(e)`:
  `sha256` hex of `json.dumps({"schema": DIRECTORY_SCHEMA, "entry": norm(e)}, sort_keys=True, separators=(",", ":"),
  ensure_ascii=True)`, where `norm` is the raw `safe_load` mapping with every key kept, `also` defaulted to `[]` and
  sorted, `items` defaulted, and every `date` written as ISO text (so YAML key order, `also` order and a quoted date
  do not change it; `norm_entry` of a loaded entry leaves out its `review`). `load_directory` computes the
  canonical entry after every other per-entry check; for `items: shown` it calls `shown_refusal(gov, body_name,
  canonical)`, which adds "the row's `entry` must equal it" to today's checks; the error names the changed keys and
  prints the whole canonical entry as the row to review and paste. The loaded entry gains `review`: the digest when
  shown, else `None`. After the entries: refuse two covered entries with one source key (row 4).
- `sitegen/national_guards.py`: `is_shown(entry) -> bool` (`items == "shown"` and `review` is a 64-hex string);
  `bind_feed(feed, entry) -> (feed, BindCounts)`: raises `BindError` (new, in the guards module, which imports only
  `config`) unless `meetings` is a list of objects and every top-level key is one the schema names, and if `body.id
  != entry["gov"]` or `body.platform != entry["platform"]` (an error repeats an id only when `id_layer` accepts it,
  else `<bad id>`, and any other value only up to 40 characters); rewrites `body` (id, name, tz, official_url,
  platform, full_url) from the entry; keeps items only when `is_shown(entry)` and `feed["review"] == entry["review"]`,
  else empties every meeting (`items: []`, `item_count: null`, `items_withheld: true`) and sets `review: null`; for
  an entry that is not shown also sets each meeting's `title` to the fixed `Meeting` (`title_ours: true`) and nulls
  `time` and `agenda.status_as_posted` (security `privacy-withhold/free-text-outside-items`); counts
  `withheld_stripped` (entry not shown) and `review_mismatch` (shown, other digest). So a published `review` is
  non-null exactly when the file carries items read under that review.
- Adapter: `_shown` becomes `is_shown`; `_feed` writes `review`; `COUNTY_BODY_KEY` check (row 10).
- Checks run at load (rows 1-7, source uniqueness), adapter (10-12), build (`bind_feed` then the schema, 14-17),
  collect (18-19, `bind_feed` again). D2's copy step (`national_copy.copy_feed`) never raises on
  `withheld_stripped > 0` (a collector bug, or a file collected while the entry was shown and read after a PR narrowed
  it to `items: withheld`): it returns `stale_feed(entry)`, sets `CopyCounts.state = "withheld-items"` and prints one
  `::warning::National pages: <id>: withheld-items, withheld_stripped=<n>` (id and count only, never the file's
  text); the build completes and nothing of the file is published (security S2b finding 1,
  `national-isolation/withheld-stop-holds-site`; section 12). Raising would un-publish nothing (`national-data` is
  public, 11.1 row 20) and would hold the narrowing PR's own deploy. It only logs `review_mismatch` (expected for one
  run after a reviewed change).

### 11.3 Tests (each route closed; fixtures: a withheld `place-` "Youth Council", an `sd*` entry, and the sentinel
item text `SENTINEL-ITEM-TEXT` in every source fixture)
1. Shipped: every shown entry's digest equals its row; one row per `gov` (`tests/test_national_directory.py`).
2. Mutation sweep, a one-entry directory per shipped shown entry: change each key in turn to another valid value
   (body_name, official_url, checked, checked_url to checked_doc, `daylight.body`, `daylight.full_url`), add one
   same-layer `also` id, and swap the `daylight` block for a `legistar` block with `host_ok`: each is refused naming
   the digest. The same edits with `items: withheld` load.
3. Digest canonical form: YAML key order, `also` order and quoted vs plain `checked` give one digest.
4. Two covered entries with one `daylight.body`, or one Legistar `client` and `body_id`: refused.
5. Adapter: `county_key` monkeypatched to `city`, or a council `body_key` of `county`: `FeedError`, no feed; feeds
   carry `review` (digest when shown, null when withheld); the schema refuses `review: null` with any item.
6. `bind_feed`: withheld entry with items, stripped and counted; shown entry with a stale `review`, stripped and
   counted; `body.id` or `platform` mismatch, `BindError`; shown and matching, unchanged.
7. Builder sweep (B4): build every output from the fixtures, including a copied M2 file with a stale `review`;
   `SENTINEL-ITEM-TEXT` appears only in the bound shown government's `.json` and `.html` (never the pagedir,
   `index`, `covered`, `requested` or another government's files); the page's items equal its JSON's. M4 extends
   the sweep to `.ics`, `.xml` and the weekly email.
8. Pagedir `alias` equals the union of loaded `also` sets; a gov-flags entry with an `alias` or `items` key is
   refused.
9. Collector (C2, C3): a withheld entry makes no items request (recorded fetcher) and leaves no cache files; a stale
   `cache/<id>/` for a now-withheld body is deleted; items are requested only for the entry's `client`/`body_id`; an
   event with another `EventBodyId` is dropped; a cache file with another `review` is a miss.
10. Single reader: no module but `sitegen/national.py` opens `directory.yml` (a source scan of `sitegen/`,
    `collector/`, `scripts/`); the morning-note sender imports no `sitegen.national*` module.

### 11.4 Alternatives considered
Explicit pins in `ShownReview` (platform, source keys, `also` set): readable, but every new key must be remembered,
which is how this family reopened. Treating a mismatch as withheld instead of refusing: safe, but silent; refusing
fails the PR's own checks before merge, as every other 3.2 rule does. Signing the file: needs a key in CI (hard stop
5) for no gain over code review.

### 11.5 Edits other sections need (manager or the engineer, in the fix PR)
3.2: the pair rule becomes the digest rule plus source-key uniqueness. 3.5 and 3.7: top-level `review` (11.2); 3.7
cache files carry `review`. 4.3: `build_national` writes only `bind_feed` output. 4.5: the `EventBodyId` check and
cache rule. Tasks B1, B3, B14, B4, C2, C3 and D2 gain the matching tests of 11.3.

## 12. Invariant: national data never holds a Clarksville build or deploy (`national-isolation`)
v1, software-architect, 2026-11-20: loop-limit re-plan after three hits in family `national-isolation` in one review
(security S2b findings 1-3, `docs/reviews/security-review-daylight-national-s2b.md`), from ADR 0013 decision 6 ("a
national failure never holds a Clarksville build or deploy"). Where 3.7, 4.3, 4.6 or 11.2 differ from this section,
this section wins. Line numbers are at 85bd69a4.
v2, software-architect, 2026-11-20: row 6 restated check by check (code review D1/D2/iso finding 1,
`docs/reviews/code-review-daylight-national-d12-iso.md`); row 4 residual and 12.2 tasks for security S2c
(`docs/reviews/security-review-daylight-national-s2c.md`); 12.6 states the `national-budget` invariant after its
second hit. Line numbers in v2 text are at 32936af3.
v3, software-architect, 2026-11-20: row 6s, after the second hit on row 6 (security S2d findings 1-2 and nits a-c,
`docs/reviews/security-review-daylight-national-s2d.md`; code review delta should-fix `feed-attr-blanks-own-footer`).
Line numbers in v3 text are at 30cb61d2.

**National inputs** are: (1) any bytes under `national-data`, or in the folder `RECORDS_NATIONAL_DATA` names, or their
absence (missing, partial, oversized, malformed, hostile, stale, or collected while an entry was shown and read after
a PR narrowed it); (2) the Clarksville data files *as the national step reads them* (`data/county-agendas/agendas.json`,
council facts and listings, through the adapter); (3) any outcome of a national step in `daily-update.yml` (failure,
timeout, cancellation, a missing output); (4) anything at all that `national-update.yml` does or fails to do.

**Invariant.** For every combination of national inputs and every reviewed national config state on `main`:
- (a) **Off** (`national.enabled: false`): the Clarksville build completes and is byte-identical to a build with no
  national input at all (7a), whatever `RECORDS_NATIONAL_DATA` names.
- (b) **On**: the build completes and writes every Clarksville page. A bad national input changes only national
  output, and only by degrading: that government's page and JSON are built from `stale_feed(entry)` (no meetings,
  "no records yet", pagedir `stale`), with one `::warning::` naming the government id, a fixed state word and counts
  or an exception's type name, never the input's text. Every file outside `digest/` is byte-identical to the same
  build with no national root. Nothing raises out of the national step because of a national input.
- (c) **Deploy**: every `daily-update.yml` job and step the Clarksville deploy depends on (gate, update, push,
  deploy, note) ends with the result it would have with no national input. A national step may fail, time out or be
  skipped without changing any of them.

**Allowed raises (the only ones).** The build may stop on the national side only for a problem that is a function of
reviewed repository files alone (`config/national/*.yml`, `config/site.yml` `national`, `schema/`, `site/templates/`,
code) and is decided in the **load phase**, before any national input is read: the loaders' `NationalConfigError`
(`load_all`, `load_page_labels`, `load_links`), `enabled()`'s switch typo (`national_pages.py:127-128`), the
adapter's route checks (`national_clarksville.py:190-194`, `:207`), `_platform_keys` (`national_copy.py:75`, `:79`,
`:81`), a missing page label for a covered entry's state, slot or zone, `gov_page` (`national.py:636`), and the
fragment anchors of `apply_site_fragments` (`national_pages.py:253`, `:262`, `:269`, `:275`). This does not break the
invariant because such a state never reaches `main`: test 12.3 #1 builds the shipped config with the switch on in
every PR, and the daily build runs the same code on the same files, so a raise there fails the PR's own checks
first, as every other 3.2 rule does. It holds only under two conditions, which are part of the invariant: (i) the
check is decidable from repository files at load, never first triggered by data (today `_tz_label` is not: row 13);
(ii) any clock dependence is monotone toward valid (`host_ok.date` no later than today: once true, it stays true).

**How it is held by construction, not by finding each raise.** `national_pages.run` gets three phases:
- **Load phase** (allowed raises only): every load and every config cross-check, including the new ones of rows 9,
  13 and 14. Its `NationalBuildError` is the only national exception `build.py` turns into `BuildError`.
- **Tier 1, per government**: everything that reads a national input for one covered entry (`copy_feed`, or the
  Clarksville adapter for that entry; bind; schema; the date and instant checks; `meeting_view`; rendering its page
  and JSON text) runs inside one `try/except Exception`. Any exception: that entry's page and JSON come from
  `stale_feed(entry)` instead, `CopyCounts.state` is a fixed word (`withheld-items`, `bad-date`, `bad-instant`,
  `adapter-error`, `render-error`), and one line `::warning::National pages: <id>: <state> (<type name>)` is
  printed. Rendering `stale_feed` depends only on config (test 12.3 #1).
- **Tier 2, the whole data phase**: anything else that raises after the load phase (`council_inputs`/`load_listing`,
  `page_directory`, the index, What we cover, the writes) clears `out/digest/`, re-runs the data phase with no
  national root and no Clarksville inputs (every covered entry `stale_feed`), prints
  `::error::National pages: built with no data (<type name>)`, and the build result and `build/run-log.json` say
  `national: degraded` (else `built`, or `off`). Its inputs are reviewed files only, so a raise in that re-run is an
  allowed raise and stops the build (test 12.3 #6). "Fall back to the off build" is not used: `digest/csp`
  (`qa/site_checks.py:2648-2659`) fails a switch-on build with no digest pages, and the Menu group on every page
  would link missing files; an all-stale digest keeps both true.

### 12.1 Every input and consumer, national input to the Clarksville deploy
| # | Consumer or route | Current behaviour at 85bd69a4 | Holds? | Fix (task) |
|---|---|---|---|---|
| 1 | `daily-update.yml` gate job budget | `timeout-minutes: 10` (:102) covers checkout, the history check (:120, no step timeout) and the D2 lookup (:267-271, `continue-on-error`, step timeout 3). A job timeout fails the job whatever `continue-on-error` says, so a slow lookup on a slow history day fails the gate and skips update, push and deploy, **even with the switch off** | **breaks** (S2b finding 3) | every gate step gets `timeout-minutes`; job timeout >= the sum of step timeouts + 1 (e.g. checkout 1, history 8, lookup 3, job 13); test (D-ISO-1) |
| 2 | gate lookup step outputs | `set -uo pipefail` (no `-e`); `found`/`none` (:277-278) write `sha` once and exit 0; a timeout or failure leaves `national_sha` empty, so update skips N | holds | - |
| 3 | update job: check out N (:394-403) | `continue-on-error`, step timeout 3; a failure gives `CHECKOUT != success`, no root | holds | - |
| 4 | update job: "Put N's data/national beside the build" (:405-426) | `continue-on-error` but **no `timeout-minutes`**: a hang (`mv`, or the `rm -rf` trap on a large tree) runs to the update job's 355-minute timeout and fails the update job, **switch off or on** | **breaks** (new, N1) | `timeout-minutes: 2`; test: every `continue-on-error` step in `daily-update.yml` has a step timeout (D-ISO-2). *v2 residual (S2c nit e, accepted, not a break):* the update job's national steps (check out N 3, put 2, D-ISO-9 issue 5: 10 minutes) are not summed against its 355-minute timeout the way the gate's are (D-ISO-1), and no test holds them inside it. Each is bounded by its own step timeout, and a cold Clarksville run takes 4-5 h, so they sit inside the job's margin today; the job timeout is set by the Clarksville collect, not by them. Revisit (devops) if a cold run's duration comes within 15 minutes of 355 |
| 5 | Collect step (:506-512) and Rebuild step (:633-638) | both build with `RECORDS_NATIONAL_DATA`. `collector/__main__.py:508` calls `site_build` with no handler, so a national raise ends the county run non-zero before `run-log.json` is written: the step and the update job fail, and **the day's records-data push is lost too**, not only the deploy | holds only as far as rows 7-19 hold | none here; rows 7-19 remove the raises |
| 6 | Site checks step (:643-647) on `build/site` | runs every check on digest pages too. v1 named only `dates/no-raw-utc-day` (fixed by B-ISO-6 with a `<main>`-wide exemption). v2 lists every check that reads a digest page's text or bytes (`.html` and `.json`) in **6a-6r below**. Three reach the feed text of every `digest/<st>/<id>.html`, and two of them the `.json` beside it, and still break (code review finding 1: `name-links`, `brand/no-old-gnoshcodes`, `brand/no-old-daylight-colors`); the v2 grep found two more (`unverified`, the `digest/csp` geo-frame name test). Any agenda author anywhere (or the county's own agenda, through the Clarksville adapter) can then hold the Clarksville deploy | **breaks** (N2, `national-isolation/site-checks-read-feed-text`, hit again in the D1/D2/iso review) | **Rule (manager decision, 2026-11-20):** verbatim source text on a digest page is exempt from every site check that judges *our* text (name links, brand, colors, the raw-OCR token scan, the date rule, the geo-frame name test), for N2's reason: it is the government's text, not ours. Our own text on the same pages, and every page outside `digest/`, stays checked. **Scope (architect decision, S2c nit b):** a narrow `data-feed` wrapper around each verbatim string, not all of `<main>`; it replaces B-ISO-6's `without_feed_text` (B-ISO-8). Tests 12.3 #9 and #14 |
| 7 | `sitegen/build.py:1049-1057` | `NationalBuildError` becomes `BuildError`; any other exception (the `ValueError` of row 11, a `TypeError`, a `UnicodeError`) passes up uncaught | **breaks** for every data raise | only load-phase `NationalBuildError` becomes `BuildError`; tiers 1 and 2 (B-ISO-3) |
| 8 | `national_pages.run` (:637-664) | the `try` (:642-651) wraps loads and `build_feeds` together and turns every `ValueError`, data or config, into `NationalBuildError`; `build_national` (:658) and the log lines run outside it | **breaks** (the mechanism of findings 1 and 2) | split into load phase, tier 1 and tier 2 (B-ISO-3) |
| 9 | `national_copy.copy_feed` (:122-147), every raise path | `_platform_keys` :75, :79, :81 (allowed: a reviewed entry; moves to the load phase); `read_body_file` :93-108 `except Exception` -> missing (holds); `clean_feed`/`bind_feed`/`feed_errors` :131-139 `except Exception` -> missing (holds; `checked_id` is inside the `try`); **`withheld_stripped` :141-143 raises `CopyError`** | **breaks** (S2b finding 1) | 11.2 as amended: `stale_feed`, state `withheld-items`, warning with id and count, never raises (B-ISO-1) |
| 10 | `build_feeds` (:368-403) | `CopyError` -> `NationalBuildError` (:386-387); "covered, but no feed" (:401) is a code assert | breaks via row 9 | per-entry tier 1 (B-ISO-3) |
| 11 | meeting dates | schema `date` `^\d{4}-\d{2}-\d{2}$` (`schema/daylight-upcoming.schema.json:45`): `\d` takes any Unicode digit and there is no calendar check, so `2026-02-30` or Arabic-Indic digits pass `copy_feed`; then `long_day` (`national_pages.py:439-442`, `date.fromisoformat`, called from `meeting_view` :490) raises `ValueError` inside `build_national`, outside `run()`'s `try`, and row 7 lets it out. `day_words` (`localdates.words`) catches `ValueError` (holds) | **breaks** (S2b finding 2) | in `copy_feed` after `feed_errors`: every `meetings[].date` fullmatches `[0-9]{4}-[0-9]{2}-[0-9]{2}` and `date.fromisoformat` accepts it, else `stale_feed`, state `bad-date`; schema `\d` -> `[0-9]` in `date` and `instant`; also `HOST_OK_DATE_RE` (`national_guards.py:114`) (B-ISO-2) |
| 12 | instants `checked_at`, `last_ok_at` | schema `instant` (:37) has the same `\d`; read by `newest_day` (:431-436) and `page_directory` (`national.py:654`) through `_parse_instant` (`national.py:620-628`, `ValueError` -> None): the page says no records, the pagedir says stale. `0001-...Z` stops at `<= EPOCH` before `astimezone`; `9999-12-31T23:59:59Z` converts only because `site_timezone` is west of UTC; a future `last_ok_at` would never go stale | holds today (degrades), fragile | in `copy_feed`: both (when not null) parse with `_parse_instant` and lie in `[EPOCH, built_at + 1 day]`, else `stale_feed`, state `bad-instant` (B-ISO-2) |
| 13 | meeting `time` and `_tz_label` (:458-461, called at :491 only when `time` is not null) | a covered Legistar entry whose zone has no `tz.<zone>` page label passes every PR test without a timed-meeting fixture, then raises `NationalBuildError` on the first collected meeting with a time | **breaks** (new, N3: a config defect first triggered by data) | load phase: every covered entry's zone (`<platform>.tz`, else `site_timezone`) has a `tz.` label (an allowed raise); the render-time raise stays as a code assert inside tier 1 (B-ISO-4) |
| 14 | Clarksville adapter on Clarksville data (`national_clarksville.py:176-222`; `build_feeds` :389-402; `council_inputs` :356-365 `load_listing`) | route checks :190-194 and :207 are allowed raises. Data-driven: `BindError` (:212-213) and schema errors (:215-216) become `FeedError` -> `NationalBuildError` -> `BuildError`; a malformed `agendas.json` meeting (an unhashable `source_id` is a `TypeError` at :151) or a listing file that is not JSON raises too. These files also build Clarksville's own pages, which tolerate shapes the national schema refuses, so one odd record holds the whole site once the switch is on | **breaks** (new, N4, latent) | the adapter call per entry runs in tier 1 (state `adapter-error`); `council_inputs` in tier 2; the route checks move to the load phase (B-ISO-5) |
| 15 | `build_national` (:527-634) | `BindError` (:551-554) cannot fire on feeds already bound by `copy_feed` or the adapter, and `feed_json`'s schema raise (:406-411) cannot fire on feeds already checked (code asserts). `_state_label` (:451-455), `labels["slot..."]` and `gov_page` are reviewed config (load phase). Item text reaches `item_topics` at 2,000 characters at most. `label_html` fills fields in one pass (a `{x}` in data is never read as a field). Writes (:629-633): text fields carry no lone surrogate after `clean_text` (`BAD_TEXT_RE` :49-50), URLs pass `allowed_url`, ids are ASCII; `date` is the one uncleaned free string, closed by row 11 | holds after rows 11 and 13; tier 1 is the backstop for anything missed | B-ISO-3 |
| 16 | `stale_feed` (`national_copy.py:111-119`) | built from the entry only; must pass the schema and render | holds (test 12.3 #1 renders every covered entry stale) | - |
| 17 | `apply_to_tree` (:293-306) on every `.html`, digest pages included | the anchors come from Clarksville templates (reviewed; B5 golden test); data on a digest page is autoescaped, so it can never hold `</ul>`, `</footer>` or the address-card tag | holds | the hostile-text sweep includes the anchors (12.3 #4) |
| 18 | ICS and Atom (`sitegen/national_feeds.py`, M4, not called yet) | bad ids and dates are left out (:107, :122, :153 catch `TypeError`/`ValueError`); the state-code raise (:214) is config | holds | M4 rule: the writers run inside tier 1 per government; an exception omits that government's `.ics`/`.xml` and every link to them |
| 19 | `page_directory` (`national.py:640-669`) | the two `ValueError`s (:646, :648) are code asserts; `last_ok_at` parsing as row 12 | holds | inside tier 2 |
| 20 | switch off | `build.py:1051-1052`: `run` is not called, so `national_copy` never reads the root | holds, untested for a bad root | test 12.3 #8 (S2b nit b; B-ISO-7) |
| 21 | update job, later steps: Tests (:662), I-pub tripwire (:671), data age (:775), uploads, push job, deploy (:1301-1320), note job | read `data/` and the Clarksville part of `build/site`; national data lives in `$RUNNER_TEMP/national`, never in `data/` (:415-424); deploy's `if:` tests each needed job by name | holds | keep: no daily job may `needs` a national-only job (test 12.3 #10) |
| 22 | `national-update.yml` coupling to `daily-update.yml` | triggers schedule and `workflow_dispatch` only (:37-48); concurrency `national-collect` (:49-50), not `daily-update`; no `workflow_run`, no cross-workflow `needs`; pushes only `national-data` with `GITHUB_TOKEN` (which starts no workflow). Shared surfaces: `national-data` (read softly, rows 2-4), the Actions cache scope (S2b finding 6, accepted residual, section 8; it saves no cache), the API rate limit (at most 10 attestation lookups a daily run) | holds | test 12.3 #10 keeps it so |
| 23 | `national-update.yml` failures | any job failing or timing out (including the dripped-answer residual of section 8) changes nothing on `national-data`; its gate refuses forever after an unattested head (S2b nit e): national stops, Clarksville is not touched; recovery is a branch reset (hard stop 2, Brian) | holds | runbook note (D-ISO-7) |
| 24 | report issue text (`national-update.yml:403-408`) | says "The Clarksville site is not affected", untrue until rows 1, 4 and 6-14 land | **wrong today** (S2b nit d) | until then drop that sentence; the PR that lands 12.3 restores it (D-ISO-6) |
| 25 | run log and annotations | counts and fixed words only (11.1 row 23) | holds | every new line matches 12.3 #13 |

**Row 6, check by check (v2).** Every check `run_checks` (`qa/site_checks.py:3961`) runs, by whether it opens a digest
file. "Feed text" is every verbatim string a digest page prints from the feed: meeting `time`, meeting `title` when
`title_ours` is false (the Clarksville adapter's titles are our kind labels, `national_clarksville.py:102-108`, and stay
checked), item `number` and item `text` (`site/templates/digest/body.html.j2:26`, `:27`, `:43`), and any such string
added later. Government names, state names and labels come from reviewed config and stay checked. "Gov JSON" is
`digest/<st>/<id>.json`. The exemption is that text only: each check below either holds by reading markup or our own
fields, or gets the fix.

| # | Check (report key) | Reads on digest pages | Holds? | Fix (B-ISO-8) |
|---|---|---|---|---|
| 6a | `name-links` (`check_name_links` :2140, every `.html` :2155) | every text node (NameLinks); a feed title naming a Clarksville or county official ("Resolution honoring A. Example") is not linked to their page | **breaks** (CR finding 1) | on `digest_gov_page` files, parse `feed_text_removed(text)`. Manager decision: verbatim source text is exempt from the name-link rule; our own digest text stays checked |
| 6b | `brand/no-old-gnoshcodes` (`check_old_brand` :2183, every file, bytes :2191) | `.html` and gov JSON bytes: the kit's file names and path data ("gnoshcodes-mark-black") | **breaks** (CR finding 1) | signatures and names over `feed_text_removed(...)` bytes for gov pages and `feed_json_without_text(...)` for gov JSON; the file-name test and the favicon sha1 stay on the raw file |
| 6c | `brand/no-old-daylight-colors` (`check_old_daylight_colors` :2211, every file, bytes :2218) | `.html` and gov JSON bytes: "Paint color #2B4BA5", "rgb(43, 75, 165)" | **breaks** (CR finding 1) | as 6b |
| 6d | `unverified` token scan (`check_unverified` :1609-1627, every text file, raw and unescaped) | `.html` and gov JSON: an unverified roll call's `outcome_text` (over 12 characters, `unverified_tokens` :1474-1493: a generic "Motion carried ..." line in any government's agenda) or a `<meeting id>/att`-shaped run fails it | **breaks** (new in v2) | as 6b. Safe because feed text can never be our OCR: the feed schema has no outcome, motion or attendance field, and the adapter reads `agendas.json` and council listings only, never roll calls (`national_clarksville.py:113-166`). The fact-id loops (:1632, :1653) read `data-fact-id` markup, which digest pages never print: hold |
| 6e | `digest/csp`, geo-frame name test (:2719) | the raw text of every page but `digest/index.html` for "geo-frame.html" | **breaks** (new in v2) | on `digest_gov_page` files, test `feed_text_removed(text)`. The CSP, script and frame tests read markup: hold |
| 6f | `provenance` (`check_provenance` :1862, every page :1871) | `BANNED` (:1769: "to present", "vacant since", "Held this seat", "in use since") and the `lines_effective` day and the day before (ISO and worded) in the whole unescaped text (only `data-transcript` text is removed, :1875). "to present" is common agenda wording ("a request to present the budget") | **breaks** (new in v2) | remove feed text too: `feed_text_removed` on gov pages before the `BANNED` scan. `SeatTexts` (:1879) reads holder markup: holds |
| 6g | `dates/no-raw-utc-day` (`check_local_dates` :3052, exemption :3084-3085) | fixed by B-ISO-6 with `without_feed_text` (:175-183), which drops all of `<main>`, so our own labels there go unchecked (S2c nit b) | holds, too wide | use `feed_text_removed`; delete `without_feed_text` |
| 6h | `sources` (`check_sources` :1393, `digest_link_urls` :2613-2650 reads gov JSON) | page links against the JSON's URLs | holds by construction (same `allowed_url`) | - |
| 6i | `links` (:1353) | hrefs; http(s) skipped | holds | - |
| 6j | `external` (:2478) | resources (`img`, `script`, `form`) and settings blocks; feed text prints only as text and `<a href>` | holds | - |
| 6k | `footer` (:2224), `unofficial/notice-on-every-page` (:2830), `header/same-on-every-page` (:2327) | footer, tag and header markup, outside `<main>` | holds (autoescaped text cannot make elements) | - |
| 6l | `switch/on-every-page` (:2234) | `SWITCH_NAV` and the raw count of `class="body-switch"` (:2253) | holds: autoescape turns the quotes into `&#34;` | probe in 12.3 #14 |
| 6m | `notcollected/never-coming` (:2437), `dates/freshness-linked` (:3007) | blocks anchored on classed markup (`NOT_COLLECTED_BLOCKS` :2433, `FRESH_BLOCK` :3001) | holds | probes in 12.3 #9 |
| 6n | `rpc-motions` (:372-377), `committee-motions` (:900-906) | every page's raw text, but only inside `RPC_CARD`/`class="rpc-motion` and `CM_ATT_BLOCK`/`CM_BLOCK` markup | holds (quoted class names; "cm-attendance" in text only passes the pre-filter, the block regex then finds nothing) | - |
| 6o | `transcripts/private-addresses` (:3568-3586) | `data-transcript` spans; the needle scan only under `data/` and `static/search-index.js` | holds (gov JSON is under `digest/`) | - |
| 6p | `hscroll`, `row-height` (:3306, :3352) | browser layout of sampled pages; `page_type` (:3262) types no `digest/` page, so none is sampled | holds (digest layout is not browser-checked: a known gap, not an isolation break) | - |
| 6q | `files` (:3975) | file count against the target cap | holds (one page and one JSON per covered entry, bounded by the reviewed directory) | - |
| 6r | all others (`index`, `layout`, `totals`, `official-numbers`, `vote-list`, `current-holders`, `about`, `transcripts`, `feeds`, `county-committees`, `rpc-*` but motions, `report-channel`, `seats-fresh`) | open no digest file (named Clarksville paths, `feeds/*.xml`, config) | holds | - |
| 6s | (v3) every feed-derived value a digest file prints **outside** a `<span data-feed>`, and the reach of the blanking itself | S2d finding 1: a Legistar meeting `title` with `title_ours: true` (body.html.j2:29, and in the gov JSON, where `feed_json_without_text` keeps it) and `checked_at` as day words (:22) print unblanked, validated by the schema only; S2d finding 2: `feed_text_removed` (qa/site_checks.py:250-264) runs `FEED_ATTR.sub` (:261) and the date-words replace (:262-263) page-wide, so our footer `datetime` and "Data as of" words, and our official link, are blanked when a feed value equals them | **breaks** (S2d findings 1, 2; second hit in row 6) | rule and table 6s below; B-ISO-12..15, D-ISO-16..17 |

**The wrapper (B-ISO-8, decided over all of `<main>`).** The templates print each feed-text string as the sole content
of `<span data-feed>…</span>` (no other attribute, no child markup), like the existing `data-item-title` and
`data-transcript` spans. `qa/site_checks.py` gets `feed_text_removed(text)`: on `digest_gov_page` files only, every
match of `<span data-feed>[^<]*</span>` becomes `<span data-feed></span>`; on any other page it returns the text
unchanged. Autoescaped text holds no `<`, so the match is exact, and a span that holds markup does not match and stays
checked (fails safe). `feed_json_without_text(raw)` parses gov JSON and blanks the feed-text fields (meeting `time`,
`title` when `title_ours` is false, agenda `status_as_posted`, item `number` and `text`); if it does not parse, the raw
bytes are scanned. A new check `digest/feed-text` keeps the exemption honest: (i) no page outside `digest_gov_page`
carries `data-feed`; (ii) each `data-feed` span's unescaped, space-normalised text is a substring of a feed-text field
of the page's own gov JSON (substring, so cut item text still matches). So none of our own words can hide in a
wrapper. *(v3: (ii) is replaced by B-ISO-14's exact, in-order rule; the printed item text is the JSON's own, already
cut, so substring matching was never needed.)* Rejected: exempting all of `<main>` (our labels, date words and links there go unchecked, S2c nit b);
exempting whole files (the same, and the brand and color rules would miss our own CSS classes).

**Row 6s, the rule (v3).** (1) Every feed-derived value a digest file prints outside a `<span data-feed>` is
validated, or blanked, before it reaches the page: validated means a check in the copy step (or the schema) that
leaves the value unable to fail any 6a-6r check; blanked means the equality blanking of B-ISO-8 as built, deviation 1.
(2) Site-check blanking (`FEED_SPAN`, `FEED_ATTR`, the date words) runs only inside `<section class="digest-meeting"
...> ... </section>` (opening tag included; the template prints no nested `<section>`, and autoescaped feed text and
`MEETING_ID_RE` ids hold no `<` or `>`). Everything else on the page (eyebrow, h1, official-record link, newest line,
no-meetings line, topic note, footer, header) is read raw. "Feed-derived" means read from a national input (12,
inputs 1 and 2), the Clarksville adapter's included. The full list, from `site/templates/digest/*.html.j2`,
`sitegen/national_pages.py` (`meeting_view`, `_gov_files`, `build_national`) and `sitegen/national.py`
(`page_directory`):

| Value | Printed (outside a span) | Held by | Test |
|---|---|---|---|
| meeting `title`, `title_ours: true`, Legistar | body.html.j2:29; gov JSON | **new** B-ISO-12: the copy step refuses it unless it is the platform's fixed title | 12.3 #15a |
| meeting `title`, `title_ours: true`, adapter | :29; gov JSON | our kind labels (`config/council.yml`, `national_clarksville.py:57`, :104): reviewed, stays checked | 12.3 #14 (last sentence) |
| meeting `title` of a withheld entry | :29; gov JSON | `bind_feed` sets WITHHELD_TITLE (`national_guards.py:409`): ours | 11.3 |
| `checked_at` day words, Legistar | :22 `body.newest` | **new** B-ISO-13: the printed local day >= the entry's `host_ok.date` | 12.3 #15b |
| `checked_at` day words, adapter | :22 | the newest `fetched_at` of Clarksville source records (`newest_record_at`, `national_pages.py:365`): our own collector's fetch day, under records-data provenance (I-prov); no fetch of ours is dated 2022. Holds without a new validator (judgment call, high confidence) | 12.3 #15b control |
| `checked_at`, `last_ok_at` | gov JSON | schema `instant` (ASCII digits and `-T:Z`) and `instant_ok`: no letter, `#`, `(` or `/`, so no byte check can match | 12.3 #15f |
| `last_ok_at` as pagedir `stale` | index.html `#digest-pagedir` | a boolean only (`national.py:658`) | - |
| meeting `id` in `id="m-..."` and `aria-labelledby` | :27, :28 | `MEETING_ID_RE`; blanked by equality inside the section (rule 2 keeps the section's own opening tag in scope) | 12.3 #14, #15c |
| meeting `date` in `datetime`; its day words (`m.day`, the agenda link's `sr`) | :28, :32 | `civil_day` (B-ISO-2); blanked inside the section | 12.3 #14, #15c |
| agenda `url`, item `source.url` (or the official-link fallback) | :32, :37, :39, :47, :48 hrefs | `allowed_url` for the client; blanked inside the section; `sources` and `links` read raw hrefs (6h, 6i) | 12.3 #14 |
| item `source.page` | :48, inside the `body.item-page` label text | **not in the findings.** Schema `integer >= 1` (a number too long to parse is `NotJson`): digits alone match no 6a-6r pattern. Holds by the schema; pinned | 12.3 #15e |
| item `seq`, `item_count`, `cut`, `may_be_incomplete`, `items_withheld`, agenda `state`, whether `time` is set | gov JSON; in HTML only as which label prints | schema types and enums; `item_topics` prints label keys only | 12.3 #4 |
| `review` | gov JSON | schema `^[0-9a-f]{64}$`: no `#`, so no color match | 12.3 #15f |
| `body.*` (id, name, tz, links) | h1, `<title>`, eyebrow, official-record; gov JSON | rewritten from the directory entry by `bind_feed`: reviewed config | 11.3 |
| covered.html and pagedir rows (`checked`, `reason`, `official_url`) | covered.html:30-33; index pagedir | directory config, not feed | - |
| ICS and Atom (M4) | each government's feed files | not built yet; the M4 writers take this rule (row 18) | M4 |

After B-ISO-12..15 rule 1 holds for every row above and rule 2 by B-ISO-14. Residual, accepted: our official link
inside a section (the `body.not-posted` fallback, :34) is still blanked when it equals a feed URL; the same href prints
at :18, outside every section, and is checked there (12.3 #15d).

**Summary.** Holds: rows 2, 3, 15-23 and 25. Break today: 1 (finding 3), 4 (N1), 6 (N2), 7, 8, 9 (finding 1), 10,
11 (finding 2), 13 (N3), 14 (N4) and 24 (nit d); row 12 is fragile. Rows 1 and 4 hold the Clarksville deploy **with
the switch off** and land now. The rest are switch-on paths and gate `national.enabled: true` with any collected
entry, as S2b gates findings 1 and 2.
*v2 (at 32936af3):* rows 1, 4 and 7-14 are fixed (B-ISO-1..7, D-ISO-1..9; code review and S2c). Row 6 still breaks
through 6a-6f and gates the switch with B-ISO-8. New, switch-on only: a refused body file is silent (code review
finding 2, B-ISO-9), the run-log contract is untested (finding 3, B-ISO-10, D-ISO-10). Row 24 stays until 12.3 #1-9
and #14 pass on `main`. The request budget has its own invariant, 12.6.
*v3 (at 30cb61d2):* B-ISO-8..11 and D-ISO-10..14 hold (S2d, code review delta). Row 6 breaks through 6s (S2d findings
1 and 2, LOW, switch-on only); B-ISO-12..15 gate `national.enabled: true` with a collected entry, with S2b ruling 5 and
12.3 #12. None of them changes Clarksville output (digest pages and `qa/` only; the switch-off build reads no national
input).

### 12.2 Fixes and owners
**backend-engineer** (opus/high under the data-integrity rule; one PR; B-ISO-3 first, the others may follow in any
order):
- B-ISO-1 S2b finding 1 (row 9): 11.2 as amended; `_platform_keys` checked for every covered collected entry in the
  load phase; rewrite point 4 of the `national_copy.py` docstring.
- B-ISO-2 S2b finding 2 (rows 11, 12): ASCII date and instant checks in `copy_feed`; schema `[0-9]`.
- B-ISO-3 the boundary (rows 7, 8, 10, 15, 19): load phase, tier 1, tier 2; `build.py` turns only load-phase
  `NationalBuildError` into `BuildError`; the build result and `run-log.json` carry `national` and each degraded
  government's state (for D-ISO-9).
- B-ISO-4 N3 (row 13): zone labels checked at load.
- B-ISO-5 N4 (row 14): the adapter per entry in tier 1; route checks in the load phase.
- B-ISO-6 N2 (row 6): the scoped `dates/no-raw-utc-day` exemption for `digest/<st>/` feed text.
- B-ISO-7 S2b nit b, plus tests 12.3 #1-9 and #13.

*As built (backend-engineer, 2026-11-20), where it differs from the text above:* (1) the copy step runs the date and
instant checks after `bind_feed` and before the schema (not after `feed_errors`), so a non-ASCII digit the schema
also refuses is reported as `bad-date`/`bad-instant` (12.3 #3), not "missing"; `withheld-items` is checked first.
(2) An exception escaping the copy step itself is `adapter-error` (no separate word); the tier-2 rebuild marks no
government (`national: degraded` says every page is stale). (3) `council_inputs` stays in tier 2, but an unreadable
listing file degrades only its council (`adapter-error`, 12.3 #7). (4) In 12.3 #7, a county meeting with no id and an
item with a null title do not degrade the county: the B14 guards drop the meeting (counted) and print an empty item
text, so the page builds; a list `source_id` and a non-JSON or non-UTF-8 listing give `adapter-error`.

*v2 tasks (backend-engineer, opus/high; one PR with D-ISO-10; B-ISO-8 blocks the switch, the rest before switch-on):*
- B-ISO-8 code review finding 1 and S2c nit b (row 6, 6a-6g): the `data-feed` wrapper in
  `site/templates/digest/body.html.j2` (:26 time, :27 title when not `title_ours`, :43 item number and text);
  `feed_text_removed` and `feed_json_without_text` in `qa/site_checks.py`, used by `name-links`, both brand checks,
  the `unverified` token scan, the `digest/csp` geo-frame test, `provenance` and `dates/no-raw-utc-day` (replacing
  and deleting `without_feed_text`); the new `digest/feed-text` check; module docstring (:101-115) lists the new
  scoped exemptions; tests 12.3 #9 (extended) and #14. Done when: every 12.3 #14 probe passes on a gov page and its
  JSON and fails on a page outside `digest/`, and our own label text on a gov page still fails each check.
- B-ISO-9 code review finding 2 (`national-isolation/refused-file-silent`, `sitegen/national_copy.py:209-227`):
  `read_body_file` returns absent (no file: state `missing`, silent, as today) apart from unreadable (exists but a
  symlink, FIFO, oversized, too deep, not UTF-8 or not JSON); unreadable, and every refusal after a read (`clean_feed`
  or `bind_feed` raising, :216; `feed_errors` true or raising, :225, :227), go through `_refused(entry, counts,
  BAD_FILE, <type name>)`: state `bad-file`, one `::warning::` with id, state and type name. `BAD_FILE = "bad-file"`
  joins `DEGRADED_STATES` (`national_pages.py:138`) and `STATE_OF`; the hostile sweep (12.3 #4) asserts `bad-file`
  for each refused case, not `{}`; 12.3 #13 covers the new line. Done when: a schema-drift fixture (every Legistar
  file with one renamed key) gives `national_states` of `bad-file` for each entry and one warning each.
- B-ISO-10 code review finding 3, backend half (`national-isolation/run-log-contract-untested`): a `cmd_run` test
  with a stubbed `site_build` (as `tests/test_rpc_daily.py:520` does for `rpc`) asserting `run-log.json` carries
  `national` (`off`, `built`, `degraded`) and `national_states` (`{}` and a degraded map) as written at
  `collector/__main__.py:510-514`, including a `site_build` result without either key (`off`, `{}`).
- B-ISO-11 code review nit 6: rename `tests/test_national_copy.py:193`
  `test_an_entry_the_collector_may_not_read_stops_the_build` to say it checks `copy_feed` raises, and point its
  docstring at `test_national_pages.py::test_a_covered_entry_without_a_feed_source_is_refused_at_load`.

*As built, v2 tasks (backend-engineer, 2026-11-20), where it differs from the text above:* (1) **B-ISO-8 covers feed
values as well as feed text.** A probe showed the same route through what a gov page prints as attributes: `allowed_url`
takes any path, query or fragment on `<client>.legistar.com`, so an agenda link
`https://example.legistar.com/gnoshcodes-mark-black/geo-frame.html/...?c=rgb(43,75,165)#2B4BA5` failed both brand
checks, `provenance` and the `digest/csp` frame-name test; a meeting id (`[a-z0-9-]`, printed as `id="m-<id>"`) can be
`gnoshcodes-mark-black`; a meeting dated the `lines_effective` day prints it in `datetime` and in words. So
`feed_text_removed(rel, text, feed)` (it takes the page path, and the parsed gov JSON for this part) also blanks every
`href`, `id`, `aria-labelledby` and `datetime` value *equal to* one of that page's own JSON links, `m-<meeting id>`,
`m-<meeting id>-h` or meeting dates, and those dates in words (`<Month> <day>, <year>`); our own links and labels on the
page stay checked. `feed_json_without_text` also blanks meeting `id`, `date`, `meeting_url`, the agenda `url` and item
`source.url`. Callers use `own_text`/`own_bytes` (`qa/site_checks.py`). (2) `digest/feed-text` also fails a `data-feed`
element that is not a bare `<span data-feed>` of text (counted with a parser), and prints page paths and counts only,
never the text. (3) 12.3 #9 v2 through the adapter: the county's own agenda page prints the same titles (Clarksville
data, checked as always), so the test compares the problems naming a `digest/` file with the same build carrying plain
titles. (4) 12.3 #14: `class="body-switch"` as text fails only on a digest page (outside, the check reads the switch's
markup), so its own-text control is the gov page only. (5) B-ISO-9: a root or `bodies/` that is not a real folder stays
`missing` (absent: the whole root, code review nit 4's case), not `bad-file`. `read_body_file` returns `(doc, None)`,
`(None, None)` (absent) or `(None, <type name>)`; the type names are `NotRegularFile`, `FileTooLarge`, `NotJson`,
`NotAnObject` (also JSON `null`), `SchemaRefused`, or the exception's own (`BindError`, `UnsafeIdError`). (6) B-ISO-10
lives in `tests/test_rpc_daily.py` beside its `county_run` fixture.

*v3 tasks (backend-engineer, opus/high; one PR; row 6s. Done for each: its 12.3 #15 tests pass, and the switch-off
fixture build is byte-identical to 30cb61d2):*
- B-ISO-12 S2d finding 1a (`sitegen/national_copy.py` `copy_feed`, after `bind_feed` and the withheld check, before
  `date_problem`): every meeting with `title_ours` true has `title` in `OURS_TITLES[platform]` (Legistar `{"Meeting"}`:
  the collector's `FALLBACK_TITLE`, `collector/national/legistar_upcoming.py:60`, which equals `WITHHELD_TITLE`), else
  `_refused(entry, counts, BAD_FILE, " (TitleNotOurs)")`. A test holds `OURS_TITLES["legistar"]` equal to both
  constants. `feed_texts` and `feed_json_without_text` keep skipping such titles (now always ours).
- B-ISO-13 S2d finding 1b: `date_problem` takes the entry; `checked_at` is also `bad-instant` when
  `newest_day(checked_at)` (the site_timezone day the page prints) is before the entry's `host_ok.date` (the collector
  cannot fetch before Brian's OK). `last_ok_at` keeps the epoch floor (never printed). Load phase (an allowed raise):
  every collected-platform entry's `host_ok.date` (daylight entries have none) is after `config/site.yml`
  `lines_effective`, so a valid day is never a `provenance` banned day. Chosen over blanking the day words: they are
  our label and stay checked.
- B-ISO-14 S2d finding 2 and nit a (`qa/site_checks.py`): `feed_text_removed` applies `FEED_SPAN.sub`, `FEED_ATTR.sub`
  and the words replace only to each `<section class="digest-meeting"[^>]*>.*?</section>` match (`re.S`); the rest of
  the page is returned as is. `check_digest_feed_text`: (iii) becomes exact and ordered: the spans in page order,
  unescaped and whitespace-normalised, are an in-order subsequence of `feed_texts` (each equals the next unused field
  exactly), so spans <= fields, no empty span without an empty field, no reordering; (iv) a `data-feed` span outside
  every digest-meeting section fails. The module docstring (:101-115) and the template comment (body.html.j2:6-9) say
  so.
- B-ISO-15 tests 12.3 #15.

**devops-engineer** (sonnet/medium; a CI workflow diff goes to a fresh security review):
- D-ISO-1 S2b finding 3 (row 1): gate step timeouts and job budget; test 12.3 #10. Chosen over moving the lookup to
  its own job: a job-level `success()` reads every ancestor, so a failed lookup job would skip `push` (whose `if:`
  calls no status function), and every downstream `if:` would need rewriting by name.
- D-ISO-2 N1 (row 4): `timeout-minutes: 2` on "Put N's data/national"; every `continue-on-error` step has a timeout.
- D-ISO-3 S2b finding 4 (`national-budget/dispatch-no-daily-cap`): the collect `if:` adds `&& (github.event_name ==
  'schedule' || (github.actor == 'gn0sh' && github.triggering_actor == 'gn0sh'))`; the shell budget regex allows 1
  to 360 only; tests.
- D-ISO-4 S2b finding 5 (optional, shared with records-data I-prov): `--format json`, require
  `sourceRepositoryDigest` in `git rev-list --first-parent HEAD`, in both lookups.
- D-ISO-5 S2b nit a: `env -u GITHUB_STATE` on the collect CLI step.
- D-ISO-6 S2b nit d (row 24).
- D-ISO-7 S2b nit e (row 23): a note in `docs/ops/u3-positive-control.md` (the U3-0 runbook) that an unattested
  `national-data` head stops the national gate until a reset, and that the reset is Brian's (hard stop 2); the
  `national-data` ruleset must block force-push and deletion (Brian's PC step, batched with the U3-0 ruleset ask).
- D-ISO-8 tests 12.3 #10 (coupling) and #11 (dispatch).
- D-ISO-9 (before the switch goes on with a collected entry, with S2b ruling 5's >20% stale issue): one fixed-title
  daily issue when `run-log.json` says `national: degraded` or any government is in a degraded state. Code review
  nit 4 (`national-observability/no-root-silent`: no root or a timed-out lookup leaves every page `missing` and opens
  nothing) lands with it, through S2b ruling 5's ">20% stale" issue.
  *S2b ruling 5, backend half as built (backend-engineer, 2026-11-22):* the build result and `run-log.json` carry
  `national_stale` = `{covered, stale, alarm, ids}` (`sitegen.national_pages.stale_report`): `covered` counts the
  covered governments not on the `daylight` platform (those are never marked stale, so counting them would dilute an
  outage), `ids` the ones the page directory marks `stale` (3.4), and `alarm` is `stale * 100 > covered * 20`
  (`STALE_ALARM_PERCENT`). Switch off: `{0, 0, false, []}`. No root or a timed-out lookup leaves every collected
  page stale, so `alarm` is true (nit 4). Workflow half (devops, not built): the D-ISO-9 step also opens its issue
  when `.national_stale.alarm == true`, listing the stale ids through the same id check.

*v2 tasks (devops-engineer, sonnet/medium; each CI workflow diff goes to a fresh security review):*
- D-ISO-10 code review findings 2 and 3, workflow half (with B-ISO-9 in one PR, backend commit first): add
  `bad-file` to the D-ISO-9 case list (`daily-update.yml:1103`); a test that parses that `case` line and asserts its
  words equal `set(sitegen.national_pages.DEGRADED_STATES)`, and that the id regex (:1102) accepts every id shape
  `id_layer` accepts and refuses the 12.3 #13 bad ids (no hand-copied list can drift unseen).
- D-ISO-11 S2c finding 1 (`national-budget/schedule-rerun-no-cap`, 12.6 route 3): the collect `if:`
  (`national-update.yml:175-177`) becomes `needs.gate.outputs.ready == 'yes' && github.ref == 'refs/heads/main' &&
  ((github.event_name == 'schedule' && github.run_attempt == '1') || (github.actor == 'gn0sh' &&
  github.triggering_actor == 'gn0sh'))`; update the comment above it to name every route of 12.6; tests 12.3 #11.
- D-ISO-12 S2c nit a: defence in depth on `gh attestation verify --format json` (`daily-update.yml:338`,
  `national-update.yml:147`): the `--jq` filter keeps only entries whose certificate `buildSignerURI` is the pinned
  `national-update.yml@refs/heads/main` and `sourceRepositoryRef == "refs/heads/main"`; a test pins the filter text.
  Wrong path fails closed. Verify on the first real run (record the run link in `docs/status.md` via the manager).
- D-ISO-13 S2c nit c / code review nit 5, recorded as built: a rebuild-only dispatch (`daily-update.yml:656`) writes
  no `run-log.json`, so a degraded rebuild opens no D-ISO-9 issue; its `::warning::`/`::error::` lines are the
  signal. Accepted (a person started that run and reads its log). Say so in a comment at the D-ISO-9 step and in
  `docs/ops/u3-positive-control.md`. No code change.
  *As built (devops-engineer, 2026-11-20):* the rebuild step runs `python -m sitegen` and `python -m collector
  export`; only `collector run` (`collector/__main__.py:523`) writes `build/run-log.json`, so the D-ISO-9 step exits
  at its `[ -f "$log" ] || exit 0`. Comment at the D-ISO-9 step; runbook section "A rebuild-only run opens no
  'national pages degraded' issue" in `docs/ops/u3-positive-control.md`.
- D-ISO-14 S2c nit d: the `national-update.yml` gate (:57-59, `timeout-minutes: 10`) gets a `timeout-minutes` on every
  step, job timeout >= their sum + 1, as D-ISO-1 for the daily gate (the unshallow fetch of `national-data` history,
  about 730 commits a year, `blob:none`, is the one that grows); extend the 12.3 #10 test to this gate; record the
  history step's duration from the first real run.
- D-ISO-15 12.6 route 10, read-only: check with `gh api repos/gn0sh/clarksville-records/actions/permissions` (and the
  fork-PR approval setting) that workflows from outside contributors' fork PRs need approval; record the result in
  `docs/platform-facts.md`. If they don't, the manager puts a one-click ask to Brian (settings change, his account).

*v3 tasks (devops-engineer, sonnet/medium; one PR, after B-ISO-12..15 or in parallel; fresh security review):*
- D-ISO-16 S2d nit b: one exact body-id rule, the one `id_layer` accepts and `daily-update.yml:1111` already uses:
  `(place-[0-9]{7}|county-[0-9]{5}|cousub-[0-9]{10}|(sdu|sds|sde)-[0-9]{7})`. It replaces `-[0-9]{5,10}` in
  `national-update.yml:319` (push validate `id=`), every `NPATHS` (`daily-update.yml:293`, `national-update.yml:104`,
  `:357`), `schema/daylight-upcoming.schema.json` `body.id`, and (**not in the findings**)
  `collector/national/run.py:76` `BODY_FILE_RE` (`[a-z]+-[0-9]{5,10}`). Extend the D-ISO-10 test: every copy, read
  from its file, equals the string built from `GEOID_DIGITS`, accepts each `id_layer` shape and refuses
  `place-12345` and `county-1234567`.
- D-ISO-17 S2d nit c (`daily-update.yml:346-347`): when `$src` is empty (the jq `select` kept no certificate), print
  "national-data <c>: no attestation by national-update.yml on main for this commit: not read."; keep the current
  text for a digest off the first-parent line. A test pins both strings.

### 12.3 Tests (each route closed)
1. **Shipped config, switch on, every PR**: `config/site.yml` patched on, fixture data, no national root: the build
   completes, `national == "built"`, every covered entry has its page and JSON; the same with every covered entry
   forced to `stale_feed` completes too. A Legistar fixture entry whose zone has no `tz.` label is refused at load.
2. **Finding 1**: a file collected while the entry was shown, read after it is narrowed to `items: withheld`: the
   build completes; that page is stale; state `withheld-items`; the warning holds the id and count and no file text;
   `SENTINEL-ITEM-TEXT` appears in no output file.
3. **Finding 2**: `2026-02-30`, Arabic-Indic and fullwidth digits, and `2026-1-05` as a meeting date -> stale,
   `bad-date`; the same for `checked_at`/`last_ok_at`, plus an instant before the epoch and one a day after the build
   -> `bad-instant`; the schema refuses non-ASCII digits.
4. **Hostile national-data sweep**, one bad file per case (not JSON, 8 MiB + 1, depth 33, symlink, FIFO, wrong
   `body.id`, wrong platform, an extra key, `meetings` or `items` not a list, `\ud800` escapes in every string field,
   `{name}` and `[x]` in text, the `MENU_ANCHOR` and `</footer>` text, huge integers in `seq` and `page`, `null`
   everywhere): each build completes; only that entry's page and JSON change; every file outside `digest/` is
   byte-identical to the build with no national root.
5. **Tier 1 backstop**: `meeting_view` monkeypatched to raise `TypeError` for one entry: that entry is stale with
   `render-error`, the others are built normally, the build completes.
6. **Tier 2**: `page_directory` monkeypatched to raise once: `digest/` is built all stale, `national == "degraded"`,
   one `::error::` line; raising on the re-run too: `BuildError` (tier 2 never hides a config or code fault).
7. **Adapter (N4)**: an `agendas.json` meeting with a list `source_id`, an item with a null title, a meeting with no
   id, and a council listing file that is not JSON: the Montgomery County or City Council entry is stale with
   `adapter-error`; files outside `digest/` are as in #4.
8. **Switch off (nit b)**: `RECORDS_NATIONAL_DATA` naming a withheld-items file, a bad-date file, a missing path and
   a symlink: the build output is byte-identical to the build with it unset, and nothing is under `digest/`.
9. **Site checks (N2)**: the #4 build with feed text "Item added 2026-01-05", "Fetched 2026-01-05", "Data as of
   2026-01-05", "meeting collected 2026-01-05", the not-collected tag word and "Coming" passes
   `python -m qa.site_checks`; the same raw day on a page outside `digest/` still fails. v2: the build carries the
   #14 probes as well, in a Legistar entry's feed (HTML and JSON) and in a Montgomery County agenda item through the
   adapter, and passes every check.
10. **Workflows (devops)**: in `daily-update.yml` every gate step has `timeout-minutes` and the job's is >= their sum
    + 1; every `continue-on-error` step in any job has `timeout-minutes`; no job `needs` a national-only job; the
    lookup keeps `continue-on-error` and `if: success()` (existing test `test_national_workflow.py:498`).
    `national-update.yml` has no `actions/cache` step, no `workflow_run` trigger, no concurrency group shared with
    `daily-update.yml`, and writes only `national-data`.
11. **Dispatch cap (finding 4)**: the collect job's `if:` holds the schedule-or-gn0sh clause; the budget regex refuses
    0 and 361. v2 (12.6, S2c finding 1): the `if:` is exactly the D-ISO-11 string, and a truth table evaluates it
    (a small evaluator for `==`, `&&`, `||` and parentheses over string literals and context values): schedule
    attempt 1 runs; schedule attempt 2 re-run by another account does not; schedule attempt 2 with actor and triggering actor gn0sh runs, with actor another account and triggering
    actor gn0sh does not (12.6 route 3);
    dispatch by gn0sh (actor and triggering actor) runs; dispatch by another account does not; gn0sh's dispatch
    re-run by another account does not; any of these on a ref other than `refs/heads/main`, or with gate `ready`
    not `yes`, does not. The `on:` keys are exactly `schedule` and `workflow_dispatch`, with two crons; the collect
    step's `BUDGET` is `inputs.budget || vars.NATIONAL_REQUEST_BUDGET || '300'` and the regex refuses 0 and 361.
12. **Issue text (nit d)**: the report job's body is the fixed text, without the "not affected" sentence until #1-9
    pass on `main`.
13. **Annotation hygiene**: every line sitegen's national step prints (tests capture stdout and stderr) holds only
    ids that `id_layer` accepts, fixed state words, exception type names and `name=<integer>` counts; a test feeds
    the sentinel text through every degrade path and finds it in no printed line.
14. **Site checks over feed text (v2, CR finding 1, row 6a-6g)**: with the 12.3 #9 harness, switch on, one probe per
    build in a Legistar meeting title, item text, item number and time, in both `.html` and `.json`: "Resolution
    honoring <a seated official's name>", "gnoshcodes-mark-black", "Paint color #2B4BA5", "rgb(43, 75, 165)", an
    unverified roll call's outcome text from the fixture facts, "<a fixture meeting id>/att", "a request to present
    the budget", the `lines_effective` day in ISO and words, "geo-frame.html", and `class="body-switch"`: every check
    passes. The same probe in our own text on that gov page (a patched page label) and on a page outside `digest/`
    fails its check. `digest/feed-text`: a `data-feed` span on a page outside `digest/`, and a span whose text is in
    no feed field of its gov JSON, each fail; an adapter meeting with `title_ours` true prints its title unwrapped.
15. **Row 6s (v3, S2d)**, the #14 harness, switch on: (a) a Legistar body file that otherwise copies (`built`), with
    `title_ours: true` and title "Paint color #2B4BA5", "gnoshcodes-mark-black", "a request to present the budget" or
    "": stale, `bad-file`, one warning naming `TitleNotOurs`; with "Meeting": `built`; every site check passes. (b)
    `checked_at: "2022-08-30T16:00:00Z"`, and one whose local day is the day before the entry's `host_ok.date`:
    `bad-instant`; on `host_ok.date`: `built`; a fixture entry with `host_ok.date` on or before `lines_effective` is
    refused at load. Control: an adapter feed's `checked_at` is its newest source `fetched_at`. (c) **Control for
    finding 2**: a meeting dated the build's "Data as of" day, with the footer day patched wrong, still fails
    `dates/no-raw-utc-day` on that gov page; with the footer right, it passes. (d) A directory `official_url` equal to
    a feed `meeting_url`: the official-record href (:18) stays in `own_text`, and a brand probe there fails. (e) Item
    `source.page` 20220830 and 2 pass every check. (f) A gov JSON `review` and instants pass both brand checks. (g)
    `digest/feed-text`: two spans swapped, an extra empty span, a span equal to a prefix of a field, and a span outside
    a digest-meeting section each fail; the shipped fixtures pass.

### 12.4 Alternatives considered
- **Keep raising and fix each raise path** (the current shape): every review has found another (S2a, S2b, and rows
  4, 6, 13 and 14 here); without a boundary the next unknown `ValueError` reopens the family. Rejected.
- **Wrap the whole national step and fall back to the off build**: the simplest code, but `digest/csp` fails a
  switch-on build with no digest pages and the Menu links break on every page, so the deploy is held anyway.
  Rejected for tier 2's all-stale rebuild.
- **Treat every national exception as a degrade, config errors included**: a broken reviewed config would then ship
  silently as a stale digest. Rejected: reviewed-config faults raise in the load phase, where PR tests catch them.
- **Move the D2 lookup to its own job** (finding 3's second option): see D-ISO-1. Allowed later if every downstream
  job's `if:` is rewritten with `!cancelled()` and named results, with a test.
- **Do nothing until the switch goes on**: rows 1 and 4 already hold the Clarksville deploy with the switch off, so
  they cannot wait; the rest can, and are gated on the switch.

### 12.5 Edits other sections need (the engineer, in the fix PR)
4.3 and 4.6 "D2 copy step": the copy step never raises on data; the three phases. 3.5: `date` and `instant` are ASCII
`[0-9]`. Tasks D2 and B13 gain 12.3 #8 and #9. ADR 0013 decision 6 gains a delta line pointing here (manager, as N3
of section 10 does for the other deltas).

### 12.6 Invariant: national requests stay within the daily budget (`national-budget`)
v1, software-architect, 2026-11-20: loop-limit statement after the second hit of family `national-budget` at the
workflow level (security S2b finding 4 `dispatch-no-daily-cap`, S2c finding 1 `schedule-rerun-no-cap`; 4.4.4 holds the
same family inside one run). From ADR 0013 decision 6: twice daily, `NATIONAL_REQUEST_BUDGET` (default 300) a run,
capacity about 100 bodies a run and 200 a day. *Assumption (recorded, not a change):* ADR 0013's "200 a day" counts
bodies; at about 3 requests a body that is about 600 requests, which is 2 runs x 300. Line numbers are at 32936af3,
in `.github/workflows/national-update.yml` unless named.

**Invariant.** In any UTC day, the reviewed `national-update.yml` on `main` sends `webapi.legistar.com` at most
**2 x B** requests on its own (B = the run budget, a whole number from 1 to 360, default 300: one first attempt of
each of the two scheduled runs), plus at most 360 for each run gn0sh himself dispatches or re-runs; **no other route,
by any account or event, reaches a collect job that sends a request.** Every route that can start a collect run is
one of the routes below, and each is capped or refused. Inside a run, the budget, the per-tenant cap and the deadline
of 4.4.4 hold. Out of scope by construction: a *changed* copy of the workflow (route 11), which no `if:` on `main` can
bind; it is held by repository access and settings, not by this file.

| # | Route that can start a collect run | Current behaviour at 32936af3 | Holds? | Fix (task) |
|---|---|---|---|---|
| 1 | schedule, first attempt (crons 04:23 and 16:23 UTC, :39-41) | collect `if:` :175-177 passes on `event_name == 'schedule'`; `BUDGET` :232 is `vars.NATIONAL_REQUEST_BUDGET` or 300 (no input on a schedule); regex :235 allows 1-360; the CLI refuses more again (`collector/national/__main__.py:72-78`, `MAX_BUDGET` :54) | holds | - |
| 2 | re-run of a scheduled run by any write-access account (Re-run all jobs, failed jobs, one job, debug re-run; UI, `gh run rerun` or REST) | `event_name` stays `schedule` on every attempt, so :177 passes; each attempt spends up to 360; concurrency only queues | **breaks** (S2c finding 1) | add `github.run_attempt == '1'` to the schedule clause (D-ISO-11) |
| 3 | re-run of a scheduled run by gn0sh | after D-ISO-11 it passes only through the gn0sh clause, which needs `github.actor == 'gn0sh'`; on a scheduled run `actor` is the account GitHub ties the schedule to (whoever last changed the workflow's cron), which may not be gn0sh | holds after D-ISO-11 (fails closed: if refused, Brian dispatches instead) | D-ISO-11 |
| 4 | `workflow_dispatch` by gn0sh (actor and triggering actor, :42-47, :177) | runs, budget `inputs.budget` checked 1-360 | holds (by design: Brian's own call, each run capped) | - |
| 5 | `workflow_dispatch` by any other account (UI, `gh workflow run`, REST) | `actor != 'gn0sh'`: collect skipped | holds (D-ISO-3) | - |
| 6 | re-run of gn0sh's dispatch by another account | `actor` stays gn0sh, `triggering_actor` is the re-runner: skipped | holds (D-ISO-3) | - |
| 7 | re-run of a dispatch by gn0sh | runs, as route 4 | holds (his own) | - |
| 8 | an agent session using gn0sh's GitHub token (`gh workflow run` or `gh run rerun`) | indistinguishable from routes 4 and 7: passes | holds only by rule | **team rule (manager to record):** no agent dispatches or re-runs `national-update.yml`; only Brian does. The manager adds it to `docs/status.md` |
| 9 | any of 1-7 on a ref other than `refs/heads/main` (dispatch from a branch; a schedule always runs the default branch) | `github.ref == 'refs/heads/main'` (:176): skipped | holds | - |
| 10 | `workflow_call`, `workflow_run`, `repository_dispatch`, `push`, `pull_request`, `pull_request_target`, `merge_group` or any other event | not in `on:` (:38-48): no such run exists | holds | test: `on:` keys exactly `schedule`, `workflow_dispatch` (12.3 #11) |
| 11 | a changed copy of the workflow (a pushed branch that adds a trigger or drops the `if:`, or a fork PR) | runs that file, not `main`'s, so it can send requests; it cannot move `national-data` (ruleset; the gates accept only attestations by `national-update.yml@refs/heads/main`) | residual, accepted: write access is trusted (as in the I-prov model); fork-PR workflows must need approval | D-ISO-15 verifies the fork-PR approval setting (read-only) |
| 12 | queued runs (concurrency `national-collect`, :50-52, never cancels a run in progress) | queues; a newer pending run replaces an older pending one, which never starts | holds: adds no route; each queued run passes the same `if:` | - |
| 13 | `python -m collector.national` outside Actions (a person's or an agent's machine) | nothing is sent for an entry without a valid `host_ok` (Brian's OK, R5: `collector/national/legistar_upcoming.py:397-398`); tests use recorded fetchers | holds by R5 and by rule: no agent runs the CLI against the network | - |
| 14 | inside one run | budget regex :235, CLI `_budget`, per-tenant cap (ADR 0013: 12 a tenant, `collector/fetch.py`), wall deadline (4.4.4) | holds | - |

**Tests.** 12.3 #11 as extended in v2 (the exact `if:`, its truth table over routes 1-7 and 9, the `on:` keys, the
budget expression and regex) and the 4.4.4 tests for route 14. Routes 8, 11 and 13 are rules and settings, not code;
D-ISO-15 records the setting in `docs/platform-facts.md`.

**Alternatives considered.** A daily request counter kept on `national-data` (each run reads the day's spend and
lowers its budget): the only design that also caps Brian's own repeat dispatches, but it adds state to a branch whose
writes are attested and gated, and a failed push would undercount; rejected while Brian is the only one who can
dispatch. A GitHub environment with Brian as required reviewer on the collect job: caps every route including
re-runs, but every scheduled run would then wait for his click twice a day; rejected. Dropping `workflow_dispatch`:
removes routes 4-8, but leaves no way to recover a missed run short of waiting 12 hours; kept, capped to gn0sh.

## 13. US13 batch: public request counts, "Added because you asked", the share link (amendment 2026-12-02)

software-architect, 2026-12-02, from spec US13 (AC13.1-AC13.10, A21) and US5. Decision record: ADR 0016
(`docs/adr/0016-public-request-counts.md`). Tasks: `docs/tasks/daylight-national.md` "US13 batch". Design only.

### 13.1 Facts this design rests on (verified how)
| Fact | How verified |
|---|---|
| `GET /v1/subscribers` answers `tags: []` for every row; tags are read per subscriber by id | project memory; `sender/buttondown.py` docstring (`sender/listing-tags-empty`, live account 2026-11-29); `subscribers()` already reads each id |
| The adapter has `read_only=True` (every method but GET refused before any request), paces at 5/s, caps at 1,000 subscribers, obeys 429 | `sender/buttondown.py` header, `MIN_INTERVAL`, `MAX_SUBSCRIBERS` |
| The key today: Brian's PC (`request_report.py`) and the `note` job of `daily-update.yml` (environment `morning-note`, main only) | `daily-update.yml` header lines 37-41, job `note` |
| `national-update.yml` may name no environment and read no secret, and its blob sha is pinned | `scripts/protect-main.sh` lines 27-34, 400 |
| `.github/workflows/` on main must hold exactly the two files (a third workflow file is NOT OK) | `scripts/protect-main.sh` lines 316-325 |
| No person writes `records-data` (I-in); an unattested tree is refused (I-prov) | ADR 0011 decisions 2a, 3 |
| `national-data` exists (seed 3eba78a); the daily build reads the newest commit attested by `national-update.yml` on main, softly (D2 never refuses) | `git ls-remote`; `daily-update.yml` header; `sitegen/national_copy.py` |
| A job whose `needs` hold a skipped or failed job is skipped unless its `if` calls a status function | GitHub docs; `daily-update.yml` deploy comment. **Unverified** for ancestors further up; the design does not depend on it |
| Buttondown offers granular API keys (per category Read/Write/None, e.g. Subscribers: Read only), since 2026-01-24 | Buttondown changelog (public page, read 2026-12-02). A scoped key read `/tags` (200) and was refused `/newsletters` (403) on the free plan (2026-11-16, `docs/platform-facts.md:272`): **verified** on Brian's plan |
| `request_report.py` ignores every `req-` id not in `directory.yml`, and a Not covered yet government has no directory entry | `request_report.py` `known`; section 3.2. So the internal report omits most requests (13.11) |
| `daylightdigest.org` forwarding is a Brian step not yet done | `docs/ops/digest-switch-on.md` section 7 |

### 13.2 Options for getting counts from Buttondown to What we cover (AC13.4-13.8)
| | a) Count in `daily-update.yml`, `morning-note` environment, file on `records-data` | b) Count in `national-update.yml`, new environment `request-counts`, read-only key, file on `national-data` (**chosen**) | c) Brian's PC weekly script committing the counts | d) Count inside the `note` job (it reads every subscriber already) |
|---|---|---|---|---|
| Key exposure | The send-capable key in a second job, on up to 5 runs a day | A second key that can only read subscribers (no send, no tag or metadata write), one job, once a week | None new | None new |
| Clarksville risk | The counts job becomes an ancestor of update, push, deploy and note: a skip or failure can skip the deploy and the morning note (13.1 row 8). Avoiding that needs a cross-run artifact channel | None: national output reaches Clarksville only through D2, which never refuses (section 12) | None | Counting code in the send job: a bug there can fail the note |
| Path to the site | `records-data` via update and push (attested) | `national-data` via the national push (attested by `national-update.yml` on main), read by D2 | Breaks I-in/I-prov on either data branch; the only legal path is a PR to `config/` on main: a Brian merge every week | The note runs after push and deploy: needs a second writer job or a cross-run channel |
| Brian steps | None | One time: make the key, the environment and its secret, run `protect-main.ps1 -Check` (ADR 0016 ask) | Every week: run, then merge | None |
| Rule changes | Workflow only | protect-main rule for `national-update.yml` and its pin; tree helper paths | ADR 0011 change | Send path (ADR 0015 locks) |

**Chosen: b.** It is the only option that keeps the key job off the Clarksville and morning-note path, reuses an
attested, soft-read data branch built for national output, and narrows the key's power instead of copying it.
Fallback if granular keys are not on Brian's plan: b with a copy of the full key in `request-counts` and
`read_only=True` enforced in code (a stated widening; security-engineer rules, 13.12 q2). Option a is the second
fallback; c and d are rejected.

### 13.3 Counts job (`national-update.yml` job `counts`; devops-engineer)
- `needs: gate`. `if`: `github.ref == 'refs/heads/main' && needs.gate.outputs.ready == 'yes' && github.run_attempt
  == '1'` and either `github.event.schedule == '23 16 * * *'` on the **weekly count day only** (Wednesday in site
  time, America/Chicago, as built by D-US13: the `if` also tests `needs.gate.outputs.countday`, which the gate prints,
  so the other 13 runs a week skip `counts` and push carries the file forward; the run has arrived 21:43 to 02:57 UTC,
  outside the note's window. Site time, not UTC, because those arrivals cross midnight UTC but stay on the scheduled
  day in Chicago (15:43 to 21:57), so exactly one scheduled run a week counts) or a `workflow_dispatch` with the new boolean input `request_counts`
  or `counts_accept_drop` true (so accepting a held drop is one tick) and `github.actor` and `github.triggering_actor`
  both `gn0sh`. Only `push` and `report` need it (13.7).
- `environment: request-counts` (deployment branch `main` only, type branch); `permissions: {contents: read}`;
  `timeout-minutes: 20`; checkout of `github.sha` with `persist-credentials: false`; a sparse checkout of the gate's
  `N` for the previous `data/national/requests.json` (public, attested, read only). **No pip install, no cache**: the
  module is stdlib only (a test imports it under `python -I -S`).
- One step holds the key: `env: BUTTONDOWN_API_KEY: ${{ secrets.BUTTONDOWN_COUNTS_KEY }}`, never in a `run:`
  expression. It runs the module the note job's way (us13-counts/invocation-path; interface as built in 13.4):
  `python -I -S -X pycache_prefix=<new empty folder> -c 'import sys; sys.path.insert(0, sys.argv[1]); from
  tools.national.request_counts import main; sys.exit(main(sys.argv[2:]))' <checkout root> --out <dir>
  --requested <checkout root>/config/national/requested.yml (--previous <N's file> | --no-previous)` (the reviewed
  list comes from this run's main checkout of `github.sha`, never from `N`, `national-data` or an artifact; I-counts,
  13.14): `--no-previous` only when `N` holds no `data/national/requests.json`
  (us13-counts/zero-out-guard; a test pins that every launch passes exactly one), with `COUNTS_ACCEPT_DROP: ${{ inputs.counts_accept_drop }}` in the step's `env:`.
- Upload: artifact `request-counts` with only `requests.json`, `retention-days: 1`, and only on exit 0.

### 13.4 `tools/national/request_counts.py` (backend-engineer; contract)
`main(argv, env, opener) -> int`. Uses `sender.buttondown.Buttondown(key, read_only=True, opener=opener)` and the
counting logic shared with `request_report.py` (moved to `tools/national/counting.py`: stdlib only, no `sitegen`
import). In order:
1. **Site-time guard:** exit 4 ("note window") when site time (`America/Chicago`, pinned to `config/site.yml`
   `site_timezone` by a test) is in `[00:00, 10:00)`, the note's arm window through `latest_send`, so the read never
   shares Buttondown's 600/minute limit with a send (bounds pinned to `morning_note` by a test).
0. **Key-scope check (us13-counts/key-scope-unenforced; L1 widened 2026-12-02):** before reading any subscriber,
   `GET /v1/newsletters` **and** `GET /v1/emails` must each answer 403 (the scoped key is refused there); a 5xx at
   either exits 5 (an outage, not a scope); 401 exits 2 "refused"; any other answer exits 2 "key too broad"; either
   way nothing else is read. A third separately scoped category is **unverified**: `docs/platform-facts.md` records
   only `/tags` 200 (scope of that key not recorded, so not usable as a probe) and `/newsletters` 403; that Emails is
   gated apart from Newsletters is itself unverified until V-US13's UI check and the Q-US13 live dispatch.
0b. **Reviewed list (I-counts, 13.14):** read the ids of `--requested` (the checkout's `requested.yml`) with
   `counting.reviewed_ids` before any request; a missing, linked or non-regular file, or one not in canonical form,
   exits 1 with nothing read.
2. Read every regular subscriber (`type == "regular"`) by id through the adapter (addresses dropped at its
   boundary, as today). The site-time guard is checked again before each read by id (us13-counts/note-window):
   reaching `00:00` mid-read exits 4 with nothing written. Pacing: a new constructor argument `min_interval` (default unchanged), 0.5 s here: at most
   2 requests a second, leaving 480/minute for anything else on the account.
3. Per subscriber, the set of `req-<id>` ids that match the id regex **and** the layer's exact GEOID length (a stdlib
   copy of `national_guards.id_layer`'s rule; a test keeps them equal). Any other `req-` tag is only counted as
   "ignored" (a number). **Tag cap (us13-counts/tag-stuffing; Brian's report only since B-US13-6, see 13.14 part B):** a subscriber whose valid `req-` ids name more than
   20 distinct governments (an `also` id is its entry's government in the report) is counted as ignored for all of
   them; more than 5,000 distinct ids in total exits 3 (held), nothing written. The
   previous file is read with the builder's rules (13.12 q4): invalid exits 3. One count per subscriber per id (AC5.5). No directory lookup in this job (YAML would need
   PyYAML in the key job); aliases are merged at build time (13.6).
4. **Reviewed and floor before anything is written:** keep only ids in the reviewed set (0b) with `n >= 5`
   (`FLOOR`, pinned to the builder's by a test). The previous file is filtered to the same reviewed set before steps
   5 and 6, so a removed row neither holds the run nor prints.
5. **Zero-out guard:** if the previous file holds at least one id and the new set is empty, or the new sum is under
   half the previous sum, write nothing and exit 3 ("held: drop"), unless the dispatch input `counts_accept_drop` is
   true (gn0sh only). Last counts and their date stay.
6. Write `requests.json` (13.5). Print only `request counts: <k> governments at 5 or more; taken <date>` (no ignored
   count: the job's log is public, us13-counts/membership-oracle, 13.13; Brian's `request_report.py` prints it), one `new <id> <n>` line per id absent from the previous file, and one `jump <id> <prev> -> <n>` line per
   id that rose by at least `max(5, prev)`. Every id and count printed is reviewed and at or above the floor (exactly
   the public file's values; `k` counts reviewed ids only) and passed validation (us13-counts/log-injection: nothing unvalidated is ever printed; one catch-all with
   fixed text and no traceback; the workflow step wraps output in `::stop-commands::` and takes inputs through `env:`).
- **Interface as built (B-US13-1, 2026-12-02; code review fixes the same day).** `main(argv, env, opener, *,
  now=None, sleep=None, clock=None)`; `now` (a fixed time), `clock` (a callable, read at the start and before each
  read by id) and `sleep` are for tests. Arguments: `--out DIR` (required; an existing folder, `DIR/requests.json`
  is created on exit 0 only and never overwritten: written to a temporary file in the same folder, linked into place
  with `os.link`, the temporary file removed; on any failure neither is left behind) and exactly one of
  `--previous FILE` (when `N` holds the file; a given path that is missing, a link or not a regular file exits 3,
  like an invalid file) or `--no-previous` (when `N` holds none); neither or both exits 1
  (us13-counts/zero-out-guard). `--help` prints the usage and exits 1 (exit 0 always means a written file). Environment:
  `BUTTONDOWN_API_KEY`; `COUNTS_ACCEPT_DROP` exactly `true` accepts a held drop, `false` or empty does not,
  anything else exits 1. Bad arguments exit 1 (never argparse's 2). Errors and holds are one fixed line on
  stderr; the summary, `drop accepted (counts_accept_drop)`, `new` and `jump` lines are on stdout, exit 0 only.
  The file is `tools/national/counting.py` `dump_requests` (sorted ids, compact JSON, one final newline); the
  builder reads it with `counting.parse_requests`, the rule the previous file is held to.
  `python -I -S -c "import tools.national.request_counts"` needs the root on `sys.path` (`-I` drops the current
  folder), as in the launch line above; the test runs it that way.
- **As built (B-US13-5, 2026-12-02).** `--requested FILE` is required (absent is exit 1 "bad arguments"); read
  after the key check and before the previous file and any request; missing, a link, not a regular file or not in
  canonical form exits 1 with the fixed line `error: --requested is not a regular requested.yml in canonical form`.
  Canonical form (`counting.parse_reviewed`, which `load_requested` also runs on the same text and then requires the
  ids to equal its rows'): blank lines and full-line comments anywhere; `schema: daylight-requested/1`; then
  `places: []` or `places:` followed by rows, each an unquoted `  - id: <id>` line (a trailing comment allowed) then
  `    name|state|checked|checked_url: <value>` lines whose value is not quoted, a block scalar, an anchor, an alias,
  a tag or flow style; no tab, no lone CR, no Unicode line separator, no BOM; no duplicate id. The key-scope probes
  run in the order `/newsletters` then `/emails` (`Buttondown.emails_status()`, status only, body unread).
  `dump_requests(taken, counts, *, reviewed)` and `changes(previous, new, *, reviewed)` take the set as a required
  keyword and raise ValueError (fixed text, no id) on any id outside it.
- Exit codes: 0 written; 2 key missing, refused or too broad; 3 held; 4 note window; 5 Buttondown error (a 5xx at
  `/newsletters` included), 429 beyond the
  adapter's three waits, or more than `MAX_SUBSCRIBERS`; 1 anything else. Fixed error text (the adapter's method,
  path template and status class), never a body, id or address.
- **API pacing:** listing pages plus one GET per confirmed subscriber: about 100 requests, under a minute, at the free
  plan's 100 subscribers; about 1,010 requests, 8 to 9 minutes, at the 1,000 cap. The 20 minute timeout holds that.
  Once a week, so under 1/4,000 of a week's limit.

### 13.5 Data contracts
`data/national/requests.json` on `national-data` (schema `daylight-requests/1`, under 256 KB, at most 5,000 ids):
```json
{"schema": "daylight-requests/1", "taken": "2026-12-09", "floor": 5,
 "counts": {"place-4164900": 7, "sdu-4703030": 5}}
```
Nothing else: no email, no subscriber id, no total of subscribers, no time of day (AC13.8). `taken` is the site date
of the read. **Only reviewed ids** (a row in `requested.yml` on the run's main checkout) at or above the floor are
here (I-counts, 13.14; security M1 fix a, 2026-12-02). An id waiting for review is never in the file.

`config/national/requested.yml` (new, curated, reviewed by PR like the directory):
```yaml
schema: daylight-requested/1
places:
  - id: place-4164900
    name: Salem city, Oregon      # the Census NAME for this GEOID, as checked
    state: OR                     # must match the GEOID's state code
    checked: 2026-12-10
    checked_url: https://tigerweb.geo.census.gov/...   # https, host on a census.gov allowlist
```
Build checks (refuse to build): unknown key; bad id or GEOID length; `state` not the id's state; an `also` id (use the
entry's own id); a duplicate; `name` failing `clean_text` or over 120 characters; `checked_url` failing `allowed_url`
with the Census host allowlist. An id here may also be a directory entry. As built (B-US13-3): `checked` after
the build day is refused too; the allowlist is `national_guards.CENSUS_HOSTS` (`allowed_url(url, "census")`);
a `name` must be exactly what `clean_text` returns (no control or bidi characters, single spaces, no edge space).

`config/national/directory.yml` gains one optional key, on `covered` entries only: `opened_after_requests: "2027-02"`
(YYYY-MM). Refused on `cant-cover`, in another format, or after the build's month. It is part of `norm_entry`, so on a
`shown` entry the same PR updates its `SHOWN_REVIEWED` row (section 11; the opening PR changes the entry anyway).

`config/site.yml` `national.share_url` (13.9): one https URL, no query, no fragment, host in
`{daylight.gnoshcodes.com, daylightdigest.org}`; embedded in `#digest-config` for `national.js`.

### 13.6 Builder (`sitegen/national_pages.py`, What we cover; backend-engineer)
- `read_requests(root) -> RequestCounts | None` beside `national_copy` (same root, `RECORDS_NATIONAL_DATA`, only while
  `national.enabled`). D2's posture: never raises on the file. Missing, refused, over size, unparsable
  (`collector.safe_json`), wrong schema, a bad `taken`, a non-integer count or an id failing the id rule gives `None`
  and one `::warning::` with a fixed word. A count under 5 is dropped again (defence in depth).
- Rows: for each `requested.yml` id, `n = max(count[id], count[a] for each alias a of id)` (max, never sum: a person
  tagged under a re-coded and the current id would otherwise count twice; may undercount, never overcounts). Listed
  only at `n >= 5`. Status: the directory's (`covered`, `cant-cover`) or Not covered yet. Order: `n` descending, then
  state name, then `name` (AC13.4). Every row has the same fields: name, state, status label, count (AC13.10).
- Ids in the file that are not in `requested.yml` (a row removed since the count) are dropped and not counted; the
  build prints only `most-requested: <k> listed` (the old `<p> waiting for review` number is removed: a public build
  log must not move with an unreviewed id, I-counts).
- Empty states (wording from the ux-designer, in `page-labels.yml`): no file or `None` -> "Counts are not available
  yet."; a file with no reviewed row at 5 or more -> "No government has 5 or more requests yet." The AC13.7 note and
  "Counts as of <taken>" print whenever a file was read. A `taken` older than 14 days still prints with its date
  (honest, never zeroed).
- "Added because you asked" (AC13.9): each `covered` entry with `opened_after_requests`, newest month first, then
  state name, then board name; the month as "February 2027"; no count, no day. None -> "None yet." An entry that
  later turns `cant-cover` leaves the list (the key is refused there).
- Site check `digest/request-floor` (`qa/site_checks.py`, `digest/covered.html`): every count printed is an integer
  of 5 or more and every listed id is in `requested.yml`; no count appears on any other page.
- **As built (B-US13-4, 2026-12-02).** `read_requests(root, today) -> counting.RequestCounts | None` (today: the
  build day; a `taken` after it is refused). No root (`RECORDS_NATIONAL_DATA` unset, and the tier-2 rebuild) is None
  with no warning; with a root, the one line is `::warning::National pages: requests.json: <word>`, word one of
  `missing`, `not-a-file`, `too-large`, `invalid`, `unreadable`. The file is read in the data phase (tier 2 covers
  it); `requested.yml` is loaded in the load phase (a bad row stops the build), and a row's `state` must have a
  `state.<st>` page label (checked there; today only `state.TN` exists, so the PR adding the first row elsewhere adds
  its label). Row markup the site check reads: `<li data-gov="<id>">` and
  `<span class="digest-count" data-requests="<n>">` (no other page may hold `data-requests`; the check also refuses
  any file holding `daylight-requests/1`, i.e. a copied counts file). Dates print in the site's one form
  (`localdates.words`, "November 16, 2026"), not the design's "9 December 2026" example; the "state · status" and
  "state · slot" lines reuse `body.eyebrow`. `FLOOR` is imported from `tools/national/counting.py`;
  the site check restates it as `REQUEST_FLOOR` (a test keeps them equal).

### 13.7 Workflow and protect-main edits (devops-engineer, one PR, fresh security review)
- `push`: `needs: [gate, collect, counts]`; its `if` gains `!cancelled() && needs.collect.result == 'success'`, so a
  skipped or failed counts never stops the national push. If `needs.counts.result == 'success'` it downloads
  `request-counts` and writes `data/national/requests.json`; otherwise it carries `N`'s file forward unchanged
  (`git show N:data/national/requests.json`, when present), whatever the collect artifact holds. It still parses
  nothing; its file check gains the path.
- The national-data tree helper (`NPATHS`; three copies, a test keeps them equal, `daily-update.yml`'s included) and
  push's `ok` regex gain `requests\.json`. The seed digest is unchanged.
- `report`: also reports `counts` failure, exit 3 and exit 5 (fixed text "request counts failed" / "request counts
  held"; job results only). Exit 4 maps to a notice, not a failure.
- `scripts/protect-main.sh` and `.ps1`: `national-update.yml` may name exactly one environment, `request-counts`, in
  exactly job `counts`, and read exactly one secret, `BUTTONDOWN_COUNTS_KEY`, there; no other job may name an
  environment or read a secret. `request-counts` is checked like the other two environments (custom policy, exactly
  `main`, type branch). The blob-sha pin moves to the new file in the same PR.
- `daily-update.yml` (I-secret-reach, 13.15, task D-US13-3): pinned by blob sha like `national-update.yml`; its
  secret-reach property is checked in the test suite with a real YAML parser, not by `protect-main`'s line scanner.

### 13.8 Failure behaviour (counts are never zeroed)
| Case | What happens |
|---|---|
| Counts skipped (other line), failed, timed out, held (3), note window (4), Buttondown error (5) | Push carries the previous `requests.json` forward; the page keeps the last counts and their "as of" date. `report` opens or comments its issue for 1, 2, 3 and 5. |
| Key missing or revoked | Exit 2, report issue; last counts stay. |
| National push fails | D2 reads the newest attested commit; last counts stay. |
| No attested commit, or the file unreadable | "Counts are not available yet." with no rows (never a zero). Clarksville unaffected. |
| A drop of more than half (people unsubscribed, a purge, or a self-unsubscribe wave) | Held until gn0sh dispatches with `counts_accept_drop`. Not "expected never": a list purge or self-unsubscribes can trigger it (us13-counts/hold-wording). The report issue says so and gives a one-click dispatch link for `counts_accept_drop`. |

### 13.9 Share link target (AC13.3; the button is built separately in `site/static/national.js`)
The spec says `daylightdigest.org`; its forwarding is not live (step 7 of `docs/ops/digest-switch-on.md`) and HTTPS
on Porkbun forwarding is unverified. **Use `https://daylight.gnoshcodes.com/digest/` now** (live; the page the domain
will forward to), from `national.share_url`. **Switch** to `https://daylightdigest.org/` in that one config line once
`curl -sI` of `https://daylightdigest.org/` and `https://www.daylightdigest.org/` both answer a 301 to
`https://daylight.gnoshcodes.com/digest/` with a valid certificate, and the domain is in `gnosh-uptime`'s
`monitor.config.json`. The AC5.3 "it's open" email sentence (M3) follows the same rule. A spec deviation for the PM to
record (proposed A22).

### 13.10 Abuse (security finding 2: counts are advisory)
Picked:
1. **Review before first appearance.** A government shows on Most requested, in `requests.json` or in any log only
   once it has a reviewed `requested.yml` row (name and state checked against the Census). This also supplies the
   name for Not covered yet governments, which have no directory entry. Cost: one PR per new place, not per count
   update, merged with Brian's usual typed line. **Order (I-counts):** Brian's local `request_report.py` marks an id
   "waiting for review" (5 or more, no row) -> Brian passes those ids to the team -> a row PR (no count in its text) ->
   merge to main -> the next count on main (the weekly run, or a gn0sh dispatch with `request_counts`) writes it ->
   push -> the daily build shows it. A row is added only for an id at 5 or more in Brian's report, or one that is
   already a directory entry, never "ahead of time" (a row for an id under 5 would publish a sub-floor signal).
2. **The AC13.7 fixed note**; the page never says "verified" or "people".
3. **Zero-out guard and `jump` lines** (13.4): no silent emptying; sudden rises are visible to the team.
4. **Regular subscribers only** (`type == "regular"`), one per id per subscriber; junk ids are a number only.
   **Correction (security review, us13-counts/membership-oracle):** the earlier claim that tags are "confirmed
   (double opt-in) only" was false. A `req-` tag added later to an existing subscriber gets no confirmation email
   (`docs/platform-facts.md:305-306`), so a count is requests received from regular subscribers, not confirmed
   requests. See 13.13 (membership oracle, accepted risk).
5. Finding 11's Buttondown firewall check stays open (Q2), unchanged here.
6. **Tag-stuffing cap** (13.4 step 3; Brian's report only since B-US13-6, 13.13 P4): a subscriber whose valid `req-` ids name more than 20 distinct governments
   counts for none of them.
Rejected: a per-day cap on displayed growth (the shown number would stop being the count: against AC13.4 and the
honesty rules); a per-subscriber tag cap (AC5.5 allows any number, and it does not stop many mailboxes naming one
place); hiding counts above a ceiling (same honesty problem).

### 13.11 Gap found: the internal report omits Not covered yet requests
`request_report.py` drops every `req-` id not in `directory.yml` (finding 11), and a Not covered yet government has no
directory entry, so Brian's report shows requests only for directory bodies. Open question 4's opening rule ("3 or
more confirmed requests") cannot be applied from it. Fix (task US13-B2): also count ids that pass the id rule but are
not in the directory, in a second section "not in the directory"; the junk-id number stays.

### 13.12 Security trade-offs for security-engineer
1. A second Buttondown key, Subscribers: Read only. If the counts job is compromised it can still read every address
   and tag; it cannot send, tag or change anything. Acceptable for a weekly job that runs reviewed code from main,
   installs nothing and holds no repository write?
2. Fallback if Brian's plan has no granular keys: the full key copied into `request-counts`, with `read_only=True`
   in code only. Accept; or option a (key stays in `morning-note` but the job joins the Clarksville path); or no public
   counts until a scoped key exists?
3. `national-update.yml` loses "no environment, no secret". Is the 13.7 protect-main rule (exactly one job, one
   environment, one secret) plus the pin enough?
4. The key job reads the previous file from `N` (public, attested) through `safe_json` with a size cap. Any concern
   with that input in a job holding a key?
5. `requests.json` on the public branch lists unreviewed ids at 5 or more. Acceptable (above the floor), or write only
   reviewed ids (needs the review list in a form the stdlib job can read, e.g. JSON)?
6. The `new`/`jump` log lines print ids and counts at or above the floor in a public Actions log. Same question as 5.

**Decided (security review 2026-12-02, `docs/reviews/security-us13-request-counts-design.md`):**
1. Accept the read-only key, with the 13.4 step 0 check (GET `/v1/newsletters` must be 403, else exit 2).
2. No public counts until a scoped key exists; the scoped key already works on the free plan (`docs/platform-facts.md:272`), so the full-key fallback is dropped.
3. protect-main adds shape checks: the counts job needs `gate`; `permissions: contents: read` only; no `download-artifact`, no cache; exactly one environment secret `BUTTONDOWN_COUNTS_KEY`; no repo-level secrets.
4. Validate the previous file with the builder's rules; invalid exits 3 (held).
5. ~~Accept unreviewed ids at 5 or more in the public file~~ **Superseded (code security review M1, 2026-12-02):**
   the file holds reviewed ids only (13.5, I-counts 13.14); the stdlib job reads `requested.yml` by a strict id-line
   reader, so no JSON copy is needed.
6. Accept the `new`/`jump` log lines, with the validated-print rule (13.4 step 6), **for reviewed ids only** (M1).

### 13.13 Membership oracle after fix (a) (us13-counts/membership-oracle; rewritten 2026-12-02 after the code security review M1; P4-P8 added 2026-12-02 after the delta review)
**The attack.** The public form adds a `req-` tag to an address with no confirmation email when the address is
already subscribed (`docs/platform-facts.md:305-306`), and the job counts only regular (confirmed) subscribers. So
"submit victim's address with `req-X`, watch X's count" tests whether the victim is subscribed. The earlier
rationale here (weekly refresh blurs the probe among other sign-ups) was wrong whenever the attacker picks X: with 4
throwaway confirmed mailboxes on an obscure X, X reaches 5 only if the victim's tag counted, and before the fix any
X at 5 was published in `requests.json` and the `new X 5` log line, reviewed or not.

**What fix (a) closes.** An id reaches `requests.json`, the counts log or the build log only with a reviewed row
(I-counts, 13.14). An attacker-chosen X without a row produces no public signal whatever its count, so the
automatic, attacker-timed oracle is gone.

**What an attacker can still learn**, and why:
| Path | Signal left | Judgment |
|---|---|---|
| P1. Probe an X that already has a row | X's exact count moves by one at the next weekly count | **Accepted** (Brian chose exact counts). X has 5 or more real requests, so the probe's step sits among real sign-ups and unsubscribes in the same week; one bit per address per week, at a published place the attacker does not control. Medium confidence that real churn blurs it on busy places; on a quiet place the step is clean. |
| P2. Push an obscure X to 5 (4 throwaways + victim) and wait for a row PR | The public `requested.yml` PR for X | **Open pending V-US13.** The review step is a person, but its trigger is still "5 or more in Brian's report", which the attacker controls up to the victim's one tag; no review rule based on the count can tell the victim's tag from the throwaways'. It costs 4 confirmed mailboxes per probe, takes weeks, and works only if the team picks that obscure X. |
| P3. Anything below 5, unreviewed ids, the ignored or capped number | None: they stay on Brian's PC (I-counts) | Closed. |
| P4. Cap-decrement (delta review 2026-12-02, `security-us13-b5-delta.md`): submit the victim's address with 21 valid ids, pushing them over the 20-government cap, so every reviewed place they asked for drops by 1 next week | Which reviewed places the victim requested (and their real requests suppressed); attacker-timed, no throwaway mailbox needed | **Closed by B-US13-6 (option a).** The job counts each regular subscriber once per reviewed id with no cap; the cap stays in Brian's report only. Rule (I-counts B1): adding tags never lowers a written count. Any cap that drops a subscriber's ids breaks B1, so no cap variant (reviewed-only cap, "first 20") is kept in the job. |
| P5. 5,000-id hold on all ids (delta review Low) | Public exit 3 "held" line: one bit about unreviewed tags | **Closed by B-US13-6.** The job tallies reviewed ids only, so the hold becomes "requested.yml has more than 5,000 rows": exit 1 before any request, a property of the reviewed file only (I-counts B2). |
| P6. Cap-decrement inside Brian's report | Report only: a victim pushed over 20 drops out of the report's counts, so an unreviewed id at exactly 5 may lose its "waiting for review" mark | **Accepted** (judgment, medium confidence). No automatic public signal: the only public effect is a row PR not opened, which a person decides and which the attacker cannot tell from "not reviewed yet"; it makes P2 less informative, not more. The cap stays there because it keeps a stuffer from flooding the waiting list (20 ids per mailbox). |
| P7. Volume limits of the adapter (16 MB per answer, 1,000 listed subscribers, 2,000 pages) | Exit 5, fixed text, last counts carried forward | **Accepted, the one stated exception to I-counts B2.** Reached only by flooding (about 16 MB of tag names on one subscriber, or 1,000+ form sign-ups); depends on volume, not on which ids, provided Buttondown's listing also returns the unconfirmed stub the form creates for a new address (V-US13 (5); otherwise a 16 MB tag flood could tell a confirmed victim from a new one, judged very unlikely in practice); reveals no id and no count; lowers nothing (counts are never zeroed, 13.8). Availability, not disclosure. |
| P8. Inflate with own mailboxes, then leave | Drop guard holds (exit 3) until Brian accepts | **Accepted** (as before). Driven only by the attacker's own subscribers on reviewed ids (allowed by B2); freezes counts, never lowers them. With no cap one mailbox reaches every reviewed id, so doubling the sum takes about sum/R mailboxes (R = rows) instead of sum/20. |

**Stuffing bound after B-US13-6.** Per reviewed id per weekly count: at most +1 per regular subscriber the attacker
controls (each needs a confirmed mailbox): unchanged from the capped design. What widens is breadth: one mailbox can
raise every reviewed id (up to R rows, at most 5,000) instead of at most 20. Only reviewed ids are affected, counts
are advisory (13.10, AC13.7 note), and a rise of max(5, previous) or more prints a `jump` line. Unreviewed ids are
not counted by the job at all; in Brian's report the cap still limits each mailbox to 20.

**Alternative (b), steelmanned and rejected:** keep the job's cap and record P4 as a residual. For it: no code
change, the cap limits stuffing breadth, and if V-US13 (1) finds the form does not tag existing subscribers, P4 is
dead anyway. Against it, decisive: P4 is stronger than P1/P2 (attacker-timed, zero throwaways, reveals every reviewed
place the victim asked for at once, and suppresses real requests, an integrity loss); the breadth the cap buys is
small next to the unchanged per-id bound; 13.10 already rejected a per-subscriber cap under AC5.5; (a) is a small
change in two functions. Decision: (a), task B-US13-6.

**V-US13 addition (4):** after the form is submitted for an existing confirmed address, its `type` must still be
`regular`. If the form can turn a subscriber `unactivated`, an attacker lowers every count the victim contributes to
(a P4 without the cap); then record it here as P9 and escalate (no fix inside our code: Buttondown sets `type`).

**Decision rule for V-US13 (owner: manager, with security-engineer):**
- If the form does **not** add a `req-` tag to an existing subscriber: P1 and P2 learn nothing; close the finding.
- If it adds the tag and **answers differently** for an existing and a new address: the form is already the oracle,
  with no counts at all; P1 and P2 add nothing new; accept and close.
- If it adds the tag and answers **the same**: P2 remains. Recommended: accept it as a recorded risk (what leaks is
  one bit, "this address gets Daylight Digest", per 4 confirmed throwaways and weeks of waiting, and only if we
  review that obscure place). No count-based review rule closes it; closing it would need Buttondown to confirm tags
  on existing subscribers, which we do not control. The weekly refresh (13.3) stays: it still blurs P1.

### 13.14 Invariant I-counts: what request data may leave Brian's PC or the counts job (us13-counts/*)
Stated before the B-US13-5 fix (loop rule: the family has been hit in design security, two code reviews and code
security). **I-counts:** request data (a `req-` id, a count, or any number derived from them) leaves Brian's PC or
the counts job's process only (1) in `data/national/requests.json` on `national-data` and the counts job's Actions
log, and then only for ids that have a row in `config/national/requested.yml` as read from that run's own checkout
of `main` (`github.sha`), each with its exact count of 5 or more, plus how many such ids and the date; (2) on What we
cover and in the build log, as a subset of (1); (3) as a `requested.yml` row added by a reviewed PR, naming no
count, only for an id at 5 or more in Brian's local report or already in the directory. Nothing else leaves: no
count under 5, no unreviewed id, no ignored, capped or total number, no email, no subscriber id. The only other
public lines are the job's fixed error and hold texts, which carry no id and no count. Everything else is printed
only by Brian's local tools, on his screen.

**I-counts, part B (restated 2026-12-02, second loop-rule pass after the delta review's cap-decrement and
5000-hold).** Part A above says what may leave; part B says what it may depend on, so a rule that leaks or suppresses
through a side effect is also forbidden. Every public output of the counts job and the build (file bytes, log lines,
exit code, `outcome` word, hold and error text) is a function only of: `requested.yml` at `github.sha` (R, the
reviewed ids); for each id r in R, the set of `type == "regular"` subscribers holding the tag `req-r`; the previous
file kept to R; the clock; the key-scope answers; and Buttondown's availability. Hence:
- **B1 monotone, per id:** a subscriber's contribution to r is 1 if it is regular and holds `req-r`, else 0, whatever
  else it holds. Adding any tag to any subscriber never lowers any written count and changes no other id's count; no
  per-subscriber rule (cap, ratio, "first n") couples one id to another in the job.
- **B2 blind to unreviewed data:** outputs, exit codes and holds included, are identical whatever unreviewed or
  invalid `req-` tags exist on any subscriber, and however many. The only exception is P7 (13.13): the adapter's
  fixed volume limits, which fail closed with fixed text, carry the last counts forward and reveal no id or count.
- **B3 private rules stay private:** any rule that may lower or reveal a count through other ids (the 20-government
  cap, `ignored`, `capped`, `others`, the waiting mark) runs only in Brian's report, on his screen (P6 accepted).
Part B supersedes 13.4 step 3's cap and 5,000-id hold and 13.10 item 6 for the job; there they now describe Brian's
report only.

**Consumers of the tag cap (`MAX_IDS_PER_SUBSCRIBER`) and the 5,000-id hold (`MAX_IDS`), and what each must do
after B-US13-6** (grep of tools/national, sitegen, qa, tests, workflows at 37ef321):
| Where | Today | After B-US13-6 |
|---|---|---|
| `tools/national/counting.py:10-18` module text | cap described for both tools | Says the cap and `ignored` are the report's (`tally`); the job uses `count_reviewed`, no cap (B1) |
| `counting.py:40` `MAX_IDS_PER_SUBSCRIBER = 20` | used by `tally` | Unchanged value; comment "Brian's report only" |
| `counting.py:41` `MAX_IDS = 5_000` | job hold on all distinct ids | Comment: most ids in `requests.json` and most rows the job accepts in `requested.yml` |
| `counting.py:127-163` `Tally`, `tally()` | caps, counts every valid id | Unchanged behaviour; docstring "report only"; the job must not call it (test) |
| `counting.py` new `count_reviewed(rows, reviewed) -> Counter` | none | Regular subscribers only; for each distinct tag name `req-r` with r in `reviewed`, +1 to r; no cap, no `ignored`, no other key; keys are a subset of `reviewed` |
| `counting.py:186-213` `parse_requests` (at most `MAX_IDS`) | reads the public file | Unchanged |
| `counting.py:216-231` `dump_requests` (at most `MAX_IDS`, reviewed only) | write guard | Unchanged |
| `tools/national/request_counts.py:26-41` module text | step 3 cap and "more than 5,000 distinct ids exits 3" | Step 3: `count_reviewed`, no cap; exit 1 when `--requested` has more than 5,000 rows; exit 3 only for drop or an invalid previous file |
| `request_counts.py:205-208` reviewed read | reads R | Then `len(R) > MAX_IDS` exits 1 `error: --requested has more than 5000 rows`, before any request |
| `request_counts.py:222-225` tally, hold, filter | `tally(rows)`, hold on `len(t.counts)`, filter | `new = at_floor(count_reviewed(rows, reviewed))`; no hold here; the previous-file filter (:226) stays |
| `tools/national/request_report.py:14-15, :42, :53-59, :64, :69-73` | cap, `ignored`, waiting mark | Unchanged behaviour (B3); docstring notes a reviewed id's published count can exceed the report's (the job has no cap) |
| `sitegen/national_pages.py:636-662` `read_requests`, `:668-692` `most_requested` | `parse_requests` limit, floor | Unchanged (they see only the job's file) |
| `sitegen/national.py` `load_requested`, `qa/site_checks.py` `digest/request-floor` | no cap, no hold | Unchanged |
| `.github/workflows/national-update.yml:403-405, :441, :456` | exit 3 "held" text (drop, purges) | Unchanged: exit 3 is now only drop or invalid previous; exit 1 maps to `error` |
| `tests/test_request_counts.py:225-261` | `tally` rules, cap 20/21 | Kept (the report's `tally`); add the job tests in B-US13-6 |
| `tests/test_request_counts.py:264-279` `ids_spread`, `test_more_than_5000_distinct_ids_is_held...` | 5,001 ids exits 3 | Replaced: 5,001 unreviewed ids gives output identical to none; 5,001 rows exits 1 with no request |
| `tests/test_request_counts.py:616` | `dump_requests` at 5,000 ids | Unchanged |
| `tests/test_request_report.py:76, :80-85` | report cap, `also` as one government | Unchanged |
| `docs/tasks/daylight-national.md` security fold-in `us13-counts/tag-stuffing` (B-US13-1) | cap and hold in the job | Superseded by B-US13-6 for the job |

| # | Producer / consumer | Role | How it upholds I-counts after B-US13-5 / D-US13-2 |
|---|---|---|---|
| 1 | `site/static/national.js` request form | produces `req-<id>` tags (to Buttondown only) | Posts the email and tags to Buttondown; no count; keeps requested ids on the device only. Unchanged. |
| 2 | Buttondown (store) | holds every tag | Outside our code; read only with Brian's key (PC) or the counts key (job). V-US13 records how its form treats an existing address. |
| 3 | `tools/national/counting.py` | tally, floor, change lines, file bytes | New `reviewed_ids(path)`: strict stdlib reader of `requested.yml` id lines. `dump_requests` and `changes` take the reviewed set and raise (dump) on any id outside it, so an unreviewed id cannot be written or printed even by a caller's slip. B-US13-6: the job's `count_reviewed` counts reviewed ids only, no cap (B1, B2); `tally` with its cap is the report's only (B3). |
| 4 | `tools/national/request_counts.py` (counts job) | the only writer of counts | Reads `--requested` before any request (13.4 step 0b); filters new and previous counts to reviewed ids before floor, drop guard, `new`/`jump` and write; summary `k` is reviewed ids only. Key scope: 403 on `/newsletters` and `/emails` (L1). B-US13-6: counts with `count_reviewed` (no cap); the 5,000 check is on `requested.yml` rows (exit 1, before any request), never on tags. |
| 5 | `tools/national/request_report.py` (Brian's PC) | the only place unreviewed ids, sub-5 counts and the ignored number appear | Prints them on screen, writes no file. Marks each id at 5 or more with no row "waiting for review"; Brian passes only those ids to the team. |
| 6 | `tools/national/tag_probe.py` (Brian's PC, one-off) | reads one team address's tag names | No counts; screen only. Unchanged. |
| 7 | `national-update.yml` `gate` | names `N` | Passes `N`'s sha only; reads no counts. Unchanged. |
| 8 | `national-update.yml` `counts` | runs #4 | Checks out `github.sha` on main; passes `--requested "$ROOT/config/national/requested.yml"` (the checkout, never `N`, `national-data` or an artifact: no `download-artifact` in the job, protect-main enforces); its log is #4's stdout inside `::stop-commands::` plus fixed outcome lines; uploads only `requests.json`, only on exit 0. |
| 9 | `national-update.yml` `push` | publishes the file | Writes the counts artifact or carries `N`'s file forward; deletes any collect-artifact copy first. A carried-forward file was written under I-counts: `national-data` (3eba78a, checked by `git ls-tree` 2026-12-02) holds no `requests.json` yet, and B-US13-5 must merge before ask 4 (the key), so no pre-fix file can exist. |
| 10 | `national-update.yml` `report` | issue text | Job results and fixed text only. Unchanged. |
| 11 | `national-data` branch (public) | stores the file | Holds only #8's output or its carried-forward copy. |
| 12 | `sitegen/national_pages.py` `read_requests`, `most_requested` | shows rows | Shows `requested.yml` ids at 5 or more; drops any other id silently; build log is `most-requested: <k> listed` only (the waiting number is removed). |
| 13 | `sitegen/national.py` `load_requested` | reviewed list for the build | Also refuses a file whose canonical `  - id: <id>` lines differ from its rows (so #3's reader and this loader always agree), and a row whose directory entry has non-empty `also` (the job cannot read aliases; today every `also` is `[]`; a re-coded id needs an amendment). |
| 14 | `daily-update.yml` build and Actions log | builds the page | Prints only #12's line. Its `note` job reads tags but uses only `note-` tags and prints no `req-` text (no `req-` in `sender/`). |
| 15 | `qa/site_checks.py` `digest/request-floor` | checks built pages | Every `data-requests` is 5 or more, every `data-gov` is in `requested.yml`, no other page holds a count. Unchanged. |
| 16 | `config/national/page-labels.yml` `form.counts`, `how.requests-3` | disclosure copy | Reworded (B-US13-5) so it is exactly true: a name and count show once there are 5 or more requests **and we have checked the name**; drop "confirmed" (13.10 item 4). |
| 17 | `config/national/requested.yml` and its PRs | the reviewed list | Rows only for ids at 5 or more in #5, or directory entries (13.10 item 1); PR text, commits and issues name no count. Header comment no longer points to `new` log lines. |
| 18 | Actions logs of both workflows | public | Hold only #8's and #14's lines. |
| 19 | Team docs, threads, issues, `docs/status.md` | team record | May name an unreviewed id only as a row PR (#17); never a count under 5 or the ignored number. |
| 20 | GoatCounter `count-<id>` events | separate "Just count me" tally | Never merged with request counts (`how.count-2`); outside this invariant. |

### 13.15 Invariant I-secret-reach: only national-update.yml's counts job can reach the counts key (us13-counts/secret-reach)
Stated before D-US13-3 (loop rule: the family was hit by the code security review, L2 in
`docs/reviews/security-us13-implementation.md`, then by the D-US13-2 review, F1-F4 in
`docs/reviews/security-us13-d2.md`). Scope: the workflow files on `main` (I-wf: exactly `daily-update.yml` and
`national-update.yml`, `docs/architecture/main-protect-invariant.md`), read the way GitHub reads them.

**I-secret-reach.** For each workflow file W on `main`, as GitHub's YAML parser and expression engine read it:
- **S1 environments.** No job names the environment `request-counts` (in any spelling: any case, a YAML escape, a
  quoted or flow form, an expression), except `national-update.yml` job `counts`, once, as plain
  `environment: request-counts`. `daily-update.yml` names only `github-pages` (job `deploy`) and `morning-note` (job
  `note`), exactly those spellings.
- **S2 secrets.** The identifier `secrets` (any case, anywhere: a key such as `secrets: inherit`, `secrets.X`,
  `secrets['X']`, `toJSON(secrets)`) appears only as a whole value of the exact form `${{ secrets.NAME }}`, NAME in
  W's list: `daily-update.yml` `BUTTONDOWN_API_KEY` and `MORNING_NOTE_CANARY_IDS`; `national-update.yml`
  `BUTTONDOWN_COUNTS_KEY`, once, in job `counts`. `BUTTONDOWN_COUNTS_KEY` and `request-counts` (any case) appear in
  no other key or value of either file.
- **S3 reusable workflows.** No job calls a reusable workflow (job-level `uses:`), in either file. Defence in
  depth, not a path of its own: a called workflow's job may name `environment: request-counts`, but GitHub still
  requires the caller to pass an environment secret to the called workflow (`secrets:` or `secrets: inherit`);
  otherwise the secret resolves empty, and S2 already catches any such passing. S3 stays because a called job would
  still get a request-counts deployment and the environment's variables. `national-update.yml` already holds this
  (I-wf property 4); `daily-update.yml` was never checked for it. Confirmed by security-engineer in
  `docs/reviews/security-us13-d3.md`.
- **S4 triggers.** The top-level `on:` is a block mapping whose keys are exactly `{schedule, workflow_dispatch}`, in
  both files (`daily-update.yml` and `national-update.yml` each use exactly these two today). Any other event
  (`pull_request_target`, `issue_comment`, `pull_request`, `push`, `workflow_run`) or a string, list or flow form of
  `on` would let someone other than Brian or the clock start a job that holds a key. The key is plain `on` (PyYAML
  node level keeps it as text, not the boolean `True`), once, any other spelling (quoted, other case) FAILS. Added
  after the D-US13-3 security review (`us13-counts/secret-reach-triggers`); the check is `tests/test_secret_reach.py`.
- **Fail closed on any reading the checker cannot make exactly as GitHub does.** The bytes are printable ASCII
  (0x20-0x7E) and LF only: no CR at all, no tab, no byte at or above 0x80 (so no lone CR, U+0085, U+2028, U+2029 or
  BOM, which YAML 1.1 and 1.2 parsers split differently, F1/F4). The document holds no anchor, alias, tag, merge key
  `<<`, directive or second document, and no key twice in one mapping (parsers differ on each). Anything else is
  FAIL, never "skip".

Not in scope: permissions and the gate (I-wf, I-prov); the `morning-note` key's own reach (only
`daily-update.yml` names that environment, as designed).

**Pin it or parse it (decided: pin, and check the property in CI with a real parser).**
- *Parse it (steelman).* `protect-main` checks the property on the live file on `main`, not on a copy someone
  reviewed; no other thread has to touch `protect-main`. `daily-update.yml` changed 10 times since 2026-11-01
  (morning note, clock, switch-on), owned by other threads; a pin adds two lines to each such PR and, if forgotten,
  makes Brian's next `-Check` (and the `v1pp-probe` guard, ask 4 step c) say NOT OK. F1-F4's fixes are known and
  small (byte allowlist, `bi = ind + 2`, case-insensitive match, `.ps1` splits on LF only).
- *Pin it (steelman).* The awk and PowerShell scanners are two hand-written YAML subsets that must agree with each
  other and with GitHub's parser; the family has been hit twice and the class is open-ended. Writing this section
  found a third hole of a new kind (S3: `daily-update.yml`'s allowlist never looked at job-level `uses:`), and flow
  maps, quoted keys (`"environment":`) and anchors are untested shapes. `national-update.yml` already relies on a pin
  for exactly this reason (`main-protect/nat-shape-heuristic-bypass`), with tests that keep both twins' pin equal to
  `git hash-object` of the checkout's file. A pin compare is one string compare, identical in both twins, and reads
  no YAML on Brian's PC (which has PowerShell 5.1 and no Python we can rely on).
- *Why pin wins.* The pin turns "main's file has the property" into two checks that are each exact: (1) on Brian's
  PC, main's blob sha equals the pinned one (identity, both twins, no parsing); (2) in the test suite, the pinned
  file, which the same test ties to the checkout's bytes, passes I-secret-reach under PyYAML (already a test
  dependency) plus the byte and token rules above. A real YAML parser in CI replaces two hand parsers on the PC. The
  coupling cost is loud, not silent: a PR that edits `daily-update.yml` without moving the pin fails its own preflight
  (pin-equality test), and two such PRs conflict on the pin line, which forces the rebase we want. The cost of "parse
  it", a third hit after merge with the key live, is worse than two extra lines per workflow PR.
- *What happens to the scanners.* For `daily-update.yml` the allowlist outputs (`denv`, `dsec`, `esc`, `rc`) and their
  four NOT OK lines are removed from both twins: a check with known bypasses that the docs call a guard is worse than
  none. The I-prov shape checks (gate step, `push` needs `gate`, writes) stay as readable heuristics behind the pin,
  as for `national-update.yml`. Their CR handling still differs between twins (F4), but no pinned file can hold a CR
  (the byte rule), so the twins agree on every file that can pass.

**Consumers** (at 09709d3; D-US13-3 changes the ones marked *):
| Consumer | Where | Today | After D-US13-3 |
|---|---|---|---|
| `scripts/protect-main.sh` header* | :24-32 (daily, L2 text), :43-45 (pin text) | L2 allowlist described | Describes the daily pin and points here |
| `protect-main.sh` `wf_awk`* | :361-412 (`esc` :368, `denv` :370-377, `dsec` :378-379, `rc` :384, END :405-412) | allowlist scanner | Those outputs removed; the rest unchanged (national uses `sec`, `envs`, `juses`) |
| `protect-main.sh` daily block* | :413-451 (secret-reach :419-436) | `drc` and three allowlist NOT OK lines | Removed; shape checks stay |
| `protect-main.sh` pins* | :494-500 | `nat_blob` only | Adds `daily_blob=<sha>` and its read/compare, same form and messages as the national pin |
| `scripts/protect-main.ps1` header* | :34-42, :53-55 | as `.sh` | as `.sh` |
| `protect-main.ps1` `WfShape`* | :448-516 (fields :451, `esc` :465, `denv` :467-475, `dsec` :478-481, `rc` :485, :511-513) | as `.sh` | as `.sh` |
| `protect-main.ps1` daily block* | :517-556 (secret-reach :527-542; reader :518 is `gh api` captured as lines, F4) | as `.sh` | as `.sh` |
| `protect-main.ps1` pins* | :606-620 | `$natBlob` only | Adds `$dailyBlob`, same form |
| `tests/test_protect_main.py`* | :1145-1278 workflow group (POST_WF, PRE_WF, CRLF, this checkout's workflow, `.ps1` parity) | serve synthetic workflows and expect OK | OK paths serve the real `daily-update.yml`; synthetic-shape tests expect their shape line and the pin NOT OK |
| `tests/test_protect_main.py`* | :1280-1326 request-counts group, :1328-1457 L2 allowlist group | text and allowlist cases | Replaced by pin NOT OK cases (each hostile file, F1-F4 repros) and the new CI test file |
| `tests/test_protect_main.py`* | :1836-1891 national pin group | national only | Same tests for the daily pin; the stub already answers `.sha` truthfully (`_blob`) |
| New `tests/test_secret_reach.py`* | none | none | I-secret-reach on both checkout files under PyYAML plus byte and token rules; fixtures for each hostile shape |
| `tests/test_workflow_lock.py` | :48 counts-key lock, CI lock of the branch file | unchanged | unchanged |
| `scripts/v1pp-probe.{sh,ps1}` step 0 | `.sh`:98-99 | runs `protect-main --check` | Unchanged code; NOT OK if Brian's checkout is behind `main` (message says to pull) |
| `scripts/cutover-data-off-main.{sh,ps1}` steps 4-5 | `.sh`:198-199, :810-851 | `--pre-cutover`, then `--check --main` | Unchanged code. The cutover is merged (8d69778) and will not re-run; a re-run would need a pin move first. Rollback does not call `protect-main`; after a rollback `-Check` says NOT OK on the daily pin until a reviewed PR moves it (fail closed, intended) |
| `docs/ops/morning-note.md` 4 item 6/6a (:453, :474) | runbook | "prints OK" | Unchanged text; the pin message itself names the fix |
| `docs/tasks/daylight-national.md` ask 4 step c | Brian's `-Check` | "should print OK" | Unchanged; D-US13-3 merges before ask 4 |
| `docs/architecture/main-protect-invariant.md` I-wf | :113-163 | national pinned | Amendment 2026-12-02 (b): both files pinned |
| **The `daily-update.yml` change process** (other threads: Clarksville daily, morning note, clock) | every PR that edits the file | edit the workflow only | Same PR moves `daily_blob` (`.sh`) and `$dailyBlob` (`.ps1`) to `git hash-object .github/workflows/daily-update.yml`; preflight shows the pin and `test_secret_reach.py` passing. Code review checks the pin move; a diff that touches `environment`, `secrets`, job-level `uses:` or `permissions` also gets security-engineer (playbook: CI diffs touching secrets). For any diff under `.github/workflows/`, the code-reviewer or security-engineer runs `python -m pytest -q tests/test_secret_reach.py` themselves at the PR head sha (not pasted output), and `protect-main -Check` runs right after the merge (no pre-merge CI runs I-secret-reach; the pin is detective only: `us13-ci/pin-after-the-fact`) |

Decision record: ADR 0017. Task: D-US13-3 (`docs/tasks/daylight-national.md`).
