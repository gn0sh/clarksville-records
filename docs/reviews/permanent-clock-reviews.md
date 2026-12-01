# Permanent morning clock (ADR 0015, PR #98): reviews and QA

## Security review: PR #98 at cc59aa8 (security-engineer, opus/high, 2026-11-27)
Verdict: OK WITH FOLLOW-UPS. No critical/high.
- F1 clock/cutoff-switch-day (medium): cutoff_from must be merge day + 1; between merge and T, old 07:00 cutoff with several armed runs loses records. Test compares ARM_FROM to `cutoff` key, not the cut in force before T. Optional guard: hold schedule route until T.
- F2 security/arm-stale-on-rerun (low): re-run failed jobs reuses arm send=true; arm.day unused. Fix: ARM_DAY == plan date; dispatch route attempt==1.
- F3 clock/alarm-green-not-sent (low): deliver exits 0 on wrong-date/claimed(other plan); note-missed counts it as handled.
- F4/F5 informational (accepted residuals R-clock, queue replacement).
- F6 security/clock-report-robustness (low): catch ValueError/KeyError in main.
Checked: triggers, ref gate, env, permissions, protect-main WfShape, injection in note-missed, concurrency/claim, clock-report gh calls.

## Code review: PR #98 at cc59aa8 (code-reviewer, opus/high, 2026-11-27)
Verdict: REQUEST CHANGES.
1. must-fix clock/cutoff-le-arm-from: before cutoff_from T, window ends 07:00 but all lines arm from 00:00 -> records lost (merge before T-1 10:00) or doubled (merge after T 00:00). Test pins ARM_FROM==cutoff ignoring cutoff_from. Fix: arm gets CUTOFF_FROM env (test = config), send=false on schedule route before T. Docs morning-note.md (arch):26, morning-clock.md:63 hard-code Nov 29/30.
2. should clock/report-s3-same-plan-sent: second run on same plan ends "sent; emails created 0", report flags as double. Parse N>0; fixture; docs morning-clock.md:14, morning-note.md:32,610.
3. should clock-alarm/silent-schedule-unwatched: scheduled run counts itself; disabled workflow not caught once PC clock removed. Correct ADR line 125 / morning-note.md:59; follow-up outside watcher (gnosh-uptime build-info age).
4. should clock/arm-day-unused: ARM_DAY to Deliver; dispatch route attempt==1.
5-7 nits: morning-note.md:404 09:07 UTC; 13:07 "backstop" can send; S1 counts disabled/no-canary/wrong-date.

## Code review r2: PR #98 at 6d6fee0 (code-reviewer, opus/high, 2026-11-27/28)
Verdict: APPROVE. I-note-day parts 1-4 hold. 1169 passed, 1 skipped.
1. should clock/cutoff-le-arm-from (docs): "00:00 to 08:00" remnants at main-protect-invariant.md:410 (+ARM_DAY at :406), architecture/morning-note.md:31,:595, platform-facts.md:368, daily-update.yml:87,:90 (send_note input description).
2. should clock-alarm/silent-schedule-unwatched: daily-update.yml:2042 and ops/morning-note.md:61 claim silent check catches disabled/60-day stop; point to FX4.
3. should clock/past-never-moves: config/site.yml:127-132 comment "never change cutoff_from after it has passed"; pin literal after merge.
4. nit ADR 0015:68-70 code block attempt on schedule branch only. ADR l.116 "collects only after arm" wrong (update doesn't need arm).
5. nit daily-update.yml:65 "data backstop".
6. nit clock/measure-window: 14-day measurement counts from T, not merge.

## Security review r2: PR #98 at 6d6fee0 (security-engineer, opus/high)
OK WITH FOLLOW-UPS. No critical/high.
- L1 security/stamp-cleared-after-publish (low): same-plan run after 07:00 could create a new edition for a subscriber whose stamp a form post overwrote. Fixed in d81a5a8 ("published" status).
- L2 clock/cutoff-switch-day (low, process): FX5 merge-day check is manual; merge must be on a site date before cutoff_from and after 10:00.
- N1 security/clock-report-robustness: AttributeError uncaught. Fixed in d81a5a8.
- V1 (follow-up): protect-main should check BUTTONDOWN_API_KEY and MORNING_NOTE_CANARY_IDS are not repository-level secrets.
- V2: exit-0 outcomes keep the alarm quiet (accepted, ADR 0015 F3).

## Security delta re-review at db18816
OK WITH FOLLOW-UPS. L1 and N1 closed; "published" needs an email of this plan already on the provider, and every partial first run exits non-zero so note-failed opens. No new findings. 1063 passed.

## QA at db18816 (qa-engineer, opus/high)
PASS WITH MINOR ISSUES. Full suite 9276 passed, 548 skipped, 0 failed. Arm shim truth table incl. 2027 DST days, 6930-instant property check (0 violations), real-data switch-day rehearsal (0 doubled, 0 lost), clock-report fixture, published guard all PASS.
1. clock-alarm/partial-send-green (minor): a first run that created 1 of 3 editions then failed, re-run at 07:10 ends "published": 3 of 4 subscribers get nothing; note-failed opens but note-missed and clock-report stay quiet, and runbook morning-note.md:659 says to close note-failed once a later job is green. Follow-up FX9.
2. clock/pr-body-stale (minor): PR body updated by the manager.
3. clock/report-counts-unfinished-today (nit): follow-up FX9.

## Code review: PR #98 at 7cb423c (code-reviewer, opus/high, fresh)

1. should-fix receipt/closed-issue-rereads-empty (most serious), .github/workflows/daily-update.yml:2388: lookup searches `--state open` only; if the receipt issue is closed, the next run creates a new issue, R2 reads no lines, R5 posts FAILED for days already SENT on the closed issue (breaks I-receipt parts 1 and 3). Test stub ignores --state. Fix: `--state all`, reopen if closed, test, runbook "don't close it".
2. should-fix receipt/lookup-failure-loses-own-line, :2388: `open=$(gh issue list …)` under set -e exits before the own line posts; R2 says a failed read still posts. Pre-existing in #108. Fix: retry once; if still failing write the line to the step summary and fail loudly; never create a new issue.
3. nit receipt/deadline-ignores-tests-job, ADR 0015 R6, runbook l.90: receipt needs `tests` (180 min budget); before T a 07:50 start can post after 10:30. Fix R6 budget or drop tests from needs.
4. nit receipt/claimed-by-draft-reads-sent, sender/deliver.py:610: `_claim` "other" includes drafts; with a lost line and taken-back emails, claimed reads SENT. Two failures at once: record as accepted risk.

Checked: duplicate lines (concurrency, first attempt on main, $lines, D always today, since window, day regex); lost lines (FAILED held only while hm<08:00 and delivered==no); R2 read (one issue by --app github-actions + exact title, only github-actions[bot] Bot comments; forks can't dispatch); missed day stays missed (nothing reads the receipt); conflict resolutions (old #98 change vs current: only old T value gone; #108 guards kept); T move consistent in config, arm env, receipt env, clock-report, docs, pinned by tests. FX5 holds at 14:13 CT Nov 30.
Tests: test_note_receipt, test_workflow_lock, test_clock_report, test_morning, test_morning_sender_deliver, test_register_morning_clock: 1342 passed, 1 skipped.

## Security review: PR #98 at 7cb423c (security-engineer, opus/high, fresh)

- L1 [low] receipt/branch-workflow-forgery, daily-update.yml:2395-2399 (and note-missed dedupe 2623-2629): R2 counts any github-actions[bot] comment without checking which workflow run wrote it; a write-access user could push a branch workflow with issues: write that posts "SENT for D". Pre-existing in #108. Fix: resolve each line's run link to daily-update.yml on main (schedule/dispatch, lower run id), or record as accepted residual risk in Amendment R. Needs: branch ruleset check.
- L2 [low] receipt/deferred-lost-before-T, 2369-2373, 2379-2381: before T, a 07:00-08:00 run that fails before Deliver waits; with no later armed run and R5 skipping days before T, no line. note-missed still catches it when MORNING_NOTE_SEND is on. Fix: wait=no when day < CUTOFF_FROM.
- L3 [low] receipt/claimed-reads-sent, 2324: claimed (exit 3) maps to "SENT ... already sent by an earlier run"; word it "SENT for D by an earlier run; this run stopped (claimed)".

Checked and holding: issue lookup (--app github-actions, exact title, numeric id, bot-only comments and body); no PR/issue event triggers; no ${{ }} in run blocks, step names sanitized by tr -cd; deliver.log strings fixed text; permissions (arm none, note contents: read with key only in Mask/Deliver, receipt and note-missed actions: read + issues: write, no secrets, no checkout); #108 guards kept (exact MORNING_NOTE_SEND l.1937, gn0sh actor checks in if and bash, run_attempt 1 twice, stale re-run refusal l.1959, staged-sender checksum, arm/today/plan date equality, lock on create/unlocked, N1 relock l.2451); schedule route only from main's gated latest commit; no catch-up send (nothing reads the receipt; clock-report read-only GETs).
Tests: test_note_receipt, test_clock_report pass; test_workflow_lock passes except 3 needing data/ (fetch-data not run offline).

## Code review delta at 3c6603a (fixes 12d355b, 9737945, 6617cd4)
(code-reviewer, opus/high, delta, 2026-11-30) **APPROVE WITH NITS**

- receipt/closed-issue-rereads-empty: **fixed**, daily-update.yml:2441-2475 (`--state all`, open issue first, exact `<n> OPEN|CLOSED`, reopen with a warning if it fails; the stub honours --state; tests 761-820).
- receipt/lookup-failure-loses-own-line: **fixed**, 2446-2464 (one retry; the second failure writes the own or deferred line to the step summary, `::error::`, exit 1, never creates an issue; tests 823-845).
- receipt/deferred-lost-before-T: **fixed**, 2423 (no wait before T; cost recorded in ADR R4 iii; only Dec 1 exposed; test 1097).
- receipt/claimed-reads-sent: **fixed**, 2333 (new wording, still matched by has_line 2494); the draft-claim case is accepted risk in the ADR risks list.
- receipt/deadline-ignores-tests-job: **fixed** in ADR R6 and the runbooks (11:20 worst case = 07:59 + 14 + 180 + 5).
- Added scope, receipt-cause (2336-2410): the status words match every `end()` status in sender/deliver.py; text is fixed apart from the validated status and count; the lowercase switch checks match GitHub's case-insensitive `if` and the jobs' exact bash checks; it falls back to the job and step name; no other consumer parses the old R5 text.
- nit receipt/header-comment-stale, daily-update.yml:46: add "or the day is before cutoff_from".
- nit receipt/find-regex-exit-loses-line, 2468: the format-check exit skips the summary line (not reachable with gh output today).

Tests: test_note_receipt, test_workflow_lock, test_clock_report: 920 passed (after fetch-data). ruff: 1 E501 at test_note_receipt.py:136, already present at 7cb423c.

## Security review delta at 3c6603a

(security-engineer, opus/high, fresh, 2026-11-30; scope `git diff 7cb423c 3c6603a`: 12d355b, 9737945, 6617cd4)

**Verdict: OK WITH FOLLOW-UPS** (no critical, high or medium findings).

Earlier follow-ups:
- L1 `receipt/branch-workflow-forgery`: accepted as a residual risk in ADR 0015 Amendment R (write access is trusted; the run link names the branch workflow). Closed.
- L2 `receipt/deferred-lost-before-T`: fixed. `daily-update.yml` ~2423 sets `wait=no` when the day is before `CUTOFF_FROM`. Its cost (before T, an early FAILED line is not followed by a later SENT line) is documented in R4(iii). Only 2026-12-01 is affected. Closed.
- L3 `receipt/claimed-reads-sent`: fixed (~2333) with separate "claimed" wording, which `has_line` still matches. Closed.

New:
- L4 [low] `receipt/lookup-failure-loses-own-line`, `daily-update.yml` ~2469: if a successful lookup's output fails the `^([0-9]{1,9}) (OPEN|CLOSED)$` check, the step exits 1 without writing the run's own line to the step summary (the lookup-failure branch does write it). Not exploitable: the input is `gh`'s own jq output. Fix: write `$line`/`$also` to `$GITHUB_STEP_SUMMARY` before `exit 1`. Owner: devops-engineer.

Checked and holding:
- **Permissions:** receipt permissions unchanged (`actions: read`, `issues: write`, no secrets, no checkout). No new `${{ }}` in `run:` lines; all values come through `env` and are validated (emails, status, date).
- **Lookup and reopen:** lookup is still `--app github-actions` with an exact title, open issues first. The number is checked as numeric before `gh issue reopen`.
- **Cause text:** fixed wording chosen from the status word; an unknown word adds nothing.
- **Send path:** the receipt is still not read anywhere on it (grep of `RECEIPT_TITLE`), so no new double-send or wrong-day path.
- **Secrets in logs:** the step summary holds only template lines and the run URL.
- **protect-main pin:** only `national-update.yml` is pinned. It is unchanged, and its blob `7ce9473d…` matches `protect-main.sh:408` and `.ps1:513`. The shape checks on `daily-update.yml` are unaffected.

Tests: `test_note_receipt` and `test_clock_report` pass (234). `test_workflow_lock` not finished in this run (covered by the code-review and QA runs).

## QA at 3c6603a (FX11, six simulator days)
(qa-engineer, sonnet/high, 2026-11-30) **PASS**, no defects. Ran the real arm and receipt bash from `daily-update.yml` through the repo's receipt harness (stub `gh`, fake America/Chicago clock), T = 2026-12-02 pinned in the `arm` and `receipt` env. 35 QA tests (kept at project files `clarksville-records/qa/test_qa_fx11-2026-11-30.py`, not committed).

| Day | Criterion (ADR 0015 Amendment R, I-receipt) | Result | Evidence |
|---|---|---|---|
| A send day | One SENT line; a later run posts nothing | PASS | 01:00 `sent 4` gives `SENT: 4 email(s) for 2026-12-03`; the 03:07 PC run ends `sent 0`, no comment, logs "already posted". |
| B quiet day | NOTHING NEW, ending `@gn0sh` | PASS | `NOTHING NEW for D: no new records on your lists`. |
| C failed run | Plain-word cause, held until 08:00 from T | PASS | 07:59 posts nothing; 08:00 posts `FAILED for D: deploy is locked` (also switch-off and I-pub tripwire wording; collect failure names the step). A run whose deliver step started posts at once (R4 ii). |
| D repeat run | A second run on a reported day posts nothing | PASS | 14 combinations (7 outcomes x scheduled/PC) leave the issue unchanged; a FAILED day too; attempt 2 posts nothing; forged lines (human, User-type github-actions[bot], evil[bot]) don't count. |
| E before T (2026-12-01) | No deferral; no receipt from the unarmed 03:07 run | PASS | Unarmed PC run makes no `gh` call; a 07:05 failure posts at once (R4 iii); a later SENT adds no line, as documented; T's closing check never covers 2026-12-01. |
| F closing check, no catch-up | A silent day becomes one FAILED; nothing sends late | PASS | 09:10 run posts one `FAILED for D: no run sent or reported this day`; arm is `false` at T 08:00/08:01/12:00/23:59 and for 12-01 before 07:00; no send-path job reads the receipt. |

Mutation checks: dropping the before-T rule (1 test fails), closing check ignoring T (2), receipt `ARM_UNTIL` 06:00 (3), removing the already-posted skip (13).
Suites: receipt + clock-report + register-clock 244 passed, 1 skipped; wider workflow-lock/national set 1108 passed (3 failures + 1 error caused by QA's own concurrent fetch-data; 163 passed on rerun). `note-replay.py --days 7`: no FAIL. No stale `07:15` in docs/ops or docs/architecture.
Residual: the harness stubs `gh`/`date`/`sleep`, so the real issue lock, `--app` filter and comment visibility are first checked live on T and T+1 (FX12).
