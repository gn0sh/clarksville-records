# Tasks: daylight-national

ADR 0013, architecture `docs/architecture/daylight-national.md` (v2), UX draft `docs/design/daylight-national.md`,
security review `docs/reviews/security-daylight-national-design.md` (finding numbers and problem keys below). Tests run
in session (`python -m pytest -q`, the node tests for `site/static/*.js`) and the output goes in the PR. Code starts
after the ADR 0011 cutover (spec A11). No task sends a request to a city, county or Legistar client endpoint unless it
says "needs Brian's host OK". Hard-stop column: what needs Brian before the task can finish.
**M1 adds no host, workflow, secret or spend**: the only outside hosts are the Census (browser), Buttondown (already
live) and GoatCounter (already live, code `daylight-gnosh`).
**Gates from the security review.** R1 (M1 live) waits for findings 1, 2, 4, 5, 9 (tasks F5, Q2, B14, B1, F1/F2).
H1 (first Legistar request) waits for findings 3, 6, 7 (tasks C4, D1, B1/D3). Low findings are items in the tasks named.

## M1: lookup, statuses, Request it, counter, What we cover, Clarksville coming-up

| Task | Owner | Depends on | Parallel | Needs Brian |
|---|---|---|---|---|
| U1 UX draft v1 (done 2026-11-19, `docs/design/daylight-national.md`); follow-ups: N4 counter wording, finding 8 copy, small focus group | ux-designer | none | yes | Who-runs-it facts (AC1.9), before live |
| B1 Directory + gov-flags + labels files, loader, build checks, `state`, `items`, `host_ok`, `lines` | backend-engineer | none | yes | no |
| B2 Confirm FUNCSTAT and class codes; seed gov-flags | backend-engineer | none | yes (with B1) | no |
| B14 Shared guards: `https_link` + host allowlist, id regex, size caps, control and bidi stripping | backend-engineer | B1 | yes (with B3) | no |
| B3 Clarksville adapter: council + county feeds in `daylight-upcoming/1` | backend-engineer | B1, B14 | yes (with F1, F5) | no |
| B4 National builder: `digest/` pages, per-government JSON, Menu group, front-page line, behind `national.enabled` | backend-engineer | B1, B3, B14, U1 | no | no |
| B13 Header variant and the two site checks (scoped to `digest/`), plus the `digest/csp` check | backend-engineer | B4 (page set) | yes (with F2) | no |
| B5 Byte-identical golden test (switch off: all files; on: only the allowed fragments) | backend-engineer | B4, B13 | no | no |
| B7 Morning note ignores `req-` tags (test only) | backend-engineer | none | yes | no |
| B12 `tools/national/request_report.py`: `req-` counts by government from Buttondown's API, ignores ids not in the directory | backend-engineer | B1 | yes | **Brian runs it on his PC with his key** (no key given to the team) |
| F1 `national.js` pure part: jsonpUrl, classify, governments, notes, device-list functions, hardening | frontend-engineer | B1 (pagedir shape), B2 | yes (with B3) | no |
| F5 `digest/geo-frame.html` and the postMessage protocol (4.0) | frontend-engineer | B1 | yes (with F1) | no |
| F4 `us-count.js` and `window.DaylightCount` (3.9) | frontend-engineer | none | yes | no |
| F2 Page wiring: frame, states, picker, list cards, in-card form with several `req-` tags, saved list, Forget, counter button | frontend-engineer | F1, F4, F5, U1, B4 | no | no |
| F3 Browser privacy test (network log, storage, URL and title) on 12 recorded answers | frontend-engineer | F2 | no | no |
| T1 Method page section "Daylight Digest" (three storage keys, counter event, GoatCounter paths, requested governments show rough location); runbook line "every manual Buttondown send is filtered" | technical-writer | U1, F2 | yes (with F3) | no |
| S1 Security review of the build: CSP and frame, form post, counter, storage, privacy claims, header exemptions | security-engineer | F2, B4, B13 | no | no |
| Q1 QA against AC1-AC4, AC8, AC9, AC12 with recorded answers | qa-engineer | F3, B5, T1 | no | no |
| Q2 Live checks with a team address (add-vs-replace, no-cors post, redirect, confirmation copy, firewall, counter event, one real lookup per test address) | qa-engineer + manager | S1 | no | **live preview OK** (Brian's device check); **Buttondown dashboard settings (Q-A)** |
| R1 Turn `national.enabled` on in a deploy | devops-engineer | Q1, Q2, S1 | no | **yes: deploy (hard stop 1)** |

Suggested order: B1, B2, B7, F4 together (U1 draft is done) -> B14, then B3, F1 and F5 together -> B4 -> B13 and F2 ->
B5, B12, T1 and F3 -> S1 -> Q1 -> Q2 -> R1. Q2's add-vs-replace test (finding 2) can run as soon as the form markup is
fixed (after F2's first slice), against a team address, because its outcome may change the plan; run it early.

Definitions of done:
- **U1** Done when (draft done): the design covers every M1 screen. Open: the counter Done text (architecture N4),
  AC9.2 and AC9.3 copy saying requested governments show roughly where a person is (finding 8,
  `national/tags-location-disclosure`), the Method wording for N2 (names and IDs of governments), and the small focus
  group the design recommends. Includes a newsletter-wide Buttondown confirmation text that reads right for both a
  morning note sign-up and a request.
- **B1** Done when: `config/national/{directory,gov-flags,labels}.yml` exist with entries for `place-4715160`,
  `county-47125` (covered, platform daylight, `items: shown`) and `sdu-4703030` (can't cover, blocks-readers,
  `checked_doc: docs/research/rpc-cmcss-sources.md` and cmcss.net); `sitegen/national.py load_directory` (via
  `yaml.safe_load`) refuses each bad case in architecture 3.2 with a test per case, including: `items: shown` on an
  `sd*` id (`privacy-withhold/national-prefix`), a missing `items` meaning withheld, a non-daylight entry with no
  `host_ok` (`national/r5-not-enforced`), a bad `full_url`/`page`, `client`, `tz` or `final_statuses`, and a missing
  `state`; the page directory (3.4) is produced by a pure function with a test, written with `|tojson`. Section 11
  v3: `shown` needs the entry's whole canonical entry, readable, in its `SHOWN_REVIEWED` row (tests 11.3 items 1-4: shipped
  digests equal their rows, the mutation sweep, the canonical form, one covered entry per source; 8: pagedir `alias`
  only from `also`, gov-flags cannot alias or name `items`; 10: single reader of `directory.yml`, the sender imports no
  `sitegen.national*`).
- **B14** Done when (finding 4, `national/url-scheme-untrusted`; finding 12, `national/untrusted-size`): one helper
  accepts an outside URL only if `config.https_link` passes and, for a non-daylight platform, its host is on that
  platform's allowlist, and is called at collection and at build; a bad URL becomes null and the page uses
  `official_url`; ids that become a path or tag match the id regex in builder and collector; item text is cut at 2,000
  characters (`cut: true`), 150 items per meeting, 60 meetings per government; bidi overrides and controls are stripped
  and counted; one test per rule, with `javascript:`, `http:`, a credentialed URL and a bidi string. Section 11 v3:
  `is_shown(entry)` and `bind_feed(feed, entry)` (BindError on another body id or platform; withheld or stale-review
  items stripped and counted) in `sitegen/national_guards.py`, tested per 11.3 item 6.
- **B2** Done when: the FUNCSTAT, COUNTYCC/PLACECC/COUSUBCC meanings used by `governments` are quoted with their
  TIGER/Line documentation source in `docs/platform-facts.md`; gov-flags seeded for CT and RI counties, the MA
  counties without government, Nashville (with its `lines: consolidated`), the VA independent-city pattern (with
  `lines: independent-city`), each with a source link; MAX_ANSWER sized for 20 matches x 6 layers (security "needs
  verification"); no request to any government host (Census documentation pages only).
- **B3** Done when: council and county feeds validate against `daylight-upcoming/1` (a JSON schema in `schema/`);
  county items equal `agendas.json` titles byte for byte (within the B14 caps); council meetings have `agenda.state`
  `not-read` or `not-posted`; no field outside the schema (test); `time` null; the `items_withheld` flag comes from
  the directory's `items` field, never from an id prefix (`privacy-withhold/national-prefix`); tests use the repo's
  real data files. Section 11 v3: items read only when `is_shown`, only on the fixed `COUNTY_BODY_KEY` route; feeds
  carry `review` and pass `bind_feed`; the schema requires `review` (null forces withheld) (11.3 item 5).
- **B7** Done when: a sender test shows a confirmed subscriber with only `req-` tags gets no morning note edition, and
  one with `note-` and `req-` tags gets exactly the note it would get without the `req-` tag.
- **B4** (revised) Done when: with `national.enabled: true` the build writes `digest/index.html`, `covered.html`,
  `requested.html`, `geo-frame.html`, and for each covered government `digest/<st>/<body id>.html` and `.json`
  (Clarksville City Council and Montgomery County Commission); CSP per architecture section 6 on each file; the Menu
  group and the front-page line are inserted by `apply_site_fragments` as fixed strings; ICS and Atom are not written
  (M4); every visible string is verbatim source text or from `labels.yml` (a test lists them, AC4.5, AC4.8), in
  "government" words; "Report an error" present; the coming-up page prints items only from the JSON, and a withheld
  government shows the fixed label (consumers 2 and 3 of architecture section 11, tested with the fixtures there);
  the JSON validates against a schema in `schema/` with no extra key. Section 11 v3: `.json` and `.html` only from
  `bind_feed` output for covered directory entries; the builder sweep of 11.3 item 7 (`SENTINEL-ITEM-TEXT` only in the
  bound shown government's files, including a copied file with a stale `review`).
- **B13** Done when: with `national.enabled` on, `qa/site_checks.py` passes on the whole build; `header/same-on-every-page`
  holds pages outside `digest/` to exactly the old rule and digest pages to the old header plus the three named
  substitutions (plate place, no moon, no `sky-in` span), and a digest page with the Clarksville header, or any other
  difference, fails (a test for each); `switch/on-every-page` still requires one switch with unchanged options on every
  non-digest page and zero on digest pages (a test for each); `digest/csp` checks the per-file policies of
  architecture section 6 and 4.0 (the Census appears in no CSP but the frame's; the parent has `script-src 'self'`);
  the PR lists any other check that flagged a digest page with the scoped exemption proposed, each naming the prefix.
  Gains 12.3 #9 (section 12, B-ISO-6): `dates/no-raw-utc-day` reads a coming-up page `digest/<st>/<id>.html` without
  its `<main>` (the feed text); a raw day there passes, the same day outside a coming-up page or in its footer fails
  (`tests/test_national_isolation.py`).
- **B5** (revised) Done when: a test builds with the switch off and compares every output file to a build of `main` at
  the same data, byte for byte (including every `static/count.js`, `_header` output and footer); with it on, removing
  the two fixed fragments (front-page line, Menu group) and the new `digest/` and `static/` files leaves a byte-equal
  tree, and the test fails if either fragment differs by one character or appears twice.
- **B12** Done when: the script (fixture tests on recorded API shapes) prints counts per government id for `req-<id>`
  tags among confirmed subscribers only, ignores ids not in the directory and lists how many it ignored (finding 11,
  `national/form-abuse`), says "advisory: anyone can tag a known email" in its header line (finding 2), reads the key
  from an environment variable, never writes it or any email to disk, and states in `--help` that it is run on Brian's
  PC. It does not read GoatCounter; the counter's taps are read in Brian's GoatCounter dashboard.
- **F1** Done when: node tests cover the recorded 1 Public Sq answer (verified shape in platform-facts) and synthetic
  answers for: no match, 3 matches, unincorporated (no place; note `no-city`), FUNCSTAT N subdivision (dropped), CT
  county (hidden; note `no-county`), coextensive town and city (one row), independent city (one row; note
  `independent-city`), consolidated city-county (note `consolidated`), school district "not defined" (dropped), an
  alias to a covered body, nothing listable; order is place, county, cousub, school districts. Hardening
  (finding 9, `national/postmessage-hardening`): GEOID regex `^\d{5,10}$`; lookups with null-prototype objects or `Map`,
  tested with ids `__proto__` and `constructor`; pagedir via `|tojson`; `textContent` only. Device list: `loadList`,
  `saveList`, `forget`, `markRequested`, `markCounted` tested with a fake storage, including bad and oversized stored
  values, a storage that throws, and that `forget` removes all three keys.
- **F5** Done when: `digest/geo-frame.html` is built with the meta CSP of 4.0 (inline-script hash computed at build,
  Census path only) and `sandbox="allow-scripts"` without `allow-same-origin`; the parent accepts a message only for
  the right source, origin `"null"`, string type, length cap and valid JSON (tests with a message from another window,
  an object, an oversize string and bad JSON, all ignored); the address reaches the frame only by postMessage after
  "ready"; no page but the frame names the Census in its CSP; the 15 s timeout and removal of the frame are tested
  (finding 1, `national/csp-jsonp-gadget`). A short note in the PR on whether the callback name check is needed (the
  proxy refused the probe, so unverified).
- **F4** Done when: `us-count.js` sends only `GET .../count?p=count-<id>&e=true&rnd=...` (a node test with a fake
  `fetch` asserts the exact URL and options), validates the id against the id regex, sends nothing under Do Not Track,
  Global Privacy Control, an automated browser, a non-https page or an empty or malformed code, sets
  `available: false` in each of those cases, resolves on send and rejects when `fetch` rejects; a test asserts its guard
  lines equal `count.js`'s; it reads no storage and no form field.
- **F2** Done when: the address input has no `name` and the form no `action`; submit only on press; 15 s timeout with
  Retry; the result is drawn on the same page and `location` and `document.title` never change; the request form sends
  only `email` and `tag` fields, one `req-<id>` per ticked government (own card's id always, others unticked by
  default), in one post by no-cors `fetch` with the native post as the fallback; every ticked card flips to Sent and
  its id is stored under `daylight.us.requested`; the email is never stored; the "Just count me" button shows only when
  `DaylightCount.available`, sends one event on a tap, shows the Done and Failed text, and stores the id under
  `daylight.us.counted`; "Your saved list" and "Forget this list" work (all three keys removed); everything works with
  analytics off; focus moves exactly once after each result.
- **F3** Done when: the browser test asserts, for each of 12 recorded answers, that only the Census request URL holds
  any address part, the page URL and title never do, storage holds no key but the three of architecture 3.8 with the
  shapes there, the Buttondown post (stubbed) holds exactly `email` and the expected `tag` fields, and the GoatCounter
  request after a tap (stubbed) holds exactly `p`, `e` and `rnd`.
- **T1** Done when: the Method page section lists the three storage keys and what each holds, the counter event and what
  GoatCounter sees (government id as an event name, plus the request's IP and browser, which it says it does not
  keep), and says plainly that requested governments show roughly where a person is (finding 8,
  `national/tags-location-disclosure`); the runbook gains the line that every manual Buttondown send must be filtered
  to its intended tag (finding 13, `national/unfiltered-send`); `slop-stopper` is not required (no marketing copy).
- **S1** Done when: review report committed by the manager; any high finding fixed; the findings 1, 2, 4, 5, 9 are each
  shown closed by test or by the Q2 result; accepted risks recorded (R-B, R-D).
- **Q1** Done when: QA report shows each M1 AC pass or a bug with a problem key.
- **Q2** Done when, recorded in `docs/platform-facts.md` (finding 2, `national/tags-existing-subscriber`, gates R1): (a)
  with a team address already holding `note-` tags, a form post carrying only `req-` tags ADDS them and keeps the
  `note-` tags (tags read by API, not the side panel); if it REPLACES them, stop: this is high, R1 is blocked, and the
  manager takes the fallbacks in architecture risk R-A to Brian; (b) a post from the live page by no-cors `fetch`
  subscribes a new team address (email arrives, tags present), else the native-post fallback is chosen and F2 is
  changed; (c) the confirmation email text, and whether the redirect can point to `digest/requested.html` (Q-A);
  (d) Buttondown's firewall and IP filtering are on (finding 11); (e) a counter tap shows in Brian's GoatCounter
  dashboard as `count-<id>`; (f) one live lookup each for the spec's test addresses plus CT, MA, NY, PA, VA, with the
  governments listed matching the expected lists; (g) M1's "done when" in the UX draft: Brian requests a government with
  a team address, confirms, and Brian sees it with B12 on his PC.
- **R1** Done when: Brian's typed OK is in the thread and the deploy shows `digest/`; Clarksville pages unchanged except
  the two fixed fragments (B5).

## M1.5 (after M1, independent)
| Task | Owner | Depends on | Needs Brian |
|---|---|---|---|
| B8 Superseded: the counter is in M1 as F4 (ADR 0013 decision 5 delta, architecture N3) | none | none | no |
| B10 Coverage share estimate: offline script writes `config/national/share.yml` ({pct, k, date}); builder prints the What we cover sentence only when the file exists | data-analyst + backend-engineer | M1 live | no (Census requests from our side use made-up addresses only; no Daylight user data) |
| F7 Move the existing landing-page address box to the static frame (finding 1 follow-up; changes Clarksville pages on purpose, own PR, own golden update) | frontend-engineer | F5, M1 live | no |
| B9 City Council agenda item reader from stored CivicClerk agenda PDFs | backend-engineer, opus/high review | M1 | no (no new host: PDFs already stored) |

- **B9** Done when: council upcoming items are stored as printed (the county reader's whitespace rules) for agendas
  already in the store; no new request; the Clarksville site's existing pages are unchanged byte for byte except the
  intended new item text; 10 sampled items match the PDF.

## M2: Legistar wave 1 (Salem first)
| Task | Owner | Depends on | Parallel | Needs Brian |
|---|---|---|---|---|
| C1 Fetcher tenant rule (`tenant_key`, `TenantBlocked`, `limit_tenant`) | backend-engineer (opus/high: state) | none | yes | no |
| C2 Legistar upcoming reader on recorded fixtures (status-aware, EventBodyId, cache by LastPublished) | backend-engineer | B3 schema | yes | no |
| C3 National run: budget order, health, proposals, never fails the run on one body | backend-engineer | C1, C2 | no | no |
| C4 ICS writer in Python with RFC 5545 escaping (finding 3); Atom via `sitegen/feeds.py` (M4 ships them, the writer lands now) | backend-engineer | B3 schema | yes | no |
| D1 `national-update.yml`, concurrency `national-collect`, budget, push `national-data`, attest; read-only collect job, separate write-scoped push job, pinned `--cert-identity` (finding 6) | devops-engineer | C3, ADR 0011 cutover | no | **ruleset for `national-data` is Brian's PC (U3-0)** |
| D2 Daily deploy reads attested `national-data` (owning thread's file; gains 12.3 #8 and #9: the switch off ignores any `RECORDS_NATIONAL_DATA`, and the site checks pass feed text with raw days; `tests/test_national_isolation.py`) | devops-engineer | D1 | no | no |
| D3 Collector refuses a non-daylight entry without `host_ok` (finding 7); directory checks reused from B1 | backend-engineer | C3, B1 | no | no |
| A2 State the `national-isolation` invariant and consumers (architecture section 12, done 2026-11-20) | software-architect | S2b | no | no |
| B-ISO National isolation, backend (architecture 12.2: B-ISO-1 to -7; S2b findings 1, 2, nit b, new N2-N4) | backend-engineer (opus/high) | A2 | yes, with D-ISO | no |
| D-ISO National isolation, workflows (architecture 12.2: D-ISO-1 to -8; S2b findings 3, 4, 5 optional, nits a, d, e, new N1) | devops-engineer | A2 | yes, with B-ISO | **nit e only: `national-data` ruleset blocks force-push and deletion (Brian's PC, batched with U3-0)** |
| D-ISO-9 Daily issue on `national: degraded` or a degraded government (with S2b ruling 5's >20% stale issue) | devops-engineer | B-ISO | no | no |
| B-ISO-12..15 Row 6s (architecture 12.1 row 6s, 12.2 v3; S2d findings 1, 2, nit a): fixed-title rule, `host_ok.date` floor on `checked_at`, blanking only inside digest-meeting sections, exact ordered `digest/feed-text`; 12.3 #15 | backend-engineer (opus/high) | A2 v3 | yes, with D-ISO-16..17 | no |
| D-ISO-16..17 S2d nits b, c: one exact body-id rule in every copy (workflows, schema, `collector/national/run.py:76`); attestation warning text | devops-engineer | A2 v3 | yes, with B-ISO-12..15 | no |
| S2 Security review C1, C2, C4, D1, D2, D3 | security-engineer | D2, D3, C4 | no | no |
| P1 Terms check for the Legistar Web API; record in platform-facts | deep-researcher | none | yes | no |
| A1 State the `privacy-withhold` invariant and consumers (architecture section 11, done in v2) and review it before C2 | software-architect | none | yes | no |
| H1 First request to `webapi.legistar.com` for Salem only (probe mode, recorded as fixture) | backend-engineer | C1-C4, D1, D3, P1, S2 | no | **yes: host OK (R5); the date and link go in the entry's `host_ok`** |
| R2 Salem covered in directory + deploy | devops-engineer | H1, QA of the Salem page | no | **yes: deploy** |

H1 gates (security review): finding 3 (C4), finding 6 (D1), finding 7 (B1, D3).
- **B-ISO / D-ISO** (`national-isolation`, architecture section 12) Done when: every test of 12.3 passes in the
  PR output (#1-9 and #13 backend, #10-12 devops); each 12.1 row marked "breaks" cites its closing test; then a fresh
  code review and a fresh security review (the diffs touch CI). D-ISO-1 and D-ISO-2 land first (they hold the
  Clarksville deploy with the switch off); B-ISO and D-ISO-9 gate `national.enabled: true` with any collected entry.
  v3: B-ISO-12..15 and D-ISO-16..17 likewise gate the switch (not a release blocker); Done when 12.3 #15 and the
  extended D-ISO-10 test pass in the PR output, the switch-off fixture build is byte-identical to 30cb61d2, and a
  fresh security review passes (D-ISO-16 touches CI).
- **C1** Done when: tests show a 403 on `/v1/a/` blocks only tenant `a`; 403 from a second tenant, 429, a 403 on
  robots.txt and a non-JSON 403 each block the host; delay and caps stay per host; `/v1/Salem/` and `/v1/salem/` are
  one tenant (finding 10, `national/tenant-key-normalize`); existing fetch tests unchanged.
- **C2** Done when: fixture tests: a "Draft" agenda yields no items request and `not-final`; "Final" and "Final-Revised"
  yield items only for an entry with `items: shown`; an entry with `items: withheld` (including a `place-` entry for a
  youth council) makes no items request at all and its JSON and cache hold no item text, tested with one `sd*` and one
  such `place-` fixture (`privacy-withhold/national-prefix`); an unknown status yields `not-final` plus a proposal;
  agenda PDFs are linked, never requested; B14 caps and URL rules apply to every field read.
- **C3** Done when: a run with a synthetic budget of 10 records `budget-skipped` for the rest; a host stop marks the
  remaining bodies stale, never cant-cover; no curated status is written; ids matched against the id regex before they
  become paths; each run stamps when it checked each body, and that stamp (not a document's first fetch) is the
  feed's `checked_at` and, on success, `last_ok_at` (B4 review, `national-freshness/checked-at-is-first-fetch`).
- **C4** Done when (finding 3, `national/feed-ics-injection`): a title or item text holding `\r\nBEGIN:VEVENT`, a
  semicolon, a comma and a backslash comes out as one escaped, folded (75 octets) line of one VEVENT; a parser test reads
  the file back as exactly the expected events; control characters are stripped through `feeds.clean`; UIDs are stable.
- **D1** (added) Done when: the collect job declares `contents: read` and holds no token; the push job alone has
  `contents: write` and writes only `data/national/**` to `national-data`; the deploy gate pins `--cert-identity` per
  workflow and branch (an attestation from another workflow or branch is refused, tested); security re-confirms.
- **D3** Done when: the collector and the build both refuse a non-daylight entry with no `host_ok: {date, link}`, with a
  test each (finding 7, `national/r5-not-enforced`).

## M3 / M4 / M5 (outline; detailed when each starts)
- M3: "email me when it opens" send (Brian OKs each; every manual send filtered to its tag, finding 13); letter (spec
  US6) with contact fields in the directory. The request report itself is B12 in M1.
- M4: weekly edition mode in `sender/` with a merged metadata stamp (ADR 0013 decision 8); per-body item cap; ICS and
  Atom shipped from the C4 writer; JSON linked from Method; Follow block; sign-up page with a consent design for `wk-`
  tags before any build (finding 2: anyone can post tags for a known email); Brian approves sample, postal address,
  first send. PM rewords AC7.1 first.
- M5: platform order per ADR 0013 decision 9 (BoardDocs, eScribe, CivicClerk by requests; then Municode, PrimeGov).

## US13 batch (Spread the word; architecture section 13, ADR 0016)
Ships as one batched deploy before the January 2027 launch (Brian's OK, hard stop 1). The share button (F-US13-1) is
already in progress separately in `site/static/national.js`.

| Task | Owner | Depends on | Parallel | Needs Brian |
|---|---|---|---|---|
| SEC-US13 Security review of ADR 0016 and architecture 13 (questions 13.12) before code | security-engineer (opus/high) | none | yes | no |
| U-US13 Labels: Most requested heading, AC13.7 note, "Counts as of", two empty states, Added because you asked heading and "None yet.", share text | ux-designer | none | yes | no (labels ride the batch's preview test) |
| B-US13-1 `tools/national/counting.py` (shared, stdlib) and `tools/national/request_counts.py` (13.4): read-only adapter, `min_interval`, note-window guard, floor, zero-out guard, `new`/`jump` lines, exit codes | backend-engineer (opus/high: data integrity) | SEC-US13 | yes (with B-US13-3, D-US13) | no |
| B-US13-2 `request_report.py` also counts ids not in the directory, second section (13.11) | backend-engineer | B-US13-1 (shared module) | yes | no (Brian reruns it when he next wants a report) |
| B-US13-3 `config/national/requested.yml` loader and checks; `opened_after_requests` directory key; `national.share_url` | backend-engineer | none | yes | no |
| B-US13-4 Builder: `read_requests`, Most requested rows (alias max, order, floor again), Added because you asked, empty states, `digest/request-floor` site check, golden update | backend-engineer | B-US13-3, U-US13 | no | no |
| D-US13 `national-update.yml` job `counts` (weekly count day only, 13.3), push carry-forward, report, tree helper path (three copies), `protect-main` rule and pin (13.7) | devops-engineer | SEC-US13, B-US13-1 interface | yes (with B-US13-4) | **one-time setup (ask 4 below)** |
| F-US13-1 Share button reads `national.share_url` from `#digest-config` (AC13.1-13.3) | frontend-engineer | B-US13-3 | yes | no |
| S-US13 Security review of the code (fresh: touches CI, a secret and protect-main) | security-engineer (opus/high) | B-US13-1..4, D-US13, F-US13-1 | no | no |
| Q-US13 QA against AC13.1-13.10 with fixture `requests.json` files (missing, bad, under-floor, alias pair, held) and one live counts dispatch after setup | qa-engineer | S-US13, ask 4 done | no | no |
| R-US13 Batched deploy | devops-engineer | Q-US13 | no | **yes: deploy (hard stop 1)** |
| V-US13 Pre-ship check, widened 2026-12-02 (`us13-counts/membership-oracle` M1 b, `us13-counts/key-scope-unenforced` L1): with Brian's own test addresses on the live form, (1) does a `req-` tag land on an **existing** confirmed subscriber (read it on Brian's PC with `request_report.py` or `tag_probe.py --dry-run`, then remove the test tag); (2) does the form answer differently (status, redirect target, page text, email) for an existing and a new address; (3) in Buttondown Settings -> API -> Keys, list the categories and confirm the counts key is Subscribers: Read and every other category None, and whether Emails is its own category. (4) after (1), is that subscriber's `type` still `regular` (architecture 13.13 V-US13 addition); (5) does the Subscribers listing include a not-yet-confirmed address the form just created (13.13 P7; security delta p7-size Low). Record all five in `docs/platform-facts.md`, apply the 13.13 decision rule, note the result in ADR 0016 | qa-engineer (writes the steps), Brian (does them) | none | yes | **yes: rides ask 4** (test addresses only) |
| B-US13-5 I-counts fix (architecture 13.14; security M1 fix a, L1, L3): reviewed-only file and logs, strict `requested.yml` id reader, `/emails` 403, build log without the waiting number, `load_requested` parity and alias refusal, `request_report.py` "waiting for review" mark, copy rewording | backend-engineer (opus/high: data integrity, a family on its third hit) | none (B-US13-1..4 merged on the branch) | yes (with D-US13-2) | no |
| D-US13-2 protect-main allowlist for `daily-update.yml` (security L2; *allowlist superseded by D-US13-3*) and the counts launch's `--requested` argument | devops-engineer | B-US13-5 interface (`--requested`) | yes (with B-US13-5) | no |
| B-US13-6 I-counts part B (architecture 13.13 P4/P5, 13.14 part B; security delta cap-decrement Medium and 5000-hold Low, option a): the job counts each regular subscriber once per reviewed id with no cap (`counting.count_reviewed`); the 5,000 check moves to `requested.yml` rows (exit 1 before any request); the cap stays in `request_report.py` only | backend-engineer (opus/high: data integrity, family `us13-counts/membership-oracle` past the loop rule) | B-US13-5 merged | yes (with V-US13) | no |
| D-US13-3 I-secret-reach (architecture 13.15, ADR 0017; security D-US13-2 F1-F4, plus S3): pin `daily-update.yml`'s blob sha in both `protect-main` twins; remove the daily allowlist scanner outputs; new `tests/test_secret_reach.py` checks both workflow files with PyYAML under byte and token rules | devops-engineer (opus/high: security, family `us13-counts/secret-reach` past the loop rule) | D-US13-2 merged | yes (with B-US13-6) | no |
| O-US13 Switch `national.share_url` to `https://daylightdigest.org/` after the 13.9 checks pass; add the domain to `gnosh-uptime` | devops-engineer | Brian's forwarding step | yes | no (his step 7 is already in the switch-on runbook) |

Suggested order: SEC-US13 and U-US13 and B-US13-3 at once -> B-US13-1 and F-US13-1 -> B-US13-2, B-US13-4 and D-US13 in
parallel -> S-US13 -> **B-US13-5 and D-US13-2 in parallel -> security delta re-review of both (fresh for D-US13-2:
CI and protect-main)** -> B-US13-6 and D-US13-3 in parallel -> delta security re-review of B-US13-6 and fresh security
review of D-US13-3 (protect-main, a secret's reach) -> ask 4 (with V-US13) -> Q-US13 -> R-US13. Ask 4 (the key) waits for B-US13-5 to merge, so
no counts file is ever written by pre-fix code (I-counts row 9).
- **B-US13-5** Done when (tests, each named for its key):
  - `us13-counts/membership-oracle`: a fake opener with ids A (row, 6), B (no row, 9), C (row, 3): the written file
    and stdout hold only A; the summary says 1; no `new B`/`jump B` line; B appears in no output, exception or
    temporary file. A previous file holding B and a removed row D is filtered: no hold, no line for B or D.
    `dump_requests` and `changes` raise or skip on an id outside the reviewed set (unit tests).
  - `requested.yml` reader: `counting.reviewed_ids` equals `sitegen.national.load_requested`'s ids on the real file
    and on fixtures (empty `places: []`, one row, three rows, comments holding `id:`); a quoted id, a flow-style row,
    `id :` or a tab exits 1 in the job and is refused by `load_requested` (same fixtures). Missing, a link or not a
    regular file exits 1, nothing read (fake opener sees no request). `--requested` is required; absent exits 1.
  - `load_requested` refuses a row whose directory entry has a non-empty `also` (fixture).
  - `us13-counts/key-scope-unenforced` (L1): `/emails` 200 exits 2 "key too broad" and `/newsletters` 403 alone is
    not enough; 5xx at `/emails` exits 5; 401 exits 2; in every case no subscriber is read (fake opener order test).
  - Build log: `most-requested: <k> listed` only; a file holding an unreviewed id at 9 changes neither the page nor
    the log (golden).
  - `request_report.py` prints "waiting for review" for an id at 5 or more with no row, and nothing in the job or
    build uses that list.
  - `us13-counts/disclosure-copy` (L3): `form.counts` and `how.requests-3` say a government's name and count show once
    it has 5 or more requests and we have checked its name; no "confirmed"; `requested.yml`'s header comment points to
    Brian's report, not to `new` log lines.
- **B-US13-6** Done when (architecture 13.14 part B and its consumer table; tests named for their keys, fake opener
  as in B-US13-5; "outputs" means the written file's bytes, stdout, stderr and the exit code):
  - `counting.count_reviewed(rows, reviewed)`: counts only `type == "regular"` rows, once per subscriber per reviewed
    id; keys are a subset of `reviewed`; no cap, no `ignored`; a tag naming an unreviewed or invalid id is skipped and
    never stored (unit tests, including `req-` with hostile text).
  - `us13-counts/membership-oracle` (cap-decrement), **adding tags never lowers a written count**: base fixture with
    reviewed A at 6 and B at 5, victim among both; for each of +0, +1, +20, +21 and +500 extra `req-` tags on the
    victim (valid unreviewed ids, reviewed ids, invalid ids, a mix), every written count is >= the base count and
    A's and B's counts are exactly the base whenever the added tags do not name them. Plus a property test (seeded,
    stdlib `random`, 200 cases): adding any tags to any one subscriber never lowers any written count.
  - `us13-counts/membership-oracle` (5000-hold), **exit and log output identical whatever unreviewed ids exist**: the
    base fixture's outputs are byte-identical with 0, 1, 21, 5,001 and 20,000 distinct unreviewed ids spread over
    1 to 1,000 subscribers (on the victim and on new subscribers), with invalid `req-` tags, and with
    unactivated/unsubscribed rows holding reviewed tags. Replaces `test_more_than_5000_distinct_ids_is_held...`.
  - `--requested` with 5,000 rows runs; with 5,001 rows exits 1 `error: --requested has more than 5000 rows`, before
    any request (fake opener sees none), nothing written.
  - The job never calls `counting.tally` (monkeypatch it to raise; the job still exits 0). Exit 3 occurs only for the
    drop guard and an invalid previous file (existing tests still pass).
  - `request_report.py` unchanged in behaviour: its cap tests (`tests/test_request_report.py:76, :80-85`) and the
    `tally` cap tests (`tests/test_request_counts.py:252-261`) still pass; its docstring says the published count of
    a reviewed id can exceed the report's.
  - Module texts of `counting.py` and `request_counts.py` match the consumer table (no "more than 5,000 distinct ids
    exits 3", no cap in the job's steps). Preflight (`docs/ops/preflight.md`) output pasted in the PR.
- **D-US13-2** Done when: `protect-main.sh` and `.ps1` (one rule, both scripts) accept in `daily-update.yml` only the
  environments `github-pages` and `morning-note` and only the secrets `BUTTONDOWN_API_KEY` and
  `MORNING_NOTE_CANARY_IDS`; an `environment:` line holding `${{`, a quote, a backslash escape or anything but a bare
  allowed name is NOT OK; each of these is a NOT OK test (`${{ format(...) }}`, `"morn\x69ng-note"`, a third
  environment, a third secret); the counts launch in `national-update.yml` must pass `--requested
  "$ROOT/config/national/requested.yml"` (NOT OK test without it); pins move in the same PR.
- **D-US13-3** Done when (architecture 13.15 and its consumer table; ADR 0017; tests named for their keys; owner
  devops-engineer, both twins in one PR, run in its own worktree):
  - **Pin, both twins** (`us13-counts/secret-reach`): `scripts/protect-main.sh` holds `daily_blob=<40 hex>` and
    `.ps1` holds `$dailyBlob = '<40 hex>'`, each once, read with the same call and messages as the national pin
    (`gh api ".../daily-update.yml?ref=$wref" --jq .sha`; `.ps1` `Lines ... '.sha'`), in both modes and with
    `--main`. A test keeps both equal to `git hash-object .github/workflows/daily-update.yml` and to `_blob` of the
    file (as `test_the_national_pin_is_this_checkouts_file_in_both_twins`). NOT OK text: "main's daily-update.yml is
    not the reviewed one (blob X, reviewed Y): a changed daily-update.yml needs its pin moved in a reviewed PR
    (architecture 13.15, ADR 0017); if main has not changed, pull main and run this again". A refused or empty `.sha`
    read is NOT OK.
  - **Stub tests, NOT OK with the pin message** (main serves each file; the stub answers its true `.sha`):
    `docs/reviews/repro-d-us13-2/evil2.yml` (F1: the lone CR is in this file, not `evil1.yml` as the review text
    says) and `evil1.yml` (F2 dash-block and F3 case); and the real file with exactly one change each: a lone CR in a
    `run: |` line (F1), U+0085, U+2028, U+2029, a leading BOM, `      - run: |` followed by a step `env:` holding
    `"${{ \x73ecrets.OTHER }}"` (F2), `${{ SECRETS.OTHER }}` and `environment: Request-Counts` (F3), a job-level
    `uses: ./.github/workflows/national-update.yml` (S3). The real file is OK.
  - **Scanner removal** (both twins): `denv`, `dsec`, `esc` and `rc` are gone from `wf_awk` and `WfShape`, with their
    four NOT OK lines and the "environments ... secrets ... backslashes" echo; a test asserts each string is absent
    from both scripts. The test groups at `tests/test_protect_main.py:1280-1326` and `:1328-1457` are replaced by
    the pin cases above. The workflow group (`:1145-1278`) serves the real `daily-update.yml` on every OK path; its
    synthetic-shape cases expect their own shape line plus the pin NOT OK. National checks, `sec`, `envs` and `juses`
    are unchanged.
  - **`tests/test_secret_reach.py` (new; the property, on both checkout files):** one function
    `problems(data: bytes, kind: "daily"|"national") -> list[str]`, empty on the real `daily-update.yml` and
    `national-update.yml`. It FAILs, each as its own named test case: any byte outside 0x20-0x7E and LF (lone CR,
    CRLF, tab, U+0085, U+2028, U+2029, BOM, any byte >= 0x80; F1, F4); any anchor, alias, tag, merge key `<<`,
    directive or second document (`yaml.scan` tokens); a key twice in one mapping (a loader that refuses duplicates;
    PyYAML keeps the last silently); S1: an environment other than `github-pages` in `deploy` and `morning-note` in
    `note` for daily, other than `request-counts` once in `counts` for national, in plain, mapping (`name:`), quoted,
    escaped (`"request\x2dcounts"`), flow (`{name: ...}`) or expression (`${{ format('{0}-counts', 'request') }}`)
    form; S2: `secrets` (any case) in any key or value except a whole value `${{ secrets.NAME }}` with NAME on the
    file's list (`secrets: inherit`, `toJSON(secrets)`, `secrets['X']`, `${{ Secrets.Buttondown_Counts_Key }}`,
    `${{ SECRETS.OTHER }}`, a top-level `env:` secret), and `request-counts` or `buttondown_counts_key` (any case)
    anywhere else; S3: any job-level `uses:` (local and `owner/repo/...@sha`). Both repro files FAIL. Names are compared
    after parsing, so escapes are already decoded.
  - **Twins:** the `.ps1` runs every stub test above under `pwsh_twin` where `pwsh` is installed; where it is not, the
    PR says "`.ps1` stub tests not run: no pwsh" with the skip count, and the static parity test (pin string, call,
    messages present in both) runs anyway.
  - Both script headers describe the daily pin and point to 13.15; `docs/ops/preflight.md` output pasted in the PR
    (full `pytest -q tests/test_protect_main.py tests/test_secret_reach.py tests/test_workflow_lock.py` counts). Fresh
    security review (touches `protect-main` and a secret's reach); L2 and F1-F4 close only on its approve.
  - **Process note for every later `daily-update.yml` PR** (other threads): move both pins in the same PR; the pin test
    and `test_secret_reach.py` must pass in its preflight. A diff touching `environment`, `secrets`, job-level `uses:`
    or `permissions` also gets security-engineer.
- **B-US13-1** Done when: a fake opener test shows only GETs (a PATCH or POST is refused before any request); counts
  one per subscriber per id; only `type == "regular"` counted; an id under 5 never appears in the file, the log or an
  exception; an empty or halved set exits 3 with nothing written unless `counts_accept_drop`; site times 00:00-09:59
  exit 4; `python -I -S -c "import tools.national.request_counts"` passes; no output holds `@`.
- **B-US13-4** Done when: fixtures for each 13.8 row give the stated page; an alias pair (4 and 3) is listed at 4, i.e.
  not at all, and (6 and 6) at 6, never 12; ties order by state name then name; no count under 5 in any built file;
  switch-off build byte-identical.
- **Security-review fold-in, 2026-12-02** (`docs/reviews/security-us13-request-counts-design.md`; each item is also done-when for the task named):
  - **B-US13-1** `us13-counts/key-scope-unenforced`: before reading any subscriber `GET /v1/newsletters` must answer 403, else exit 2 "key too broad" with no subscriber read; test with a fake opener answering 200.
  - **B-US13-1** `us13-counts/tag-stuffing`: a subscriber with more than 20 valid `req-` ids counts as ignored for all; more than 5,000 distinct ids exits 3 (held), nothing written; tests at 20/21 and 5,000/5,001. *Superseded for the job by B-US13-6 (cap and hold now report-only / rows-only).*
  - **B-US13-1** `us13-counts/log-injection`: only validated ids are printed; one catch-all, fixed text, no traceback; test with hostile tag text in the fake opener (newline, `::error::`) shows it never reaches output. Q4: the previous file is validated with the builder's rules; invalid exits 3 (test).
  - **D-US13** `us13-counts/push-stray-file`: push always deletes `data/national/requests.json` from the collect artifact before it writes or carries forward its own (test: a collect artifact holding a forged file).
  - **D-US13** `us13-counts/invocation-path`: the counts step uses the note job's `python -I -S -X pycache_prefix=... -c` pattern with an explicit `sys.path`; the previous file's folder is never on `sys.path` (test).
  - **D-US13** `us13-counts/log-injection`: `::stop-commands::` around the step's output; every input (including `counts_accept_drop`) arrives through `env:`, never inside `run:`.
  - **D-US13** protect-main shape checks (`.sh` and `.ps1`; Q3): counts needs `gate`; `permissions: contents: read` only; no `download-artifact` or cache in the job; exactly one environment secret `BUTTONDOWN_COUNTS_KEY`; no repo-level secrets; each violation is a NOT OK test.
  - **D-US13** weekly refresh (`us13-counts/membership-oracle`): counts runs on the weekly count day only; the other daily runs skip it and push carries the file forward (workflow test).
  - **U-US13 and technical-writer** `us13-counts/disclosure-copy`: the request copy and the How-it-works page say that counts are public per government once a government reaches 5 requests.
  - **D-US13 (report text)** `us13-counts/hold-wording`: the hold issue says purges or self-unsubscribes can trigger it, and gives a one-click dispatch link for `counts_accept_drop`.
- **D-US13** Done when: `protect-main.sh --check` against the branch file reports the new shape OK and a second
  environment or secret NOT OK (tests); push carries `N`'s `requests.json` forward when counts is skipped, failed or
  held (workflow test); the three tree-helper copies are equal (test).

## Asks for Brian (batched for the manager's card)
0. Before Q2 (Buttondown dashboard, free if available): set the confirmation redirect to `digest/requested.html` and
   edit the newsletter-wide confirmation text (U1 supplies it). Options: yes / skip. Recommended: yes (default: the
   label rides in the confirmation email as the design allows). Also confirm the who-runs-it facts (AC1.9, UX Q2) and
   run `tools\national\request_report.py` once on your PC with your Buttondown key (B12; the key never leaves your PC).
   Architecture N1 (Menu group on every page: accept / front-page line only; recommended accept) and N2 (device list
   keeps names with ids: accept; recommended accept) are the manager's to record; default if no answer: accept.
1. M1 live (R1): deploy `digest/` behind the switch after QA and security. Options: yes / not yet. Recommended: yes,
   once Q2 passes (default if no answer: stays off).
2. Host OK for `webapi.legistar.com`, Salem City Council only (H1). Options: yes / later. Recommended: yes, after S2
   (default: no request is made).
3. Postal address for email footers (M4 only, CAN-SPAM): LLC address / P.O. box / decide later. Recommended: decide
   later (default: no national email).
4. US13 one-time setup for public counts (ADR 0016; only after SEC-US13 passes and D-US13, B-US13-5 and D-US13-2 are merged; the manager
   sends it with exact links). Options: yes / later. Recommended: yes. Default if no answer: the counts job fails with
   "key missing", the page says "Counts are not available yet.", nothing else waits. Steps, one action each:
   a. buttondown.com -> Settings -> API -> Keys -> new key, label `daylight request counts`, Subscribers **Read**,
      every other category **None** (Emails and Newsletter included); copy it. Then do the three V-US13 checks the
      manager sends with this ask. (If there is no per-category choice, stop and say "no scoped keys": public
      counts then wait, 13.12 decided q2; a scoped key already worked on the free plan, `platform-facts.md:272`.)
   b. github.com/gn0sh/clarksville-records/settings/environments -> New environment `request-counts` -> Deployment
      branches: Selected branches -> add rule `main` (type branch) -> Add secret `BUTTONDOWN_COUNTS_KEY`, paste.
   c. On the PC: `powershell -NoProfile -File scripts\protect-main.ps1 -Check -Apps claude`; it should print `OK`.
