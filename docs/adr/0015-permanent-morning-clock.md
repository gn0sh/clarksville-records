# ADR 0015: A permanent morning clock: several GitHub schedule lines, an arm window, and a midnight cutoff

Status: **proposed** (software-architect, 2026-11-27, branch `claude/permanent-clock`). Design only, no code.
Supersedes ADR 0014 decisions 1 (the claude.ai cloud task), 3 (the schedule never sends), 4 (one cron) and 5 (the
`clock-missed` alarm). Keeps ADR 0014 decision 2 (`send_note`) and decision 6, and ADR 0004's sender, day claim and
send window. Tasks: `docs/tasks/permanent-clock.md`. Problem family: `clock/` (third hit: ADR 0014's two, and the
Nov 27 refusal; **fourth hit: the PR #98 reviews at cc59aa8**, `clock/cutoff-le-arm-from` and
`clock/cutoff-switch-day`), so the invariant and every consumer are stated below before any fix. The fourth hit
restated the invariant (section "Invariant I-note-day") and changed decisions 3, 4 and 6; its findings and their
fixes are in "Review of PR #98". **Amended 2026-11-30** ("Amendment R", at the end): one receipt per site day
with several send runs.

## Context
- ADR 0014's clock was a claude.ai scheduled cloud task. On **Nov 27** its AI safety check refused the dispatch
  ("Unsanctioned Communication"): no run, no note. The run list (`gh api .../daily-update.yml/runs`, 2026-11-27
  19:33 UTC) has no dispatched run on Nov 27. Temporary fix: Brian's PC runs the same `gh workflow run` at 03:07
  (`scripts/register-morning-clock.ps1`); it needs the PC on and Brian signed in. Brian wants a clock that depends
  on neither his PC nor an AI session.
- **Measured lateness (verified 2026-11-27 from the run lists, `created_at`):**
  - `daily-update.yml`, 13 scheduled runs Nov 13 to 25, created 15:42 to 21:10 UTC. These were all on the **09:07 UTC**
    cron: PR #94 moved it to 13:07 only on Nov 26 at 18:21 UTC. Lateness **6.6 to 12.1 h**, median 8.6 h (not 2.6 to
    8.1 h: that figure measured them against 13:07).
  - `national-update.yml` (same repository, never edited in this period): the 04:23 UTC line, 7 runs Nov 21 to 27,
    **8.3 to 10.5 h** late; the 16:23 UTC line, 6 runs, **5.3 to 10.6 h** late, arriving 21:43 to 02:57 UTC.
  - Together: 26 samples, **5.3 to 12.1 h**, at three different hours of the UTC day. The national 16:23 line
    arrives in the small hours UTC, so the delay is a lag after the cron time, not a fixed afternoon band (the
    09:07 data alone could not tell those apart). This holds for our repository in late November only.
  - **One drop:** no scheduled `daily-update` run exists for Nov 26. The 09:07 run was not yet created (it would have
    come at about 15:40 to 21:10 UTC) when PR #94 changed the cron at 18:21 UTC. Inference: changing a workflow's
    schedule discards its pending run. GitHub documents that schedules "can be delayed during periods of high
    loads" and that "some queued jobs may be dropped", with no bound.
  - Nov 27's 13:07 run was not yet created at 19:33 UTC (at least 6.4 h).
- Run time (successful runs Nov 16 to 26): 44 to 118 min, the recent ones 85 to 118 min. `deliver` schedules each email
  for `max(send_at 07:00, now + 5 min)` and refuses after `latest_send` 10:00 (exit 3, "missed").
- **The schedule's actor is not an identity.** Every scheduled run lists `actor` and `triggering_actor` `gn0sh`.
  GitHub's docs: for `schedule`, the actor is whoever last edited the cron (or changed the default branch). A
  schedule event is created only by GitHub's scheduler, only on the default branch, from "the latest commit on the
  default branch", with no inputs; `github.event.schedule` says which line fired.
- **The note's window loses items when two runs collect before the cutoff.** The plan for day D holds records first
  fetched in `[D-1 07:00, D 07:00)` (`sitegen/morning.py` `window()`). If a run sends D at 01:00 and a later run
  before 07:00 collects new records, those fall in D's window; D is already claimed by the first plan, the later run
  ends "claimed" (exit 0, silent), and the records are never mailed (ADR 0014 accepted this for a manual
  dispatch only). Any design with several possible send runs per night must fix this first.

## Decision (option A: no account, no secret)
1. **Several schedule lines** (all UTC, off the hour). Send lines `37 20`, `37 23`, `37 2`, `37 6`, plus the
   existing data backstop `7 13`. All five may send; time decides (item 3), not the line. Coverage: a run that
   **starts** by 05:00 site time ends by about 07:00. That is 06:00 to 10:00 UTC on every day of the year (CST and CDT
   both). Each line covers a 4 h band of lateness: 20:37 covers 9.4 to 13.4 h, 23:37 covers 6.4 to 10.4 h, 02:37 covers
   3.4 to 7.4 h, 06:37 covers 0 to 3.4 h. Together that is **0 to 13.4 h**. The 5.3 to 12.1 h measured is covered at
   least once, and twice for 6.4 to 7.4 h and 9.4 to 10.4 h. CST adds an hour at the top. A line that arrives before
   midnight site time is an ordinary collect-and-deploy run. The lines are tuned from the first 14 days' data (item 8).
2. **`run-name` names the line:** `Daily update (schedule <cron>)` for scheduled runs, so lateness per line can be
   read from the run list alone. The dispatch names are unchanged.
3. **New job `arm`** (no `needs`, so it starts when the run starts; `permissions: {}`, no checkout, no repository
   code, `date` only). It outputs `send=true` and `day=<YYYY-MM-DD>` when the site time (`TZ=America/Chicago`, a test
   keeps it equal to `config/site.yml` `site_timezone`) on site day D is in **`[cut(D), ARM_UNTIL 08:00)`**,
   otherwise `send=false`. `cut(D)` is the cut in force for D (decision 5): `CUTOFF` (`"00:00"`) when
   `D >= CUTOFF_FROM` (T), else `LEGACY_CUTOFF` (`"07:00"`). The three come in as env, and a test pins them equal to
   `morning_note.cutoff`, `morning_note.cutoff_from` and `sitegen/morning.py` `LEGACY_CUTOFF` (fourth hit: the
   fixed `ARM_FROM 00:00` broke the invariant on every day before T). So on days before T the window is
   `[07:00, 08:00)` on **both routes**: the PC clock's 03:07 run skips the note, and a run (or a by-hand recovery)
   that starts 07:00 to 08:00 sends it late. From T on it is `[00:00, 08:00)`. Its log names the site time, the
   line and the window (`arm window [<cut>, 08:00): send=...`, the format `clock-report.py` reads). 08:00 plus the slowest observed run (118 min) is just
   inside 10:00, and `deliver` still refuses after 10:00 on its own. Because the decision is taken when the run
   starts, a run that waited in the queue is judged by when it actually runs.
4. **The note job's `if` (two routes, one set of locks):**
   ```
   github.run_attempt == '1'
   && ( github.event_name == 'schedule'
        || (github.event_name == 'workflow_dispatch' && inputs.send_note == true && inputs.collect == true
            && github.actor == 'gn0sh' && github.triggering_actor == 'gn0sh') )
   && needs.arm.outputs.send == 'true' && vars.MORNING_NOTE_SEND == 'true'
   && github.ref == 'refs/heads/main' && needs.gate.outputs.verified == 'true'
   ```
   `needs` gains `arm`. **Both routes need `github.run_attempt == '1'`** (fourth hit: "Re-run failed jobs" reuses
   the first attempt's `arm` output, so a re-run hours or days later would still read `send=true`). The Deliver
   step checks all of this again in bash before `--live` (the second lock): `GITHUB_EVENT_NAME`,
   `GITHUB_RUN_ATTEMPT` = `1` on either route, `ARM` = `true`, **`ARM_DAY` (the arm job's `day`) equal to both the
   site date now and the plan's `date`** (read from the plan file with `jq`), and the existing dispatch checks. Any
   mismatch exits 2, nothing sent, and `note-failed` opens its issue. With these locks, `deliver`'s own
   "wrong-date" (exit 0) is unreachable on a live run. The arm window applies to the dispatch route too, so the PC clock or a by-hand recovery that
   fires before midnight or after 08:00 skips the note instead of failing "missed".
5. **The cutoff moves to midnight, from a dated switch day.** `morning_note.cutoff: "00:00"` with
   `cutoff_from: <T>`. Days before T keep 07:00. T's window is `[T-1 07:00, T 00:00)`. From T+1 on it is
   `[D-1 00:00, D 00:00)`: "everything first found yesterday". Each record still has one note day (no gap, no
   overlap), and past digest pages do not change. Because the arm opens at `cut(D)` (decision 3), a run that may
   send D collects only into D+1 (invariant part 3). So every send run on D builds the same plan D, and any number of them is safe: the
   first sends, and the rest end "claimed" or finish the same plan's editions not yet created. ADR 0014's residual
   about an early dispatch claiming the day "with older data" goes away.
6. **The alarm** (job `note-missed`, replacing `clock-missed`): it runs on every scheduled **and** dispatched run on
   `main` with `MORNING_NOTE_SEND` exactly `true`, with `actions: read` and `issues: write` only, a fixed title and
   the `--app github-actions` lookup, as now. It checks every site day X in {yesterday, and today once it is past
   `latest_send` 10:00} that has no note yet. It reads the run list and its jobs, and asks whether a `note` job
   ended `success` with `completed_at` on X by 10:00. If none did, it opens or comments on **"Daily update: no
   morning note"** at most once per day X. It also opens or comments on that issue when **no scheduled run was
   created in the last 26 h** ("the schedule went silent"). **Limit (fourth hit, `clock-alarm/silent-schedule-
   unwatched`):** a scheduled run counts itself, so only a *dispatched* run (the PC clock or a by-hand run) can
   report a silent schedule, and a **disabled workflow runs nothing at all** (dispatch included), so nothing inside
   this repository can see it. That needs an outside watcher: follow-up FX4 (gnosh-uptime alarms when the live
   `build-info.json` is older than 26 h). A run on X+1 catches a missed X, which closes
   `clock-alarm/very-late-backstop`.
7. **The PC clock stays, as an optional extra path that is on time** (`scripts/register-morning-clock.ps1`,
   unchanged). It is not required. It stays on through the 14-day measurement. After that Brian may remove it or
   keep it. **The claude.ai cloud task is retired** (paused or deleted). ADR 0014's "Invariant: the clock" (an
   unattended AI session holding `gn0sh`) and its residual leave with it.
8. **Measurement:** `scripts/clock-report.py` (standard library plus `gh api`, read-only). For each site day it
   prints each line's created time and lateness, whether it was armed, the route that sent, the `note` job's
   conclusion and completion time, on time (done by 06:55) or late, and how many runs collected. Results go to
   `docs/platform-facts.md`.

## Invariant I-note-day (restated at the fourth hit; family `clock/`)
Definitions, for a site date D (site time is `site_timezone`, wall clock):
- `cut(D)` is the cut **actually in force** for D: the end of `window(D)` as `sitegen/morning.py` computes it from
  the config of the commit that builds plan D. It is `morning_note.cutoff` for `D >= cutoff_from` (T) and the legacy
  07:00 for `D < T`. `window(D) = [cut(D-1) on D-1, cut(D) on D)`.
- `A(D)` is the **earliest instant at which any run that may send D can collect**: the instant the `arm` job of such
  a run opens for D (runs are serial, and records first fetched before cut(D) are stored before any armed run builds plan D, so the invariant holds without `update` needing `arm`).

For each site date D:
1. **Who may send.** Emails for note D are created only by a `note` job of a first-attempt run on a send route (a
   `schedule` run on `main`, or a `gn0sh`-dispatched and -triggered run with `send_note` and `collect`), whose `arm`
   job saw site date D and a site time in `[cut(D), ARM_UNTIL)`, with `MORNING_NOTE_SEND` exactly `true`, the gate's
   verified main, and the Deliver step seeing `ARM_DAY == today == plan date` and `now <= latest_send`.
2. **At most once.** At most one plan's editions for D are ever created (day claim, `sender/deliver.py` `_claim`).
3. **Nothing lost or doubled. `cut(D) <= A(D)` for every route.** Then every record first fetched at or after
   `A(D)` has a note day after D, so every plan D (all built at or after `A(D)`) holds the same records, and the
   first one sent loses none. The `arm` job enforces it by opening at `cut(D)` (equality).
4. **The past never moves.** A commit never changes `window(D)` for a day D whose plan may already have been built.
   For the switch this means **T is later than the site date of the merge** (a merge on day T or later would
   redefine `window(T)` after T's note went out under the legacy rule: records found T 00:00 to 07:00 would be in
   both T's and T+1's notes, and T's digest page would change). With part 3's guard, a merge on any day before T is
   safe; a merge on or after T needs T moved first.

It rests on: `first_fetched_at` never changing once written; runs being serial (the workflow-level `concurrency:
daily-update` group; only this workflow writes `records-data`); and the `arm` env and the plan's config coming from
the same commit (both are `github.sha`: the arm job reads its run's workflow file, and the note job checks out the
gate's commit, which equals `github.sha`).

Consumers (each relies on it; the fix tasks FX1 to FX5 change or test each):
| Consumer | Relies on | State at cc59aa8 | Fix |
|---|---|---|---|
| `arm` job (`daily-update.yml`): window, `day` output, env | 1, 3 | **broken**: fixed `ARM_FROM 00:00` ignores `cutoff_from`, so before T `cut(D) = 07:00 > A(D) = 00:00` | FX1: opens at `cut(D)` from pinned `CUTOFF`, `CUTOFF_FROM`, `LEGACY_CUTOFF` |
| `note` job `if` (both routes) | 1 | dispatch route lacks `run_attempt == '1'`; a re-run reuses a stale `arm` | FX1 |
| Deliver step bash re-check | 1, 2 | `arm.day` unused | FX1: `ARM_DAY == today == plan date`, attempt 1 on both routes |
| `sender/deliver.py` wrong-date, `latest_send`, `_claim`, `plan_digest` | 1, 2 | holds; exit-0 outcomes (F3) are an accepted gap, see "Review of PR #98" | none |
| `sender/plan.py` `today()`, `sender plan` (builds plan D from `window(D)` with the commit's config) | 3, 4 | holds | none; FX1's property test calls it |
| `sitegen/morning.py` `window()`, `note_day()`, `_cut()`, `LEGACY_CUTOFF`, `problems()` | 3, 4 | holds (T1) | none; source of truth the arm env is pinned to |
| `config/site.yml` `morning_note.cutoff`, `cutoff_from`, `site_timezone`, `sender.latest_send` | 3, 4 | `cutoff_from` 2026-12-02 | FX5: T > merge's site date, checked at merge |
| PC clock (`scripts/register-morning-clock.ps1`, 03:07 dispatch) | 1, 3 | before T it would send at 03:07 with a 07:00 cut while the new lines collect overnight: same loss | none in the script; FX1 makes its run skip before T; FX3 docs |
| `note-missed` job | 1 | 26 h claim overstated (decision 6) | FX3 docs; FX4 outside watcher |
| `scripts/clock-report.py` (armed, S1, S3) | 1, 2 | counts a same-plan "sent; emails created 0" as a double; S1 counts non-sends; derives armed from a fixed 00:00; crashes on bad JSON | FX2 |
| `tests/test_workflow_lock.py` (`test_arm_from_is_the_notes_cutoff` l.1708, arm and route tables), `tests/test_clock_report.py`, `tests/test_morning.py` | all | the pin test ignores `cutoff_from` | FX1, FX2 |
| Docs: `docs/ops/morning-note.md`, `docs/ops/morning-clock.md`, `docs/architecture/morning-note.md`, `main-protect-invariant.md`, `docs/platform-facts.md` | all | hard-coded Nov 29/30; 09:07 UTC; 13:07 "backstop"; 26 h claim | FX3 |
| Buttondown scheduled emails (created up to 7 h before 07:00) | 2 | holds | none |

## Questions the brief asked, answered
- **Is a schedule run on protected `main` as trustworthy as ADR 0014's `gn0sh` dispatch lock?** Yes, and its reach is
  narrower. A `gn0sh` dispatch is any `gn0sh` credential choosing any moment. A schedule run has no principal
  choosing anything: GitHub's clock, main's latest reviewed commit (gate-verified history), and no inputs. The ways to
  influence it: merge to main (full control already), change the default branch (fails the `github.ref` check),
  re-run (fails `run_attempt == 1` on both routes, and the Deliver step's `ARM_DAY` check), or disable the workflow
  (denial only; nothing in this repository can see it, so the outside watcher FX4 does). The
  `actor` field on a schedule run is not authentication, so the lock must never test it. Before ADR 0014 the schedule
  was the only send route (ADR 0004), and it was reviewed as such. The schedule route adds no new principal. It only
  adds *when*, inside the arm window.
- **Delays and drops.** Covered by four lines over 0 to 13.4 h, the late window (start 05:00 to 08:00: the note goes
  out 07:00 to 10:00), and the PC clock while it stays on. A line dropped on a day loses that line only.
- **A run before midnight site time:** `arm` says no. The run collects and deploys, and its records (with the new
  cutoff) fall in the next day's note, which is still unsent. No "missed" failure and no issue.
- **The one-waiting-slot queue:** a newer run replaces a pending one before it starts, so the replacement starts at
  the same moment and `arm` judges it the same way. Among send runs, a replacement never loses the day. Only a run
  that cannot send (an ordinary "Run workflow") can still take the slot. The manual-run rule stays, reworded:
  between 00:00 and 08:00 site time start only a `send_note` run, and never while one is queued.
- **Alarm semantics:** "no successful `note` job on day X by 10:00", and "no scheduled run in 26 h". It is checked on
  every run, including the next day's, so a very late or missing backstop no longer blinds it. Cancelled and
  replaced runs no longer matter.
- **DST:** `arm` and the cutoff use site wall-clock time (midnight always exists in Chicago; the change is at 02:00).
  The cron lines are UTC, and their coverage above is computed for the DST-safe band, so no edit at a DST change.
- **The "by 7 AM" promise on bad days:** if a send line arrives (or queues) to start by 05:00, the note goes at 07:00.
  If one starts 05:00 to 08:00, it goes late, between 07:00 and 10:00 (inside `latest_send`, the owner's "never late"
  bound). If none starts by 08:00 (GitHub later than 13.4 h on every line, or drops, and the PC clock off or missed),
  no note that day. It is never sent after 10:00 and never the next day. The records stay on the site, and the alarm
  opens. Honest promise: "by 7 AM most days, by 10 AM on a bad day, otherwise none, with an alarm".

## Risk of the pick (most serious)
**The measured lag may not hold.** 26 samples from two weeks of late November, from one repository. If GitHub
gets busier (lag over 13.4 h on every line) or drops more, A loses days. Without the PC clock nothing in A can make
GitHub on time. Mitigations: the late window, the 14-day measurement with a decision rule (Success signal), and
option B ready to go. Confidence that A meets 13 of 14 days on time without the PC: medium.

Other risks:
- **More collection.** Up to 5 scheduled collect runs a day plus the PC run, against 2 now. Each obeys robots.txt
  and the crawl delays, but the load on small government sites roughly triples. The report counts collecting runs
  a day. If that is too many, a follow-up lets a run that comes after the day's note already succeeded skip
  collection (it touches the update, push and deploy conditions, so it is out of scope here).
- **A schedule edit drops that day's pending runs** (Nov 26, inferred). So merge the T2 PR, and any later line
  change, after 10:00 site time, with the PC clock on.
- **The switch day and the merge day** (invariant part 4). The planned merge, Mon Nov 30 or Tue Dec 1 after 10:00 CT
  (after PR #108), with T = 2026-12-02 > the merge's site date (moved from 2026-11-30 when the merge slipped past
  Sun Nov 29). A day between the merge and T (Dec 1 after a Nov 30 merge) is a day before T: it gets its note only
  from a run that starts 07:00 to 08:00, as below. With the arm guard (decision 3), a
  merge on any earlier day is also safe: each day before T gets its note only from a run that starts 07:00 to
  08:00 (the PC clock's 03:07 run skips), otherwise none and the alarm opens. A merge on or after T 00:00 needs T
  moved to the merge day + 1 first (config and the `arm` env together; the pin test fails if only one moves).
- **What the note covers changes.** Records first found overnight move to the next day's note, so a record posted in
  the evening and found at 00:30 waits one more day. A reader gets "everything new yesterday". The change is
  reversible in config (`cutoff`). Assumption: acceptable to Brian (FYI, not an ask).
- **Retries are automatic but noisy.** A later line can finish a failed note. The `note-failed` issue may then be open
  for a day that did get its note; the runbook says to close it when the alarm stays quiet.

## Review of PR #98 (fourth hit, 2026-11-27): findings and decisions
| Finding (key) | Reviewer recommendation | Decision | Why | Task |
|---|---|---|---|---|
| CR1, SEC F1 `clock/cutoff-le-arm-from` (must-fix) | arm gets `CUTOFF_FROM`, pinned to config; `send=false` on the schedule route before T | **accept, widened**: the arm opens at `cut(D)` on **both** routes (before T `[07:00, 08:00)`), env `CUTOFF`, `CUTOFF_FROM`, `LEGACY_CUTOFF` pinned by a test; a property test checks `note_day(t) > D` at every armed instant | A schedule-only guard leaves the dispatch route (the PC at 03:07) sending with a 07:00 cut while the new lines collect overnight: the same loss. Opening at `cut(D)` is the invariant itself, keeps a 07:00 to 08:00 recovery, and makes an early merge safe | FX1 |
| CR4, SEC F2 `clock/arm-day-unused`, `security/arm-stale-on-rerun` | `ARM_DAY` to Deliver, checked against the plan and today; dispatch route `attempt == 1` | **accept** | A re-run reuses the first attempt's `arm` outputs; both locks are cheap and in bash | FX1 |
| CR2 `clock/report-s3-same-plan-sent` | count only `emails created N>0` as a send | **accept** | A second run on the same plan ends "sent; emails created 0" and is not a double | FX2 |
| CR nit 7 (S1 counts disabled, no-canary, wrong-date) | limit S1 to real outcomes | **accept**: S1 counts only "sent" with N>0 by 06:55; "no-send" days leave the count (nothing to send); disabled, no-canary and wrong-date count as not on time | The success signal must measure emails, not job colours | FX2 |
| SEC F6 `security/clock-report-robustness` | catch `ValueError`/`KeyError` in `main` | **accept** (also `TypeError`): one-line error naming the run id, exit 2 | A read-only report must fail with a message, not a trace | FX2 |
| CR3 `clock-alarm/silent-schedule-unwatched` | correct the "26 h catches a disabled workflow" claim; outside watcher as a follow-up | **accept** | True: a disabled workflow runs nothing, and a scheduled run counts itself. Corrected in decision 6 and "Is a schedule run as trustworthy" | FX3 (docs), FX4 (watcher, follow-up, not blocking) |
| SEC F3 `clock/alarm-green-not-sent` | decide whether deliver's exit-0 outcomes fail | **reject a code change; accepted gap**, recorded here | "wrong-date" becomes unreachable live (FX1's `ARM_DAY` lock exits 2 first). "claimed" by an earlier, different plan means a note *did* go out that day, so `note-missed` is right to count the day; after T it should never happen (benign cause: a record's text edited between runs), so `clock-report` S3 flags it as "possible lost records" (FX2). "disabled" and "no-canary" are deliberate pre-launch config states, not a clock fault, and S1 no longer counts them. Changing `sender/deliver.py` exit codes would also change `note-failed`, outside this PR | FX2 |
| SEC F4, F5 (informational: R-clock, queue replacement) | none | accepted residuals, unchanged | | none |
| CR nits 5, 6 (morning-note.md:404 says 09:07 UTC; 13:07 called a "backstop" though it can send) and the hard-coded Nov 29/30 | fix docs | **accept**: docs name `morning_note.cutoff_from` as the one place for T, with "currently 2026-11-30" | Dates written in prose drift when T moves | FX3 |

## Options considered (steelmanned)
- **B. External free cron calling `workflow_dispatch`** (Cloudflare Workers Cron Triggers, free plan). The strongest
  case is that it is on time to the minute, and the existing `gn0sh` route passes unchanged (a fine-grained PAT reports its owner
  as actor). It costs a new account (hard stop 4) and a new secret at a third party (hard stop 5). The token, with
  Actions read and write on this repository only, can dispatch, re-run, cancel and delete runs and logs (never
  push code or read secrets). It needs yearly renewal. The Worker must convert UTC to Chicago time itself. **What
  Brian would do (only if A fails its signal):** (1) create a free Cloudflare account, or say he has one; (2) create a
  fine-grained token at https://github.com/settings/personal-access-tokens/new: repository `gn0sh/clarksville-records`
  only, Actions: Read and write, expiry 1 year; (3) paste it once into the Worker's secret (the devops-engineer
  gives the exact clicks). The team writes the Worker code in the repository and a test.
- **Keep the PC clock as the primary.** No new parts, on time. But it fails Brian's requirement (PC power, sleep,
  sign-in, and Windows Update restarts at about 03:00). Kept as the optional extra path.
- **Keep the 07:00 cutoff and dedupe instead** (later runs that see a send run today do not send). Fewer changes to
  sitegen. But later runs still collect into today's window, so records are lost from the note silently, on most
  nights. Rejected: it breaks invariant part 3.
- **A third, tiny workflow that dispatches the daily run.** It keeps the daily run's routes as they are. But it needs `actions: write` in a
  workflow (the U-pages concern), a bot actor on the send route, and a third file under `.github/workflows/`
  (protect-main pins two). It costs more security for the same scheduler.
- **Another repository's cron, or an iPhone Shortcuts automation with a PAT.** The first uses the same scheduler and
  needs a secret. The second needs a new secret on a phone, with no measurement. Rejected.
- **Do nothing** (the PC clock only). Zero work, but a missed note on every PC-off night, and Brian has asked for this
  to be fixed.

## Success signal and how we measure it (first 14 site days after T (`cutoff_from`))
`scripts/clock-report.py` daily, summarized at day 14 by `data-analyst` into `docs/platform-facts.md`:
- **S1 (the promise):** on at least 13 of 14 days a `note` job succeeded and its deliver ran by 06:55 site time
  (emails at 07:00).
- **S2 (independent of the PC):** on at least 12 of 14 days an armed *schedule* run was created by 05:00 site time,
  whether or not the PC also ran.
- **S3 (safety, every day):** no day with emails from two plans (one "sent" deliver line a day; the others "claimed"
  or the same plan), no send after 10:00, no `note-failed` caused by `arm` or the route, the alarm fired exactly on
  the days with no successful note job, and no record lost or doubled across the T switch day (QA check).
- **Decision at day 14:** S2 at least 12, so A is the permanent clock and the PC clock is optional. S2 at 9 to 11,
  so keep the PC, re-tune the lines from the per-line lateness, and measure 14 more days. S2 at 8 or under, so
  recommend B to Brian as one decision card.

## Verification before the switch
- Truth tables in tests: routes (schedule attempt 1 and 2, the dispatch cases kept from ADR 0014, branch, verified
  false, dispatch attempt 2), `arm` at 23:59, 00:00, 04:59, 07:59, 08:00 and on both DST change days, and on T-1
  at 03:07, 06:59 and 07:00 (false, false, true) and T at 00:00 (true); the invariant as a property (every instant
  `arm` arms on day D has `note_day > D`, days T-3 to T+3); and the alarm (yesterday or today, once per day, a
  silent schedule).
- The cutoff transition: `sender plan --rehearse` for T-1, T and T+1 on a fixture whose records sit on each side of
  07:00 and 00:00. Every record must appear exactly once.
- Security review of the T2 PR (send path, CI), in session. Merge after 10:00 site time with the PC clock on.

## Amendment R (2026-11-30): one receipt per site day with several send runs
software-architect, branch `claude/permanent-clock-on-108` at cb4754c (PR #98 merged with PR #108). Design only, no
code. Tasks FX9 to FX13 in `docs/tasks/permanent-clock.md`. Problem family `receipt/`, proposed key
`receipt/multi-run-one-day`.

### Context
PR #108 added the daily receipt (`docs/postmortems/morning-note-misses.md`, fix 1): one SENT / NOTHING NEW / FAILED
line on the locked "Morning note receipt" issue, ending `@gn0sh`: Brian's one daily status. Its job `if` is the
dispatch route only (the PC clock's 03:07 `send_note` run), because #108 was built when that was the day's one send
run. With decisions 1, 3 and 4 above, a day has zero to five send-route runs, some armed and some not. Together the
two break the receipt three ways:
1. Before T the 03:07 dispatch is not armed, the note job is skipped, and the receipt says `FAILED ... note / not
   run` every day, for a run that was never meant to send.
2. From T, when a scheduled run sends first, a later dispatch ends `sent; emails created 0` (same plan, before
   07:00), `published` (same plan, after 07:00) or `claimed` (another plan, exit 3). The receipt calls all three
   FAILED on a day whose note went out.
3. A scheduled run that sends posts no receipt, and "no receipt by 07:15" contradicts the before-T arm window
   (07:00 to 08:00 start, so a note can go out at 09:30).

Requirements (the receipt's owning thread, relayed by the coordinator, 2026-11-30): (a) a missed day stays missed,
no catch-up send ever (Brian, Nov 29; postmortem fix 4); (b) every site day gets exactly one receipt, saying sent,
nothing new or failed, with no fourth kind, so an unarmed run posts nothing rather than "not armed"; (c) a later run
that finds the day already sent (`claimed`, `published`) never makes the day read FAILED and posts no second line.

### Decision
- **R1. Who posts a line about its own run.** The `receipt` job runs on every first-attempt run on `main`: `if:
  always() && github.ref == 'refs/heads/main' && github.run_attempt == '1'`, and `needs` gains `arm`. It posts a
  line about its own run only when the run is a **send-route, armed** run: the note job's route test (a `schedule`
  event, or a `workflow_dispatch` with `send_note` and `collect` exactly true and `gn0sh` as actor and triggering
  actor), re-checked in bash from env, with the arm job's `send` exactly `true` and its `day` a date. The day it
  reports is the arm job's `day` (D). Armed scheduled runs post, like the PC run. **Unarmed runs, non-send runs and
  re-runs post no line of their own** (requirement b). The route test serves honesty, not safety: the receipt
  sends nothing.
- **R2. Read before posting; one line per day.** The job first reads the receipt issue's lines: the body of the
  issue GitHub Actions opened, and comments by `github-actions[bot]` with `user.type == "Bot"` only (as the runbook
  already says only those count), read with the REST comments list and `since` = the day before yesterday. A line
  belongs to day X when its first line matches `^(SENT: [0-9]{1,6} email\(s\) for|SENT for|NOTHING NEW
  for|FAILED for) X([: ]|$)`. **If D already has a line, the job posts nothing** and logs "receipt for D already
  posted". Runs are serial (the workflow `concurrency` group) and only first attempts post, so two runs never race
  for one day. If the read fails, the job still posts its own line (a rare duplicate beats a silent day) and skips
  R5. The issue is found by `--app github-actions` and the exact title, **open or closed** (`--state all`, an open
  one first; the answer must be exactly `<number> OPEN|CLOSED`). A closed one is reopened, never replaced, so its
  lines still count; a failed reopen is a warning and the job still writes to it (code review at 7cb423c,
  `receipt/closed-issue-rereads-empty`). A lookup that fails is retried once; failing again, the job writes its own
  line to the step summary and fails the step (`::error::`), and never creates an issue
  (`receipt/lookup-failure-loses-own-line`).
- **R3. Classification: existing outcome codes only.** Unchanged: `SENT: n email(s) for D` (note `success`,
  status `sent`, n > 0) and `NOTHING NEW for D: no new records on your lists` (`no-send` with reason quiet,
  backfill or unselectable, or `none-due`). Two new wordings of SENT when D has no line yet (the earlier run's own
  receipt was lost): **`SENT for D: already sent by an earlier run`** when deliver reports `published` (exit 0), and
  **`SENT for D by an earlier run; this run stopped (claimed)`** when it reports `claimed` (exit 3; review at
  7cb423c, `receipt/claimed-reads-sent`). Everything else is FAILED, including `sent` with 0 emails when D has no
  line (it can also mean nobody was mailed: no audience, or every stamp changed). **A FAILED line names its cause
  in plain words when the cause is known** (the receipt owner's request, 2026-11-30): `FAILED for D: <cause>`, fixed
  text built from known states only: the tripwire held the deploy; `deploy is locked`; `sending is switched off
  (MORNING_NOTE_SEND)`; a switch that is not exactly `true`; or deliver's status word in fixed words with `(deliver:
  <status>, <n> emails created)`; R5's `no run sent or reported this day`. Otherwise `FAILED for D at <job> /
  <step>` (the step name from the jobs list, sanitized by `tr -cd`). Never provider or issue text. In the normal case
  a later run on a reported day never gets here: R2 stops it first. No new deliver status, exit code or sender
  change.
- **R4. FAILED waits while the day can still be sent.** A FAILED line is posted at once when (i) the site time is
  at or past `ARM_UNTIL` (08:00) on D, so no later run can arm for D (a run arms only if it starts before 08:00, and
  runs are serial), (ii) this run may have written to the provider: the note job ran (`result` is not
  `skipped`) and its new output `delivered` is not exactly `no`, or (iii) D is before T: R5 never checks those
  days, so a deferred FAILED there would be lost if no later armed run came (security review at 7cb423c,
  `receipt/deferred-lost-before-T`). The cost of (iii): before T, a later armed run that sends D finds that FAILED
  and adds no SENT line (the run link shows it); before T only runs started 07:00 to 08:00 are armed. The existing "Record the note's outcome" step
  (`if: always()`) sets `delivered=yes` when `$RUNNER_TEMP/deliver.log` exists (the Deliver step's `tee` creates it
  only after the bash locks pass, so `yes` means deliver started with the key), else `no`; a job that died before
  that step leaves it empty, which counts as "may have written". Otherwise (a failure before deliver started, and
  before 08:00: gate, update, push or deploy failed, the tripwire held, the stale check or the plan download
  failed) the line is **deferred**: the job logs `FAILED for D at ...: not posted yet; a later armed run may still
  send D before 08:00` and posts nothing. A later armed run then posts SENT, NOTHING NEW or its own FAILED; if none
  comes, R5 posts FAILED. A run that created some emails and then failed posts FAILED at once (honest about a
  partial day); a later run that finishes the day finds that line and adds none.
- **R5. The closing check: a silent day becomes FAILED.** After its own line (or none), every first-attempt run
  on `main`, armed or not, on any route, checks each day X in {yesterday, and today once the site time is past
  `ARM_UNTIL`} with `X >= CUTOFF_FROM` (T). A day with no line gets `FAILED for X: no run sent or reported this
  day`, one comment per day. Serial runs and the R2 read keep it to once. Days before T are
  never checked (the issue has no history to compare yet, and T is already pinned later than the merge's site
  date, invariant part 4), so no new date constant is needed.
- **R6. Deadline.** The receipt job waits on every job of its run, `tests` included, so an armed run's own line
  lands about 5 minutes after the slowest of them ends. A run takes about 90 minutes, so a run that started before
  08:00 normally posts by about 09:30. The real bound is later (code review at 7cb423c,
  `receipt/deadline-ignores-tests-job`): deliver refuses after `latest_send` 10:00, so the note path of a run ends by
  about 10:15, but `tests` (it needs only `gate`) has a 180-minute budget, so a run that started at 07:59 and whose
  test suite hangs posts at about **11:20** (07:59 + gate 14 + tests 180 + receipt 5 minutes; a hung `update`, 355
  minutes, is later still, but then the note itself fails). From T on the owner's rule stays: **no receipt by 10:30
  site time means something is broken.** A day reaches 10:30 with no line only when no armed run settled it (every
  armed run absent, late or failing before deliver before 08:00, deferred by R4) or the settling run's tests ran
  over two hours (normally about 12 minutes); both are faults, and in the second the line still comes by about
  11:20 and may read SENT. On most days after T the line comes before 07:00 (the first armed run starts by 05:00).
  Before T (the day or days between the merge and T): a line only from a run that started 07:00 to 08:00, normally
  by about 09:30 and at the latest about 11:20, and none is expected when no such run started; R5 does not cover
  those days, so a FAILED there is posted at once (R4 (iii)). The runbook's "07:15" rule goes.
- **R7. No catch-up; the receipt never drives a send.** Nothing on the send path reads the receipt issue. A day is
  sent only by its own armed runs (start in `[cut(D), 08:00)`, deliver by `latest_send` 10:00, the `ARM_DAY ==
  today == plan date` lock), never on a later day. Assumption (recorded, not asked): a later armed run of the
  **same** site day that finishes a note an earlier run of that day failed (decision 1's retry) is not a catch-up;
  requirement (a) forbids sending a day after its window, which ADR 0015 already never does.

Kept as they are: the lock and unlock-once guard (`receipt/spoofable-public-thread`, `receipt/unlock-left-open`),
the `--app github-actions` lookup, the fixed template and pattern-checked values, env-only inputs, `actions: read`
and `issues: write` only, no checkout, no repository code, `@gn0sh` on every line posted. `note-failed` and
`note-missed` are unchanged: they stay the team's channels (issues); the receipt is Brian's.

### Invariant I-receipt (new; family `receipt/`)
For each site day D:
1. **At most one.** The receipt issue holds at most one bot line for D (R2; serial runs; first attempts only).
2. **Exactly one from T on.** For D >= T, D has a line once any first-attempt run on `main` has ended after 08:00
   on D (R4 (i) or R5). Before that it may be missing only while D can still be sent; silence at 10:30 is itself
   the alarm (a dead clock, a failed receipt job).
3. **Honest.** SENT only when emails of D were created (by this run, n > 0, or by an earlier run: `published`,
   `claimed`); NOTHING NEW only when a note job for D succeeded with `no-send` (quiet, backfill, unselectable) or
   `none-due`; otherwise FAILED. A day where a run created some emails and then failed reads FAILED.
4. **Final.** A line is posted only when D's outcome can no longer change: SENT and NOTHING NEW are final (the day
   claim and I-note-day part 3 make every later run of D build the same plan and end `sent` 0, `published` or the
   same NOTHING NEW); FAILED only when no later run can arm for D or this run may have written.
5. **Only armed send runs speak for themselves, and the receipt never sends.** Unarmed runs, non-send runs and
   re-runs post no line of their own (R5 speaks only for a day with none). Nothing on the send path reads the
   receipt (no catch-up, R7).

It rests on: serial runs (workflow `concurrency`), the arm window (no run arms for D after 08:00 on D), the day
claim (`sender/deliver.py` `_claim`), only `github-actions[bot]` lines counting (the lock and the bot filter), and
`SITE_TZ`, `ARM_UNTIL` and `CUTOFF_FROM` in the receipt env equal to the `arm` env (pinned by a test).

Consumers:
| Consumer | Relies on | Change | Task |
|---|---|---|---|
| `receipt` job: `if`, `needs` (+`arm`), env (+ the arm's `send` and `day`, `ARM_UNTIL`, `CUTOFF_FROM`, the note's `delivered`, the route inputs and actors), its one step | 1-5 | R1 to R5; the lock block unchanged | FX9 |
| `note` job "Record the note's outcome" step and `outputs` (+`delivered`: `yes` or `no`) | 3, 4 | one fixed word from a file test; nothing else changes in the job that holds the key | FX9 |
| `arm` job outputs `send`, `day` | 1, 2, 4 | none (now read by the receipt too) | FX9 (pin test) |
| `sender/deliver.py` statuses `sent` (n), `none-due`, `no-send`, `published` (0), `claimed` (3) and the rest | 3, 4 | none; its docstring "`sent` with 0 emails stays a failure on the receipt" still holds (when D has no line) | none |
| `note-failed`, `note-missed` | 2 (team backstop) | none | none |
| Workflow header (`receipt` line, l.43) and the receipt job comment (l.2185-2206) | all | "every armed send run; one line per day; closing check" | FX9 |
| `tests/test_note_receipt.py` (`RECEIPT_IF`, needs, least privilege, `_receipt` stub, `CASES`), `tests/test_workflow_lock.py` (env pins) | all | new cases and a day simulator | FX9 |
| `docs/ops/morning-note.md` l.65-76 (receipt), "The clock", "When the note job fails" (close `note-failed` once the day's receipt reads SENT or NOTHING NEW) | 2, 3, 5 | rewrite those lines | FX10 |
| `docs/ops/morning-clock.md` (the PC run posts nothing before T, and nothing on a day already reported) | 1, 5 | a few lines | FX10 |
| `docs/architecture/morning-note.md` l.774-779 (receipt bullets) | 3 | the "already sent" line, R2 | FX10 |
| `scripts/clock-report.py` | none | none required; FX13 adds a "partial day" flag (QA's earlier follow-up) | FX13 |

### Consequences
- From T on, Brian gets one line a day from whichever armed run settled the day, usually before 07:00. The PC run
  adds nothing when a scheduled run already reported the day, and before T posts nothing.
- An early failure followed by a successful later line reads SENT, not FAILED then SENT. The early run's
  `note-failed` issue stays open for the team until the day's receipt reads SENT or NOTHING NEW.
- A partial day (some emails, then a failure) reads FAILED even if a later run finished it before 07:00. Accepted:
  it over-reports, never under-reports, and the run link shows the rest.
- When every armed run of a day failed before deliver and before 08:00, the FAILED line comes from the next run
  after 08:00 (often the afternoon, given the measured lateness). Silence at 10:30 is the alarm meanwhile.
- The day(s) between the merge and T (Dec 1 for a Nov 30 merge): a line only if a run started 07:00 to 08:00 (the
  PC's 03:07 run is not armed). Otherwise no note and no receipt that day, as decision 3 already says for the
  note. The manager may start one by-hand `send_note` run between 07:00 and 07:45 that day under the runbook's
  recovery rule (team decision, not an ask to Brian).
- About 30 more lines of bash in the receipt job (postmortem finding 7: complexity). No new job, deliver status,
  date constant or permission.

### Alternatives considered
- **Receipts from the PC dispatch only, with new wording for unarmed and already-sent runs** (smallest diff). Fails
  requirement (b) on every PC-off day, and before T needs a fourth "not armed" kind.
- **Post every FAILED at once and a correcting SENT later.** Simplest code, but two lines on a retried day
  (requirement b).
- **A FAILED receipt closes the day (later runs do not send).** Exactly one line with no deferral, but it couples
  the send path to a public issue and turns one transient failure into a lost day. Rejected (R7).
- **Post the late FAILED from `note-missed`.** It already finds days without a successful note, but two jobs
  writing the receipt issue would duplicate the lock guard. Rejected; R5 lives in the receipt job.
- **A deliver status for "published but incomplete".** Needs a subscriber read after `send_at`, which
  `security/stamp-cleared-after-publish` avoids on purpose. Rejected; R4 (ii) covers the partial day.

### Risks
- **Most serious: the R2 read is all that stands between two runs and a duplicate line.** A GitHub lag on the
  comments list, or a bot comment edited later (`since` filters on update time), could hide a line. Mitigation:
  the REST list (not search), serial runs, and a duplicate is visible, not silent. Judgment call, high confidence.
- `ARM_UNTIL` and `CUTOFF_FROM` copied into the receipt env could drift from the arm job's: pinned by a test.
- A receipt job that fails twice leaves the day to R5, which then says FAILED for a day that may have been sent.
  The run link shows it; accepted.
- **Accepted (security review at 7cb423c, L1, `receipt/branch-workflow-forgery`):** R2 counts any
  `github-actions[bot]` comment without checking which workflow run wrote it, so someone with write access could
  push a branch workflow with `issues: write` that posts "SENT for D". Write access is trusted here, as in the
  records-data incident rule in `docs/ops/morning-note.md`; a forged line is visible on the issue, and its run link
  names the branch workflow. Not fixed: resolving each line's run link to `daily-update.yml` on `main` would add an
  API read per line for a risk that already needs a trusted person.
- **Accepted (code review at 7cb423c, nit 4, `receipt/claimed-by-draft-reads-sent`):** deliver's `claimed` also
  counts drafts of an earlier plan (`sender/deliver.py` `_claim`), so a day whose earlier run's line was lost
  **and** whose emails were taken back to drafts would read SENT. It needs two failures at once; the run link and
  the "morning note failed" issue (exit 3) show the rest.
