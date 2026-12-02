# S-US13 security review of the code (6ad69b3..58c9180, excluding docs)

security-engineer (opus/high), 2026-12-02, read-only. Verdict: OK WITH FOLLOW-UPS (no critical or high).

## Findings
| # | Sev | Key | Where | Finding | Fix | Owner |
|---|---|---|---|---|---|---|
| M1 | Medium | us13-counts/membership-oracle | request_counts.py:216, counting.py:173, arch 13.13 | The 13.13 rationale fails when the attacker picks the id: 4 throwaway confirmed mailboxes tagged with obscure valid ids, plus one victim address per id; an id at 5 next week proves the victim subscribed, read from public requests.json or the "new <id> 5" log line. Unreviewed ids are published, so no requested.yml row is needed. | (a) write and print only ids in requested.yml; waiting ids only in Brian's local report. (b) widen V-US13: does the form add a req- tag to an existing subscriber, and does it answer differently. Correct 13.13. | architect, backend, qa |
| L1 | Low | us13-counts/key-scope-unenforced (residual) | request_counts.py:193-199 | 403 on /newsletters doesn't prove no Emails/Subscribers write scope | also require 403 on GET /v1/emails (and one more separately scoped category); key steps say every category None except Subscribers: Read; V-US13 confirms in the UI | backend, writer |
| L2 | Low | us13-counts/secret-reach | protect-main.sh:364, .ps1 ~461 | daily-update.yml check is literal text; YAML escapes or ${{ format() }} slip past (defence in depth only) | allow only environments github-pages, morning-note; reject ${{ and escapes on environment lines; allow only secrets BUTTONDOWN_API_KEY, MORNING_NOTE_CANARY_IDS | devops |
| L3 | Low | us13-counts/disclosure-copy (residual) | page-labels.yml:135, :207 | counts are also public in requests.json and run logs, including unreviewed ids | fix M1(a) makes the copy exactly true | backend (via M1) |

## Design findings 1-8
1 membership-oracle: partly (see M1). 2 key-scope: done (residual L1). 3 tag-stuffing: done. 4 push-stray-file: done. 5 invocation-path: done. 6 log-injection: done. 7 disclosure-copy: done (residual L3). 8 hold-wording: done.

## Checked and holding
Secret reach (main-only environment, one step env, contents read, no repo-level secrets, pinned blob); GET-only client, pinned host, no redirects; morning note unaffected (min_interval only slows, before_read default None); forged counts (only "written" artifact, else N's blob; builder re-validates, rejects future dates, re-floors); no sub-5 counts or emails in file, logs, artifact or pages; XSS (autoescape, Markup.format, clean_text, census host); share button uses config only and sends nothing; no new dependencies or actions.

## Manager decision (2026-12-02)
M1: adopt fix (a) and widened V-US13 before Brian's ask 4. us13-counts has now been hit in design, code and security review, so per the loop rule the architect states the invariant and lists every consumer first.
