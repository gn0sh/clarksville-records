# Review: PR #112 at 5eb8a23 (docs after the Digest switch-on), Dec 2 2026

code-reviewer, sonnet/medium. **APPROVE**, no must-fix.

- Runbook step 4a check b: prints nothing for 6ad69b31..4a09fc24. Negative tests in a scratch worktree (committed
  variants): national flipped back to true, the "on" test restored, and an unrelated config/site.yml edit each
  print a difference. Closes rollback-recut/runbook-check-bc-wording.
- nit rollback-recut/check-b-line-multiset: check b compares the changed lines, not which file holds them; checks a
  and c cover that. Fixed in wording ("checks a, b and c together are the guarantee").
- nit: check c is a read, not a command. Kept on purpose as a human read.
- platform-facts R-A entry consistent with docs/architecture/daylight-national.md:901 and
  docs/reviews/digest-switch-on-review.md:99 (PR #105 @153326b exists).
- Record text matches git: 23001ac2 = #109, 6ad69b31 = #102, 4a09fc24 = rollback on 6ad69b31, a951e61 = its
  report commit. Run ids, times and test counts come from the run ledger (not checkable from the repo).
