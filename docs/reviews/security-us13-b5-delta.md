# S-US13 delta security re-review: B-US13-5 (commit 4cc6376)

security-engineer (opus/high), 2026-12-02, read-only. Fix commits: 0713352, ae2eaa7, 89158ae, e6a95d4, 18b9726, b079e8b.
**Verdict: APPROVE** (no critical or high). The new Medium must be decided before ask 4 (the key).

## Earlier findings
- **M1 membership-oracle: CLOSED** for the reported path. request_counts.py:207 reads `--requested` first; :225-226 keep only reviewed ids (new and previous); counting.py:227 and :244ff raise on ids with no row; national_pages.py:1186 logs only `<k> listed`; national-update.yml:431/434 pass the run's own requested.yml. Residual P1/P2 in arch 13.13.
- **L1 key-scope: CLOSED in code** (request_counts.py:162-169, :215 fail closed: 401→2, 5xx→5, 2xx/3xx/404→2 "too broad", 429→waits then 5, conn fail→5; buttondown.py:347 reads status only; tests test_request_counts.py:170-196). Buttondown scoping Emails apart from Newsletters still needs V-US13.
- **L3 disclosure-copy: CLOSED.** page-labels.yml:135, :207.

## New findings
| Sev | Key | Where | Finding | Fix | Owner |
|---|---|---|---|---|---|
| Medium (needs V-US13: does the form add 21+ tags to an existing subscriber) | us13-counts/membership-oracle (cap-decrement) | counting.py:158; request_counts.py:222-225 | Tag cap applied before the reviewed filter, to all ids. Submitting a victim's address with 21 obscure valid ids pushes them over the cap, so every reviewed place they asked for drops by 1 next week: reveals which places they requested, and suppresses their real requests. Not covered by P1/P2. | (a, recommended) count each subscriber once per reviewed id with no cap in the job; cap stays in Brian's report only; test that adding tags never lowers a written count. (b) record as P4 in 13.13. | architect, backend, qa |
| Low | us13-counts/membership-oracle (5000-hold) | request_counts.py:223-224 | 5,000-id hold checked on all ids incl. unreviewed: public exit-3 line is a 1-bit signal about unreviewed data, against I-counts. | Fixed with (a); else state the exception in 13.14. | backend |

## Checked and holding
parse_reviewed strict (counting.py:76); load_requested ids equal YAML rows (national.py:782), `also` rows refused (:758); reviewed_ids lstat/O_NOFOLLOW/fstat + size cap, fixed-text errors (tested :689); previous file filtered before drop guard (:697); no reviewed rows → `{}` (:719); report waiting marks screen-only; no email/subscriber id in new paths; upload carries only requests.json.

## Tests (git archive 4cc6376)
test_request_counts/test_request_report/test_requested_config/test_most_requested: 316 passed in 11.07s; buttondown status probes: 35 passed. Wider -k run needs scripts/fetch-data (environmental). Gap: no test that adding tags never lowers a count.

---
# Delta 2: B-US13-6 at 6348d7c (security-engineer opus/high, 2026-12-02): **APPROVE**
- cap-decrement Medium: CLOSED. count_reviewed (counting.py:145-163), job uses only it (request_counts.py:229-230); tally only in request_report.py:62.
- 5000-hold Low: CLOSED. Only check is requested.yml rows (request_counts.py:214-215, exit 1 before any request); exit 3 now only drop guard / invalid previous (filtered :231).
- New Low (needs verification) `us13-counts/membership-oracle (p7-size)`, arch 13.13 P7, buttondown.py:66, :325-334: the 16 MB per-answer limit could differ for a confirmed victim vs a new address unless the listing also returns the unconfirmed stub. Fix applied by manager: P7 wording conditioned, V-US13 item (5) added. No code change.
- Published count > Brian's report count: not a problem (report only undercounts; can delay a row, never expose early).
- Tests pin B1 (200 seeded cases, ≥10 non-vacuous) and B2 (byte-identical outputs across 1..20,000 unreviewed ids, four previous-file setups). 333 passed in 16.67s.
