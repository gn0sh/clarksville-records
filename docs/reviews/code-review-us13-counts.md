# Code review: B-US13-1..3 counts tools (57ae9fd..92daa78)

Reviewer: code-reviewer (opus/high), 2026-12-02. Verdict: APPROVE WITH CHANGES (no must-fix).

| Key | Severity | Where | Finding | Owner |
|---|---|---|---|---|
| us13-counts/zero-out-guard | should-fix | tools/national/request_counts.py:152 | without --previous the drop guard is off; an empty tally writes {"counts":{}} with exit 0 and zeroes the public list; only the workflow's argument passing prevents it. Fix: require exactly one of --previous FILE or --no-previous; workflow passes --no-previous only when N has no file | backend-engineer (with workflow call) |
| us13-counts/key-scope-unenforced | should-fix | request_counts.py:160 | a 5xx from /newsletters exits 2 "key too broad", so an outage would send Brian to rotate a good key. Fix: 5xx exits 5 | backend-engineer |
| us13-counts/exit-contract | nit | request_counts.py:131-136 | --help exits 0 with no file | backend-engineer |
| us13-counts/exit-contract | nit | request_counts.py:120-127 | O_EXCL write not atomic; failure mid-write leaves a file with exit 1 | backend-engineer |
| us13-counts/tag-stuffing | nit | counting.py:77/82 | report path caps tags, not distinct governments | backend-engineer |
| us13-counts/note-window | nit | request_counts.py:139-141 | window checked only at start; late manual dispatch could read past 00:00 | backend-engineer |
| us13-counts/membership-oracle | nit (accepted risk) | 13.4 log line | "ignored req- tags: n" is exact, unfloored, public | backend-engineer: drop from public log or note in 13.13 |

Checked and holds: GET-only adapter; /newsletters 403 check first, body unread; regular subscribers only, once per subscriber per id; caps 20/5,000; floor in at_floor and dump_requests, no sub-floor id in file, log or exception; drop guard and COUNTS_ACCEPT_DROP parsing; note window pinned to latest_send; fixed one-line errors, hostile tags never printed, no "@"; --previous strictness; --out never overwritten; min_interval only slows (0.2-60), note unchanged; request_report writes no file; requested.yml checks; bad share_url raises. Reviewer ran 943 targeted tests passed and note-replay 7 days with no FAIL.

Delta re-review 2026-12-02 at 75accd1: APPROVE, all keys closed (protect-main pin 7e3e9ffe verified by hash-object). 516 targeted tests passed.
