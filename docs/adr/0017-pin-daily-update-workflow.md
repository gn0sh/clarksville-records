# ADR 0017: Pin daily-update.yml in protect-main; check its secret reach in the test suite with a real YAML parser

Status: **accepted** (2026-12-02; proposed by software-architect, 2026-12-02), feature `daylight-national`, family `us13-counts/secret-reach`
(loop rule, second hit). Invariant and consumer list: `docs/architecture/daylight-national.md` 13.15. Task: D-US13-3.
Builds on ADR 0011 (I-wf, `protect-main`) and ADR 0016 (the counts key in environment `request-counts`).

## Context
ADR 0016 put a read-only Buttondown key in environment `request-counts`, for `national-update.yml` job `counts` only.
`protect-main` (Brian's PC, `.sh` and `.ps1` twins) is the after-the-fact check that no other workflow on `main` can
reach it. `national-update.yml` is pinned by blob sha. `daily-update.yml` was checked by a line scanner (awk and
PowerShell): first a text denylist (bypassed, L2), then an allowlist (D-US13-2, bypassed four ways, F1-F4: lone-CR
line breaks, `- ` block indent, case, twin divergence). While stating the invariant the architect found a fifth gap:
the allowlist never checked job-level `uses:`, and a called reusable workflow's job may name the caller's
environment.

## Decision
1. `protect-main` pins `daily-update.yml`'s blob sha in both twins, both modes, exactly like `national-update.yml`.
   Any other blob, or a failed read, is NOT OK.
2. The property (I-secret-reach S1-S3, fail-closed byte and token rules) is checked by a new test,
   `tests/test_secret_reach.py`, on both checkout workflow files with PyYAML. A pin-equality test ties each pin to
   `git hash-object` of the checkout's file, so main's file is the one the test passed.
3. The `daily-update.yml` allowlist outputs and NOT OK lines are removed from both scanners. The I-prov shape checks
   stay as heuristics behind the pin.
4. Every PR that edits `daily-update.yml`, from any thread, moves the pin in both twins in the same PR.

## Alternatives considered
- **Patch the scanners (fix F1-F4).** Keeps the check on the live file, and other threads never touch
  `protect-main`. Rejected: two hand-written YAML subsets must match each other and GitHub's parser, the class of
  differentials is open-ended (S3, flow maps, quoted keys, anchors are further shapes), and the family has already
  been hit twice.
- **Strict exact-line allowlist** (only listed lines may contain `secrets` or `environment`). Simpler than a scanner,
  but it still needs line splitting and indentation to agree with YAML, so F1 and F2 recur, and it misses S3.
- **Python YAML parse on Brian's PC.** Exact, but adds a Python and PyYAML dependency to a PowerShell 5.1 script that
  Brian runs, and a third reader to keep equal to the `.sh`.

## Consequences
- The pin check is one string compare, identical in both twins; F4 cannot change a verdict because no pinned file can
  hold a CR.
- About two extra lines in each `daily-update.yml` PR (10 edits since 2026-11-01). Forgetting fails that PR's
  preflight, not Brian's later `-Check`. Two concurrent workflow PRs conflict on the pin line and must rebase.
- A Brian checkout behind `main` makes `-Check` (and the `v1pp-probe` guard) say NOT OK until he pulls; the message
  says so.
- After a D3 cutover rollback, `-Check` stays NOT OK until a reviewed PR moves the pin (fail closed, intended).
- Reversible by one PR. No Brain Trust needed.
