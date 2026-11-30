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

## Second round: 62b87de9..4e726dc0 (fresh, CI-touching fixes), 2026-11-30. Verdict: OK WITH FOLLOW-UPS
- S1 [low] receipt/none-due-masks-tag-loss: none-due passes when subscribers carry only seat tags (no list tag), so a form
  that drops list tags would read NOTHING NEW daily. Fix: none-due only when any(r.lists); else end(2, "no-list-tags").
- S2 [low/info] audience/none-due-skips-stray-check: in stamp mode none-due returns before _strays(). Fix: run it first.
- S3 [info] render/slug-echo-unverified: who gets mail is unchanged; archival_mode still checked when present. Keep slug
  and archival_mode on the first-send checklist.
- S4 [info] receipt/unlock-left-open: fixed; relock runs before exit 1. Residual: a timeout between unlock and relock
  self-heals at the next receipt.
Held: workflow diff only adds the step timeout and the relock; permissions/needs/if unchanged; receipt NOTHING NEW only for
none-due with a successful note job; slug notice prints a count only; BUILD_ENV only in children; main merge benign.

## Delta re-confirm at 48cc243a (2026-11-30): OK
S1 closed (no-list-tags exit 2 fails the note job, receipt FAILED; audience-check NO-LIST-TAGS fixed text). S2 closed
(order guard only; _strays returns [] with no edition). Canary of seat-only subscribers now fails loudly: fails safe.
