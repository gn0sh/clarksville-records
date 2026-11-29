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
- No step is run between 08:30 and 10:30 UTC (2:30 to 4:30 AM CT), so nothing meets the 09:07 UTC daily run.
- The rollback PR (branch `claude/digest-switch-off`, below) is open and reviewed alongside the switch-on PR, so a
  rollback is a merge and a rebuild, with no new review in the middle of an incident.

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
The manager posts the PR number, its reviewed head sha and the review report paths. Brian runs:
```
powershell -NoProfile -File scripts\merge-reviewed.ps1 <PR> <reviewed head sha> <code review> <security review> <QA report>
```
- Success: exit 0, and the last line is `Rule suite <id> for <merge sha>: bypass`.
- Exit 1: refused, nothing was merged. Exit 2: merged, but the rule suite is not bypass: tell the team.

## 5. Daily deploy
Wait for the 09:07 UTC (3:07 AM CT) daily run, or start a rebuild-only run at once (no fetching, no note):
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

## 6. Check `/digest/` live
Open https://daylight.gnoshcodes.com/digest/ on the PC and on the iPhone.
- Success: the Digest page loads with its address lookup, and the front page shows its one Digest line. The
  Clarksville pages look as before (only the Menu's Digest group and the front-page line are new).
- Then the team adds `/digest/` to `monitor.config.json` in gn0sh/gnosh-uptime (playbook step 6).

## 7. Domain forwarding: daylightdigest.org (about 3 minutes, only after step 6 passes)
Free URL forwarding at the registrar, from daylightdigest.org to https://daylight.gnoshcodes.com/digest/ (the digest
preview README, section 3; Brian bought the domain on Nov 20 and it renews automatically). No new repo or hosting, and
no cost. It goes in only today, because before step 6 the target page doesn't exist. Assumed registrar: Porkbun, like
gnoshcodes.com. If the domain is somewhere else, say where in the thread and the team rewrites these steps.
1. On https://porkbun.com, open Account, then Domain Management.
2. On the daylightdigest.org row, tap **Details**, then **URL Forwarding**.
3. Add the first entry: Hostname blank; Forward traffic to `https://daylight.gnoshcodes.com/digest/`; Type
   **Permanent (301)**; Include path **No**; Wildcard **Yes**. Tap **Submit**.
4. Add a second entry the same way with Hostname `www`. Tap **Submit**.
- Success: opening daylightdigest.org (and www.daylightdigest.org) on the iPhone lands on the Find page,
  https://daylight.gnoshcodes.com/digest/. Forwarding can take a few minutes to start.
- If Porkbun asks for any payment, stop: a paid forwarding service is hard stop 3.
- Undo (with the rollback below, or on its own): delete both URL Forwarding entries on the same page.

## Rollback: switch the Digest off
The switch is one line, and its revert is ready before the switch-on: branch `claude/digest-switch-off`, the
switch-on branch plus one commit that sets
`national: {enabled: false}` in `config/site.yml` and puts `test_shipped_switch_is_off` back in
`tests/test_national_pages.py` (nothing else). Its PR is reviewed alongside
the switch-on PR (see "Before you start"); the manager posts its number, its reviewed head sha and the review report
paths (a sha written here would go stale each time the switch-on branch moves). Brian runs:
```
powershell -NoProfile -File scripts\merge-reviewed.ps1 <switch-off PR> <reviewed head sha> <code review> <security review> <QA report>
```
then the rebuild of step 5. If `main` has moved so the PR no longer merges cleanly, the team rebases it and it gets a
delta review first.
- Success: https://daylight.gnoshcodes.com/digest/ returns 404 and the front page has no Digest line. The off build is
  byte for byte the build without the feature (`tests/test_national_pages.py`).
- `national-data` and its ruleset stay. They are harmless off: the daily deploy reads national data only while the
  switch is on. Deleting the branch would need the ruleset lifted first, so it is hard stop 2 and never part of this
  rollback.
- If `national-data` ever gets a head that is neither the seed nor attested, the national update refuses on every run
  until it is reset (`docs/ops/u3-positive-control.md`). The reset is Brian's decision (hard stop 2): he lifts the
  ruleset, resets, then runs step 1 again, which restores the ruleset from `scripts/national-data-ruleset.json`.
