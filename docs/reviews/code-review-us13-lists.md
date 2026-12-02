# Code review: B-US13-4 page lists (92daa78..aa01d41)

Reviewer: code-reviewer (opus/high), 2026-12-02. Verdict: APPROVE WITH NITS (no must-fix).

| Key | Severity | Where | Finding | Owner |
|---|---|---|---|---|
| us13-page/label-fields-at-load | should-fix | sitegen/national_pages.py:1035-1039, :705 | a page-labels edit that drops {date}/{month} or adds a field fails only once counts data exists (data-triggered, pages go stale); check_load should assert each label's one field; load_page_labels docstring overclaims | backend-engineer |
| us13-page/dup-work | nit | national_pages.py:1171-1172, :1027 | most_requested runs twice; _waiting unused; status_label never rendered | backend-engineer |
| us13-page/dup-row | nit | qa/site_checks.py:3010-3030 | duplicate data-gov rows not refused | backend-engineer |
| us13-page/false-count | nit | qa/site_checks.py:3036-3040 | "N requests" in a reworded empty-state label would fail falsely | backend-engineer |
| us13-page/sr-punctuation | nit | covered.html.j2:37-39 | screen readers get no pauses between row fields (A6) | UX/accessibility pass (deferred) |
| lint | nit | national_pages.py:119 | E501 from a94aeaa | backend-engineer (with the above) |

Checked and holds: floor applied three times, aliases max not sum, no small count in logs or problems; ordering with state ties; requested.yml gating (places: []); every 13.8 empty state; read_requests never raises (O_NOFOLLOW); switch-off byte-identical; autoescape and Markup.format; 11 labels match A2; AC13.10 same fields; site check fails closed. Reviewer ran 174 tests passed.

Delta re-review 2026-12-02 at 7a54df8: APPROVE, all backend keys closed; us13-page/sr-punctuation deferred to the UX pass.
