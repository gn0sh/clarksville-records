# Morning note reliability review (independent, read-only), 2026-11-29

Scope: gn0sh/clarksville-records at main 772552d, PR #98 at origin/claude/permanent-clock 24ddde1.
Evidence tags: `wf:N` = .github/workflows/daily-update.yml line N on main; "run data" = `gh api` run and job lists
read 2026-11-29 ~21:30 UTC; "live" = https://daylight.gnoshcodes.com/morning/<day>.json read the same hour;
"data" = manifests on origin/records-data (63b9d03). Judgment calls are marked with a confidence.

## 0. The single most serious problem

**The note is a one-shot, deadline-bound side effect at the very end of a 85-118 minute chain of about twelve
all-must-pass gates, with no catch-up: any one failure anywhere loses that day's news for good, and the only
report goes to GitHub issues the owner does not read.** The daily run it sits behind fails about one time in
three (13 failures + 1 cancel in the last 40 runs; 5 of 13 scheduled runs Nov 15-28 failed, 1 was dropped: run
data). "Never sent the next day" is written policy (docs/ops/morning-note.md:630, sender/deliver.py:627,634).
Every fix so far, PR #98 included, hardens the first link (the trigger) and leaves the chain and the policy alone.

Two facts that reframe the owner's complaint:
- **Since go-live (MORNING_NOTE_SEND set Nov 23) there has been exactly one morning with news, Nov 26, and it was
  lost.** Live morning/2026-11-26.json has 1 entry (seats list, "2026-12-01, executive session"); the document was
  first fetched 2026-11-25T19:14:39Z (data). That morning's 09:08 UTC dispatch could not send (send_note not merged
  yet; the note job was schedule-only), and no scheduled run exists for Nov 26 at all (run data; ADR 0015 infers
  PR #94's cron edit dropped it). Every other morning Nov 23-29 had zero documents in its window (data).
- **So most "misses" were quiet days that look exactly like broken days.** Nov 29: run 46245801458 fully green,
  note job 11 s, "send false (quiet)". The owner got the same thing he gets on a failure: nothing.
- Consequence: **the production sender has never called Buttondown.** `no-send` returns before any provider call
  (deliver.py:611). The only real API traffic was the Nov 16 probe script, different code. platform-facts.md:305
  and :317 still say "checked by the sender's first real run". The first live execution of stamp, create, echo
  check and schedule will happen unattended at about 04:30 on the next news morning. Expect "a new reason" then
  (judgment, confidence medium-high).

## 1. The chain, end to end (main today)

| # | Stage | What must hold | Evidence |
|---|---|---|---|
| 1 | Trigger | A `gh workflow run ... -f collect=true -f send_note=true` by gn0sh at 03:07 CT. Today that is Brian's PC Task Scheduler (PC on, signed in, gh login valid, Central time zone); the AI cloud task was refused Nov 27. GitHub cron `7 13 * * *` never sends. | wf:47-71, scripts/register-morning-clock.ps1, ADR 0015 context |
| 2 | Queue | `concurrency: daily-update`, no cancel: waits behind a running run; a third run replaces the one waiting (the waiting one is cancelled). | wf:73-75 |
| 3 | gate | main's history is all person-reviewed PRs; records-data head attested. Fail closed. | wf:120-290 |
| 4 | update: collect | committees (warning only), then city + county must exit 0. RPC and some others degrade to warnings/issues. | wf:537-676 |
| 5 | update: site checks | qa.site_checks passes (4.5 min) | wf:688 |
| 6 | update: plan | `sender plan --rehearse`, continue-on-error; builds plan for "today" in site time from morning/<D>.json; window [D-1 07:00, D 07:00) | wf:699-705, sender/plan.py, sitegen/morning.py:423,853 |
| 7 | update: tests | **Full suite, 62.6 of the 84 minutes on Nov 29** (step name still says "about 12 min"). Any failure fails the job. | wf:851-858, run data |
| 8 | update: tripwire, uploads | held must be `no`; plan artifact uploaded only `if success()` | wf:893-934, 1427-1434 |
| 9 | push | data commit attested and fast-forwarded to records-data | wf:1436-1620 |
| 10 | deploy | RECORDS_DEPLOY_ENABLED, gate verified, update success, held == no, push success | wf:1636-1641 |
| 11 | note | `needs: [gate, update, deploy]` with no status function, so **skipped whenever any of them fails or is skipped**. Then: stale-rerun check against main, stage sender, download and validate plan, dry run, deliver --live. | wf:1680-1862 |
| 12 | deliver | plan.send true, plan date == today, now <= 10:00, day not claimed, subscribers have note- tags, caps, per-subscriber re-read and stamp, create email `scheduled` for max(07:00, now+5 min) with a metadata filter, echo check | sender/deliver.py:582-803 |
| 13 | Buttondown | At 07:00 the scheduled email is sent to whoever the filter matches then. **Nothing ever checks this happened.** | no code reads email status after create |
| 14 | Subscriber | Gets mail only if an entry matches their lists and seat tags (sitegen/morning.py:913-929). The owner's own inbox is therefore not a health signal either. | |

On Nov 29 the plan was ready at 09:28 UTC, 21 minutes into the run. The note then waited 63 minutes for tests
that have nothing to do with it (run data).

## 2. Every point a day's note can fail, and who hears

Loud = an issue is opened or commented. No failure reaches the owner by email in a form he reads; "loud" below
means "loud on GitHub".

| # | Failure | Loud or silent | Evidence |
|---|---|---|---|
| F1 | PC off, asleep, signed out, Windows Update restart, gh token expired | Issue "morning clock did not fire", but only when a scheduled run arrives after 05:00 CT, hours later, after the send window. #99 is open since Nov 27 with 0 comments. | wf:1921-1955 |
| F2 | Scheduled run dropped or 16-22 h late: the alarm itself does not run | **Silent** | ADR 0014 "Reliability"; Nov 26 had no scheduled run |
| F3 | Clock run waiting in the queue is replaced by a later dispatch (a team session at 3 AM) | **Silent** until F1's alarm (cancelled runs do not count) | wf:73-75, 1943 |
| F4 | Gate refuses (a bot merge, API read error) | Issue "main history check failed"; note skipped, note-failed does not fire | wf:1889; #68 |
| F5 | Collect exits non-zero | Issue "Daily update failed" (#5, 15 comments); **note skipped, note-failed silent** | wf:1047, 1866 |
| F6 | A source collector degrades (RPC, county minutes) | Its own issue (#70 six comments, #13 stale since Nov 13); the note then says **"quiet" and is green**. A false "nothing new". RPC is the zoning list's source; its newest first-fetch is Nov 18 (data). | wf:1067, 1008; judgment, confidence medium that news is being missed this way |
| F7 | Site checks fail | as F5 | wf:688 |
| F8 | Any one of about 9,000 tests fails twice, or the suite is slow | as F5. **This is Nov 28**: run 46128940981, update failed at 11:03 UTC, note skipped, note-failed skipped (run data). | wf:851-858 |
| F9 | Plan step errors | continue-on-error; no artifact; note job fails at download; issue "morning note failed" | wf:699-701, 1773 |
| F10 | Tripwire holds the deploy | Issue "deploy held"; deploy skipped, so **note skipped, note-failed silent** | wf:1640, 1680-1685 |
| F11 | Push not fast-forward, attestation fails | Issue "Daily update failed"; note skipped silently | wf:1608 |
| F12 | Pages deploy fails | **No issue at all** (deploy has no failure step); note skipped silently | wf:1622-1660 |
| F13 | A PR touching sender/, config/site.yml or .github/ merges during the run | note fails (exit 2), issue #42 | wf:1722-1729 |
| F14 | Run ends after 10:00 CT (late start, cold cache: the job budget is 355 min) | "missed" exit 3, issue #42 | deliver.py:634 |
| F15 | Plan date is not today (run spans midnight, manual run) | **Silent, green** ("wrong-date", exit 0) | deliver.py:627 |
| F16 | Day already claimed by a different plan (an earlier dispatch, or any render difference between two runs) | **Silent, green** ("claimed", exit 0) | deliver.py:666 |
| F17 | Plan true but no subscriber shape matches | **Silent, green** ("sent; emails created 0") | deliver.py:755, 803 |
| F18 | No subscriber carries a note- tag, caps exceeded, stray stamp, echo mismatch, provider error, bad key | exit 1 or 2, issue #42 (reason only in the job log) | deliver.py:680-802 |
| F19 | Buttondown does not send the scheduled email at 07:00 (plan limit, account state, filter matches nobody after a form post or a key rotation, deliverability) | **Silent, green** | nothing reads the email back; runbook :623 names the key-rotation case |
| F20 | MORNING_NOTE_SEND or sender.enabled turned off and forgotten | **Silent** (note skipped, alarm disabled too) | wf:1684, 1922 |
| F21 | A quiet day | **Silent, green, and correct** but indistinguishable from F2, F3, F5-F8, F10-F12, F15-F17, F19, F20 | |
| F22 | Workflow disabled, GitHub outage, 60-day inactivity stop | **Silent** | ADR 0015 decision 6 admits it |

Count: 10 of 22 are silent or green; the rest land in six different fixed-title issues that only grow comments.

## 3. Common causes, ranked

1. **No catch-up, hard deadline.** A fixed-day window plus "never late, never next day" turns every transient
   fault into a permanent loss. With catch-up, Nov 26's entry would have gone out Nov 27 or 28; with the current
   rule it never will. (Code and runbook, above.)
2. **The note is last in line behind work it does not need.** It needs: collected data, a built note, a plan. It
   waits for: 63 minutes of tests, the tripwire, the push, the Pages deploy. The run fails a third of the time
   for reasons unrelated to email. (Run data.)
3. **Tests run for the first time in the 3 AM production run.** There is no pull_request CI: the repository has
   exactly two workflows, both schedule/dispatch (grep of .github/workflows). Engineers run tests in-session, on
   a different machine. Nov 28's failure was a glob-order difference between session and runner (commit 19f74ad).
   Every merge is a bet placed on the next morning's note.
4. **Nobody can tell the three outcomes apart.** Sent, nothing new and failed all reach the owner as silence.
   Alerts are GitHub issues with comment streams (#5 has 15). This is why one lost note and five quiet days read
   as "misses almost every day".
5. **An unreliable, single trigger.** GitHub cron 5-12 h late (run data: Nov 27-29 came 7.7-8.8 h after 13:07),
   then an AI session (refused Nov 27), now a home PC. Real, but it is cause 5, not cause 1: with 1 and 2 fixed a
   late trigger delays a note instead of losing it.
6. **Heavy change traffic on the send path itself.** The send route was rewritten Nov 26 (PR #94), the trigger
   swapped Nov 27, and PR #98 changes it again (2,895 added lines, 344 in the workflow, a dated cutoff switch).
   Each change is first exercised live. "A new reason each time" is the expected result (judgment, confidence high).
7. **Design effort went to "never send wrongly", almost none to "know it was sent".** The note job is defended in
   depth against double sends and tampering; there is no read-back, no receipt, no rehearsal send.

## 4. The simplest sturdy design

Principle: make the send **level-triggered** (any healthy run sends whatever is still unsent) instead of
edge-triggered (one run, one window, one chance), and give the owner **one email every day**.

**D1. Catch-up by day claim (small change to code that exists).** The build already writes morning/<D>.json for
7 days (sitegen/morning.py:940). Have `sender plan` write plans for the last 3 days and `deliver` walk them
oldest first: for each day with entries and no claim in Buttondown, send it. Delete the "wrong-date" exit;
widen the claim listing from "since yesterday" to 3 days. A late note carries its own date in the subject.
`latest_send` becomes "do not send between 20:00 and 07:00" (schedule for the next 07:00), not "refuse".
This needs the owner's yes: it reverses his "never late" rule. Blunt version: never-late, never-miss and a free
scheduler cannot all hold; pick two.

**D2. Take the note out from behind tests and deploy.** Order: gate, collect, site checks, build, plan, push,
deploy, note. Tests move to (a) a pull_request workflow on the same runner image (public repository, so no cost;
needs the protect-main two-file pin moved to three, reviewed once) and (b) a parallel job in the nightly run
that opens its issue but gates nothing. Keep only the fast data-dependent checks (site checks, tripwire) in the
path. The run drops from about 85 to about 25 minutes, and the note links pages that are live.

**D3. One owner receipt every day, by email, from the note job.** Run the note job with `if: always()` plus the
existing locks, pass it the results of gate/update/push/deploy, and end every run by sending one fixed-template
email through Buttondown to the owner's subscriber id only (the existing stamp mechanism with its own metadata
key; the canary-id secret already exists). Subject is one of:
- `Daylight Nov 30: sent (3 records, 2 emails, 14 people)`
- `Daylight Nov 30: nothing new (7 of 7 sources read)` or `... (RPC not read since Nov 18)`
- `Daylight Nov 30: FAILED at tests` plus the run link
Fixed words and counts only: no AI, no record text, no names. **The rule the owner learns: no receipt by
07:15 means it is broken.** That one rule covers F1-F3, F12, F19-F22, which no in-repo alarm can see. The next
day's receipt adds "yesterday's emails: status sent" by reading them back (closes F19).
Issues stay for the team; retire `clock-missed` and the planned `note-missed`.

**D4. Trigger: boring and redundant, because it no longer has to be on time.** Keep GitHub cron (two lines, e.g.
the existing 13:07 UTC and one aimed at the small hours) and keep the PC clock as the on-time path. With D1 any
of them sends. No arm job, no dated cutoff switch. If "by 7 AM" matters more than freshness, moving the cutoff
to midnight (PR #98's one good idea) lets an evening run schedule tomorrow's 07:00 email.

**Steelman of "do the simplest thing":** change nothing structural; do D3 only, and set `latest_send` to 20:00.
Cost: one always-run job and one config line. Result: every day the owner sees sent / nothing new / failed, and
a late run sends late instead of never. It would have shown Nov 23-25 and 27-29 as "nothing new" or "failed at
tests" and the complaint would have been one lost note, not a week of doubt. It does not fix Nov 28-type losses
(tests in the path) or Nov 26-type losses (no run). I rate it the best first step (ship this week), with D2
next and D1 after the owner's answer. Confidence high on the order, medium on D1's size.

## 5. PR #98 judged against this

What it gets right: retires the AI clock; no PC dependency; the midnight cutoff makes several send runs safe;
`note-missed` looks back a day; honest ADR; merges cleanly onto main (git merge-tree).

What it does not do:
- **Leaves causes 1-4 untouched.** Tests still gate the note; still never the next day; alarms are still issues;
  exit-0 non-sends are an "accepted gap" (ADR 0015, review F3). Replayed against history it would not have saved
  Nov 28 unless a second armed line also arrived and passed the same broken test (it would not have: the fix
  merged at 18:57 UTC).
- **It is the fourth hit in the clock/ family and adds the most machinery yet**: five cron lines, an arm job, a
  hand-pinned date `CUTOFF_FROM: "2026-11-30"` duplicated in workflow env and config, a manual merge-day rule
  ("merge on a site date before T, after 10:00", security r2 L2), a 370-line report script, about 1,000 changed
  test lines. T is tomorrow; if it does not merge before midnight CT tonight the date must be moved in two places.
- **Triples polite-crawl load and run count** (5 scheduled collects a day plus the PC) on small government sites,
  its own stated risk, to buy coverage that D1 gets for free.
- Its coverage rests on 26 lateness samples from two weeks; its own confidence is "medium".

Verdict: **do not merge #98 as the fix.** Salvage two parts as small PRs: the midnight cutoff (if the owner
wants "everything found yesterday") and the looks-back-a-day check (folded into the receipt). If the team merges
it anyway, it is not harmful, but the note will keep missing for the reasons in section 3, items 1-4.

## 6. End-to-end tests that would have caught these

1. **PR CI on the Actions runner** (full suite, same image as the nightly run). Catches Nov 28 before merge.
2. **History replay test.** Feed the real run list Nov 13-29 (created_at, duration, per-job result) and the real
   per-day entry counts through the send-route and outcome logic as a pure function. Assert: every day with
   entries is sent within 48 h, and every day yields exactly one of sent / nothing new / failed(why). Today's
   design scores 0 of 1 news days; a design must score Nov 26 as sent to pass.
3. **Chaos table for the outcome function.** For each failure F1-F22 that happens inside a run, assert a receipt
   is produced with the right word. No combination may yield green-and-silent.
4. **Weekly live rehearsal** (dispatch input `rehearse`): a fixture note with one entry, delivered through the
   real note job and real Buttondown to the canary ids only, subject prefixed TEST, then read back until status
   is `sent`. This is the first real execution of buttondown.py in production; run it now, before the next news
   day, and after every merge that touches sender/, config/site.yml or the workflow.
5. **Read-back check** in each run: yesterday's claimed emails are `sent`, not `scheduled` or `draft`.
6. **Workflow shape tests** (they already have the style in tests/test_workflow_lock.py): the note job does not
   `need` the test job; the receipt step is `always()`; no deliver outcome other than sent/no-send exits 0.
7. **Source-health in "nothing new".** A test that a note built while a collector reported failure cannot render
   an unqualified "nothing new" receipt.

## 7. Decision for the owner (one card, recommendation marked)

"If the 7 AM note cannot go out on time, should it go out late (same day or next morning, with its date in the
subject) instead of never?" **Yes (recommended)** / No. If no answer: build D3 and D2 only, which need no
policy change.

## 8. What I did not verify

- Run logs of the note job (only job and step results); the "send false (quiet)" wording is from the brief,
  consistent with the live JSON and the data.
- Subscriber count and tags; whether Buttondown's free plan can filter on a second metadata key for the receipt
  (the Nov 16 probe showed metadata filters work: platform-facts.md "Stamp mode works").
- Whether the sources truly posted nothing Nov 26-29 (Thanksgiving week makes it plausible; F6 says it is not
  proven).
