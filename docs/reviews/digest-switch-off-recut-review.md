# Review: Digest rollback re-cut (PR #111)

Branch `claude/digest-switch-off-recut`, rollback commit 4a09fc24 (3c33e7f6 cherry-picked onto the switch-on squash
6ad69b31, Dec 1 2026), runbook docs/ops/digest-switch-on.md step 4a.

## Step 4a check record
- a. `git diff --name-only 6ad69b31 HEAD`: `config/site.yml`, `tests/test_national_pages.py`. Pass.
- b, c. Whole-file diffs against 6ebb87f7 and 129b1f96 print only `main`'s own later `morning_note` edits (cutoff and
  cutoff_from, ADR 0015 #98; run-time comment #108; seats_hint and seats_unticked #107), nothing in `national` or the
  national tests. Per the runbook that sends the rollback to a real review (below).
- `git diff 6ad69b31 4a09fc24` equals `git show 3c33e7f6` apart from index lines (empty diff of the two).

## Code review (code-reviewer, sonnet/medium): APPROVE
Only the `national` line and its comment, and the switch test on -> off. No remaining assertion that the shipped
switch is on (other `enabled: True` hits are monkeypatched or parametrized). With the switch off the browser test
skips without a browser, by design. 154 passed in tests/test_national_pages.py, test_digest_site_checks.py,
test_national_browser.py.

## Security review (security-engineer, opus): APPROVE, OK with follow-ups
- Switching off leaves nothing on: every reader goes through `national_pages.enabled()` (sitegen/build.py,
  qa/site_checks.py fails the build on any digest/ file while off); deploys replace the whole site; no service
  worker; the sender does not read `national`; the uptime monitor watches only the root URL.
- L1 `national-switch/collector-keeps-running` (low): after a rollback, national-update.yml keeps collecting.
  Decision: on a rollback the manager also runs the runbook's `gh workflow disable national-update.yml` step.
- Info `rollback-recut/runbook-check-bc-wording`: checks b and c can no longer print nothing once `main` edits
  config/site.yml; scope them to the `national` block, or compare against `git show 3c33e7f6`. Owner: manager,
  in the post-switch-on follow-up PR.
