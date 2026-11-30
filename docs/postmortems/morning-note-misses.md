# Postmortem: morning note misses, Nov 23 to 29, 2026

Independent audit (thread "Make Daylight morning note reliable", manager on Opus). A second, independent review
by Fable is in `docs/reviews/note-reliability-fable-review.md`. The two reached the same main findings separately.
Evidence: the daily-update.yml run list, job logs, records-data manifests at 63b9d03, and a replay of the real
build, plan and dry-run deliver for Nov 25, 26 and 29 on that data.

## What actually happened, day by day
`MORNING_NOTE_SEND` has been true since Nov 23. The note window was [D-1 07:00, D 07:00) CT.

| Day | Was there news? (replayed) | What the chain did | Did anyone hear? |
|---|---|---|---|
| Nov 23-24 | No (no new documents) | Send route was GitHub's schedule, which ran 6.6 to 12 h late, after the 10:00 cutoff | No |
| Nov 25 | No: only an Executive Session agenda with no list entries ("quiet") | Scheduled run at 3 PM CT, note job: no-send | No |
| **Nov 26** | **Yes: 1 entry, City Council Dec 1 executive session agenda (seats list)** | **Lost.** The 03:07 dispatch ran before PR #94 (the `send_note` route) merged, and changing the cron dropped that day's scheduled run | **No** |
| Nov 27 | No | Cloud AI clock refused by a safety check; no run | Issue #99 at 3:55 PM CT, on GitHub only |
| Nov 28 | No | PC clock fired; 1 of 9,067 tests failed (glob order, fixed in PR #100); note job **skipped**, so `note-failed` never fired | 15th comment on issue #5, GitHub only |
| Nov 29 | No | Everything worked. Plan "quiet", 0 emails | No (and nothing said "nothing new") |

So in seven days there was exactly one news morning, and it was lost. The other six looked like failures but
three of them would have sent nothing even if every part had worked. The production sender has still never made a
live call to Buttondown.

## The chain (main 772552d)
PC task "Daylight morning clock" 03:07 CT -> `gh workflow run ... send_note=true` -> gate -> **update** (one serial
job, 85-118 min: install, restore store, collect 12-15 min, build, site checks, plan, browsers, **full test suite
60-90 min**, tripwire, uploads) -> push -> deploy -> note (re-stage sender, dry run, deliver: emails at
max(07:00, now+5 min), refused after 10:00, never the next day). Alerts: fixed-title GitHub issues only.
On Nov 29 the plan was ready 21 minutes in; the note then waited 63 minutes for tests.

## Common causes, ranked
1. **The note is the last link of a long all-must-pass chain, with no catch-up.** Tests, push and deploy all gate
   it, and a missed day is gone for good. About 1 run in 4 of the last 30 failed somewhere (8 failed, 1 cancelled).
2. **Silent outcomes.** A note skipped because something upstream failed raises nothing. Quiet days, failures and a
   dead clock all look the same to Brian: no email. Every alarm is a GitHub issue, which he does not read.
3. **Tests first run at 3 AM on the runner.** There is no pull-request CI, so a test that passes locally (Nov 28's
   glob order) first fails on the morning run, and that stops the note.
4. **The trigger was redesigned three times in four days** (schedule -> cloud task -> PC), each version first tried
   live on a real morning. Each change opened a new failure (dropped schedule run, safety refusal).
5. **Verified by reading, not by running.** No fix was rehearsed on real data before it went live. PR #94 merged
   with no end-to-end run; PR #100 fixed one test while 9,000 still gate the note.
6. **Steps sent to Brian unverified.** The same habit as cause 5, aimed at Brian: steps, menus and settings handed to
   him without first running them or checking they exist. That sends him on wild goose chases. Rule (Brian, Nov 29):
   prove every step yourself before it reaches him (run scripts on his PC up to the part only he can do, check that
   each menu or setting really exists). If a step can't be verified, say so, and send one ask that works.
7. **Complexity.** daily-update.yml is 1,955 lines (2,100+ with PR #98), and the `clock/` family has had four hits.
   Each fix added locks, and the locks became new failure points.
8. **Possible hidden collector gaps.** Issue #70 (RPC step failed) has 6 comments, and RPC's newest first fetch is
   Nov 18. A collector that fails can show up as a green "nothing new". Judgment call, medium confidence.

## The fix (in order)
1. **Daily receipt to Brian** (every armed run, `if: always()`): SENT (n emails) / NOTHING NEW (and the date of the
   last new record) / FAILED at <step>: <first error line>. Rule for Brian: no receipt by 7:15 AM means broken,
   which also covers a dead clock. No AI and no record text in it.
2. **Take the tests off the note's path.** The full suite moves to its own parallel job that opens an issue but
   does not stop the note. The note keeps every content check that guards the email (site checks, plan checks,
   deliver's body and subject checks). A morning run drops to about 25 minutes.
3. **A real end-to-end rehearsal** (`scripts/note-replay.py`): build, plan and deliver against the fake provider
   for each of the last N days on real records-data. Required in the preflight of every PR touching the note path.
   Plus one live canary send to Brian before the next news day, so the first live Buttondown call isn't unattended.
4. **No catch-up** (Brian, Nov 29 3:48 PM CT: "No, skip it as now"). A missed day stays missed; the receipt says
   it failed and why.
5. **Freeze the trigger.** Keep the PC clock until 1-3 are in, then merge PR #98 (moving its `cutoff_from`), and
   make no more clock changes for 14 days except bug fixes.
