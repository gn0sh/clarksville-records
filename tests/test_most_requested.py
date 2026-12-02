"""What we cover, US13 (tasks B-US13-4 and B-US13-5; architecture daylight-national 13.6, 13.8 and 13.14, ADR 0016;
design US13 addendum A1-A3, A6, A7; spec AC13.4-AC13.10): `read_requests`, the Most requested rows (alias max never a
sum, order, the floor again), "Added because you asked", the empty states, the site check digest/request-floor, the
build log (I-counts: no number about unreviewed ids), and the switch-off build.

Problem keys: us13-counts/floor (no count under 5 in any built file), us13-counts/membership-oracle (an unreviewed id
moves neither the page nor the log), national-switch/byte-identical.
The page tests run the national step's one call (`national_pages.run`) on a copy of config/national/ with a test
requested.yml and directory, and a temporary national root holding requests.json."""
import html
import json
import os
import re
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml

from conftest import FIXTURE, FIXTURE_DISTRICTS, FIXTURE_SEATS
from qa import site_checks as SC
from sitegen import build as build_mod, config
from sitegen import national as nat
from sitegen import national_copy as ncopy
from sitegen import national_pages as npg
from test_national_directory import CANT, LEGISTAR, changed
from test_national_pages import FRAME_WORDS, _SITE_CTX, leftover, main_text
from test_requested_config import requested_yaml
from tools.national import counting

BUILT_DAY = date(2026, 11, 19)
TAKEN = "2026-11-16"
CHECKED_URL = "https://www.census.gov/geographies/reference-files.html"


def place(gid, name, state):
    return {"id": gid, "name": name, "state": state, "checked": "2026-12-01", "checked_url": CHECKED_URL}


ALPHA = place("place-4100001", "Alpha city, Oregon", "OR")                       # not covered yet
SALEM = place("place-4164900", "Salem city, Oregon", "OR")                       # covered (Legistar), opened 2026-11
CITY = place("place-4715160", "Clarksville city, Tennessee", "TN")               # covered (daylight)
COUNTY = place("county-47125", "Montgomery County, Tennessee", "TN")             # covered (daylight)
CMCSS = place("sdu-4703030", "Clarksville-Montgomery County School District, Tennessee", "TN")   # can't cover
PAIR = place("sdu-4700001", "Example School District, Tennessee", "TN")          # can't cover (no `also`: 13.14)
PLACES = [ALPHA, SALEM, CITY, COUNTY, CMCSS, PAIR]
PAIR_ENTRY = changed(CANT, gov="sdu-4700001", body_name="Example Board of Education")
SALEM_ENTRY = changed(LEGISTAR, opened_after_requests="2026-11")
NAMES = {p["id"]: p["name"] for p in PLACES}

COUNTS = {"sdu-4703030": 12, "place-4100001": 9, "place-4164900": 9, "place-4715160": 9, "county-47125": 9,
          "sdu-4700001": 6, "sdu-4700002": 6,               # sdu-4700002 has no row: dropped, never added (6, not 12)
          "place-4799999": 50}                              # not in requested.yml: not shown, not counted, not logged
ORDER = ["sdu-4703030", "place-4100001", "place-4164900", "place-4715160", "county-47125", "sdu-4700001"]


def requests_bytes(counts=None, taken=TAKEN, **extra) -> bytes:
    doc = {"schema": counting.SCHEMA, "taken": taken, "floor": counting.FLOOR,
           "counts": COUNTS if counts is None else counts, **extra}
    return json.dumps(doc).encode()


def folder_with(tmp_path, places=PLACES, govs=(PAIR_ENTRY, SALEM_ENTRY)) -> Path:
    """A copy of config/national/ with `govs` added to directory.yml, requested.yml holding `places`, and the labels
    an Oregon row and a Pacific-time Legistar entry need."""
    folder = tmp_path / "national-config"
    shutil.copytree(nat.NATIONAL_DIR, folder)
    p = folder / "directory.yml"
    doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    doc["govs"].extend(govs)
    p.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    (folder / "requested.yml").write_text(requested_yaml(list(places)), encoding="utf-8")
    labels = folder / "page-labels.yml"
    labels.write_text(labels.read_text(encoding="utf-8").replace(
        "  state.TN: Tennessee\n", "  state.TN: Tennessee\n  state.OR: Oregon\n"
        "  tz.America/Los_Angeles: Pacific Time\n"), encoding="utf-8")
    return folder


def national_root(tmp_path, raw: bytes | None) -> Path:
    root = tmp_path / "national-data"
    (root / "bodies").mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (root / "requests.json").write_bytes(raw)
    return root


def run(tmp_path, folder, root, monkeypatch) -> str:
    """The national step's one call; returns digest/covered.html."""
    if root is None:
        monkeypatch.delenv(ncopy.ENV, raising=False)
    else:
        monkeypatch.setenv(ncopy.ENV, str(root))
    out = tmp_path / "site"
    out.mkdir(exist_ok=True)
    npg.run(out, build_mod.make_env(), _SITE_CTX(), councils=[], county_agendas=None,
            built_day=BUILT_DAY, counter=None, fixture=True, folder=folder)
    return (out / npg.COVERED).read_text(encoding="utf-8")


def section(html: str, heading: str) -> str:
    """The HTML between the <h2> named `heading` and the next <h2>."""
    m = re.search(rf"<h2>{re.escape(heading)}</h2>(.*?)<h2>", html, re.S)
    assert m, heading
    return m.group(1)


def rows_of(html: str) -> list[tuple[str, int]]:
    return [(g, int(n)) for g, n in re.findall(r'<li data-gov="([^"]+)">.*?data-requests="([0-9]+)"', html, re.S)]


@pytest.fixture(scope="module")
def L():
    return npg.load_page_labels()


@pytest.fixture
def built(tmp_path, monkeypatch, capsys):
    """The page with every reviewed row: the order and the unreviewed-id cases at once."""
    html = run(tmp_path, folder_with(tmp_path), national_root(tmp_path, requests_bytes()), monkeypatch)
    return {"html": html, "out": capsys.readouterr().out, "site": tmp_path / "site",
            "folder": tmp_path / "national-config"}


# --- the shared floor -------------------------------------------------------------------------------------------

def test_the_builder_and_the_site_check_use_the_one_floor():
    """FLOOR lives in tools/national/counting.py only; the builder imports it and the site check restates it."""
    assert npg.counting.FLOOR == counting.FLOOR == SC.REQUEST_FLOOR == 5
    assert not hasattr(npg, "FLOOR")


# --- rows (13.6) ------------------------------------------------------------------------------------------------

def test_page_order_is_covered_most_requested_added_then_cant_cover(built, L):
    heads = re.findall(r"<h2>(.*?)</h2>", built["html"])
    assert heads == [L["covered.h-covered"], L["covered.h-most"], L["covered.h-added"],
                     L["covered.h-cant"].replace("'", "&#39;")]


def test_rows_order_by_count_then_state_name_then_name_and_an_unreviewed_neighbour_adds_nothing(built):
    """AC13.4: count descending; ties by the state's name (Oregon before Tennessee), then the name. An unreviewed id
    beside a reviewed one (sdu-4700002 at 6) adds nothing: one row at 6, never 12."""
    assert rows_of(built["html"]) == [(g, 12 if g == "sdu-4703030" else 6 if g == "sdu-4700001" else 9)
                                      for g in ORDER]
    assert "12 requests" in built["html"] and built["html"].count("12 requests") == 1


def test_every_row_has_the_same_fields_and_no_rank_or_commentary(built, L):
    """AC13.10, design A1 and A7: name (a link only when covered), "state · status", "<n> requests"; nothing else."""
    most = section(built["html"], L["covered.h-most"])
    items = re.findall(r"<li data-gov=\"([^\"]+)\">(.*?)</li>", most, re.S)
    assert len(items) == len(ORDER)
    status = {"sdu-4703030": "lookup.status-cant", "sdu-4700001": "lookup.status-cant",
              "place-4100001": "lookup.status-not-yet"}
    for gid, body in items:
        parts = re.findall(r"<(a|span) ([^>]*)>", body)
        state = "Oregon" if gid.startswith("place-41") else "Tennessee"
        eyebrow = npg.label_text(L["body.eyebrow"], state=state,
                                 slot=L[status.get(gid, "lookup.status-covered")]).replace("'", "&#39;")
        assert f'<span class="eyebrow">{eyebrow}</span>' in body
        assert NAMES[gid] in body
        covered = gid not in status
        assert (parts[0][0] == "a") is covered, gid
        assert len(re.findall(r'class="digest-count"', body)) == 1
    for word in ("top", "leading", "winning", "verified", "#1"):
        assert not re.search(rf"\b{re.escape(word)}\b", main_text(most), re.I)


def test_note_and_date_sit_above_the_list(built, L):
    most = section(built["html"], L["covered.h-most"])
    note = L["covered.most-note"].replace("'", "&#39;")
    asof = '<time datetime="2026-11-16">November 16, 2026</time>'
    assert most.index(L["covered.most-what"]) < most.index(note) < most.index(asof) < most.index("<ul")
    assert f"<p>Counts as of {asof}.</p>" in most


def test_unreviewed_ids_reach_neither_the_page_nor_the_log(built):
    """I-counts (13.14): the build log is `most-requested: <k> listed` only; no waiting number."""
    assert "place-4799999" not in built["html"] and "50" not in main_text(built["html"])
    lines = [ln for ln in built["out"].splitlines() if "most-requested" in ln]
    assert lines == ["sitegen: national: most-requested: 6 listed"]
    assert "waiting" not in built["out"] and "place-4799999" not in built["out"]
    assert "::error::" not in built["out"] and "::warning::" not in built["out"]


def test_membership_oracle_golden_an_unreviewed_id_at_9_changes_neither_the_page_nor_the_log(tmp_path, monkeypatch,
                                                                                            capsys):
    """us13-counts/membership-oracle: the same build with and without an unreviewed id at 9 in requests.json gives
    byte-identical pages and the same log."""
    got = []
    for i, counts in enumerate((COUNTS, {**COUNTS, "place-4799998": 9})):
        sub = tmp_path / f"b{i}"
        sub.mkdir()
        html = run(sub, folder_with(sub), national_root(sub, requests_bytes(counts)), monkeypatch)
        log = [ln for ln in capsys.readouterr().out.splitlines() if "most-requested" in ln or "requests" in ln]
        got.append((html, log))
    assert got[0] == got[1]
    assert got[0][1] == ["sitegen: national: most-requested: 6 listed"]


def test_every_visible_string_is_a_label_or_source_text(built, L):
    directory, _flags, labels = nat.load_all(built["folder"])
    sources = {*NAMES.values(), *(g["body_name"] for g in directory.govs), "November 16, 2026", "November 2026"}
    sources |= {"Tennessee", "Oregon"}
    rest = leftover(main_text(built["html"]), [*L.values(), *labels.values(), *FRAME_WORDS], sources)
    assert re.fullmatch(r"[\s.,·:/]*", rest), rest.strip()[:300]


def _pair_rows(counts):
    """most_requested on an entry with an `also` id (defence in depth: load_requested now refuses a row for such an
    entry, 13.14, so only a unit test can reach this)."""
    d = nat.Directory(govs=(_gov("sdu-4700001", "cant-cover", ["sdu-4700002"]),), alias={"sdu-4700002": "sdu-4700001"})
    req = [nat.RequestedPlace("sdu-4700001", "Example School District, Tennessee", "TN", date(2026, 12, 1),
                              CHECKED_URL)]
    rows = npg.most_requested(req, counting.RequestCounts(taken=TAKEN, counts={k: v for k, v in counts.items()
                                                                                if v >= counting.FLOOR}),
                              d, {"state.TN": "Tennessee"})
    return [(r["id"], r["n"]) for r in rows]


def test_an_alias_pair_of_4_and_3_is_not_listed():
    """(4 and 3) is listed at 4, i.e. not at all (max, never a sum of 7)."""
    assert _pair_rows({"sdu-4700001": 4, "sdu-4700002": 3}) == []


def test_an_alias_pair_of_6_and_6_is_listed_at_6():
    assert _pair_rows({"sdu-4700001": 6, "sdu-4700002": 6}) == [("sdu-4700001", 6)]


def test_an_alias_alone_counts_for_its_entry():
    assert _pair_rows({"sdu-4700002": 7}) == [("sdu-4700001", 7)]


def test_a_requested_row_whose_entry_has_also_ids_stops_the_build_at_load(tmp_path, monkeypatch):
    """I-counts row 13: the counts job cannot read aliases, so the build refuses the row."""
    folder = folder_with(tmp_path, places=[PAIR], govs=(changed(PAIR_ENTRY, also=["sdu-4700002"]),))
    with pytest.raises(npg.NationalBuildError, match="also"):
        run(tmp_path, folder, None, monkeypatch)


def _gov(gid, status, also=(), state="TN"):
    return {"gov": gid, "also": list(also), "status": status, "state": state, "body_name": gid}


def test_most_requested_unit_max_floor_order_and_no_waiting_number():
    labels = {"state.TN": "Tennessee", "state.OR": "Oregon", "state.AL": "Alabama"}
    d = nat.Directory(govs=(_gov("sdu-4700001", "cant-cover", ["sdu-4700002"]),), alias={"sdu-4700002": "sdu-4700001"})
    req = [nat.RequestedPlace("sdu-4700001", "B district", "TN", date(2026, 12, 1), CHECKED_URL),
           nat.RequestedPlace("place-0100001", "Z town", "AL", date(2026, 12, 1), CHECKED_URL),
           nat.RequestedPlace("place-0100002", "A town", "AL", date(2026, 12, 1), CHECKED_URL),
           nat.RequestedPlace("place-4100001", "A city", "OR", date(2026, 12, 1), CHECKED_URL)]
    counts = counting.RequestCounts(taken=TAKEN, counts={"sdu-4700001": 8, "sdu-4700002": 5, "place-0100001": 8,
                                                         "place-0100002": 8, "place-4100001": 8, "county-01001": 9})
    rows = npg.most_requested(req, counts, d, labels)
    assert [(r["id"], r["n"]) for r in rows] == [("place-0100002", 8), ("place-0100001", 8), ("place-4100001", 8),
                                                 ("sdu-4700001", 8)]
    assert [r["status"] for r in rows] == ["not-covered-yet"] * 3 + ["cant-cover"]
    assert "county-01001" not in repr(rows)          # an unreviewed id: dropped, not counted
    # the floor applies again even if a count under it reached the builder another way
    low = counting.RequestCounts(taken=TAKEN, counts={"sdu-4700001": 4, "sdu-4700002": 3})
    assert npg.most_requested(req, low, d, labels) == []
    assert npg.most_requested(req, None, d, labels) == []


# --- empty states and 13.8 failure behaviour --------------------------------------------------------------------

def _none_file(html, L):
    most = section(html, L["covered.h-most"])
    assert f"<p>{L['covered.most-none-file']}</p>" in most
    assert L["covered.most-note"].replace("'", "&#39;") not in most and "Counts as of" not in most
    assert "<ul" not in most and "data-requests" not in html
    assert not re.search(r"\b0\b", main_text(most))           # never a zero


def test_no_national_root_says_counts_are_not_available_and_warns_nothing(tmp_path, monkeypatch, capsys, L):
    """13.8: no attested commit (the tier-2 rebuild too): no rows, never a zero."""
    _none_file(run(tmp_path, folder_with(tmp_path), None, monkeypatch), L)
    assert "requests.json" not in capsys.readouterr().out


def _symlink(tmp_path):
    real = tmp_path / "elsewhere.json"
    real.write_bytes(requests_bytes())
    root = national_root(tmp_path, None)
    os.symlink(real, root / "requests.json")
    return root


def _folder(tmp_path):
    root = national_root(tmp_path, None)
    (root / "requests.json").mkdir()
    return root


BAD = {
    "missing": (lambda t: national_root(t, None), "missing"),
    "symlink": (_symlink, "not-a-file"),
    "folder": (_folder, "not-a-file"),
    "too-large": (lambda t: national_root(t, b" " * (counting.MAX_FILE + 1)), "too-large"),
    "not-json": (lambda t: national_root(t, b"{not json"), "invalid"),
    "wrong-schema": (lambda t: national_root(t, requests_bytes(schema="daylight-requests/2")), "invalid"),
    "extra-key": (lambda t: national_root(t, requests_bytes(emails=["a@example.com"])), "invalid"),
    "taken-after-the-build-day": (lambda t: national_root(t, requests_bytes(taken="2026-11-20")), "invalid"),
    "bad-taken": (lambda t: national_root(t, requests_bytes(taken="2026-02-30")), "invalid"),
    "count-not-an-integer": (lambda t: national_root(t, requests_bytes({"sdu-4703030": "12"})), "invalid"),
    "count-a-float": (lambda t: national_root(t, requests_bytes({"sdu-4703030": 12.0})), "invalid"),
    "bad-id": (lambda t: national_root(t, requests_bytes({"place-47151600": 12})), "invalid"),
    "another-floor": (lambda t: national_root(t, json.dumps({"schema": counting.SCHEMA, "taken": TAKEN, "floor": 1,
                                                             "counts": {"sdu-4703030": 2}}).encode()), "invalid"),
}


@pytest.mark.parametrize("case", sorted(BAD))
def test_a_missing_or_refused_file_gives_the_no_file_state_and_one_fixed_warning(tmp_path, monkeypatch, capsys, L,
                                                                                    case):
    """13.6 and 13.8 "the file unreadable": None, one ::warning:: with a fixed word, the page's no-file state."""
    make, word = BAD[case]
    _none_file(run(tmp_path, folder_with(tmp_path), make(tmp_path), monkeypatch), L)
    warnings = [ln for ln in capsys.readouterr().out.splitlines() if "requests.json" in ln]
    assert warnings == [f"::warning::National pages: requests.json: {word}"]


def test_read_requests_never_raises_and_drops_counts_under_the_floor(tmp_path):
    assert npg.read_requests(None) is None
    root = national_root(tmp_path, requests_bytes({"sdu-4703030": 5, "sdu-4700001": 4}))
    got = npg.read_requests(root, BUILT_DAY)
    assert got == counting.RequestCounts(taken=TAKEN, counts={"sdu-4703030": 5})


def test_a_file_with_no_reviewed_row_at_5_says_so_with_the_note_and_date(tmp_path, monkeypatch, L):
    """13.8 / A3 row 2: heading, what, note, as-of, then covered.most-none; no row and no zero."""
    html = run(tmp_path, folder_with(tmp_path), national_root(tmp_path, requests_bytes({"place-4799999": 7})),
               monkeypatch)
    most = section(html, L["covered.h-most"])
    assert L["covered.most-what"] in most and "Counts as of" in most
    assert f"<p>{L['covered.most-none']}</p>" in most and "<ul" not in most and "data-requests" not in html


def test_an_empty_counts_file_is_the_none_state_too(tmp_path, monkeypatch, L):
    html = run(tmp_path, folder_with(tmp_path), national_root(tmp_path, requests_bytes({})), monkeypatch)
    assert f"<p>{L['covered.most-none']}</p>" in section(html, L["covered.h-most"])


def test_carried_forward_counts_keep_their_old_date_with_no_stale_word(tmp_path, monkeypatch, L):
    """13.8 rows 1-3 and 5 (counts skipped, failed, held, key revoked, push failed, a held drop): the previous file
    stays, so the page keeps the last counts and their date, however old (A3: honest by date alone)."""
    html = run(tmp_path, folder_with(tmp_path), national_root(tmp_path, requests_bytes(taken="2026-10-01")),
               monkeypatch)
    assert rows_of(html)[0] == ("sdu-4703030", 12)
    most = section(html, L["covered.h-most"])
    assert '<time datetime="2026-10-01">October 1, 2026</time>' in most
    assert not re.search(r"\b(stale|old|out of date)\b", main_text(most), re.I)


def test_a_requested_row_whose_state_has_no_label_stops_the_build_at_load(tmp_path, monkeypatch):
    folder = folder_with(tmp_path, places=[place("place-0100001", "Abbeville city, Alabama", "AL")])
    with pytest.raises(npg.NationalBuildError, match="state.AL"):
        run(tmp_path, folder, None, monkeypatch)
    assert not (tmp_path / "site" / "digest").exists()


def test_a_bad_requested_file_stops_the_build_at_load(tmp_path, monkeypatch):
    folder = folder_with(tmp_path, places=[dict(ALPHA, state="TN")])
    with pytest.raises(npg.NationalBuildError, match="requested.yml"):
        run(tmp_path, folder, None, monkeypatch)


# --- Added because you asked (AC13.9) ---------------------------------------------------------------------------

def test_added_lists_each_opened_entry_by_month_with_no_count_or_day(built, L):
    added = section(built["html"], L["covered.h-added"])
    assert L["covered.added-what"] in added
    rows = re.findall(r"<li>(.*?)</li>", added, re.S)
    assert len(rows) == 1 and "Salem City Council" in rows[0]
    assert '<span class="digest-opened">Opened <time datetime="2026-11">November 2026</time></span>' in rows[0]
    assert "data-requests" not in added and not re.search(r"\b[0-9]{1,2}\b(?![0-9])", main_text(added).replace(
        "2026", ""))


def test_added_is_newest_month_first_then_state_then_board():
    labels = {"state.TN": "Tennessee", "state.OR": "Oregon"}
    govs = [dict(_gov("place-4715160", "covered"), body_name="B council", opened_after_requests="2026-11"),
            dict(_gov("county-47125", "covered"), body_name="A commission", opened_after_requests="2026-11"),
            dict(_gov("place-4164900", "covered", state="OR"), body_name="Z council", opened_after_requests="2026-11"),
            dict(_gov("place-4100001", "covered", state="OR"), body_name="Y council", opened_after_requests="2027-01"),
            _gov("place-4100002", "covered", state="OR")]
    _d, flags, card_labels = nat.load_all()
    rows = npg.added_after_requests(nat.Directory(govs=tuple(govs)), flags, card_labels, labels)
    assert [r["board"] for r in rows] == ["Y council", "Z council", "A commission", "B council"]
    assert [r["month_words"] for r in rows] == ["January 2027", "November 2026", "November 2026", "November 2026"]


def test_none_added_says_none_yet(tmp_path, monkeypatch, L):
    html = run(tmp_path, folder_with(tmp_path, govs=(PAIR_ENTRY,), places=[CMCSS]),
               national_root(tmp_path, requests_bytes()), monkeypatch)
    added = section(html, L["covered.h-added"])
    assert f"<p>{L['covered.added-none']}</p>" in added and "<ul" not in added


# --- digest/request-floor ---------------------------------------------------------------------------------------

def _check(built):
    return SC.check_digest_request_floor(built["site"], built["folder"] / "requested.yml")


def test_site_check_passes_on_the_built_page(built):
    problems, note = _check(built)
    assert problems == [] and note.startswith("6 Most requested rows")


def _edit(path, old, new, count=1):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, count), encoding="utf-8")


@pytest.mark.parametrize("change", ["marker-4", "label-4", "both-4", "row-not-reviewed", "two-counts", "order"])
def test_site_check_fails_a_count_under_5_or_a_row_out_of_rule_on_covered(built, change):
    page = built["site"] / npg.COVERED
    if change == "marker-4":
        _edit(page, 'data-requests="6">6 requests', 'data-requests="4">6 requests')
    elif change == "label-4":
        _edit(page, 'data-requests="6">6 requests', 'data-requests="6">4 requests')
    elif change == "both-4":
        _edit(page, 'data-requests="6">6 requests', 'data-requests="4">4 requests')
    elif change == "row-not-reviewed":
        _edit(page, '<li data-gov="sdu-4700001">', '<li data-gov="sdu-4700002">')
    elif change == "two-counts":
        _edit(page, '<span class="digest-count" data-requests="6">6 requests</span>',
              '<span class="digest-count" data-requests="6">6 requests</span>'
              '<span class="digest-count" data-requests="6">6 requests</span>')
    else:
        _edit(page, 'data-requests="12">12 requests', 'data-requests="5">5 requests')
    problems, _note = _check(built)
    assert problems, change


def test_site_check_fails_a_repeated_row(built):
    """us13-page/dup-row: the same reviewed id twice (same count, so order and label totals still agree) fails."""
    page = built["site"] / npg.COVERED
    text = page.read_text(encoding="utf-8")
    row = re.search(r'<li data-gov="sdu-4700001">.*?</li>', text, re.S).group(0)
    _edit(page, row, row + row)
    problems, _note = _check(built)
    assert any("repeats an id" in p for p in problems), problems


def test_no_other_covered_label_reads_as_a_request_count():
    """us13-page/false-count: the site check counts every "{n} requests" form on digest/covered.html, so any other
    covered.* label (an empty state reworded to say "4 requests", say) would fail the build's check falsely, or hide
    a real one. Every covered.* label, as written and with its fields filled, holds no count form."""
    label = SC._row_count_re()
    assert label is not None
    labels = npg.load_page_labels()
    filled = {"date": "November 16, 2026", "month": "November 2026", "n": "7"}
    for key, text in labels.items():
        if not key.startswith("covered.") or key == "covered.most-row-count":
            continue
        for form in (text, npg.FIELD_RE.sub(lambda m: filled.get(m.group(1), m.group(0)), text)):
            assert not label.search(form), key
            assert not label.search(html.escape(form, quote=False)), key
    assert label.fullmatch(npg.label_text(labels["covered.most-row-count"], n=7))


@pytest.mark.parametrize("change", ["marker-elsewhere", "label-elsewhere", "label-outside-list", "json-copy",
                                    "zero"])
def test_site_check_fails_a_count_anywhere_else(built, change):
    site = built["site"]
    if change == "marker-elsewhere":
        _edit(site / npg.HOW, "</main>", '<span data-requests="7">7 requests</span></main>')
    elif change == "label-elsewhere":
        _edit(site / npg.HOW, "</main>", "<p>3 requests</p></main>")
    elif change == "label-outside-list":
        _edit(site / npg.COVERED, "</main>", "<p>2 requests</p></main>")
    elif change == "json-copy":
        (site / "digest" / "requests.json").write_bytes(requests_bytes())
    else:
        _edit(site / npg.COVERED, "</main>", "<p>0 requests</p></main>")
    problems, _note = _check(built)
    assert problems, change
    assert not any(re.search(r"\b[0-4] requests\b", p) for p in problems)     # problems never print a small count


def test_site_check_passes_a_build_with_no_digest_pages(tmp_path):
    (tmp_path / "index.html").write_text("<main>3 requests for proposals</main>", encoding="utf-8")
    assert SC.check_digest_request_floor(tmp_path) == ([], "0 Most requested rows, each 5 or more")


# --- the switch (national-switch/byte-identical) ----------------------------------------------------------------

def _full_build(out, national, root):
    saved, saved_env = config.SITE.get("national", "absent"), os.environ.get(ncopy.ENV)
    try:
        if national == "absent":
            config.SITE.pop("national", None)
        else:
            config.SITE["national"] = {**(saved if isinstance(saved, dict) else {}), "enabled": national}
        if root is None:
            os.environ.pop(ncopy.ENV, None)
        else:
            os.environ[ncopy.ENV] = str(root)
        build_mod.build(FIXTURE, out, internal=True, seats_path=FIXTURE_SEATS, districts_path=FIXTURE_DISTRICTS,
                        target="pages", today=BUILT_DAY)
    finally:
        if saved == "absent":
            config.SITE.pop("national", None)
        else:
            config.SITE["national"] = saved
        if saved_env is None:
            os.environ.pop(ncopy.ENV, None)
        else:
            os.environ[ncopy.ENV] = saved_env
    return {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}


def test_switch_off_is_byte_identical_whatever_the_counts_file_holds(tmp_path):
    root = national_root(tmp_path, requests_bytes({"place-4715160": 9}))
    off = _full_build(tmp_path / "off" / "site", False, root)
    absent = _full_build(tmp_path / "absent" / "site", "absent", None)
    assert off == absent
    assert not any(b"data-requests" in b or b"Most requested" in b for b in off.values())


def test_switch_on_full_build_passes_the_site_check_with_counts(tmp_path):
    """The shipped requested.yml (no rows yet): the full build reads the file and lists nothing; the check passes."""
    root = national_root(tmp_path, requests_bytes({"place-4715160": 9}))
    on = _full_build(tmp_path / "on" / "site", True, root)
    page = on[npg.COVERED].decode()
    assert "Counts as of" in page and "data-requests" not in page
    assert SC.check_digest_request_floor(tmp_path / "on" / "site")[0] == []
