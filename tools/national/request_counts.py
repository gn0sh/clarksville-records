"""The weekly request counts for What we cover (architecture daylight-national 13.3 and 13.4, ADR 0016; task B-US13-1).

Run only by the `counts` job of `.github/workflows/national-update.yml` (environment `request-counts`, main only),
with a Buttondown key scoped to Subscribers: Read in BUTTONDOWN_API_KEY. Standard library only; the job installs
nothing and launches it the note job's way, with the repository root as the only added path:

    python -I -S -X pycache_prefix="$pc" -c 'import sys; sys.path.insert(0, sys.argv[1]);
        from tools.national.request_counts import main; sys.exit(main(sys.argv[2:]))' \\
        "$ROOT" --out "$OUT" --requested "$ROOT/config/national/requested.yml" (--previous "$PREV" | --no-previous)

`--requested FILE` (required; I-counts, architecture 13.14): the run's own checkout of config/national/requested.yml.
Read with `counting.reviewed_ids` before any request; missing, a link, not a regular file or not in canonical form is
exit 1 with nothing read, and so is more than 5,000 rows (`counting.MAX_IDS`). Only ids with a row there are ever
counted, written or printed (us13-counts/membership-oracle).
`--out DIR`: an existing folder; `DIR/requests.json` is created there on exit 0 only (never overwritten), through a
temporary file in the same folder linked into place, so a failure never leaves it behind.
Exactly one of (us13-counts/zero-out-guard: neither is exit 1, so the drop guard can never be left off by mistake):
`--previous FILE`: the gate's `N` copy of `data/national/requests.json`;
`--no-previous`: N holds no such file (the first count; the guard has nothing to compare with).
COUNTS_ACCEPT_DROP (environment, the dispatch input `counts_accept_drop`): exactly "true" accepts a held drop;
"false" or empty does not; anything else is exit 1.

In order: (1) the note window, site time [00:00, 10:00) America/Chicago: exit 4, nothing read (checked again before
each read by id, us13-counts/note-window: exit 4, nothing written); the key; (0b) the reviewed ids of --requested,
more than 5,000 rows exits 1; the previous file, validated with the builder's rules (`counting.parse_requests`):
invalid exits 3; (0) GET
/v1/newsletters and then GET /v1/emails must each answer 403 (a key scoped to Subscribers: Read is refused there;
us13-counts/key-scope-unenforced, security L1): 401 exits 2 "refused", a 5xx exits 5, any other answer exits 2 "key
too broad", and in every case no subscriber is read; (2) every regular subscriber read by id through the read-only
adapter at 2 requests a second; (3) the count (`counting.count_reviewed`: one count per regular subscriber per
reviewed id, no cap; any other tag is skipped first, so nothing about unreviewed or invalid tags, however many, can
change an output: I-counts B1 and B2, architecture 13.14), in memory only; (4) the previous file kept to the reviewed
ids, then the floor (5) on both; (5) the zero-out guard: an emptied set or a sum under half the previous exits 3
unless COUNTS_ACCEPT_DROP is "true"; (6) the file, then the summary, `new` and `jump` lines, all about reviewed ids
only. The 20-government cap and the "ignored" number belong to Brian's report (`counting.tally`), never to this job.

Exit codes: 0 written; 1 anything else (bad arguments, --help, --requested refused or over 5,000 rows, the output
already there, an unexpected failure); 2 key missing, refused or too broad; 3 held (drop, or an invalid previous
file; only these); 4 note window; 5 Buttondown error, rate limited beyond the adapter's three waits, or the adapter's
volume limits (more subscribers than its cap, an answer over its size limit, too many pages: architecture 13.13 P7).

Output (us13-counts/log-injection, I-counts): only reviewed ids that passed the id rule, with counts at or above the
floor, are ever printed or written (the job's log is public, so no unreviewed id, no count under the floor and no
ignored, capped or total number is: us13-counts/membership-oracle; Brian's request_report.py prints those on his
screen); every error is one line of fixed text (the adapter's method, path template
and status class at most), never a body, a tag, an address or a traceback. No address is read past the adapter's boundary.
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
_TEMPLATES = ("/newsletters", "/emails", "/subscribers", "/subscribers/{id}")
_HTTP = re.compile(r"HTTP ([1-5])[0-9]{2}")


class _Exit(Exception):
    """Stops the run with an exit code and one line of fixed text (to stderr)."""

    def __init__(self, code: int, text: str):
        super().__init__(text)
        self.code, self.text = code, text


class _Parser(argparse.ArgumentParser):
    def error(self, message):           # never argparse's exit 2 (that is "key"), never the bad argument echoed
        raise _Exit(1, "error: bad arguments (see --help)")

    def exit(self, status=0, message=None):     # --help prints, then exit 1: only a written file is exit 0
        raise _Exit(1, "help printed; nothing counted")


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
    """us13-counts/exit-contract: the bytes go to a new temporary file in the same folder, which is then linked to
    the target (os.link never replaces an existing name) and removed. The target appears whole or not at all; on any
    failure neither the target nor the temporary file is left behind."""
    tmp = os.path.join(os.path.dirname(target), f".{OUT_NAME}.{os.urandom(8).hex()}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    linked = False
    try:
        fd = os.open(tmp, flags, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, target)
        linked = True
        os.unlink(tmp)
    except BaseException as exc:
        for name in ((target,) if linked else ()) + (tmp,):
            try:
                os.unlink(name)
            except OSError:
                pass
        if not isinstance(exc, Exception):
            raise
        raise _Exit(1, f"error: could not create {OUT_NAME}") from None


def _scope(status: int, t: str) -> None:
    """us13-counts/key-scope-unenforced (L1): a key scoped to Subscribers: Read must be refused (403) at `t`."""
    if status == 401:
        raise _Exit(2, "error: Buttondown refused the key")
    if 500 <= status <= 599:        # an outage, not a scope: never send Brian to rotate a good key
        raise _Exit(5, f"error: Buttondown error (GET {t}: HTTP 5xx)")
    if status != 403:
        raise _Exit(2, f"error: key too broad: GET {t} was not refused (want Subscribers: Read only)")


def _site_now(clock) -> datetime:
    return clock().astimezone(ZoneInfo(SITE_TZ))


def _check_window(site_now: datetime) -> None:
    if NOTE_WINDOW[0] <= site_now.strftime("%H:%M") < NOTE_WINDOW[1]:
        raise _Exit(4, f"note window: site time is {NOTE_WINDOW[0]} to {NOTE_WINDOW[1]} {SITE_TZ}; nothing read")


def _run(argv, env, opener, clock, sleep) -> int:
    ap = _Parser(prog="request_counts",
                 description=("Weekly request counts for What we cover (ADR 0016). Run by the counts job of "
                              "national-update.yml with a Subscribers: Read key in " + KEY_ENV + "."))
    ap.add_argument("--out", required=True, help="an existing folder; requests.json is created there on exit 0")
    prev = ap.add_mutually_exclusive_group(required=True)
    prev.add_argument("--previous", metavar="FILE", help="the last published requests.json")
    prev.add_argument("--no-previous", action="store_true", help="there is no published requests.json yet")
    ap.add_argument("--requested", required=True, metavar="FILE",
                    help="the checkout's config/national/requested.yml: only its ids are written or printed")
    args = ap.parse_args(argv)

    site_now = _site_now(clock)
    _check_window(site_now)
    today = site_now.date().isoformat()

    accept = env.get(ACCEPT_ENV, "")
    if accept not in ("true", "false", ""):
        raise _Exit(1, f"error: {ACCEPT_ENV} must be true or false")
    accept = accept == "true"

    key = env.get(KEY_ENV, "")
    if not (isinstance(key, str) and _KEY.fullmatch(key)):
        raise _Exit(2, f"error: {KEY_ENV} is missing or not a usable key")

    try:
        rows_reviewed = counting.reviewed_ids(args.requested)
    except counting.RequestedFormError:
        raise _Exit(1, "error: --requested is not a regular requested.yml in canonical form") from None
    if len(rows_reviewed) > counting.MAX_IDS:       # a property of the reviewed file only (I-counts B2)
        raise _Exit(1, f"error: --requested has more than {counting.MAX_IDS} rows")
    reviewed = frozenset(rows_reviewed)
    previous = {} if args.no_previous else _read_previous(args.previous, today)
    target = _check_out(args.out)

    client = Buttondown(key, opener=opener, sleep=sleep, read_only=True, min_interval=MIN_INTERVAL)
    try:
        for where, probe in (("/newsletters", client.newsletters_status), ("/emails", client.emails_status)):
            _scope(_call(sleep, probe), where)
        rows = _call(sleep, client.subscribers, lambda: _check_window(_site_now(clock)))
    except ProviderError as e:
        code, text = _provider_text(e)
        raise _Exit(code, text) from None

    # reviewed ids only, no cap (I-counts B1, B2): never counting.tally, whose cap is Brian's report's
    new = counting.at_floor(counting.count_reviewed(rows, reviewed))
    previous = {gid: n for gid, n in previous.items() if gid in reviewed}   # a removed row neither holds nor prints
    dropped = counting.held_by_drop(previous, new)
    if dropped and not accept:
        raise _Exit(3, "held: drop (the counts are empty or under half the last ones; purges or self-unsubscribes "
                       "can do this; dispatch with counts_accept_drop to accept)")
    lines = [f"request counts: {len(new)} governments at {counting.FLOOR} or more; taken {today}"]
    if dropped:
        lines.append("drop accepted (counts_accept_drop)")
    lines += counting.changes(previous, new, reviewed=reviewed)
    text = "".join(line + "\n" for line in lines)
    _write(target, counting.dump_requests(today, new, reviewed=reviewed))
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except BaseException:               # exit 0 only with the file and the log; anything else leaves no file
        try:
            os.unlink(target)
        except OSError:
            pass
        raise
    return 0


def main(argv: list[str] | None = None, env=None, opener=None, *, now: datetime | None = None, sleep=None,
         clock=None) -> int:
    """`opener` (the adapter's HTTP layer), `now` (an aware datetime: a fixed clock), `clock` (a callable returning
    an aware datetime, read at the start and before each read by id) and `sleep` are for tests."""
    import time
    if clock is None:
        clock = (lambda: now) if now is not None else (lambda: datetime.now(ZoneInfo(SITE_TZ)))
    try:
        return _run(sys.argv[1:] if argv is None else list(argv), os.environ if env is None else env, opener, clock,
                    time.sleep if sleep is None else sleep)
    except _Exit as e:
        print(e.text, file=sys.stderr)
        return e.code
    except Exception:       # noqa: BLE001  us13-counts/log-injection: one fixed line, no traceback, no detail
        print("error: request counts failed", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
