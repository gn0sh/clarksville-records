# Daylight Digest switch-on: Brian's steps (release task R1)

What this does: turns on the national pages (`/digest/`) on https://daylight.gnoshcodes.com, ADR 0013 and
`docs/tasks/daylight-national.md` R1. Step 4 is a production deploy (hard stop 1): only Brian's typed OK in the thread
starts it. Every step runs on Brian's Windows PC, in PowerShell, in the `clarksville-records` folder, signed in to gh
as gn0sh. The cloud session can't write rulesets (`docs/ops/u3-positive-control.md`, "U3-0 = no").

## Before you start (the manager checks these, not Brian)
- The prep PR (branch `claude/digest-switch-on-prep`: `scripts/national-data-setup.ps1`, its ruleset file and this
  runbook) is merged, so step 1 runs reviewed code from `main`.
- The switch-on PR (branch `claude/digest-switch-on`) is open, reviewed (code review, security review, QA), and its
  body shows `REQUIRE_BROWSER=1 python -m pytest -q tests/test_national_browser.py tests/test_national_pages.py
  tests/test_national_isolation.py` passing plus the full preflight (`docs/ops/preflight.md`). The full suite must
  pass with the switch on, or the daily run's Tests step holds every Clarksville deploy: the prep PR makes the
  Clarksville tests digest-aware and fixes the two product gaps they found (a full-pages link only to a page the
  build wrote; the Menu group on the 404 page too), so it merges first. Browser prerequisite
  (`docs/reviews/browser-test-gate-b2d55c7.md`): the daily run installs the pinned Chromium (PR #89), so a switch-on
  build fails closed without it.
- Brian's approval of the Digest copy is recorded (PR #89 "switch-on prerequisite"), and R1's gates Q1, Q2 and S1
  (`docs/tasks/daylight-national.md`) are done or waived in the thread.
- Steps 4 and 5 run only between 14:00 and 03:30 UTC (8:00 AM to 9:30 PM CT), outside the morning note's arm
  window (00:00 to 08:00 CT from Dec 2 2026, ADR 0015 decision 3; config/site.yml `morning_note`), so the first
  build with the switch on is never a send run's.
- After the prep PR merges, `main` is merged into the switch-on branch (keep `main`'s copy of this runbook: both
  branches add it, so GitHub can't squash-merge the PR until then) and that new head gets a delta review. Step 4
  uses that head's sha.
- The reviewed rollback diff (`git diff 129b1f9690dbbd62bb4987d26f8926122059f194
  6ebb87f7d5b46b2bd334cbe7346ac7c0d5a37527`) has a code review and a security review committed under
  `docs/reviews/`. The manager has their paths ready for step 4a.
- The rollback branch can't be cut ahead of the switch-on: `scripts/merge-reviewed.ps1` squash-merges, so a branch
  cut before step 4 no longer shares history with `main` afterwards. The team re-cuts it right after step 4
  (step 4a) and runs three checks against the reviewed diff. Once the manager has posted that re-cut in the thread,
  a rollback is a merge and a rebuild, with no new review in the middle of an incident. Until that post, the team
  does the same re-cut and checks then.

## Rollback invariant (read before changing any step)
The switch-off PR Brian merges changes, against the `main` it merges into, exactly what the reviewed rollback diff
changes (`config/site.yml` and `tests/test_national_pages.py`, nothing else), and its head is that diff applied to
the switch-on squash. It is cut and checked before any run can deploy the switch-on, or the thread says plainly
that it isn't.

Every place that must keep it true:
- "Before you start": the switch-on head, the committed reviews of the rollback diff, why the re-cut waits.
- Step 4: the manager on hand at the merge (no time window since ADR 0015) and what Brian agrees to.
- Step 4a: the re-cut (`git cherry-pick`, never `git revert`), checks a to c, the posted record.
- Step 5: right after step 4, outside the arm window, without waiting for the 4a post.
- Rollback: the reports Brian passes, and a rebase when `main` moves.
- `scripts/merge-reviewed.ps1`: squash-merges (no shared history afterwards), refuses unless the PR's head is the
  sha given, needs at least one report, and deletes the head branch.
- The deploy clocks: the daily-update schedule (five lines since ADR 0015, each created 5 to 12 h late) and the
  morning clock (09:07 UTC). Any of them deploys whatever `main` holds.
- The pin branch `claude/project-thread-ko748d` at `6ebb87f7d5b46b2bd334cbe7346ac7c0d5a37527`: it keeps the three
  reference commits (129b1f96, 3c33e7f6, 6ebb87f7) reachable after `merge-reviewed.ps1` deletes the switch-on branch.
  Never move or delete it before the Digest is retired.
- Tests: none pin this runbook's text (`grep -rln digest-switch-on.md tests/` finds only a docstring in
  `tests/test_national_data_setup.py`).

## 0. Brian's one settings check (about 30 seconds)
Open https://github.com/gn0sh/clarksville-records/settings/actions and scroll to **Workflow permissions**.
- Success: **Read repository contents and packages permissions** is selected (the default token is read-only;
  `docs/ops/u3-positive-control.md`, "Accepted: F5"). Change nothing.
- If **Read and write permissions** is selected: stop and say so in the thread. Don't change it yourself here.

## 1. Create `national-data` and its ruleset (about 1 minute)
First the read-only seed check (it writes nothing on GitHub):
```
git checkout main
git pull --ff-only
powershell -NoProfile -File scripts\national-data-setup.ps1 -Seed
```
- Success: the last line starts `OK: the seed is commit 3eba78a54bd4ab88fbbe49affa9992dcaadc38d7`. Anything else:
  stop and paste the output in the thread.

Then the setup:
```
powershell -NoProfile -File scripts\national-data-setup.ps1
```
It refuses unless gh is signed in as gn0sh and `scripts\national-data-ruleset.json` is `main`'s copy. It builds the
seed from git alone, checks it against the pin in `main`'s `national-update.yml`, creates the ruleset
"national-data: no deletion or force push" (no bypass), then pushes the seed as the new branch `national-data`.
- Success: the last line starts `OK: national-data is ready for the national update:
  3eba78a54bd4ab88fbbe49affa9992dcaadc38d7, the pinned seed`, and the exit code is 0.
- `REFUSED: ...`: nothing on GitHub changed. Paste the output in the thread.
- `STOPPED` or `NOT OK` with exit 2: something changed (the last lines say what). Run the same command again; it
  writes only what is missing. If it repeats, paste the output.
- Re-check any time, read-only: `powershell -NoProfile -File scripts\national-data-setup.ps1 -Check`.

## 2. Dispatch the first national update (about 3 minutes)
```
(Get-Date).ToUniversalTime().ToString('u')
gh workflow run national-update.yml --repo gn0sh/clarksville-records --ref main
gh run list --repo gn0sh/clarksville-records --workflow national-update.yml --event workflow_dispatch --user gn0sh --limit 3 --json databaseId,createdAt,status --jq '.[] | [.databaseId, .createdAt, .status] | @tsv'
```
The first line prints the time now (UTC). Pick the run whose `createdAt` is after that time; an older line is an
earlier run, never this one. If no line is newer yet, wait 10 seconds and run the `gh run list` line again. Then:
```
gh run watch <that run's id> --repo gn0sh/clarksville-records
```
Brian dispatches it himself: the collect job runs only for a dispatch by gn0sh (or the schedule).
- Success: jobs gate, collect and push are green and report is skipped. The gate's log says `national-data
  3eba78a54bd4ab88fbbe49affa9992dcaadc38d7 is the seed (no parents; listing sha256 daf2f7c6...)`. The push job's log
  says `No national data changes.`: the directory has no covered Legistar entry yet, so the run sends no request and
  writes exactly the seed. No "National update needs a look" issue opens.
- Any red job, or that issue: paste the run link in the thread. National collection stops, but Clarksville is not
  affected.

## 3. Check
```
powershell -NoProfile -File scripts\national-data-setup.ps1 -Check
```
- Success: the last line starts `OK: national-data is ready for the national update:` (still the seed after step 2).
- Later, once national-data has commits on the seed, `-Check` is OK only if it can show what the gate checks: the
  head's listing attested by `national-update.yml` on `main`, from a commit on `main`'s first-parent line. Otherwise
  it says `head is not the seed: the gate decides` and is NOT OK; paste the output in the thread.

## 4. Merge the switch-on PR (hard stop 1: only after Brian's typed OK in the thread)
No time window (changed Dec 1 2026 after ADR 0015, PR #98): `daily-update.yml` now has five schedule lines, each
created 5 to 12 h late, plus the morning clock, so a daily run can start at almost any hour and no wait buys a
deploy-free gap. Instead the manager is on hand when Brian merges and re-cuts the rollback (step 4a, about 15
minutes of mechanical checks) at once. Brian merges any time the manager has said in the thread that it is on
hand, and only between 14:00 and 03:30 UTC (8:00 AM to 9:30 PM CT): the note's arm window is 00:00 to 08:00 CT,
and a send run builds the site before it sends (the `note` job needs `update`), so a switch-on build that failed on
an armed run would cost that day's note. Step 5 follows at once, so the switch-on build is proven on real data by a
rebuild-only run (no note) before the next armed run.

Know this before you give your OK: the Digest may go live before the rollback is posted. Any daily-update run after
this merge deploys `main` with the switch on. Until the rollback is posted, the team does the step 4a re-cut and
checks then.

The manager posts the PR number, its reviewed head sha and the review report paths. Brian runs:
```
powershell -NoProfile -File scripts\merge-reviewed.ps1 <PR> <reviewed head sha> <code review> <security review> <QA report>
```
- Success: exit 0, and the last line is `Rule suite <id> for <merge sha>: bypass`.
- Exit 1: refused, nothing was merged. Exit 2: merged, but the rule suite is not bypass: tell the team.

## 4a. The team re-cuts the rollback (no step for Brian; at once, alongside step 5)
Right after the switch-on squash merge, the team re-cuts the rollback on a new branch `claude/digest-switch-off-recut`
(never by moving `claude/digest-switch-off`: PR #103 is closed unmerged and its commits stay as the reference) as one
commit on the new
`main` by applying the reviewed rollback commit, never by `git revert` (a revert puts back the old
`config/site.yml` comment, not the reviewed one):
```
git fetch origin main claude/project-thread-ko748d
git cat-file -e 129b1f9690dbbd62bb4987d26f8926122059f194 && git cat-file -e 3c33e7f672d0cb0d1a336ca80657a2197e346ef3 && git cat-file -e 6ebb87f7d5b46b2bd334cbe7346ac7c0d5a37527
git switch -c claude/digest-switch-off-recut <switch-on squash sha>
git cherry-pick 3c33e7f672d0cb0d1a336ca80657a2197e346ef3
```
If the cherry-pick conflicts, stop: the rollback needs a real review. Then three checks, each with exact output:
- a. `git diff --name-only <switch-on squash sha> HEAD` prints exactly `config/site.yml` and
  `tests/test_national_pages.py`.
- b. The re-cut changes exactly the lines the reviewed rollback changes. This prints nothing:
  ```
  diff <(git diff <switch-on squash sha> HEAD | grep '^[+-]' | grep -v '^+++\|^---') \
       <(git show 3c33e7f672d0cb0d1a336ca80657a2197e346ef3 | grep '^[+-]' | grep -v '^+++\|^---')
  ```
- c. `git diff <switch-on squash sha> HEAD -- config/site.yml` changes only the `national:` line and the comment
  just above it (read it). Check b compares only the changed lines, not which file holds them; checks a, b and c
  together are the guarantee.
- Why b and c changed (Dec 1 2026, security info finding rollback-recut/runbook-check-bc-wording): the old checks
  compared whole files with the reviewed rollback's, so they print `main`'s later edits elsewhere in
  `config/site.yml` (the morning_note block, #98) and can never pass once `main` moves. The changed-lines form
  printed nothing for 6ad69b31..4a09fc24 (PR #111).

Any check that fails stops the step, and the rollback needs a real review. When all pass, the team pushes the
branch, opens a new switch-off PR (closing #103 unmerged), and posts the three commands and their output as a comment on it (the
check record). The manager then posts in the thread the PR number, the re-cut's head sha, and the three report
links for the Rollback command: the code review and the security review of the rollback diff (paths under
`docs/reviews/`) and the link to that check record.
- Why: the rollback branch cut before step 4 sat on the unsquashed switch-on branch. After the squash merge it
  conflicts in `config/site.yml`, and `tests/test_national_pages.py` can merge without a conflict to the "on" test,
  so the rollback would pass its tests while leaving the switch on.
- Step 5 does not wait for that post (step 4 says why): the Digest may go live before it (accepted). If the post
  is not in within an hour of the merge, and in any case before the next arm window opens (00:00 CT), the manager
  says so in the thread, and a rollback then needs its review first.
- Clock times: the morning clock runs at 03:07 Central, which is 09:07 UTC only while Central is on standard time
  (to Mar 13 2027). From Mar 14 2027 it is 08:07 UTC: move every UTC time in this runbook one hour earlier.

## 5. Daily deploy
Right after step 4 (same sitting, outside the arm window), start a rebuild-only run (no fetching, no note):
```
(Get-Date).ToUniversalTime().ToString('u')
gh workflow run daily-update.yml --repo gn0sh/clarksville-records --ref main -f collect=false
gh run list --repo gn0sh/clarksville-records --workflow daily-update.yml --event workflow_dispatch --user gn0sh --limit 3 --json databaseId,createdAt,status --jq '.[] | [.databaseId, .createdAt, .status] | @tsv'
```
As in step 2: pick the run whose `createdAt` is after the time the first line printed (wait 10 seconds and list again
if none is), then:
```
gh run watch <that run's id> --repo gn0sh/clarksville-records
```
- Success: the run is green through the deploy job. Its step "Find the newest attested national-data" says `No
  national-data commit among the newest 10 is attested by national-update.yml on main (the seed never is): no national
  data this run.` That is expected until the first covered government (tasks H1, R2), because the seed is never
  attested; the national pages are built from the directory alone. No "Daily update: national pages degraded" issue
  should open (no collected government yet, so the stale alarm can't fire); if one does, paste it in the thread.
- Red deploy: the live site stays as it was. Paste the run link; if it is the national step, roll back (below).
- Queued too long: runs in the `daily-update` group go one at a time and a newer queued run cancels a waiting one.
  If the rebuild shows cancelled, or is not green by 00:00 CT, the manager dispatches it again or says so in the
  thread (the merge window ends 03:30 UTC so a late scheduled run ahead of it can still finish first).

## 6. Check `/digest/` live
Open https://daylight.gnoshcodes.com/digest/ on the PC and on the iPhone.
- Success: the Digest page loads with its address lookup, and the front page shows its one Digest line. The
  Clarksville pages look as before (only the Menu's Digest group and the front-page line are new).
- Then the team adds `/digest/` to `monitor.config.json` in gn0sh/gnosh-uptime (playbook step 6).

## 7. Domain forwarding: daylightdigest.org (about 3 minutes, only after step 6 passes)
**Done 2026-12-01 evening (Brian):** one Porkbun URL forward, Hostname blank, Wildcard Forwarding ticked,
type 302 (the default), to https://daylight.gnoshcodes.com/digest/. Checked from the big PC at 10:29 PM CT:
http and https on daylightdigest.org and www.daylightdigest.org all answer 302 to /digest/. Watched by gn0sh/gnosh-uptime
("daylightdigest.org forward"). The steps below are kept for a redo.

Free URL forwarding at the registrar, from daylightdigest.org to https://daylight.gnoshcodes.com/digest/ (the digest
preview README, section 3; Brian bought the domain on Nov 20 and it renews automatically). No new repo or hosting, and
no cost. It goes in only today, because before step 6 the target page doesn't exist. Assumed registrar: Porkbun, like
gnoshcodes.com. If the domain is somewhere else, say where in the thread and the team rewrites these steps.
Registrar checked 2026-12-02: Porkbun (its email about daylightdigest.org is in the gnoshcodes inbox). Steps checked
against Porkbun's own help articles 39 "How to Set Up URL Forwarding" (updated Jul 29 2026) and 68 "How to Edit DNS
Records" (updated Sep 4 2026).
1. On https://porkbun.com, sign in. If you land elsewhere, tap **ACCOUNT** (top right), then **Domain Management**.
2. On the daylightdigest.org row, tap **Details** (far right), then the pencil (edit) icon next to **URL Forwarding**.
3. In **Edit URL Forwarding**: leave **Hostname** blank; **Forward Traffic To** `https://daylight.gnoshcodes.com/digest/`;
   tick **Wildcard Forwarding** (it covers www too). Leave the redirect type at the default **302** (the live
   setting; easy to undo, browsers don't cache it). Under **Toggle advanced settings**, leave "Include the requested
   URI path" unticked. Tap **Submit**.
4. The rule shows under **Current Forwards**. It starts working within 10 to 15 minutes.
- If the form shows an error, Porkbun's default parking records (pixie.porkbun.com) are in the way: in **Details**,
  tap the edit icon next to **DNS Records**, tap the trash can on each pixie.porkbun.com record, **OK**, then step 3
  again. Leave any other record alone.
- Success: opening daylightdigest.org (and www.daylightdigest.org) on the iPhone lands on the Find page,
  https://daylight.gnoshcodes.com/digest/, and http and https on both names answer 302 to /digest/. Forwarding can
  take a few minutes to start.
- If Porkbun asks for any payment, stop: a paid forwarding service is hard stop 3.
- Undo (with the rollback below, or on its own): delete the entry under Current Forwards on the same page.

## Rollback: switch the Digest off
The switch is one line. Once the manager has posted the step 4a re-cut, it is ready: branch
`claude/digest-switch-off-recut`, one commit on `main` (the reviewed rollback commit, cherry-picked onto the switch-on
squash merge) that sets `national: {enabled: false}` in `config/site.yml` and puts `test_shipped_switch_is_off` back
in `tests/test_national_pages.py` (nothing else). The manager posted its PR number, its head sha and the three report
links in step 4a (a sha written here would go stale). If that post is not in yet, the team does the step 4a re-cut
and checks then. Brian runs, with the PR number, sha and links from that post:
```
powershell -NoProfile -File scripts\merge-reviewed.ps1 <switch-off PR> <re-cut head sha> <rollback code review> <rollback security review> <check record link>
```
then the rebuild of step 5. If `main` has moved so the PR no longer merges cleanly, the team re-cuts it on the new
`main` with the same cherry-pick, and checks b and c run again with `main`'s head in place of the squash sha (a still
lists only the two files). If c then prints anything, the PR gets a delta review first.
- Success: https://daylight.gnoshcodes.com/digest/ returns 404 and the front page has no Digest line. The off build is
  byte for byte the build without the feature (`tests/test_national_pages.py`).
- Optional, to stop the national update's runs while the Digest is off (it changes nothing else; `gh workflow
  enable` with the same arguments undoes it):
  ```
  gh workflow disable national-update.yml --repo gn0sh/clarksville-records
  ```
- The emails people gave on "Request it" (at Buttondown, ADR 0013 decision 4) are kept, so the "we'll email you
  once" promise can still be kept when the Digest comes back. Deleting them is hard stop 2 and never part of this
  rollback.
- `national-data` and its ruleset stay. They are harmless off: the daily deploy reads national data only while the
  switch is on. Deleting the branch would need the ruleset lifted first, so it is hard stop 2 and never part of this
  rollback.
- If `national-data` ever gets a head that is neither the seed nor attested, the national update refuses on every run
  until it is reset (`docs/ops/u3-positive-control.md`). The reset is Brian's decision (hard stop 2): he lifts the
  ruleset, resets, then runs step 1 again, which restores the ruleset from `scripts/national-data-ruleset.json`.
