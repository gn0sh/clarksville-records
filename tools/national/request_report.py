"""Count "Request it" taps per government from Buttondown (architecture daylight-national section 6; task B12).

Run on Brian's PC, never in Actions: it needs his Buttondown key in the environment variable BUTTONDOWN_API_KEY.
Steps in PowerShell, from the repository folder; the key is typed hidden and never on a command line,
so it is not in the shell history:
    python -m pip install -r requirements.txt          (once; into the Python itself, not --user: -I skips the user folder)
    $env:BUTTONDOWN_API_KEY = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString "Buttondown key")).Password
    python -I tools\\national\\request_report.py
    Remove-Item Env:BUTTONDOWN_API_KEY

Counts the `req-<gov id>` tags of confirmed (type "regular") subscribers only, one per subscriber per government; an
`also` id in config/national/directory.yml counts for its entry's id. A valid id with no directory entry (a Not
covered yet government) is counted in a second section, "not in the directory" (architecture 13.11); a tag that is
not a valid id, or an id of a subscriber naming more than 20 governments (us13-counts/tag-stuffing), is ignored and only the
number ignored is printed (security finding 11, national/form-abuse). The counting is tools/national/counting.py
(`tally`). The 20-government cap and the ignored number are this report's only (I-counts B3, architecture 13.14):
the weekly counts job counts reviewed ids with no cap (`count_reviewed`), so the published count of a reviewed id
can exceed this report's count of it. The counts are advisory: anyone can tag a known
email (finding 2). An id at 5 or more with no row in config/national/requested.yml is marked "waiting for review"
(I-counts, architecture 13.14): this report is the only place such ids appear, so Brian passes only those ids, never
a count, to the team for a requested.yml row PR. Nothing in the counts job or the build reads this list. It never
prints or writes an email address or the key, reads no GoatCounter, and writes no file.
The subscriber list is read through the sender's Buttondown adapter (sender/buttondown.py: https to api.buttondown.com
only, every page, rows checked against the listing's count, paced, addresses dropped at the boundary). Needs PyYAML
and Jinja2 (sitegen.national loads the directory), hence the pip step.
"""
from __future__ import annotations

import argparse
import http.client
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sender.buttondown import KEY_ENV, Buttondown  # noqa: E402
from sender.deliver import ProviderError, RateLimited  # noqa: E402
from tools.national import counting  # noqa: E402

PREFIX = counting.PREFIX
HEADER = "advisory: anyone can tag a known email"
IGNORED_LABEL = "ignored req- tags (not a valid id, or more than 20 governments on one subscriber)"
OTHERS_HEADING = "not in the directory (valid ids with no entry yet):"
WAITING = "waiting for review"           # an id at FLOOR or more with no requested.yml row (I-counts, 13.14)
_KEY = re.compile(r"[!-~]{16,256}")
# works in Windows PowerShell 5.1 and in PowerShell 7, and the typed key is not recorded by a transcript
KEY_STEP = f"$env:{KEY_ENV} = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString \"Buttondown key\")).Password"
RUN_STEP = "python -I tools\\national\\request_report.py"
STEPS = (f"Steps (PowerShell): python -m pip install -r requirements.txt (once); {KEY_STEP}; {RUN_STEP}; "
         f"Remove-Item Env:{KEY_ENV}")


def count_requests(rows, known: dict[str, str]) -> counting.Tally:
    """The tally (`tools/national/counting.py`, this report's only; the counts job has no cap, so its published count
    of a reviewed id can exceed this one): `counts` per directory entry,
    `others` per valid id with no directory entry (13.11), `ignored` (not a valid id, or an id of a subscriber naming
    more than 20 governments), `subscribers` (confirmed, type "regular", read). `rows` are the adapter's reduced
    subscribers ({"id", "type", "tags", "metadata"}); `known` maps every directory id and `also` id to its entry's id. A
    subscriber counts once per government, whichever of its ids it tagged."""
    return counting.tally(rows, known)


def _rows(counts, names: dict[str, str], reviewed) -> list[str]:
    def mark(gov, n):
        return f"  ({WAITING})" if n >= counting.FLOOR and gov not in reviewed else ""
    return [f"{n:5d}  {gov}  {names.get(gov, '')}".rstrip() + mark(gov, n)
            for gov, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def render(t: counting.Tally, names: dict[str, str], reviewed=()) -> str:
    """The report text. `reviewed`: the requested.yml ids; an id at FLOOR or more not among them is marked."""
    reviewed = frozenset(reviewed)
    lines = [f"Request report ({HEADER})", f"confirmed subscribers read: {t.subscribers}",
             f"{IGNORED_LABEL}: {t.ignored}"]
    lines += _rows(t.counts, names, reviewed) or ["no requests for any government in the directory"]
    lines.append(OTHERS_HEADING)
    lines += _rows(t.others, {}, reviewed) or ["none"]
    return "\n".join(lines)


def _fail(text: str) -> int:
    print(f"error: {text}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None, env=None, opener=None) -> int:
    """`opener` is for tests (the adapter's HTTP layer); the default is the adapter's own https-only opener."""
    ap = argparse.ArgumentParser(
        prog="request_report.py",
        description=("Counts req-<government id> tags among confirmed Buttondown subscribers. Run on Brian's PC with his "
                     f"key in the environment variable {KEY_ENV}; never in Actions. Advisory only: anyone can tag a known "
                     "email. Valid ids not in config/national/directory.yml are listed in their own section; "
                     "invalid ones are ignored (the number is printed). Prints no email address and writes no file."),
        epilog=STEPS)
    ap.parse_args(argv)
    env = os.environ if env is None else env
    key = env.get(KEY_ENV, "")
    if not _KEY.fullmatch(key):
        print(f"error: set {KEY_ENV} to your Buttondown API key", file=sys.stderr)
        return 2
    try:
        from sitegen.national import NationalConfigError, load_directory, load_requested
    except ImportError:
        return _fail("PyYAML or Jinja2 is missing: run python -m pip install -r requirements.txt")
    try:
        directory = load_directory()
        reviewed = {r.id for r in load_requested(directory=directory)}
    except NationalConfigError as e:      # names the file, the entry and the key; never a subscriber or the key
        return _fail(str(e))
    names = {g["gov"]: g["body_name"] for g in directory.govs}
    known = {**{a: gov for a, gov in directory.alias.items()}, **{g: g for g in names}}
    try:
        rows = Buttondown(key, opener=opener).subscribers()
    except RateLimited:
        return _fail("Buttondown asked to slow down; try again in a minute")
    except ProviderError as e:
        # the adapter's text is method, path template and status; only the status class is echoed, as fixed text
        if str(e).endswith(("HTTP 401", "HTTP 403")):
            return _fail("Buttondown refused the key (check it)")
        return _fail("could not read the subscriber list from Buttondown")
    except (ValueError, OSError, http.client.HTTPException, RecursionError):
        return _fail("could not read the subscriber list from Buttondown")
    print(render(count_requests(rows, known), names, reviewed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
