# PR #109 review: the run-path fixtures stop live county fetches into data/

Problem key: `test-isolation/live-fetch-in-run-fixture`.

## Cause (manager, 2026-11-30)
Full suite at main content (c1f01c5) gave 9121 passed, 1 error: the session guard (conftest.py, qa/published_guard.py)
saw data/localities/montgomery-tn/committee-agendas/{manifest.json,changes.jsonl,agendas.json} rewritten mid-run by a
live montgomerytn.gov fetch. A per-test watcher (data mtimes + network audit) named
collector/tests/test_shrink_guard.py::test_guard_correction_new_sha_wins[True]: its `county` fixture ran
`collector run` online without stubbing run_county_committees, run_school_videos or run_city_books.
tests/test_rpc_daily.py `county_run` had the same gap (plus cmd_fetch and finance_fetcher).

## Code review 1 (code-reviewer, sonnet/medium) at 3f0a6fa: APPROVE, 1 should-fix
1. collector/tests/run_isolation.py unreplaced_steps false negatives (`__module__` check; bare-Name calls only).
2. Seal tests vacuous if main() returns early: assert the return code.
Checked: 94 passed on the touched files; mutation (drop the run_school_videos stub) makes the guard test fail on all
three argvs; audit hook is inert outside sealed() (returns at once while `_active` is empty); order assertions still
pin every step before the site build; no test weakened, skipped or removed.

## Delta re-review (same reviewer) at d9b1c69: APPROVE
Both findings closed: identity against ORIGINALS captured at import; bare, attribute and body-import calls found;
new test_a_step_added_to_cmd_run_is_found_until_it_is_replaced; seal tests assert code 0 and that books then site ran.
95 passed on the touched files. Nits left (not blocking): a step hidden in a helper is caught only by the seal;
ORIGINALS relies on run_isolation being imported at collection, before any fixture patches.

## Engineer evidence
Before the fix (seal on): 5 failed, live fetch attempts and a data/ removal refused. After: full suite at d9b1c69
9131 passed, 604 skipped, no guard error; committee-agendas sha256 identical before and after.

Security review: not required (test-only diff, no auth, secrets, CI or deploy change).
