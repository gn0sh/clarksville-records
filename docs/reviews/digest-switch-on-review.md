# Daylight Digest switch-on: reviews (Nov 29 2026)

Reviewed branches: prep claude/digest-switch-on-prep (PR #101), switch-on claude/digest-switch-on (PR #102), rollback diff 129b1f96..6ebb87f7 (PR #103, kept as the reference; the live rollback is re-cut by cherry-pick per runbook step 4a, round 4). Problem keys as in docs/status.md ledger.


## Code review (code-reviewer, opus/high): APPROVE WITH NITS
- Flip and rollback differ from parents exactly as stated. All 7 first-round fixes present.
- Off build on real data (records-data 63b9d03) byte-identical to main 19f74adf. On build: growth of 618 pages equals
  fragment_bytes(rel); largest page officials/joshua-beal.html 997,279 B (< PAGE_BYTES, ~2.7 KB headroom).
- No weakened tests found: each digest exemption is prefix-scoped with a positive check in its place.
- should-fix digest-switch/page-weight-untested (sitegen/build.py:666-680): no test guards page_bytes use.
- should-fix national-isolation/ps1-unexecuted: ps1 never run (PWSH unset).
- nit digest-full-link/is-built-default-open (sitegen/national.py:642).
- nit digest-note/requested-indexable (site/templates/digest/requested.html.j2:4): add noindex.
- Judgment call: accept requested.html built while note off (arch row 28 "built either way"), plus noindex.

## Security review (security-engineer, opus/high, fresh)
Verdicts: prep OK WITH LOWS; flip OK WITH LOWS; rollback BLOCKED (H1). Release: BLOCK until H1 fixed.
- H1 high digest-rollback/squash-ancestry-conflict: merge-reviewed.ps1 squash-merges; simulated with git merge-tree:
  prep + flip merge clean, rollback CONFLICTs in config/site.yml while test_national_pages.py silently auto-merges to
  test_shipped_switch_is_on. Fix (superseded in round 4: cherry-pick, not revert): re-cut rollback as one revert commit on main right after the switch-on squash merge,
  delta review, before runbook step 5; runbook step added.
- L1 national-setup/ps1-never-executed: run the twin under pwsh once before the real run.
- L2 national-setup/origin-not-pinned: refuse unless origin is github.com/gn0sh/clarksville-records.
- L3 national-setup/put-over-same-name: refuse PUT unless live target and ref include are national-data.
- L4 digest-email/free-tier-shared-list: national requests share Buttondown's 100-seat free list with the morning note.
  Manager: Brian's standing word is that he will pay for more outgoing mail if needed (project memory); spending is
  still hard stop 3 when it comes; flagged in the switch-on ask.
- L5 digest-rollback/residual-state: optional workflow disable + note that requester emails are kept.
- Verified F1-F6 fixed by reading and runs (full suite on e9020428 in its own worktree: 9106 passed, 585 skipped).
- Sound: write order (ruleset before push), R-N cannot widen access, injection, workflow blob pins unchanged, CSPs,
  geo frame, requested.html static, runbook output lines match.

## Manager finding (run, not read)
- P0 national-setup/ps1-fails-under-pwsh: under PowerShell 7 (Microsoft apt), 33 of 37 ps1 twin tests fail with a
  SwitchParameter binding error; one exits 0 on it. Both reviewers had judged the .ps1 fail-closed by reading.
  (Run log kept in the team files.)

## Decisions this changed
| Finding | Decision changed | Scope | Owner |
|---|---|---|---|
| H1 rollback conflicts after squash | yes: re-cut + review rollback after switch-on merge, before step 5 | +1 runbook step | devops-engineer / manager |
| P0 ps1 fails when run | yes: fix before any ask to Brian | fix | devops-engineer |
| L2, L3 | yes | small | devops-engineer |
| page-weight test, 2 nits | yes | small | devops-engineer |
| L4 email capacity | no (Brian's standing word); noted in ask | none | manager |
| L5 | yes, doc line | small | devops-engineer |

## Full suite (qa-engineer, sonnet/medium), REQUIRE_BROWSER=1, -n 2
- ON e9020428: 9106 passed, 585 skipped, 0 failed, 2 errors (1:14:59). OFF 578c1701: 9106 passed, 585 skipped, 0 failed,
  2 errors (1:14:34). Both errors = conftest published-files guard: a collector test rewrote
  data/localities/montgomery-tn/committee-agendas/{agendas.json,changes.jsonl,manifest.json} (pre-existing, not the switch).
- test_national_browser.py ON: 12 passed. ruff: 129 pre-existing errors on both (same as main).
- Full logs kept in the team files.

## Round 3: fix delta 578c1701..a21f4c36 (flip 129b1f96, rollback 6ebb87f7)
- Fixes (devops-engineer, opus/high): P0 d43bcd32 ($script:seed clobbered [switch]$Seed; script-level trap, exit 1/2,
  never 0; text pin), L2 44f89c3c, L3 df89e739, H1 docs + L5 791de123 (step 4a re-cut), page-weight test
  aa320c3a/44b11ab5, is_built required 501fe645, noindex a21f4c36. ps1 twin under pwsh 7.7: 108 passed, 3 skipped.
- Code review delta (resumed, opus/high): REQUEST CHANGES, docs only: must-fix digest-rollback/backstop-window (the
  backstop run starts 6.6-12.1 h late, inside the "afternoon CT" window step 4 suggested). All code fixes verified;
  page-weight test bites (fails with the fragment_bytes line removed); trap can't mask REFUSED/NOT OK.
- Security delta (fresh, opus/high): prep OK WITH LOWS, flip OK, rollback 6ebb87f7 superseded by 4a (don't merge).
  Low digest-rollback/ready-before-deploy: runbook :22-25 and :148 promise a pre-reviewed rollback that :102-105
  contradicts. Confirmed the old exit-0 path covered every uncaught runtime error after ps1 line 120; trap closes it.
- Manager decision: step 4 only after that day's scheduled daily run has started; 4a review = byte check against the
  reviewed rollback diff (129b1f96..6ebb87f7); Brian's step-4 OK covers "Digest may go live before the rollback is
  posted"; :22-25/:148 made conditional (technical-writer, sonnet/medium).

## Round 4: docs delta a21f4c36..a5c28ca0 and a5c28ca0..54256bf3
- Code review (resumed): a5c28ca0 closed backstop-window and ready-before-deploy, but must-fix
  digest-rollback/byte-check-unpassable (git revert restores the old site.yml comment; raw diff bytes carry index lines),
  should-fix report-args (merge-reviewed.ps1 needs report paths), nit run-list date.
- Family digest-rollback hit 4 times: software-architect (opus/medium) stated the invariant ("Rollback invariant"
  section of the runbook) and listed consumers, then fixed 4a (cherry-pick 3c33e7f6 + checks a-c), report args, date rule.
  Simulation: prep squash then switch-on squash conflicts (AA on the runbook) unless main is merged into the switch-on
  branch after prep merges (runbook now says so; new switch-on head gets a delta review); cherry-pick applied cleanly;
  checks a, b, c passed.
- Reviews of the rollback diff 129b1f96..6ebb87f7 (= rollback commit 3c33e7f6's change): code review rounds 1-3 above
  confirmed it is exactly config/site.yml + test_shipped_switch_is_off; security round 3: content OK.

## Round 5: final docs delta a5c28ca0..c6b3d603
- Code review (resumed): must-fix digest-rollback/reference-unreachable: merge-reviewed.ps1 deletes the switch-on
  branch, leaving 129b1f96/3c33e7f6/6ebb87f7 only on claude/digest-switch-off, which 4a would have moved. Fix (manager):
  pin branch claude/project-thread-ko748d at 6ebb87f7 (pushed); re-cut onto claude/digest-switch-off-recut with a new PR,
  #103 closed unmerged; 4a starts with fetch + cat-file -e of the three shas; pin in the consumer list. Nit: the morning
  clock is 03:07 CT (09:07 UTC in CST, 08:07 UTC from Mar 14 2027): runbook line added. Record wording fixed.
  Everything else held: flip/rollback switch-only, cherry-pick + checks a-c sound, date rule errs toward waiting.

## Round 6: merge deltas to 3b186d4 (Nov 30 2026)
- 231960db + origin/main c1f01c5 (#104) -> 1148ee9, + claude/tests-no-live-county-fetch 8f8cb2b (PR #109) -> 3b186d4.
- Code review delta (code-reviewer, sonnet/medium): APPROVE. `git diff 8f8cb2b 3b186d4` is only config/site.yml and
  tests/test_national_pages.py, byte-identical (apart from index lines) to the reviewed `git diff 772552d 231960db`;
  `git diff c1f01c5 3b186d4` is the switch plus #109's reviewed files, no conflict resolution, no stray file; the
  runbook is main's copy. Security: no new change to review (the switch is unchanged since the round 5 sign-off).
- Full suite (manager), REQUIRE_BROWSER=1, no xdist: 1148ee9 gave 9121 passed, 604 skipped, 1 error (the session
  guard catching a live county fetch by a test, test-isolation/live-fetch-in-run-fixture, fixed by #109); 3b186d4
  gave 9131 passed, 604 skipped.
- R1 gate Q2(a) (R-A, add-vs-replace): settled Nov 29 by Brian's live tag probe (PR #105 @153326b): ADDS, restored.

## Round 7: main moved to d74cd33 (#98, ADR 0015) (Dec 1 2026)
- origin/main d74cd331 and #109's 68122d0 merged in cleanly (5246d63). `git diff origin/main <head> --stat`: only
  config/site.yml (the national line and its comment), tests/test_national_pages.py, #109's four test files, the
  review docs and docs/ops/digest-switch-on.md.
- Runbook: ADR 0015's five late schedule lines leave no deploy-free gap, so step 4's wait-for-the-daily-run window
  is gone (d443296). Security delta (security-engineer, opus): REQUEST CHANGES, 2 medium + 1 low
  (switch-on/exclusion-mislabelled: the 08:30-10:30 UTC exclusion was not the send window;
  switch-on/first-build-on-send-run: a failed first build on an armed run would cost the note;
  switch-on/escalation-clock). Fixed in 10c23e3 (merge only 14:00-03:30 UTC, outside the 00:00-08:00 CT arm
  window; step 5's rebuild-only run at once). Re-review APPROVE with one low (switch-on/rebuild-queue), fixed in
  1c173af (window ends 03:30 UTC; re-dispatch a cancelled rebuild). Final delta: APPROVE, nothing open.
- Full suites (manager, no xdist): #109 at 68122d0: 9625 passed, 604 skipped, 0 errors (1:07:10). #102 at d9fd16a,
  REQUIRE_BROWSER=1: 9625 passed, 604 skipped, 0 errors (1:07:56). Recorded here after the merge, since a commit
  before it would have moved the reviewed heads.

## Switch-on and rollback re-cut (Dec 1 2026)
- Brian typed "OK merge #109 68122d0 and switch on the Digest #102 d9fd16a" (5:10 PM CT). Merged via
  merge-reviewed.ps1 on the big PC: #109 squash 23001ac2 (rule suite 5498504520 bypass), #102 squash 6ad69b31
  (rule suite 5498506586 bypass). Rebuild run 46767461815 (collect=false): deploy green, site checks PASS digest/*.
- Step 6 (PC part): /digest/ 200 with the address form, front-page Digest line present, / 200. The lookup in a
  real browser waits on Brian's iPhone check.
- Step 4a: claude/digest-switch-off-recut 4a09fc24 = 3c33e7f6 cherry-picked clean onto 6ad69b31 (PR #111; #103
  closed unmerged). Check a PASS. Checks b and c as then worded could not print nothing, because main had edited
  config/site.yml's morning_note block since the reviewed rollback; so the re-cut got a real review instead
  (docs/reviews/digest-switch-off-recut-review.md on that branch: code APPROVE, security APPROVE with follow-ups).
  The changed-lines form of the check (runbook step 4a, now) prints nothing for 6ad69b31..4a09fc24.
- Full suite at a951e61 (PR #111 head), REQUIRE_BROWSER=1: 9624 passed, 605 skipped, 0 errors (1:00:21).
