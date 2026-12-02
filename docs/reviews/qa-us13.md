# QA: US13 request counts and share (Q-US13), base d77688b

Run: data fetched (records-data a95653e), `python -m pytest -q` on the US13 files plus the browser file: 1415 passed, 253 skipped
(skips are the unrelated pre-existing ones; `tests/test_national_browser.py` ran, 12 passed, not skipped). `node tests/national.test.js`: 52/52.
Rendered check: fixture `requests.json` (taken 2026-11-16; counts 12, 9, 9, 9, 9 and one at exactly 5; Alpha at 4; an unreviewed id at 50;
an alias-less id with no requested.yml row at 6) + a test `requested.yml`, built through `national_pages.run` (scratch, not committed),
then read `digest/covered.html` and ran a Playwright pass on it.
Added test (committed): `tests/national_browser.js` runShare, "a later visit still shows the share button on both remembered cards" (AC13.1).
Fails only if the saved-list cards stop drawing the button (first draft failed with 0 and showed my own mistake: the saved list had been replaced by a later lookup).

| AC | Verdict | Evidence |
|---|---|---|
| 13.1 button only after request/count, stays on later visits | PASS | browser: "no share button before acting", "shown on the counted card only", "shown on the requested card after Sent", new later-visit check, "none on Covered cards"; static covered.html and index.html hold zero `digest-share` nodes |
| 13.2 share sheet, else clipboard + "Link copied.", no account/cookie | PASS (Chromium only; no Safari/Firefox/real share sheet) | browser modes sheet, clipboard, manual (no clipboard: address shown as text); tap sends no request, writes no storage |
| 13.3 plain share_url, fixed text, name only, no tracking/ID, not counted | PASS | browser `checkShareUrl`: url === config share_url `https://daylight.gnoshcodes.com/digest/`, no query/fragment/id; payload keys exactly title,text,url; text = share.text with Census name; tap logs no request (network log) |
| 13.4 Most requested, order, status + number | PASS | built page: 12 (CMCSS), then 9s ordered OR Salem, TN Clarksville, TN Montgomery, then 5; each row eyebrow "State · status" and `N requests` |
| 13.5 floor 5, nothing under in page/JSON/source | PASS | count 4 and unreviewed/no-row ids: `grep -r` of whole built site for those ids: no match; exactly 5 is listed; tests floor/oracle/alias (4+3 not listed, 6+6 listed as 6) pass |
| 13.6 "just count me" not in number | PASS (by code and tests only) | counts come only from Buttondown `req-` tags (counting.count_reviewed); GoatCounter taps never read; no live data to prove end to end |
| 13.7 fixed line + "Counts as of <date>", never "verified" | PASS | built page has both lines, `<time datetime=2026-11-16>`; copy equals page-labels.yml (covered.most-note, most-asof) and design A5; no "verified/real people" wording |
| 13.8 no address leaves, only id+count, key placement | PASS on code/tests; live part BLOCKED | test_request_counts (read-only client, 403 scope probes, membership oracle, file contract), test_secret_reach, test_protect_main, test_workflow_lock all pass; a real counts dispatch needs Brian's key (V-US13) |
| 13.9 Added because you asked, month only, "None yet." | PASS | built: "Salem City Council ... Opened November 2026" with no day/count; test_none_added_says_none_yet passes |
| 13.10 neutral rows | PASS | every row same fields; test_every_row_has_the_same_fields_and_no_rank_or_commentary; no scores in the rendered page |

Keyboard/a11y (manual Playwright on covered.html): lang=en; h1, then h2 Covered, Most requested, Added, Can't cover in order; lists are real ul/li; no empty links; no outline-none stops through 12 Tab stops; share button focus/44px checks pass in the browser test. No axe available in this run: not a full a11y audit, no contrast check.

Bugs: none against US13 found.
- Note (not US13, minor): `ruff check .` reports 208 findings with ruff 0.16.9 (mostly E501/E702 in older files; 2 E501 in sitegen/national.py:68 and :271). The repo's ruff pin or config is unknown here, so I did not treat it as a defect. Owner: devops-engineer to confirm the pin.
- Observation: Added list eyebrow reads "Oregon · CITY OR TOWN" (all caps, from the directory's type label) while Most requested uses "State · status": same fields per row within each list, so not an R2 issue.

BLOCKED: V-US13 (live counts dispatch with Buttondown key, real Buttondown tag read, real-device share sheet on iOS/Android) waits on Brian's ask 4.

Not tried: real mobile share sheets, Firefox/WebKit, a Buttondown outage mid-count (unit-covered only), a 5,000-row requested.yml build.

Verdict: PASS (live parts BLOCKED).
