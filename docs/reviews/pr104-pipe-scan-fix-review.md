# Review: PR #104 national-data-setup pipe-scan fix (code-reviewer, sonnet/medium, 2026-11-29)
Verdict: APPROVE at fef69d1. 3 files, 1 line each.
- Same matches: old and new regex agreed on all 14 origins under bash ERE (8 legitimate forms, 6 lookalikes such as
  https://github.com.evil/..., git@github.com:gn0sh/clarksville-records-x, http://...). .NET not run (no pwsh); the
  three alternatives start with distinct literals (git@, https:, ssh:), none a prefix of another, anchored ^...$, so
  order cannot change the match set.
- No other file pins the old string (grep, escaped variants included).
- Tests: test_cutover_data_off_main.py -k no_ps1_pipes 1 passed; test_national_data_setup.py -k twins 1 passed.
  Manager run: both files 217 passed, 207 skipped (pwsh twins).
- Nit (optional): the fix dodges a text-scan heuristic; reordering the alternation again would bring it back.
Cause: main 772552d (PR #101) failed test_no_ps1_pipes_text_into_a_native_command_and_only_gitrun_starts_a_process
on a clean checkout; the full suite gates the morning note, so the Nov 30 03:07 run would have skipped it.
