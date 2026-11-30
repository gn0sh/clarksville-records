# Code review: claude/project-thread-c8hg80 @ ce5ac8b vs main 772552d
Reviewer: code-reviewer (opus/high, fresh, independent), 2026-11-30. Verdict: APPROVE (no must-fix; 4 should-fix, 3 nits).

Checked: deliver.run claim/held/done/stamps and every exit code; Buttondown.subscribers() by-id reads (404, duplicates,
cap, 429 inside a by-id read vs the listing); audience-check read-only guarantee; every job's needs/if in
daily-update.yml (no path skips the note or the receipt wrongly; tests job off the note path and still opens its issue;
exact MORNING_NOTE_SEND); privacy step (pytest pinned, 5 ids exist, reads build/site); plan "unselectable"; L1 rule.
Tests: 9 note-path files, 1560 passed, 1 failed (finding 3; passes alone).

1. should-fix render/slug-echo-unverified (most serious): sender/deliver.py _check_echo fails an edition when the create
   answer's slug differs or is null; nothing shows Buttondown echoes the slug. Would take every edition back to a draft
   and leave the day "held". Fix: drop slug from the echo check; note "Unverified: slug echo" in platform-facts.md.
2. should-fix receipt/sent-zero-false-failed: deliver ends `sent` with 0 emails when no subscriber's shape gets an
   edition; the receipt says FAILED. Fix: a distinct status (none-due) mapped to NOTHING NEW.
3. should-fix tests/env-leak-note-replay: scripts/note-replay.py:395 os.environ.update(BUILD_ENV) in-process leaks into
   later tests (test_launch_overrides_are_read_from_the_environment fails after test_note_replay). Fix: child env only.
4. should-fix ci-test/no-step-timeout: full-suite step has no timeout-minutes; a hang hits the 180-min job timeout and the
   failure issue may never open. Fix: timeout-minutes: 100.
5. nit sender/run-time-budget: budget ignores network latency (1000 subs at ~0.4 s ≈ 23 min > 15). Fine at free-plan 100.
6. nit receipt/lock-fallback-unlocked: same as security N1.
7. nit privacy-gate/data-precondition: tests/test_site_raw_leaks.py preconditions (`assert raw`) now gate the note on a
   day with no unmatched names. Same at base; consider skip + issue.

## Delta re-review at 4e726dc0 (2026-11-30): APPROVE
Findings 1-6 closed (d76548fd, 883db636, 0bd6bca5, f8f4c64e, efd7e464, b0b4c823); 681d2e73 sound; merge of main
byte-identical to #104. Tests: 1234 passed, 57 skipped, 0 failed (note-path files). Accepted limit: none-due cannot tell
"nothing due" from a plan/deliver signature disagreement; both share common.signature, covered by recovery/replay tests.

## Delta re-review at b62a5379 (2026-11-30): APPROVE
f5122e8a (S1 no-list-tags) correct; 48cc243a (S2 order) correct, behaviour unchanged; b62a5379 (--ask-key, launcher)
correct: key asked only off-env on a tty, via getpass, never printed. Nit pc-launcher/paste-hint: in the old console
right-click pastes into a hidden prompt. Tests: 625 passed (deliver, receipt, audience-check, buttondown, recovery).

## Full suite (2026-11-30)
At 48cc243a: 9267 passed, 604 skipped, 1 error (session tripwire: data/ committee-agendas changed). Root cause
tests/writes-real-data: collector/tests/test_shrink_guard.py `county` fixture ran the real county_committees step online
against montgomerytn.gov (also tests/test_rpc_daily.py `county_run`, offline). Present on main since 4c5cd910. Fixed
(test files only: fake the unfaked steps, shut the network). At 48cc243a + fix: 9267 passed, 604 skipped, 0 errors,
nothing new under data/ or build/ (76 min, was 92). b62a5379 (launcher) adds only audience-check tests: 57 passed.
Delta review of b0738f8f (test-only fix): APPROVE. Fake signatures match; run() ignores their returns; the shrink-guard
and run-order code still runs; network shut in both fixtures; 85 passed, data/ and build/ unchanged. Nit
tests/fake-step-log: the fakes write nothing to `log`.
