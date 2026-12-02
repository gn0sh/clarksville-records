"""The weekly request counts for What we cover (architecture daylight-national 13.3 and 13.4, ADR 0016; task B-US13-1).

Run only by the `counts` job of `.github/workflows/national-update.yml` (environment `request-counts`, main only),
with a Buttondown key scoped to Subscribers: Read in BUTTONDOWN_API_KEY. Standard library only; the job installs
nothing and launches it the note job's way, with the repository root as the only added path:

    python -I -S -X pycache_prefix="$pc" -c 'import sys; sys.path.insert(0, sys.argv[1]);
        from tools.national.request_counts import main; sys.exit(main(sys.argv[2:]))' \\
        "$ROOT" --out "$OUT" [--previous "$PREV"]

`--out DIR`: an existing folder; `DIR/requests.json` is created there on exit 0 only (never overwritten).
`--previous FILE`: the gate's `N` copy of `data/national/requests.json`; leave it out only when N has none.
COUNTS_ACCEPT_DROP (environment, the dispatch input `counts_accept_drop`): exactly "true" accepts a held drop;
"false" or empty does not; anything else is exit 1.

In order: (1) the note window, site time [00:00, 10:00) America/Chicago: exit 4, nothing read; the key; the previous
file, validated with the builder's rules (`counting.parse_requests`): invalid exits 3; (0) GET /v1/newsletters must
answer 403 (a key scoped to subscribers is refused there), else exit 2 "key too broad" and no subscriber is read;
(2) every regular subscriber read by id through the read-only adapter at 2 requests a second; (3) the tally
(`counting.tally`: one count per subscriber per id, valid ids only, more than 20 on one subscriber counts for none;
more than 5,000 distinct ids exits 3); (4) the floor (5); (5) the zero-out guard: an emptied set or a sum under half
the previous exits 3 unless COUNTS_ACCEPT_DROP is "true"; (6) the file, then the summary, `new` and `jump` lines.

Exit codes: 0 written; 1 anything else (bad arguments, the output already there, an unexpected failure); 2 key
missing, refused or too broad; 3 held (drop, an invalid previous file, too many ids); 4 note window; 5 Buttondown
error, rate limited beyond the adapter's three waits, or more subscribers than the adapter's cap.

Output (us13-counts/log-injection): only ids that passed the id rule and counts at or above the floor are ever
printed; every error is one line of fixed text (the adapter's method, path template and status class at most),
never a body, a tag, an address or a traceback. No address is read past the adapter's boundary.
"""
from __future__ import annotations

import argparse
import os
import re
import stat
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

if __package__ in (None, ""):          # run as a file: the repository root, as request_report.py does
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sender.buttondown import KEY_ENV, Buttondown  # noqa: E402
from sender.deliver import ProviderError, RateLimited, _call  # noqa: E402
from tools.national import counting  # noqa: E402

SITE_TZ = "America/Chicago"            # config/site.yml site_timezone (a test pins it)
NOTE_WINDOW = ("00:00", "10:00")       # the note's day through morning_note.sender.latest_send (a test pins it)
MIN_INTERVAL = 0.5                     # seconds between requests: at most 2 a second
ACCEPT_ENV = "COUNTS_ACCEPT_DROP"
OUT_NAME = "requests.json"
_KEY = re.compile(r"[!-~]{16,256}")
_TEMPLATES = ("/newsletters", "/subscribers", "/subscribers/{id}")
_HTTP = re.compile(r"HTTP ([1-5])[0-9]{2}")


class _Exit(Exception):
    """Stops the run with an exit code and one line of fixed text (to stderr)."""

    def __init__(self, code: int, text: str):
        super().__init__(text)
        self.code, self.text = code, text


class _Parser(argparse.ArgumentParser):
    def error(self, message):           # never argparse's exit 2 (that is "key"), never the bad argument echoed
        raise _Exit(1, "error: bad arguments (see --help)")


def _provider_text(exc: ProviderError) -> tuple[int, str]:
    """(exit code, fixed text) for an adapter error. Its text is method, template and what happened, built from
    constants and a status number; it is parsed here and rebuilt from the known templates, never echoed."""
    if isinstance(exc, RateLimited) or str(exc) == "rate limited":
        return 5, "error: Buttondown asked to slow down (rate limited)"
    text = str(exc)
    for t in _TEMPLATES:
        head = f"GET {t}: "
        if text.startswith(head):
            m = _HTTP.fullmatch(text[len(head):])
            if m and text.endswith(("HTTP 401", "HTTP 403")):
                return 2, "error: Buttondown refused the key"
            if m:
                return 5, f"error: Buttondown error (GET {t}: HTTP {m.group(1)}xx)"
            return 5, f"error: Buttondown error (GET {t})"
    return 5, "error: Buttondown error"


def _read_previous(path: str, today: str) -> dict[str, int]:
    try:
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size > counting.MAX_FILE:
            raise OSError
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as f:
            raw = f.read(counting.MAX_FILE + 1)
    except OSError:
        raise _Exit(3, "held: the previous requests.json is not valid") from None
    got = counting.parse_requests(raw, today=today)
    if got is None:
        raise _Exit(3, "held: the previous requests.json is not valid")
    return got.counts


def _check_out(out: str) -> str:
    try:
        st = os.lstat(out)
    except OSError:
        raise _Exit(1, "error: --out must be an existing folder") from None
    if not stat.S_ISDIR(st.st_mode):
        raise _Exit(1, "error: --out must be an existing folder")
    target = os.path.join(out, OUT_NAME)
    if os.path.lexists(target):
        raise _Exit(1, f"error: {OUT_NAME} is already in the --out folder")
    return target


def _write(target: str, raw: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(target, flags, 0o644)
    except OSError:
        raise _Exit(1, f"error: could not create {OUT_NAME}") from None
    with os.fdopen(fd, "wb") as f:
        f.write(raw)


def _run(argv, env, opener, now, sleep) -> int:
    ap = _Parser(prog="request_counts",
                 description=("Weekly request counts for What we cover (ADR 0016). Run by the counts job of "
                              "national-update.yml with a Subscribers: Read key in " + KEY_ENV + "."))
    ap.add_argument("--out", required=True, help="an existing folder; requests.json is created there on exit 0")
    ap.add_argument("--previous", help="the last published requests.json (leave out only when there is none)")
    args = ap.parse_args(argv)

    site_now = (now or datetime.now(ZoneInfo(SITE_TZ))).astimezone(ZoneInfo(SITE_TZ))
    if NOTE_WINDOW[0] <= site_now.strftime("%H:%M") < NOTE_WINDOW[1]:
        raise _Exit(4, f"note window: site time is {NOTE_WINDOW[0]} to {NOTE_WINDOW[1]} {SITE_TZ}; nothing read")
    today = site_now.date().isoformat()

    accept = env.get(ACCEPT_ENV, "")
    if accept not in ("true", "false", ""):
        raise _Exit(1, f"error: {ACCEPT_ENV} must be true or false")
    accept = accept == "true"

    key = env.get(KEY_ENV, "")
    if not (isinstance(key, str) and _KEY.fullmatch(key)):
        raise _Exit(2, f"error: {KEY_ENV} is missing or not a usable key")

    previous = _read_previous(args.previous, today) if args.previous is not None else {}
    target = _check_out(args.out)

    client = Buttondown(key, opener=opener, sleep=sleep, read_only=True, min_interval=MIN_INTERVAL)
    try:
        status = _call(sleep, client.newsletters_status)
        if status == 401:
            raise _Exit(2, "error: Buttondown refused the key")
        if status != 403:
            raise _Exit(2, "error: key too broad: GET /newsletters was not refused (want Subscribers: Read only)")
        rows = _call(sleep, client.subscribers)
    except ProviderError as e:
        code, text = _provider_text(e)
        raise _Exit(code, text) from None

    t = counting.tally(rows)
    if len(t.counts) > counting.MAX_IDS:
        raise _Exit(3, f"held: more than {counting.MAX_IDS} distinct request ids")
    new = counting.at_floor(t.counts)
    dropped = counting.held_by_drop(previous, new)
    if dropped and not accept:
        raise _Exit(3, "held: drop (the counts are empty or under half the last ones; purges or self-unsubscribes "
                       "can do this; dispatch with counts_accept_drop to accept)")
    _write(target, counting.dump_requests(today, new))
    print(f"request counts: {len(new)} governments at {counting.FLOOR} or more; taken {today}; "
          f"ignored req- tags: {int(t.ignored)}")
    if dropped:
        print("drop accepted (counts_accept_drop)")
    for line in counting.changes(previous, new):
        print(line)
    return 0


def main(argv: list[str] | None = None, env=None, opener=None, *, now: datetime | None = None, sleep=None) -> int:
    """`opener` (the adapter's HTTP layer), `now` (an aware datetime) and `sleep` are for tests."""
    import time
    try:
        return _run(sys.argv[1:] if argv is None else list(argv), os.environ if env is None else env, opener, now,
                    time.sleep if sleep is None else sleep)
    except _Exit as e:
        print(e.text, file=sys.stderr)
        return e.code
    except Exception:       # noqa: BLE001  us13-counts/log-injection: one fixed line, no traceback, no detail
        print("error: request counts failed", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
