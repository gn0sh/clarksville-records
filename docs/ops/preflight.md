# Preflight: the local checks before a pull request goes to review

Run these from the repository folder and paste the output in the pull request (playbook step 4).

1. Install: `python -m pip install --require-hashes --only-binary :all: -r requirements.lock` (and `pip install ruff` once).
2. **Data** (ADR 0011): from the cutover on, `main` tracks no `data/`; the collector's output lives on branch
   `records-data`. Fill `data/` from it:
   - bash: `bash scripts/fetch-data.sh`
   - PowerShell: `powershell -NoProfile -File scripts\fetch-data.ps1`

   It never commits or pushes, and keeps the `data/` it replaces at `.git/fetch-data/previous` until the next run.
   Until the cutover `data/` is still tracked, so it prints "nothing to fetch" and changes nothing.
3. Lint: `ruff check .`
4. Tests: `python -m pytest -q` (slow: run it in the background).
   With `--basetemp=<folder>`, give each concurrent session its own folder: a second session on the same folder
   stops with a usage error (`conftest.py`; two sessions sharing one once emptied each other's test folders,
   main-protect/test-flake). Delete the folder after the run.
5. Build and site checks:
   `python -m sitegen --facts data/facts.json --out build/site`, then
   `python -m qa.site_checks --site build/site --facts data/facts.json --store data/store --no-browser`.

## Morning note rehearsal (note-reliability)

Any pull request that touches `sender/`, `sitegen/morning*.py`, `config/site.yml` or the morning note path of
`.github/workflows/daily-update.yml` (the "Plan the morning note" step, the note job) must paste the output of:

    python scripts/note-replay.py --days 7

after step 2 (it needs `data/`). It builds the real site once (about a minute; `--full` builds each day, slower)
and runs, for each of the last 7 days, the plan stage and the dry-run deliver stage exactly as the workflow runs them,
then the live deliver logic against the tests' in-memory provider (`qa/fake_provider.py`) at 06:50 that day, with
made-up subscribers. No network, no secret. One line per day: `SENT-WOULD n edition(s), m entries`,
`NOTHING NEW (quiet|backfill|unselectable)` or `FAIL <stage>: <error>`; any FAIL exits 1 and blocks the merge. Other days:
`--date YYYY-MM-DD` (repeatable); keep the sites and plans to read: `--keep <empty folder>`.

## Workflow pins (I-secret-reach, architecture 13.15, ADR 0017)

`scripts/protect-main.sh` and `scripts/protect-main.ps1` pin the blob sha of both workflow files on `main`
(`daily_blob` / `$dailyBlob`, `nat_blob` / `$natBlob`). Any pull request that edits
`.github/workflows/daily-update.yml` or `national-update.yml`, from any thread, moves that file's pin in both twins
in the same pull request to the output of `git hash-object .github/workflows/<file>`, and pastes:

    python -m pytest -q tests/test_protect_main.py tests/test_secret_reach.py tests/test_workflow_lock.py

`tests/test_secret_reach.py` checks with PyYAML that only `national-update.yml`'s `counts` job can reach the counts
key. A diff that touches `environment`, `secrets`, a job-level `uses:`, `on:` or `permissions` also goes to security-engineer.

No pre-merge CI runs `tests/test_secret_reach.py`, and the pin only detects after the fact. So for any diff under
`.github/workflows/`, the code-reviewer or security-engineer runs `python -m pytest -q tests/test_secret_reach.py`
themselves at the PR head sha (their own run, not the author's pasted output), and `protect-main -Check` runs right
after the merge (`us13-ci/pin-after-the-fact`).
