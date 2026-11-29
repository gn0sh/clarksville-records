"""note-window/built-before-cutoff: the note for day D covers [D-1 07:00, D 07:00) site time (morning_note.cutoff),
but the one run that mails it is the 03:07 clock's, which collects and builds at about 03:10 to 04:40 (ADR 0014; the
emails are then fixed and scheduled for 07:00). A document first fetched after that build and before 07:00 (a late
backstop run, a hand-started run) belongs to D's window, which is already mailed, and never to D+1's: it is in no
email on any day.
"""
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT)]
from sitegen import config, morning  # noqa: E402

TZ = ZoneInfo("America/Chicago")
D = date(2026, 11, 30)
URL = "https://example.org/agenda.pdf"
DOC = {"url": URL, "entries": [morning._entry(id="county/meeting/x/agenda", kind="document", body="county",
                                              body_name="Montgomery County Commission", title="x", title_ours=True,
                                              lists=["seats"], seat_body="district", recorded="Agenda posted")]}


def _ids(day, docs, first):
    return [e["id"] for e in morning.day(day, docs, first, config.SITE, data_as_of="2026-11-30")["entries"]]


def test_a_document_first_fetched_between_the_clock_build_and_0700_is_in_no_mailed_note():
    assert config.SITE["morning_note"]["cutoff"] == "07:00" and config.SITE["morning_note"]["sender"]["send_at"] == "07:00"
    fetched = datetime(2026, 11, 30, 5, 30, tzinfo=TZ)               # a second collecting run at 05:30 on D
    assert morning.note_day(fetched, "07:00", "America/Chicago") == D
    # what the 03:07 clock's run built and scheduled for D: the document did not exist yet
    assert _ids(D, [], {}) == []
    # the next morning's note (the only later email) starts at D 07:00, so it leaves the document out
    assert _ids(D + timedelta(days=1), [DOC], {URL: fetched}) == []
    # only a rebuild of D's note has it, and D's emails were fixed at about 04:40
    assert _ids(D, [DOC], {URL: fetched}) == ["county/meeting/x/agenda"]


def test_windows_tile_time_with_no_gap_or_overlap_across_both_dst_changes():
    for start in (datetime(2027, 3, 12, 0, 0, tzinfo=TZ), datetime(2027, 11, 5, 0, 0, tzinfo=TZ)):
        t = start.astimezone(ZoneInfo("UTC"))
        for _ in range(4 * 24 * 4):                                 # four days in 15-minute steps
            day = morning.note_day(t, "07:00", "America/Chicago")
            holds = [d for d in (day - timedelta(days=1), day, day + timedelta(days=1))
                     if morning.window(d, "07:00", "America/Chicago")[0] <= t < morning.window(d, "07:00", "America/Chicago")[1]]
            assert holds == [day], (t, holds)
            t += timedelta(minutes=15)
