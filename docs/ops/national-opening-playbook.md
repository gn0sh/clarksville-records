# Playbook: opening a new government on the national Daylight Digest

For the agent team. Goal: open one government in under one week once people have requested it and Brian approves the
source. Sources: `docs/architecture/daylight-national.md` (3.2, 4.4, 4.5, 11, 13), `docs/specs/daylight-national.md`
(R1-R6, AC5.2, AC5.3, US13), `sitegen/national.py`, `collector/national/`, `docs/ops/preflight.md`.
Steps not proven in the repo are marked "(unverified)".

## What is real today
- The only national platform with a reader is **Legistar** (`collector/national/legistar_upcoming.py`, `webapi.legistar.com`).
  `PLATFORM_KEYS` in `sitegen/national.py` knows only `daylight` (Clarksville and Montgomery County) and `legistar`.
  Boarddocs, eScribe, CivicPlus, Granicus and PrimeGov have no adapter. `collector/civicclerk.py` is Clarksville-only.
  So "known platform" means Legistar.
- A government not in `config/national/directory.yml` is "Not covered yet" and has no page.
- Demand: `tools/national/request_report.py` (Brian's PC only, needs his Buttondown key, prints counts per `req-<id>` tag,
  no emails) and the weekly counts job (`national-update.yml`, `tools/national/request_counts.py`).

## Rules that apply to every opening
- **R4 polite collection.** Obey robots.txt and any crawl delay, public pages only, stop on 403, 429 or a disallow, never
  retry by another route. The fetcher (`collector/fetch.py`) enforces robots, per-host delay and the request cap. A body
  that blocks us becomes `cant-cover` with a `reason`. A rate limit on a shared host is stale data, never `cant-cover`.
- **R5.** No request to a new host until Brian types his OK. It is recorded as `host_ok: {date, link}`; without it the
  build and the collector both refuse.
- **R1, R2, R3 neutrality.** Every official and body is shown the same way. Agenda text is verbatim. We write only fixed
  labels: no commentary, no scores or rankings, and no AI-written text about a named official.
- **Items are `withheld` by default.** `items: shown` needs a reviewed `SHOWN_REVIEWED` row, and is refused for school
  districts (`sdu-`, `sds-`, `sde-`) and for youth, school or similar bodies.
- **Never say:** that we will cover any place, any number of requests that "unlocks" a place, or any date. Allowed wording
  is "we open a government only after real requests, one at a time, and we may never reach yours" (AC5.2).

## Path A: known platform (Legistar). Target: under one week
1. **Pick from demand.** Who: Brian (runs `python -I tools\national\request_report.py` per its header) or the weekly counts
   job. Files: none. Check: the government has real confirmed requests. Counts are advisory (anyone can tag a known email).
2. **Check the source is public and readable.** Who: backend-engineer. Files: none yet. Check: the body's own council or
   commission is on `<client>.legistar.com`; the pages are public; robots.txt allows the paths. Write the evidence
   (URL, date, robots result) in `docs/platform-facts.md`. Find `client` and `body_id`: how to look them up is (unverified);
   the reader only needs them, it has no discovery tool.
3. **Owner approves the new source.** Who: Brian, by typing his OK in the thread, naming the host. Files: none. Check: the
   thread link exists (it goes in `host_ok.link`). No request to the host before this (R5).
4. **Add the directory entry.** Who: backend-engineer. Files: `config/national/directory.yml`. Fields: `gov` (`<layer>-<GEOID>`),
   `also`, `body_name`, `state`, `status: covered`, `official_url`, `checked`, `checked_url` (or `checked_doc`),
   `items: withheld` (the default), `platform: legistar`, `legistar: {client, body_id, tz, final_statuses?}`,
   `host_ok: {date, link}`. Hosts must be `<client>.legistar.com` or `webapi.legistar.com`. Check: `python -m pytest -q tests/test_national_directory.py`
   passes, and the build refuses a typo (the loader names the file, row and key).
5. **Add to Most requested only if listed there.** Who: backend-engineer. Files: `config/national/requested.yml`. A row needs the
   Census `name`, `state` matching the GEOID, `checked`, and a `checked_url` on census.gov. Check: `load_requested` accepts it.
   Shows only at 5 or more requests.
6. **Show the items (optional, separate review).** Who: backend-engineer then code-reviewer. Files: `sitegen/national.py`
   `SHOWN_REVIEWED` row plus `items: shown`. Check: the build prints no `shown` refusal. Skip if unsure; withheld is safe.
7. **Collector rehearsal.** Who: backend-engineer. Files: none. Check: a dry run of the Legistar reader on the new entry
   (`python -m collector.national`; exact flags: see `collector/national/__main__.py`) reads upcoming meetings with 0 robots
   or block violations, inside the request budget. A real first read happens in the `national-update.yml` run after merge.
8. **Preflight.** Who: backend-engineer, pasted in the PR. Follow `docs/ops/preflight.md`: install, `scripts/fetch-data.sh`,
   `ruff check .`, `python -m pytest -q`, `python -m sitegen --facts data/facts.json --out build/site`, then
   `python -m qa.site_checks --site build/site --facts data/facts.json --store data/store --no-browser`.
   Check: all pass; the new government's page appears under `digest/<st>/`.
9. **Review.** Who: code-reviewer, security-engineer (new host, `items`), qa-engineer (neutrality: same layout and fields as
   other governments; no commentary). Check: approve, with the head SHA recorded.
10. **Merge to production.** Who: Brian only. Production merges happen only by his typed line through
    `scripts/merge-reviewed.ps1 <pr> <full head sha> <review reports>` (pinned to that SHA), between 8:00 AM and 9:30 PM CT
    (14:00-03:30 UTC), outside the morning note's arm window. Check: the script's last line reads
    `Rule suite <id> for <sha>: bypass`, exit code 0.
11. **First data.** Who: devops-engineer. Check: the next `national-update.yml` run reads the new body without a block, and
    the page shows real meetings. Add the Digest site to `gnosh-uptime` only if a new site was deployed (not for a new page).
12. **Set `opened_after_requests`.** Who: backend-engineer, in a small PR after step 11 shows real data (or in step 4's PR if
    Brian wants it public the day it opens). Files: `config/national/directory.yml`, `opened_after_requests: "YYYY-MM"` on the
    covered entry, the month it opened. Rules: covered entries only, not after the build's month. If the entry is `shown`,
    update its `SHOWN_REVIEWED` row in the same PR (it is part of the entry's canonical form). Check: What we cover lists
    the government under "Added because you asked" as "<Month Year>", with no count and no day. Merge as in step 10.
13. **The one "it's open" email.** Who: Brian sends; the team drafts. Each requester gets exactly one, after Brian OKs the
    send (AC5.3, R6). Text is fixed, ends with one share sentence: "Know someone nearby who'd want this? Send them
    daylightdigest.org." (plain address, no tracking; use `https://daylight.gnoshcodes.com/digest/` until the forwarding
    passes the checks in architecture 13.9). Sender tooling for this email (unverified; not found in `sender/` or
    `tools/national/`). Check: Brian approves a sample first; recipients are only those who requested that id.
14. **Status line.** Who: manager. Update `docs/status.md`; say "open" in plain words, no date promises, no "next place".

## Path B: unknown platform (no time promise)
1. Record the platform, the host and the evidence in `docs/platform-facts.md`; tell Brian it is not on the fast path.
2. If it blocks readers, disallows us, posts scanned PDFs only or needs a token: add a `cant-cover` entry with `reason`
   (a label from `config/national/labels.yml`), `reason_url`, `official_url` and `checked`. No `platform` keys, no `host_ok`.
   That is an honest, finished answer.
3. If it is readable: a new adapter is a normal feature. Run the standard pipeline (spec amendment, architecture with a
   new `PLATFORM_KEYS` entry and host allowlist, security review of the new host class, build, QA). Needs: Brian's R5 OK,
   a fetcher tenant rule (architecture 4.4), tests for every refusal in 3.2. Then rejoin Path A at step 4.
4. Say nothing to requesters about progress. Their confirmation already says we may never reach their place (AC5.2).

## Checks before calling it done
- The directory loader, requested loader and site checks pass; `digest/request-floor` shows no count under 5.
- 0 requests to hosts without Brian's OK; 0 robots or block violations.
- No sentence about any named official that a person at the source did not write.
