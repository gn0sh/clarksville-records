# Security delta review: claude/project-thread-c8hg80, dc04ca9...ce5ac8b5
Reviewer: security-engineer (opus/high, read-only), 2026-11-30. Verdict: OK WITH FOLLOW-UPS (no critical/high).

## New findings
- N1 [low] receipt/unlock-left-open (devops). daily-update.yml ~L2190-2195: under `set -euo pipefail`, after the unlock
  fallback a second refused `gh issue comment` exits before `lock "$open"`, leaving the receipt issue unlocked until the
  next receipt (about a day). Fix: `gh issue comment ... || { lock "$open"; exit 1; }` or a relocking trap; assert relock
  in test_a_comment_refused_twice_fails_the_step_loudly.
- N2 [low] privacy/test-output-prints-match (backend). tests/test_site_raw_leaks.py
  test_real_public_files_carry_no_check_detail and ..._no_unmatched_raw_name put the leaked text in the assertion
  message, which now prints into the public run log from the blocking step. Fix: assert on counts / file names only.

## Earlier findings
- M1 closed: blocking step in `update`, no secret, no continue-on-error; push/deploy/note need `update`; reads build/site.
- L1 closed: probed district-5+district-3 -> (); district-99 -> (); district-5+ward-99 -> zoning, district 5; none -> all.
- L2 closed except N1. Needs verification: Actions token commenting on a locked issue (fallback covers it).
- L3 closed.

## New code, checked and holding
- By-id read (sender/buttondown.py subscribers): errors use path templates only; ids regex-checked and quoted; answer id
  must match; same _reduce_subscriber drops the address; MAX_SUBSCRIBERS fails before any by-id read; ~11 min budget.
- audience-check (sender/audience.py): GET-only enforced in _send before any request; check() refuses a non-read-only
  provider; prints counts and note- list names only; key read from BUTTONDOWN_API_KEY and never printed.
- qa/fake_buttondown.py, scripts/note-replay.py: no network, made-up data, FAKE_SECRET only.
Tests run by reviewer: 419 passed (audience_check, sender buttondown/recovery/plan, note_receipt, note_replay, morning_page).
