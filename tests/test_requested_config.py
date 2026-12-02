"""US13 config (tasks B-US13-3 and B-US13-5; architecture daylight-national 13.5, 13.9 and 13.14, ADR 0016):
config/national/requested.yml (the reviewed Most requested rows, and its canonical form, which the counts job's
reader `counting.reviewed_ids` and `load_requested` must read alike), the directory key `opened_after_requests`, and
config/site.yml `national.share_url`. Every refusal of 13.5 is one case here."""
import json
from datetime import date

import pytest
import yaml

from sitegen import config
from sitegen import national as nat
from sitegen import national_pages as npg
from sitegen.national_guards import allowed_url
from test_national_directory import CANT, COVERED, LABELS, LEGISTAR, changed, load, write_dir
from test_request_counts import REFUSED_TEXTS
from tools.national import counting

TODAY = date(2026, 12, 15)
SALEM = {"id": "place-4164900", "name": "Salem city, Oregon", "state": "OR", "checked": "2026-12-10",
         "checked_url": "https://tigerweb.geo.census.gov/tigerwebmain/Files/acs25/tigerweb_acs25_place_or.html"}
CMCSS = {"id": "sdu-4703030", "name": "Clarksville-Montgomery County School District, Tennessee", "state": "TN",
         "checked": "2026-12-10", "checked_url": "https://www.census.gov/geographies/reference-files.html"}


def _value(key, v) -> str:
    """A YAML value as a reviewer writes it: plain when it reads back the same (a `checked` day plain too), else
    JSON (a bad value a row check must refuse first)."""
    if isinstance(v, str):
        if key == "checked" and counting._day_ok(v):
            return v
        try:
            if v and yaml.safe_load(f"k: {v}") == {"k": v} and not v.startswith(("'", '"', "-", "&", "*", "!")):
                return v
        except (yaml.YAMLError, ValueError):
            pass
    return json.dumps(v)


def requested_yaml(rows, **top) -> str:
    """requested.yml in canonical form (counting.parse_reviewed): `  - id:` first, then `    <key>:` lines."""
    lines = [f"schema: {top.pop('schema', 'daylight-requested/1')}"]
    if "places" in top:
        lines.append("places: " + json.dumps(top.pop("places")))
    else:
        lines.append("places:" if rows else "places: []")
        for r in rows:
            if not isinstance(r, dict):
                lines.append(f"  - {json.dumps(r)}")
                continue
            keys = sorted(r, key=lambda k: k != "id")
            for i, k in enumerate(keys):
                lines.append(("  - " if i == 0 else "    ") + f"{k}: {_value(k, r[k])}")
    lines += [f"{k}: {json.dumps(v)}" for k, v in top.items()]
    return "\n".join(lines) + "\n"


def write_requested(tmp_path, rows, **top):
    p = tmp_path / "requested.yml"
    p.write_text(requested_yaml(list(rows), **top), encoding="utf-8")
    return p


def load_req(tmp_path, *places, directory=None, **top):
    d = directory if directory is not None else nat.Directory(govs=())
    return nat.load_requested(write_requested(tmp_path, list(places), **top), directory=d, today=TODAY)


# --- requested.yml ----------------------------------------------------------------------------------------------

def test_shipped_requested_file_loads():
    got = nat.load_requested(directory=nat.load_all()[0])
    assert isinstance(got, tuple)
    for r in got:
        assert nat.id_layer(r.id) and allowed_url(r.checked_url, "census") == r.checked_url


def test_a_good_file_loads_in_file_order_with_dates(tmp_path):
    got = load_req(tmp_path, SALEM, CMCSS)
    assert [r.id for r in got] == ["place-4164900", "sdu-4703030"]
    assert got[0] == nat.RequestedPlace(id="place-4164900", name="Salem city, Oregon", state="OR",
                                        checked=date(2026, 12, 10), checked_url=SALEM["checked_url"])


def test_an_id_may_also_be_a_directory_entry(tmp_path):
    d = load(tmp_path, LEGISTAR)
    assert [r.id for r in load_req(tmp_path, SALEM, directory=d)] == ["place-4164900"]


def test_an_empty_list_loads(tmp_path):
    assert load_req(tmp_path) == ()


# --- the canonical form (I-counts, 13.14): the counts job's reader and the builder agree -------------------------

def test_the_shipped_file_reads_the_same_in_the_job_and_the_build():
    got = nat.load_requested(directory=nat.load_all()[0])
    assert counting.reviewed_ids(nat.REQUESTED_PATH) == tuple(r.id for r in got)


def _fixture_file(tmp_path, text):
    p = tmp_path / "requested.yml"
    p.write_bytes(text.encode("utf-8"))
    return p


COUNTY = changed(CMCSS, id="county-47125", name="Montgomery County, Tennessee")
PARITY = {
    "empty": ("schema: daylight-requested/1\nplaces: []\n", ()),
    "one-row": (requested_yaml([SALEM]), ("place-4164900",)),
    "three-rows": (requested_yaml([SALEM, CMCSS, COUNTY]), ("place-4164900", "sdu-4703030", "county-47125")),
    "comments-holding-id": ("# id: place-4748000\n" + requested_yaml([SALEM]).replace(
        "  - id: place-4164900", "  # - id: county-47125\n  - id: place-4164900   # id: place-4748000\n"
        "    # id: sdu-4703030"), ("place-4164900",)),
    "crlf": (requested_yaml([SALEM, CMCSS]).replace("\n", "\r\n"), ("place-4164900", "sdu-4703030")),
}


@pytest.mark.parametrize("name", sorted(PARITY))
def test_reviewed_ids_equals_load_requested_on_each_fixture(tmp_path, name):
    text, ids = PARITY[name]
    p = _fixture_file(tmp_path, text)
    got = nat.load_requested(p, directory=nat.Directory(govs=()), today=TODAY)
    assert counting.reviewed_ids(p) == tuple(r.id for r in got) == ids


@pytest.mark.parametrize("name", sorted(REFUSED_TEXTS))
def test_a_file_the_job_refuses_is_refused_by_load_requested_too(tmp_path, name):
    """A quoted id, a flow-style row, `id :`, a tab, ...: the job exits 1 (tests/test_request_counts.py) and the
    build stops, so the two can never read different ids."""
    p = _fixture_file(tmp_path, REFUSED_TEXTS[name])
    with pytest.raises(counting.RequestedFormError):
        counting.reviewed_ids(p)
    with pytest.raises(nat.NationalConfigError):
        nat.load_requested(p, directory=nat.Directory(govs=()), today=TODAY)


@pytest.mark.parametrize("variant", ["quoted-id", "flow-row", "space-before-colon", "tab"])
def test_a_valid_row_in_another_yaml_form_is_refused_by_load_requested(tmp_path, variant):
    """The same good row as YAML a reviewer might write: YAML reads it, the counts job would not, so the build
    stops (the error names the file and `places`)."""
    canon = requested_yaml([SALEM])
    text = {"quoted-id": canon.replace("  - id: place-4164900", '  - id: "place-4164900"'),
            "flow-row": "schema: daylight-requested/1\nplaces:\n  - " + json.dumps(SALEM) + "\n",
            "space-before-colon": canon.replace("  - id: place-4164900", "  - id : place-4164900"),
            "tab": "#\ta comment with a tab\n" + canon}[variant]
    assert yaml.safe_load(text)["places"][0]["id"] == "place-4164900"          # YAML would read the row
    with pytest.raises(nat.NationalConfigError) as e:
        nat.load_requested(_fixture_file(tmp_path, text), directory=nat.Directory(govs=()), today=TODAY)
    assert "requested.yml: file: places: " in str(e.value)


def test_a_yaml_duplicate_places_key_cannot_hide_a_row_from_the_build(tmp_path):
    text = requested_yaml([SALEM]) + "places: []\n"
    with pytest.raises(nat.NationalConfigError):
        nat.load_requested(_fixture_file(tmp_path, text), directory=nat.Directory(govs=()), today=TODAY)


def test_a_row_whose_directory_entry_has_also_ids_stops_the_build(tmp_path):
    """I-counts row 13: the counts job cannot read aliases, so a reviewed row may not name an entry with `also`."""
    d = load(tmp_path, changed(LEGISTAR, also=["place-4164901"]))
    with pytest.raises(nat.NationalConfigError) as e:
        load_req(tmp_path, SALEM, directory=d)
    assert ": id: " in str(e.value) and "also" in str(e.value)
    assert [r.id for r in load_req(tmp_path, SALEM, directory=load(tmp_path, LEGISTAR))] == ["place-4164900"]


@pytest.mark.parametrize("place, key", [
    (changed(SALEM, extra="x"), "extra"),
    (changed(SALEM, id=...), "id"),
    (changed(SALEM, name=...), "name"),
    (changed(SALEM, state=...), "state"),
    (changed(SALEM, checked=...), "checked"),
    (changed(SALEM, checked_url=...), "checked_url"),
    (changed(SALEM, id="place-41649"), "id"),                    # a GEOID too short for the layer
    (changed(SALEM, id="place-416490000"), "id"),
    (changed(SALEM, id="town-4164900"), "id"),
    (changed(SALEM, id=4164900), "id"),
    (changed(SALEM, state="WA"), "state"),                       # not the id's state (41 is Oregon)
    (changed(SALEM, state="Oregon"), "state"),
    (changed(SALEM, name=""), "name"),
    (changed(SALEM, name="Salem‮city"), "name"),           # a bidi override: fails clean_text
    (changed(SALEM, name="Salem\ncity"), "name"),
    (changed(SALEM, name="Salem  city"), "name"),                # clean_text would change it
    (changed(SALEM, name=" Salem city"), "name"),
    (changed(SALEM, name="x" * 121), "name"),
    (changed(SALEM, name=12), "name"),
    (changed(SALEM, checked="2026-12-32"), "checked"),
    (changed(SALEM, checked="2026-12-16"), "checked"),           # after today
    (changed(SALEM, checked_url="http://tigerweb.geo.census.gov/x"), "checked_url"),
    (changed(SALEM, checked_url="https://census.gov.evil.example/x"), "checked_url"),
    (changed(SALEM, checked_url="https://evilcensus.gov/x"), "checked_url"),
    (changed(SALEM, checked_url="https://user@www.census.gov/x"), "checked_url"),
    (changed(SALEM, checked_url="https://www.census.gov:8443/x"), "checked_url"),
    (changed(SALEM, checked_url="https://example.com/"), "checked_url"),
])
def test_every_bad_entry_stops_the_build(tmp_path, place, key):
    with pytest.raises(nat.NationalConfigError) as e:
        load_req(tmp_path, place)
    assert f": {key}: " in str(e.value) and "requested.yml" in str(e.value)


def test_a_duplicate_stops_the_build(tmp_path):
    with pytest.raises(nat.NationalConfigError, match="duplicate"):
        load_req(tmp_path, SALEM, changed(SALEM, name="Salem city, Oregon (again)"))


def test_an_also_id_stops_the_build_naming_the_entrys_own_id(tmp_path):
    d = load(tmp_path, changed(LEGISTAR, also=["place-4164901"]))
    with pytest.raises(nat.NationalConfigError) as e:
        load_req(tmp_path, changed(SALEM, id="place-4164901"), directory=d)
    assert "place-4164900" in str(e.value) and ": id: " in str(e.value)


@pytest.mark.parametrize("top, key", [({"schema": "daylight-requested/2"}, "schema"), ({"extra": 1}, "extra"),
                                      ({"places": {"a": 1}}, "places"), ({"places": ["x"]}, "id")])
def test_a_bad_file_stops_the_build(tmp_path, top, key):
    with pytest.raises(nat.NationalConfigError) as e:
        load_req(tmp_path, SALEM, **top)
    assert f": {key}: " in str(e.value)


def test_a_missing_file_stops_the_build(tmp_path):
    with pytest.raises(nat.NationalConfigError):
        nat.load_requested(tmp_path / "nope.yml", directory=nat.Directory(govs=()), today=TODAY)


def test_census_hosts_only_for_the_census_platform():
    for url in ("https://www.census.gov/x", "https://tigerweb.geo.census.gov/x", "https://data.census.gov/x",
                "https://www2.census.gov/geo/docs/reference/codes2020/place/st41_or_place2020.txt",
                "https://geocoding.geo.census.gov/geocoder/"):
        assert allowed_url(url, "census") == url
    for url in ("https://census.gov.example.com/", "https://www.census.gov.", "https://xcensus.gov/",
                "https://api.census.gov:444/"):
        assert allowed_url(url, "census") == ""


# --- opened_after_requests --------------------------------------------------------------------------------------

def test_opened_after_requests_on_a_covered_entry(tmp_path):
    d = nat.load_directory(write_dir(tmp_path, [changed(LEGISTAR, opened_after_requests="2026-12")]), LABELS,
                           today=TODAY)
    assert d.govs[0]["opened_after_requests"] == "2026-12"
    assert nat.norm_entry(d.govs[0])["opened_after_requests"] == "2026-12"      # part of the reviewed entry


@pytest.mark.parametrize("value", ["2027-01", "2026-13", "2026-00", "2026-1", "2026-12-01", "Dec 2026", 202612,
                                   "2026–12", date(2026, 12, 1), None, ""])
def test_opened_after_requests_refuses_another_format_or_a_later_month(tmp_path, value):
    with pytest.raises(nat.NationalConfigError, match="opened_after_requests"):
        nat.load_directory(write_dir(tmp_path, [changed(LEGISTAR, opened_after_requests=value)]), LABELS,
                           today=TODAY)


def test_opened_after_requests_is_refused_on_a_cant_cover_entry(tmp_path):
    with pytest.raises(nat.NationalConfigError, match="opened_after_requests"):
        nat.load_directory(write_dir(tmp_path, [changed(CANT, opened_after_requests="2026-11")]), LABELS,
                           today=TODAY)


def test_a_shown_entry_gaining_the_key_needs_its_reviewed_row_updated(tmp_path):
    with pytest.raises(nat.NationalConfigError, match="SHOWN_REVIEWED"):
        nat.load_directory(write_dir(tmp_path, [changed(COVERED, opened_after_requests="2026-11")]), LABELS,
                           today=TODAY)


# --- national.share_url -----------------------------------------------------------------------------------------

def test_shipped_share_url_is_the_live_digest_page():
    assert npg.share_url() == "https://daylight.gnoshcodes.com/digest/"
    assert npg.enabled() is True


@pytest.mark.parametrize("url", ["https://daylight.gnoshcodes.com/digest/", "https://daylightdigest.org/"])
def test_share_url_accepts_the_two_hosts(url):
    assert npg.share_url({"national": {"enabled": True, "share_url": url}}) == url


@pytest.mark.parametrize("url", ["http://daylightdigest.org/", "https://daylightdigest.org/?ref=x",
                                 "https://daylightdigest.org/#x", "https://daylightdigest.org/?",
                                 "https://www.daylightdigest.org/", "https://evil.example/",
                                 "https://daylightdigest.org.evil.example/", "https://u@daylightdigest.org/",
                                 "https://daylightdigest.org:443/", "https://daylightdigest.org:8443/",
                                 "https://DAYLIGHTDIGEST.org/", "https://daylightdigest.org/a/../b",
                                 "https://daylightdigest.org/\n", "javascript:alert(1)", "", 7, None,
                                 "https://daylightdigest.org", "https://daylight.gnoshcodes.com/digest",
                                 "https://daylight.gnoshcodes.com/digest/ x"])
def test_share_url_refuses_anything_else(url):
    with pytest.raises(npg.NationalBuildError):
        npg.share_url({"national": {"enabled": True, "share_url": url}})


def test_share_url_is_optional_and_the_switch_still_refuses_other_keys():
    assert npg.share_url({"national": {"enabled": True}}) is None
    assert npg.share_url({}) is None
    assert npg.enabled({"national": {"enabled": False, "share_url": "https://daylightdigest.org/"}}) is False
    with pytest.raises(npg.NationalBuildError):
        npg.enabled({"national": {"enabled": True, "share": "https://daylightdigest.org/"}})


@pytest.mark.parametrize("block, want", [({"enabled": True, "share_url": "https://daylightdigest.org/"},
                                           "https://daylightdigest.org/"),
                                          ({"enabled": True}, None)])
def test_share_url_rides_in_the_digest_config(tmp_path, monkeypatch, block, want):
    import json
    import re

    from sitegen import build as build_mod
    from test_national_pages import _SITE_CTX, BUILT_AT
    monkeypatch.setitem(config.SITE, "national", block)
    directory, flags, labels = nat.load_all()
    feeds = npg.build_feeds(directory, npg.council_inputs([], True), None, date(2026, 11, 19))
    npg.build_national(tmp_path, build_mod.make_env(), _SITE_CTX(), directory, flags, labels, npg.load_page_labels(),
                       feeds, built_at=BUILT_AT, counter=None)
    html = (tmp_path / "digest" / "index.html").read_text(encoding="utf-8")
    cfg = json.loads(re.search(r'id="digest-config">(.*?)</script>', html, re.S).group(1))
    assert cfg["share_url"] == want
