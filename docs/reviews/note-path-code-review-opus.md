# Code review: morning-note path, gn0sh/clarksville-records @ 772552d (origin/main)

Reviewer: code-reviewer (read-only). Worktree: /tmp/claude-0/review-opus. Proof files: /tmp/claude-0/review-opus-tests/.
Known and not re-reported: Nov 26 loss; Nov 28 note skipped because update failed, note-failed silent (family
`note-job/skip-silent`; deploy held by the tripwire, or push failing, skips the note the same silent way: same family).

## What I ran
- Site build for 2026-11-26 (pages target, ~3 min): exit 0; morning/2026-11-26.json has 1 entry
  (city/meeting/2026-12-01-executive/agenda, seats list, seat_body ward); 11-20..11-25 are quiet.
- `python -m sender plan --rehearse --site /tmp/x --out /tmp/p --date 2026-11-26`: send true (ok), 1 edition,
  2112 shapes. `python -m sender deliver --plan ... --config config/site.yml` (no --live): dry run, exit 0.
- Sender/morning/clock/fetch-data tests: 1782 passed, 2 skipped (190 s). `ruff check sender sitegen/morning*.py`: clean.
- My tests against the repo's own fake provider: tests/test_zz_review_deliver.py copied from
  /tmp/claude-0/review-opus-tests/test_review_deliver.py (3 passed; output quoted below).
- The note job's "Deliver the morning note" bash, extracted from the YAML with only the digest check and the
  python call stubbed: /tmp/claude-0/review-opus-tests/deliver_step.sh.
- Buttondown's public OpenAPI (raw.githubusercontent.com/buttondown/openapi) and docs enums.json
  (buttondown/docs lib/openapi/enums.json), copies in /tmp/claude-0/review-opus-tests/dl/. api.buttondown.com is
  blocked by the session proxy, so nothing was sent to it.
- pwsh is not installed and Linux has no ScheduledTasks module, so the .ps1 findings are read, not run.

## Most serious problem
**F1. A recovery run after a partial send exits 0 "claimed" and never sends the rest of the day (must-fix).**
`sender/deliver.py:544-566` (`_claim`) and `:665-666`: any email of the day whose `note_sha256` or `note_plan`
differs from this plan ends the run at `end(0, "claimed")`. The note job runs only with `collect == true`
(`.github/workflows/daily-update.yml:1683`), so every recovery run (runbook docs/ops/morning-note.md:632-636)
collects and rebuilds the note again. `common.note_digest` (sender/common.py:202-209) hashes the whole note except
coming_up: every entry's href (a meeting page's part number can move, sitegen/morning.py:819), watch link, counts
and data_as_of, plus every new record first fetched before 07:00. One byte of change gives a different digest, and
then the editions run 1 never created are never sent. The run is green, so note-failed does not fire. The runbook
says "The day claim means a note that already went out is never sent twice", which implies the rest gets sent. It
doesn't.
Proof (fake provider, test `test_partial_send_then_recovery_with_a_changed_note_is_green_and_sends_nothing`):
```
morning note 2026-11-11: failed (the provider call failed at: email create); emails created 1; recipients in total 1
morning note 2026-11-11: claimed (the day belongs to an earlier, different plan); emails created 0; recipients in total 0
```
code 0; 1 of 3 editions created. Fix: make "claimed" exit non-zero (a person reads it; it should only happen on a
recovery run). Also compute the claim's identity from what decides who gets what (edition keys = entry ids and
headings, plus signatures), not from the whole note, so a rebuild that only moved an href can still finish the day.
Add this case as a test.

## Other findings
**F2 should-fix. A mis-cased `MORNING_NOTE_SEND` gives a green dry run every day.** `daily-update.yml:1684` (`if:`
`vars.MORNING_NOTE_SEND == 'true'`, where an expression's == ignores case, as the file's own line 1651 says) and
`:1849` (bash `= "true"`, exact). With the variable set to `True`, the job runs, `--live` is left out, deliver
prints its dry run and exits 0. clock-missed (`:1938`) also exits "nothing checked". Proof (deliver_step.sh):
`true` -> `deliver --plan /p --config /x/site.yml --live`, exit 0; `True` and `TRUE` -> no `--live`, exit 0.
Fix: as the deploy job does (`:1653-1656`), fail the step when the variable is not exactly `true`
(`[ "$MORNING_NOTE_SEND" = true ] || { echo ::error::...; exit 2; }`).

**F3 should-fix. An edition taken back to a draft counts as sent on the re-run.** `deliver.py:563-565` adds an
email's edition to `done` whatever its status. After an echo mismatch (`:649-660`, which is right to take the email
back), that draft still carries the claim metadata, so the re-run skips the edition and ends 0 "sent". On a
1-edition day (Nov 26's shape) that is "sent; emails created 0", exit 0. Proof
(`test_echo_mismatch_then_rerun_reports_sent_with_nothing_sent`): run 1 `failed (... email check (the email was
taken back to a draft))`, code 1; run 2 `sent; emails created 2`, code 0, with 1 draft and 2 scheduled: the first
edition's readers get nothing. Likelihood: the OpenAPI `Filter`/`FilterGroup` response shape matches what is sent,
so the chance is low, but the echo check has never run against a live create (archival_mode and metadata echo are
unverified, platform-facts:315). Fix: count only `status in {"scheduled","sent","about_to_send","in_flight"}` as
done, and make a run that finds a draft carrying our claim exit non-zero.

**F4 should-fix (unverified; first busy day). Editions share subjects; Buttondown has an `email_duplicate` error.**
The fixture busy day plans 191 editions with only 39 distinct subjects (up to 12 editions with
"2 zoning items and 2 budget items: your Clarksville morning note"). The topics subject has no date, so it also
repeats across days. Buttondown's `EmailCreationErrorCode` lists `email_duplicate`, "An email with the same
identifiers already exists" (docs enums.json). The slug is made from the subject unless one is given. The probe
only ever created emails with different subjects. If slugs collide, the 2nd create fails, and recovery (F1 aside)
hits the same wall. Fix: send a unique `slug` per edition (e.g. `note-<day>-<key>`; `EmailInput.slug` allows
`[a-zA-Z0-9_-]{1,100}`), adding `slug` to `buttondown._EMAIL_FIELDS`, or verify two same-subject creates once.

**F5 low. The brief's DST date is wrong, and the window logic holds.** US DST starts 2027-03-14 (and started
2026-03-08), not 2027-03-08. `morning.window`: 2027-03-14 is 23.0 h, 2027-11-07 is 25.0 h; 06:59:59 maps to that
day's note and 07:00:00 to the next (run output in the report). `deliver.at()` and `plan._at` use ZoneInfo and
compare instants, so they are fine.

**F6 low. A record fetched between the clock run's collect and 07:00 is never mailed.** It falls in note D's window
(`morning.py:423-429`) after D's plan was made. Only a manual run, or a backstop cron more than about 14 h late
(the most measured so far is 12.1 h, and GitHub documents no bound), could fetch in that slot. Fix if wanted: have
the note's plan cut off at the plan's own collect time, or document the slot.

**F7 low. The run-time budget assumes zero latency.** `docs/architecture/morning-note.md:715-718` counts
(2+400+2x1000) x 0.2 s = 8 min. Real requests take 0.2 s pacing plus round-trip time, so at the caps this is
likely more than the 15-minute job timeout (`daily-update.yml:1687`). Harmless while the free plan caps
subscribers at 100.

**F8 low (read, not run). PC clock, `scripts/register-morning-clock.ps1`:**
- `:79` LogonType Interactive: the task never runs after an overnight reboot (Windows Update) until Brian signs in.
- `:76` `-WakeToRun` needs "Allow wake timers" in the power plan (often off on Modern Standby laptops), so "wakes
  the PC" (`:17`) is not guaranteed. The script could print the power setting in `-Check`.
- `:57-58` checks the zone Id but not "adjust for daylight saving automatically" (a CST-all-year PC fires at
  04:07 CDT: still in time).
- gh path: `Get-Command gh` gives the full path, and a WinGet/scoop shim is fine.
- PS 5.1: native stderr under `ErrorActionPreference Stop` is not redirected, so it is safe.
The cloud clock is primary, so all of these are low.

**F9 low. The same family as F1-F3: exit 0 with nothing sent.** `wrong-date` (`deliver.py:626-627`) is exit 0; a
"Re-run failed jobs" of yesterday's note job (plan retention 2 days, `:1433`) passes the sender/config sameness
check when nothing changed and ends green. The runbook forbids it; a non-zero exit would make it visible.

Checked and holds: plan/deliver subject and body re-checks, stamp HMAC and stray logic, idempotency keys (a create
that timed out after storing is found by the claim, never sent twice), the latest_send/publish margin
(max(07:00, now+5 min), refused past 10:00 with exit 2), the canary split and mask, the settings reader's parity,
the plan-file validation, the staged-sender digest, the clock-missed time math (`date -u -d 'TZ="America/Chicago"
2027-03-14 00:00'` = 06:00Z), fetch-data.sh/.ps1 (refusals, swap, count check; I ran the .sh), and subscriber
tags (read_tags, one-seat rule, MAX_LIST_VALUES; the API returns tags as names per OpenAPI `Subscriber.tags`).
The probe .ps1/.cmd is a one-time tool that already ran; I skimmed it and found nothing in the live path.

## Verdict
REQUEST CHANGES: F1 (must-fix) before relying on manual recovery; F2-F4 should-fix before or at the first busy
live day.
