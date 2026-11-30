# Security review: clarksville-records claude/project-thread-dy3nxz @ 2f932365 vs main 772552d
Reviewer: security-engineer (read-only). Verdict: OK WITH FOLLOW-UPS (no critical/high).

## Findings
M1 [medium] privacy-gate/realdata-tests-off-deploy-path. Owners: devops-engineer (workflow), backend-engineer (checks)
  Where: .github/workflows/daily-update.yml tests job (L1272, needs: gate); push/deploy/note do not need it; it tests the gate's D, not this run's data.
  Exploit: today's collection introduces a public leak that qa.site_checks does not cover (unmatched raw OCR names, verification-check
  detail: tests/test_site_raw_leaks.py real_* tests; also the real-data parts of test_transcript_privacy, test_csp, test_unconfirmed_values).
  At base those tests ran on fresh data in update and blocked push/deploy. Now the leak deploys, and is seen a day later, non-blocking.
  Fix: add a blocking step in update after "Site checks" that runs the real-data privacy subset on the fresh data/ (raw-leak subset measured
  at 67 s), or move those assertions into qa.site_checks. Needs verification: which other real-data tests are not duplicated by site_checks.
L1 [low] audience-reach/ambiguous-seat-widens. Owner: backend-engineer
  Where: sender/deliver.py:388-393 _one_seat (+ sitegen/morning.py _seat_match, site/static/morning.js seatMatch).
  Proved: tags note-zoning+note-district-5+note-district-3 (or note-district-99) -> signature zoning|-|- -> 4 of 4 zoning entries (base: 0).
  This breaks _one_seat's own invariant ("gets less zoning, never someone else's", sender/tags-ambiguous-seat). Exploit: anyone who can add a tag
  to an existing address through the public form (the docstring's threat; unverified on Buttondown), or a re-signup that keeps old tags
  (runbook check 4a), switches that person to every zoning/seats item. The content is public records, so no data is exposed: the harm is
  unwanted volume and a broken invariant.
  Fix: only "no seat tag at all" means everything. If seat tags are present but unusable, drop zoning/seats from that recipient's lists. Add a test.
L2 [low] receipt/spoofable-public-thread. Owner: devops-engineer
  Where: receipt job (L2050). The issue is public, and any GitHub user can comment "SENT: 9 email(s) for <date>"; Brian is emailed for it. That defeats the
  "no receipt by 07:15 = broken" rule. Fix: `gh issue lock` the receipt issue when it is created. Needs verification: whether the Actions token can still comment
  on a locked issue. Also tell the runbook that only github-actions[bot] comments count.
L3 [low] privacy-text/seatless-unticked. Owner: frontend-engineer / technical-writer
  The new seats_hint (config/site.yml:340) shows only when no seats are saved. A subscriber with saved seats who unticks "Include my saved seats"
  now also gets every zoning/seats item, and no text tells them. The data-flow text (sent_line, seats_sent, method_sent) still matches: no new data leaves.

## Checked and holding (evidence)
- Key and subscriber data: BUTTONDOWN_API_KEY is in one step only (test). Secrets appear only in the note job (WfShape emulation: sec=note).
  deliver.log stays in RUNNER_TEMP and is never uploaded. In live mode it holds only end()'s totals line (deliver.py:621); describe() runs only in non-live mode.
  Job outputs are regex-checked words and numbers, and the step summary holds the receipt line only.
- Exit codes: `set -euo pipefail` keeps deliver's exit through tee (proved: exit 3 survives).
- Outcome step: no env, no key, `python -I -S` with stdlib json only, nothing on sys.path. PLAN is set only after validation. GITHUB_ENV writers are safe.
  The launcher allowlist was loosened by tee and one python, and the test pins its exact text. Acceptable.
- Receipt injection: I ran the step with a hostile status (newline, $(id)), date and step names (backticks, @, $(), []). Everything was sanitized or
  defaulted. The body goes through --body-file, and permissions are actions: read and issues: write, with no checkout.
- tests job: contents: read and issues: write, persist-credentials false. That is the same access update already had at base (update has issues: write
  and ran the suite), so no privilege is added. pip uses --require-hashes.
- Send routes: the job `if` plus a bash re-check of actor and triggering_actor, the exact-case switch step, the stale re-run check, and wrong-date now exits 2.
  The claim digest covers date, signatures, edition keys and entry_ids. The same selection skips created editions (drafts are never re-created, run fails "held").
  A different selection is "claimed" (exit 3). I found no way for a non-gn0sh actor or a re-run to send, or to send twice.
- protect-main WfShape: emulated on the new file. Top permissions are {}, the gate step is only in gate, attestations and contents write only in push,
  and there is no PR write and no inline permissions. tests/test_protect_main.py: 172 passed, 162 skipped. The pwsh twin was not run (no pwsh here);
  it needs a run on Brian's PC.
- slug note-<day>-<key>: no personal data. It is derivable from public data, as the old subject-derived slug was, and archival is disabled.
  Needs verification: whether Buttondown serves a non-archived email by its slug. Exposure is unchanged.
- Tests (after scripts/fetch-data.sh): workflow_lock, note_receipt, sender deliver/recovery/buttondown/plan, morning, morning_page, note_replay:
  1333 passed. There are no dependency changes.
