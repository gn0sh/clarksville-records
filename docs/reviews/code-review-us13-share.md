# Code review: F-US13 share button (commit 5c25333)

Reviewer: code-reviewer (opus/medium), 2026-12-02. Verdict: APPROVE WITH CHANGES. No blocking problem.

| Key | Severity | Where | Finding | Owner / status |
|---|---|---|---|---|
| us13-share/host-allowlist | should-fix | sitegen/national_pages.py:254-269 | share_url() has no host allowlist (arch 13.5/13.9 requires daylight.gnoshcodes.com or daylightdigest.org); test accepts example.org | fixed bdaea0f, delta approved |
| us13-share/py-js-rule-drift | nit | national_pages.py:269 vs national.js:469 | Python accepts URLs the JS SHARE_RE rejects, so the button silently would not show | fixed bdaea0f, delta approved |
| us13-share/double-tap | nit | national.js shareCard ~1136-1167 | second tap during open sheet falls through to copy() | fixed bdaea0f, delta approved |
| us13-share/site-param | nit | national_pages.py:875 | share_url() reads global config.SITE, not the site passed in | fixed bdaea0f, delta approved |
| us13-share/session-scope | nit | spec AC13.1 | "in this browser session" vs device-wide localStorage | manager: AC13.1 amended to "on this device" |
| us13-share/text-plain-untested | nit | tests | share.text-plain fallback never reached | fixed bdaea0f, delta approved |

Checked and sound: the three share paths and silent cancel; button only after sent/returning/successful count, never on Covered or after a failed count; no network, storage or count on tap; link from config only, no ID in text or link; textContent only, CSP-safe; label keys match design A4; role=status, focus kept, 44px, visible focus outline. Ran national_page.test.js 58/58 and targeted pytest (4 passed).

Delta re-review 2026-12-02 at bdaea0f: APPROVE, all keys closed. Follow-up for B-US13-3: read national.share_url directly so daylightdigest.org is shared as its root (arch 13.9).
