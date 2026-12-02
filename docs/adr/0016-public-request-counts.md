# ADR 0016: Public request counts come from a read-only key in the national workflow, through `national-data`

Status: **proposed** (software-architect, 2026-12-02), feature `daylight-national`, spec amendment US13 (AC13.4-13.9,
A21). Design only. Contracts and the full option table: `docs/architecture/daylight-national.md` section 13. Tasks:
`docs/tasks/daylight-national.md` "US13 batch". Builds on ADR 0004 (sender adapter), 0011 (data off main, I-in,
I-prov), 0013 (national, decision 6: `national-update.yml` and `national-data`) and 0015 (the note's arm window).
**Recommend a security-engineer review before any code** (it changes where a Buttondown key lives and lifts
`national-update.yml`'s "no environment, no secret" rule). A Brain Trust is not needed: every part is reversible by a
revert and a key revoke.

## Context
- Brian answered open question 5 (2026-12-01): show a public "Most requested" list with counts, at 5 or more
  confirmed email requests per government. Counts must reach the What we cover page with no email address leaving
  the counting step, and only ids and counts leaving Buttondown (AC13.8).
- Tags are readable only per subscriber (`GET /v1/subscribers/{id}`); the listing answers `tags: []`. A count is one
  read per confirmed subscriber.
- The key lives on Brian's PC and in the `morning-note` environment, used only by `daily-update.yml`'s `note` job.
- Merges to main need Brian's typed line on his PC; nothing may need a merge per count update. No person may write
  `records-data` or `national-data` (ADR 0011 I-in, I-prov; ADR 0013 decision 6 attestation).
- `protect-main` forbids an environment or secret in `national-update.yml` (pinned by blob sha) and a third workflow
  file.
- Buttondown offers granular API keys (Subscribers: Read, others None) since 2026-01-24. A scoped key worked on the
  free plan (read `/tags` 200, refused `/newsletters` 403; 2026-11-16, `docs/platform-facts.md:272`).

## Decision
1. **A new job `counts` in `national-update.yml`**, once a week (the `23 16 * * *` line on the count day only, or a gn0sh dispatch with
   `request_counts`), main only, first attempt only, in a **new environment `request-counts`** (main only) holding a
   **new read-only Buttondown key** `BUTTONDOWN_COUNTS_KEY` that Brian creates (Subscribers: Read; everything else
   None). Stdlib only, no install, adapter in `read_only=True`, 0.5 s between requests, refused inside the note's
   window `[00:00, 10:00)` site time.
2. **The 5-request floor and the reviewed list are applied inside that job**, before anything is written or
   printed. Its only output is `requests.json` `{schema, taken, floor, counts: {id: n}}`, holding only ids with a row
   in `config/national/requested.yml` read from the run's own main checkout (amended 2026-12-02, code security review
   M1 fix a; invariant I-counts, architecture 13.14); no email, subscriber id, total or time. Ids waiting for review
   appear only in Brian's local `request_report.py`. The key must be refused at `GET /v1/newsletters` and
   `GET /v1/emails` (403) before any subscriber is read.
3. **The national push writes it to `national-data`** (attested by `national-update.yml` on main); the daily build
   reads it through D2, softly. A skipped, failed or held count keeps the previous file and its date; it is never
   zeroed (zero-out guard: an empty set or a fall of more than half is held until a gn0sh dispatch accepts it).
4. **A government appears anywhere public (page, file, log) only after a reviewed row in
   `config/national/requested.yml`** (Census name and state), added only for an id at 5 or more in Brian's report.
   The build merges `also` aliases by max, never sum. This is the abuse check and the name source for Not covered yet
   governments. Cost: one PR per new place, never per count.
5. **"Added because you asked"** is a curated directory key, `opened_after_requests: YYYY-MM`, on covered entries. No
   secret, no new data path.
6. **The share link is `https://daylight.gnoshcodes.com/digest/` until `daylightdigest.org` forwards over HTTPS** (a
   301 to that page with a valid certificate, checked by curl and in `gnosh-uptime`), then one config line
   (`national.share_url`) switches it.
7. `protect-main` allows exactly one environment (`request-counts`), in exactly job `counts`, and exactly one secret
   (`BUTTONDOWN_COUNTS_KEY`) in `national-update.yml`, checks that environment's branch policy, and pins the new blob.

## Alternatives considered
- **a) Count in `daily-update.yml` with the `morning-note` environment, file on `records-data`.** No Brian step and no
  new key, but the send-capable key runs in a second job up to five times a day, and the counts job would sit on the
  path of update, push, deploy and note: a skipped or failed counts can skip the Clarksville deploy and the morning
  note unless every later job is rewritten with status functions, or the counts travel run to run by artifact.
  Second fallback.
- **b with the full key copied** (if Brian's plan has no granular keys): same isolation from Clarksville, but a
  second copy of a key that can send; only code (`read_only=True`) stops a write. First fallback, for
  security-engineer to rule on.
- **c) Brian's PC runs a weekly script and commits the counts.** No key in Actions at all, but a person's commit on
  either data branch breaks I-in/I-prov, and the only legal path (a PR to `config/` on main) is a Brian merge every
  week. Rejected (Brian's rule: minimise his steps).
- **d) Count in the `note` job**, which already reads every subscriber by id. No new key or reads, but it puts counting
  code on the send path and its result would need a second writer job or a cross-run channel to reach the site.
  Rejected.
- **No review list (show any id at 5 or more, names from the Census gazetteer offline).** No per-place merge, but a
  scripted or tagged-email inflation would appear with no human look, and the gazetteer is a new multi-megabyte
  input. Rejected for now; revisit if more than two places a week wait for review.
- **Display caps (growth per day, a ceiling).** The number shown would stop being the count. Rejected.

## Consequences
- Brian does a one-time setup (about 5 minutes): the key, the environment and its secret, then
  `protect-main.ps1 -Check`. Until then the counts job fails with exit 2, the report issue says so, and the page shows
  "Counts are not available yet." Nothing else waits on it.
- A compromised counts job could read subscriber addresses and tags (the read scope), but could not send or change
  anything. Every other national job still holds no secret.
- Counts are at most about a week old, plus D2 lag; the page shows their date.
- **Membership oracle** (security reviews 2026-12-02, `us13-counts/membership-oracle`, Medium). A `req-` tag added to
  an existing subscriber with no confirmation email lets someone test whether an address is subscribed by watching a
  count. The first rationale (weekly refresh blurs it) failed when the attacker picks an obscure id; decision 2's
  reviewed-only output closes that automatic path. What remains (a probe on an already listed place, accepted; a
  pushed obscure id surfacing as a row PR, open) and the V-US13 decision rule are in architecture 13.13. Other review
  decisions (key-scope check, tag cap, protect-main shape checks, validated logs) are in architecture 13.4, 13.7 and
  13.12.
- Brian's internal report (`request_report.py`) is fixed in the same batch to count Not covered yet ids (it drops
  them today), so his opening decision sees the same requests the public list does.
- Revert: remove the job and the environment, revoke the key; the page falls back to the empty state.
