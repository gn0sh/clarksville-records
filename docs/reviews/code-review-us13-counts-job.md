# Code review: D-US13 counts job (reviewed at d1f7104)

Reviewer: code-reviewer (opus/high), 2026-12-02. Verdict: APPROVE WITH NITS (no must-fix).

| Key | Severity | Where | Finding | Owner |
|---|---|---|---|---|
| us13-counts/push-stray-file | should-fix | national-update.yml:266-270, :506-508 | collect checks out all of N, so once N holds requests.json every collect artifact carries it and push warns ~14 times a week; the forged-file signal becomes noise. Fix: collect removes it after the N check; push delete stays as backstop with "unexpected"/error wording; test with a seed holding the file; pin moves | devops-engineer |
| us13-counts/hold-wording | nit | national-update.yml:711 | "Push carried ... forward" prints even when push failed or was skipped | devops-engineer |
| us13-counts/invocation-path | nit | national-update.yml:416 | case glob on counts-previous.* is loose; tighten to a regex | devops-engineer |
| us13-counts/secret-reach | nit | protect-main.sh:387-409, .ps1 | live check doesn't stop daily-update.yml naming request-counts (only CI lock test does) | devops-engineer (optional) |
| docs | nit | daylight-national.md:1579 | "other six daily runs" should be the other 13 runs a week | devops-engineer |

Checked and holds: job shape (needs gate, contents read, one secret in the step env, no ${{ }} in run:, stop-commands, launch line, -I -S); Wednesday-Chicago count day under CST and CDT; push runs when counts skipped/failed/held and carries forward from N's git objects; counts file checks; national and daily pipelines unaffected (NPATHS same in 4 copies); hold text; every protect-main NOT OK case tested; .ps1 logic matches .sh; pin 7e3e9ff matches hash-object. Reviewer ran 459 + 683 passed (3 known empty-data fails); one unexplained 4-fail run, re-run in preflight.

Delta re-review 2026-12-02 at 2d121cb (checked b780fa0): APPROVE, all keys closed; pin 725619af matches. Residual accepted: push backstop prints ::error:: but does not fail the job.
