# Security review: US13 public request counts design (e8cb053)

security-engineer (opus/high), 2026-12-02, read-only. Verdict: **APPROVE WITH CHANGES** (no critical/high).

Most serious: public counts plus Buttondown adding tags to an existing confirmed subscriber without a confirmation
email make a membership oracle (submit victim's email with a reviewed req- id; watch the count rise).

| # | Sev | Key | Fix | Owner |
|---|---|---|---|---|
| 1 | Medium (verify) | us13-counts/membership-oracle | Manager decision: keep exact counts (Brian's choice), refresh weekly, record as accepted risk; first verify whether the form already reveals existing-vs-new; correct arch line ~1710 ("confirmed only" is false for tags added later) | manager, architect |
| 2 | Medium | us13-counts/key-scope-unenforced | Before reading subscribers, GET /v1/newsletters must return 403, else exit 2 "key too broad"; test | backend |
| 3 | Medium | us13-counts/tag-stuffing | Subscriber with >20 req- ids counts as ignored for all; >5,000 ids exits 3 (held) | backend |
| 4 | Low | us13-counts/push-stray-file | Push always deletes data/national/requests.json from the collect artifact first | devops |
| 5 | Low | us13-counts/invocation-path | Use the note job's `python -I -S -X pycache_prefix=... -c` pattern with explicit sys.path; previous file in a folder never on sys.path | devops |
| 6 | Low | us13-counts/log-injection | Print only validated ids; catch all, fixed text, no traceback; stop-commands; inputs via env: | backend, devops |
| 7 | Low | us13-counts/disclosure-copy | Request copy and How-it-works page say counts are public per government at 5+ | ux, writer |
| 8 | Low | us13-counts/hold-wording | Hold issue text: purges or self-unsubscribes can trigger it; give one-click dispatch | architect |

Open questions (arch 13.12): 1 accept read-only key with #2; 2 no public counts until a scoped key exists (scoped key
already shown working on the free plan, platform-facts.md:272; cite it); 3 protect-main adds shape checks (needs gate,
contents: read only, no download-artifact/cache, exactly one environment secret BUTTONDOWN_COUNTS_KEY, no repo-level
secrets); 4 validate previous file with the builder's rules, invalid = exit 3; 5 accept unreviewed ids at 5+ with #3;
6 accept new/jump log lines with #6.

Checked and holding: adapter drops addresses; stdlib only; persist-credentials false; artifact only on exit 0 after the
floor; failed or held count never zeroes; concurrency group and note-window guard protect the morning note; share URL
https allowlist, no query.
