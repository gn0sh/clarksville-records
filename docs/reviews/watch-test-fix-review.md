# Review: PR #100 watch test fix (code-reviewer, sonnet/medium, 2026-11-28)
Verdict: APPROVE at 1abf1af. Test-only change (tests/test_watch.py:76-77).
- Still tests the docstring promise: dated pages come from the per-meeting render (build.py:916) with the county Watch link.
- meetings/agendas.html is a list page (build.py:796), not a body home or meeting page, so no Watch link is expected there; the test, not the page, was wrong.
- `[0-9]*.html` matches only dated meeting pages; an empty set fails loudly (IndexError). Sorted, so deterministic.
- No other order-dependent globs in tests/; tests/test_trust_pages.py:238 is sorted (dated pages sort first). Optional hardening noted.
- Tests: tests/test_watch.py + tests/test_trust_pages.py 52 passed.
Cause: run 46128940981 (Nov 28 09:07 UTC) full suite: 1 failed, 9066 passed; glob returned agendas.html first on the runner.
