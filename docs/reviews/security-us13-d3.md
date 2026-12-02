# Security review: D-US13-3 at 7148d2e (58effca, 916271e, c0bdc25)

security-engineer (opus/high), 2026-12-02, fresh, read-only. **Verdict: APPROVE** (no critical/high/medium).
Tests: `pytest -q tests/test_secret_reach.py tests/test_protect_main.py` → 384 passed, 253 skipped (pwsh) in 471.67s; .ps1 read by hand.
Pins: daily 170037d6… (.sh:471, .ps1:591), national c68de95d… (.sh:463, .ps1:575), tied to `git hash-object` (test_protect_main.py:1319-1328). Pin compare not bypassable: failed/empty reads NOT OK in both twins, retries only under --main against an immutable sha, check runs in both modes (:1344-1345), old scanner gone, twins agree.

## Earlier findings
L2 CLOSED (pin .sh:471-475 + PyYAML S1/S2 test_secret_reach.py:131-173). F1 CLOSED (byte rule :43-48, :103-105; repro files and CR/U+0085/U+2028/U+2029/BOM fail :204-261). F2 CLOSED (:211-213). F3 CLOSED (:34-36, :134-136, :151-153, dup keys :70). F4 CLOSED (byte rule makes CR files fail the pin).
S3 confirmed as defence in depth; the stated rationale is overstated (GitHub: the caller must still pass an environment secret, else it resolves empty; S2 catches that). Deviations: no hole found. Extra probes (flow-mapping job, `? environment`, escaped key, line-folded secret) all fail.

## New findings
1. Low `us13-ci/pin-after-the-fact` (protect-main.sh:471-475; docs/ops/preflight.md:36-40): no pre-merge CI runs I-secret-reach; pin is detective only. Fix: for any diff under .github/workflows/, the reviewer runs `pytest tests/test_secret_reach.py` at the PR head sha themselves; run -Check right after the merge. Owner devops (runbook), manager enforces.
2. Low `us13-counts/secret-reach-triggers` (test_secret_reach.py:97-173; 13.15): `on:` unconstrained; adding pull_request_target/issue_comment would let outsiders start the counts job with the key. Fix: S4, `on:` keys exactly {schedule, workflow_dispatch} in both files.
3. Info `us13-counts/secret-reach-s3-rationale`: reword S3 in 13.15 per the GitHub docs; mark ADR 0017 accepted.
Needs verification: residual PyYAML vs GitHub parser differences (mitigated by byte/token rules, strict S1, GitHub rejecting unknown keys).

---
## Delta at f4c8075 (same reviewer, 2026-12-02): **APPROVE**
- secret-reach-triggers CLOSED (test_secret_reach.py:121-132, cases :446-470, real files :473-477). pin-after-the-fact CLOSED as a process control (preflight.md:46-51; 13.15 change-process row), enforced by the manager. s3-rationale CLOSED; ADR 0017 accepted. 146 passed in 12.63s. Pins unchanged.
- Nit `us13-counts/secret-reach-s4-nonscalar-key` (:123-124): non-scalar top-level key raised AttributeError (fails closed). Fixed by manager: S4 reads scalar keys only; _walk reports the rest.
