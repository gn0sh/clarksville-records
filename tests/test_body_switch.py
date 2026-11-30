"""The "Show records from" switch (owner's mock, 2026-11-12; sitegen/bodies.py, static/switch.js): on every page under
the header, All plus one plain link per body to its hub page; hub cards, the coming ones dashed with a Coming tag and
an official link from the config; the home page's overview; data-body on the rows the script filters; the Finance
page's "County budget only so far" line; and the script's storage rules.

Builds the county fixture beside the city fixture subset (tests/test_council_pages.py) and the RPC fixture
(tests/test_rpc_pages.py), so all four bodies have a hub."""
import json
import os
from datetime import date
import re
import shutil
import subprocess
from html import unescape

import pytest

from conftest import FIXTURE, FIXTURE_DISTRICTS, FIXTURE_SEATS, ROOT, ROOT_ABSOLUTE_PAGES, root_prefix
from qa import site_checks as SC
from sitegen import bodies, config
from sitegen.build import build
from test_council_pages import cfg, city_facts, city_wards  # noqa: F401  (module fixtures)
from test_rpc_pages import rpc_cfg  # noqa: F401  (module fixture)

SW = config.SITE["switch"]
LABELS = ["All", "Montgomery County", "Clarksville", "School board", "Planning (RPC)"]
TODAY = date(2024, 12, 1)     # the day page's window then holds two county fixture meetings (tests/test_days.py)
SWITCH_JS = ROOT / "site" / "static" / "switch.js"
CSS = (ROOT / "site" / "static" / "style.css").read_text(encoding="utf-8")


def plain(fragment: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


@pytest.fixture(scope="module")
def site(tmp_path_factory, cfg, rpc_cfg):  # noqa: F811
    out = tmp_path_factory.mktemp("switch") / "build" / "site"
    build(FIXTURE, out, seats_path=FIXTURE_SEATS, districts_path=FIXTURE_DISTRICTS, councils=[cfg], rpc=rpc_cfg,
          today=TODAY)
    return out


@pytest.fixture(scope="module")
def html(site):
    return {p.relative_to(site).as_posix(): p.read_text(encoding="utf-8") for p in site.rglob("*.html")}


def switch_of(page: str) -> tuple[str, list[tuple[str, str, str, str]]]:
    m = SC.SWITCH_NAV.search(page)
    assert m, "no body switch"
    return m.group(1), SC.SWITCH_LINK.findall(m.group(2))


def hub_cards(page: str) -> dict[str, str]:
    hub = re.search(r'<section class="hub".*?</section>', page, re.S).group(0)
    return dict(re.findall(r'<li class="hub-card[^"]*" data-card="([^"]+)" id="card-[^"]+">(.*?)</li>', hub, re.S))


def test_the_owners_labels_in_order():
    assert [SW["all"]["label"]] + [SW["bodies"][k]["label"] for k in bodies.ORDER] == LABELS
    assert SW["label"] == "Show records from"


def test_switch_is_on_every_page_under_the_header_with_plain_links(site, html):
    assert len(html) > 40
    for rel, page in html.items():
        if rel.startswith(SC.DIGEST):     # a Daylight Digest page (switch on): no body switch at all (architecture 7a)
            assert 'id="body-switch"' not in page and 'class="body-switch"' not in page, rel
            continue
        assert page.count('id="body-switch"') == 1, rel
        here, opts = switch_of(page)
        assert [unescape(label) for _, _, label, _ in opts] == LABELS, rel
        assert [k for _, k, _, _ in opts] == ["all", "county", "city", "school", "rpc"], rel
        nav = SC.SWITCH_NAV.search(page)
        assert page.index("</header>") < nav.start() < page.index('<main id="main">'), rel
        assert ">Show records from</p>" in nav.group(2), rel
        assert "<button" not in nav.group(2) and "<form" not in nav.group(2), rel   # links only: works without script
        # every option resolves to the same built page from anywhere
        targets = [SC.resolve(rel, href) for href, _, _, _ in opts]
        assert targets == ["index.html", "montgomery-county.html", f"{cfg_slug(site)}/index.html",
                           "school-board.html", "rpc/index.html"], rel
    pages = SC.site_pages({rel: SC.parse(site / rel) for rel in html})      # as the site check sees them
    problems, note = SC.check_switch(site, pages)
    assert problems == [], problems[:5]
    digest = [rel for rel in pages if rel.startswith(SC.DIGEST)]
    assert f"the switch on {len(pages) - len(digest)} pages" in note
    assert (f"; none on {len(digest)} digest/ pages" in note) == bool(digest), note


def cfg_slug(site) -> str:
    return next(p.name for p in site.iterdir() if p.is_dir() and (p / "members").is_dir())


def test_only_an_options_own_page_marks_it_current(site, html):
    city = f"{cfg_slug(site)}/index.html"
    own = {"index.html": "all", "montgomery-county.html": "county", city: "city", "school-board.html": "school",
           "rpc/index.html": "rpc"}
    for rel, page in html.items():
        if rel.startswith(SC.DIGEST):     # no switch there (the test above holds that)
            continue
        here, opts = switch_of(page)
        assert here == own.get(rel, ""), rel
        assert [k for _, k, _, cur in opts if cur] == ([own[rel]] if rel in own else []), rel


def test_school_board_option_carries_the_coming_tag_and_rpc_a_short_phone_label(html):
    nav = SC.SWITCH_NAV.search(html["about.html"]).group(2)
    assert re.search(r'data-switch="school"[^>]*>School board <span class="chip chip-coming">Coming</span></a>', nav)
    assert nav.count("chip-coming") == 1
    assert '<span class="bs-long">Planning (RPC)</span><span class="bs-short" aria-hidden="true">RPC</span>' in nav


def test_footer_page_list_lists_every_hub(site, html):
    """The footer's "All pages" list (the drawer's single source) has the county hub beside the other bodies' hubs,
    and marks it current on its own page."""
    def nav_hrefs(page):
        nav = re.search(r'<nav id="site-nav".*?</nav>', page, re.S).group(0)
        return re.findall(r'<li><a href="([^"]+)"', nav)
    hrefs = nav_hrefs(html["about.html"])
    hubs = ["montgomery-county.html", f"{cfg_slug(site)}/index.html", "rpc/index.html", "school-board.html"]
    assert all(h in hrefs for h in hubs), hrefs
    assert hrefs.index("officials.html") + 1 == hrefs.index("montgomery-county.html")
    assert hrefs.index("montgomery-county.html") < hrefs.index(f"{cfg_slug(site)}/index.html")
    nav = re.search(r'<nav id="site-nav".*?</nav>', html["montgomery-county.html"], re.S).group(0)
    assert '<a href="montgomery-county.html" aria-current="page">Montgomery County</a>' in nav


def test_county_hub_page(html):
    page = html["montgomery-county.html"]
    assert '<p class="hub-kicker">County government</p>' in page
    assert "<h1>Montgomery County</h1>" in page
    assert '<p class="lede">Records of the Montgomery County Commission' in page
    cards = hub_cards(page)
    assert list(cards)[:2] == ["meetings", "votes"] and list(cards)[-1] == "budget-committee"
    assert 'href="meetings.html"' in cards["meetings"] and re.search(r'href="votes/\d{4}\.html"', cards["votes"])
    bc = cards["budget-committee"]
    assert '<span class="chip chip-coming">Coming</span>' in bc
    link = config.SITE["committees"]["links"][0]
    assert f'<a data-ext="committee" href="{link["url"]}" target="_blank" rel="noopener noreferrer">{link["label"]}' in bc


def _body_head(cover: str, cover_in_toggle: bool, own: bool = True) -> str:
    """body_head (_hub.html.j2) alone, with a line that has minutes and agendas (so the note on minutes behind
    agendas applies) and the given coverage line."""
    from sitegen.build import make_env
    line = {"body": "Example Commission", "lagged": True, "parts": [
        {"what": "minutes and votes", "iso": "2026-05-11", "text": "May 11, 2026", "href": "meetings/a.html"},
        {"what": "agendas", "iso": "2026-11-09", "text": "November 9, 2026", "href": "meetings/b.html"}]}
    if own:
        line["own"] = True
    tpl = make_env().from_string(
        '{% from "_hub.html.j2" import body_head with context %}'
        '{% call body_head(none, "Example", "A lede.", freshness=lines, freshness_note="LAG NOTE.", '
        'cover_in_toggle=tuck) %}{{ cover }}{% endcall %}')
    return tpl.render(lines=[line], cover=cover, tuck=cover_in_toggle, site={"morning_note": None}, root="")


def _toggle(html: str) -> str:
    m = re.search(r'<details class="fresh-about">.*?</details>', html, re.S)
    return m.group(0) if m else ""


def test_the_lag_note_is_in_the_toggle_and_a_date_range_may_join_it():
    html = _body_head("Minutes, May 1, 2020 to May 11, 2026.", cover_in_toggle=True)
    toggle = _toggle(html)
    assert '<p class="muted fresh-note">LAG NOTE.</p>' in toggle and html.count("LAG NOTE.") == 1
    assert '<p class="body-cover">Minutes, May 1, 2020 to May 11, 2026.</p>' in toggle
    # the page's own body: its name is not repeated in the strip; a line not marked as the page's own keeps it
    assert "Example Commission" not in html
    assert "Example Commission: Minutes and votes through" in _body_head("x", True, own=False)


def test_what_is_not_collected_stays_outside_the_toggle():
    """disclosure/collapsed-limits: a coverage line that says what the site does not hold is never folded away."""
    cover = ("Meetings, April 24, 2019 to October 27, 2026: 135 meetings, 236 documents collected, 1,200 case items "
             "read from the agendas. 3 documents are linked on another host and were not collected.")
    html = _body_head(cover, cover_in_toggle=False)
    toggle = _toggle(html)
    assert "were not collected" not in toggle and "case items read from the agendas" not in toggle
    assert f'<p class="body-cover">{cover}</p>' in html.replace(_toggle(html), "")
    assert "LAG NOTE." in toggle                                   # the note still goes in the toggle


def test_the_rpc_coverage_line_is_in_sight(html):
    rpc = html["rpc/index.html"]
    head = rpc[rpc.index('<div class="body-head"'):rpc.index('<section class="hub"')]
    cover = re.search(r'<p class="body-cover">(.*?)</p>', head, re.S).group(1)
    assert "case items read from the agendas" in cover and cover not in _toggle(head)


def test_every_body_page_has_the_one_header(site, html):
    """Owner, 2026-11-14: "the header is inconsistent across the entity pages (county, city, school board, RPC): make
    it one header." Each body's landing page opens with the same block (_hub.html.j2 body_head), its rows always in
    the same order and a row only when the body has that fact: kicker, h1, lede, coverage line, how recent the
    records are, Watch; the section cards come right after it. The masthead above is the same on all four, and on
    the home page: name plate and tag, no coverage line (the school board's used to show the County Commission's)."""
    # wall of text (owner, 2026-11-19): the newest dates come first, as a date strip; the coverage line moved under
    # the strip's "About these dates" toggle with the note on minutes behind agendas, every word kept
    order = ["hub-kicker", "h1", "lede", "freshness", "body-cover", "watch-line"]
    pages = {"county": "montgomery-county.html", "city": f"{cfg_slug(site)}/index.html", "school": "school-board.html",
             "rpc": "rpc/index.html"}
    rows = {}
    for key, rel in pages.items():
        page = html[rel]
        main = page[page.index('<main id="main">'):]
        assert main.count('<div class="body-head"') == 1, rel
        head = re.search(r'<div class="body-head" data-body-head="(\w+)">(.*?)</div>', main, re.S)
        # the collected bodies' header shares a wrapper with the morning note's invitation (test_front_signup.py)
        lead = key != "school"
        start = re.match(r'\s*(<div class="body-top">\s*)?<div class="body-head"', main[len('<main id="main">'):])
        assert head.group(1) == key and start and bool(start.group(1)) == lead, rel
        found = re.findall(r'<(?:p|section) class="(hub-kicker|lede|body-cover|freshness|watch-line)"|<(h1)>', head.group(2))
        rows[key] = [a or b for a, b in found]
        assert rows[key] == [r for r in order if r in rows[key]], (rel, rows[key])       # one order, no repeats
        assert rows[key][:3] == order[:3], (rel, rows[key])                              # every body has these three
        after = main[head.end():].lstrip()
        if lead:                                      # the invitation, then the wrapper closes
            after = re.sub(r'^<section class="note-invite".*?</section>\s*</div>', "", after, flags=re.S).lstrip()
        assert after.startswith('<section class="hub" aria-labelledby="hub-h"'), (rel, after[:80])
        # disclosure/collapsed-limits: only a coverage line that is a date range alone (the county's, the city's) goes
        # in the toggle; the RPC's also counts what is collected and what is not, so it stays in sight
        tucked = re.search(r'<details class="fresh-about"><summary>About these dates</summary>\s*<p class="body-cover">',
                           head.group(2))
        assert bool(tucked) == (key in ("county", "city")), rel
        header = page[page.index("<header"):page.index("</header>")]
        assert 'class="kicker"' not in header and '<p class="unofficial-tag">' in header, rel
    assert rows["county"] == rows["city"] == rows["rpc"] == order      # the three collected bodies: every row
    assert rows["school"] == order[:3]                                 # nothing collected: no dates, no Watch
    assert '<h1>School board <span class="chip chip-coming">Coming</span></h1>' in html["school-board.html"]
    home = html["index.html"]
    assert 'class="kicker"' not in home[home.index("<header"):home.index("</header>")]
    for rel, page in SC.site_pages(html).items():  # no masthead prints one body's coverage dates over every page
        assert 'class="kicker"' not in page[page.index("<header"):page.index("</header>")], rel
    # each body's own facts stay: its coverage dates, its newest records, its own Watch link
    county, city, rpc = (html[pages[k]] for k in ("county", "city", "rpc"))
    assert re.search(r'<p class="body-cover">Minutes, <span class="nowrap">[A-Z][a-z]+ \d{1,2}, \d{4}</span> to ', county)
    assert re.search(r'<p class="body-cover">Meetings, <span class="nowrap">[A-Z][a-z]+ \d{1,2}, \d{4}</span> to ', city)
    assert re.search(r'<p class="body-cover">Meetings, <span class="nowrap">[A-Z][a-z]+ \d{1,2}, \d{4}</span> to '
                     r'.*? case items', rpc)
    for page in (county, city):                    # the page's own body, named by its h1, is not repeated in the strip
        assert "How recent the records are Minutes and votes through" in plain(page)
    assert "How recent the records are" in plain(rpc) and " through " in plain(rpc)
    watch = [re.search(r'<p class="watch-line"><a class="watch" data-ext="watch" href="([^"]+)"', p).group(1)
             for p in (county, city, rpc)]
    assert len(set(watch)) >= 2                                        # not one body's link copied to the others
    # the RPC's long reading note sits under its cards, not in the header
    assert rpc.index('id="hub-h"') < rpc.index('<p class="muted body-notes">Case items are shown')


def test_a_present_card_is_shown_only_when_its_page_is_built(site, html):
    """The fixture has no budget lines, so Finance and Capital projects are "coming" pages in this build: the county
    hub does not link them as if they were collected."""
    cards = hub_cards(html["montgomery-county.html"])
    for key, rel in (("finance", "finance/index.html"), ("capital", "capital/index.html")):
        assert (key in cards) == (site / rel).is_file()
    for key, card in cards.items():
        for href in re.findall(r'<a href="([^"#]+)', card):
            assert (site / href).is_file(), (key, href)


def test_city_and_rpc_homes_are_their_hubs(site, html):
    city = hub_cards(html[f"{cfg_slug(site)}/index.html"])
    assert {"meetings", "votes", "finance-committee", "audit-committee"} <= set(city)
    assert "is-coming" not in city["meetings"] and "#meetings-h" in city["meetings"]
    for key in ("finance-committee", "audit-committee"):
        assert '<span class="chip chip-coming">Coming</span>' in city[key]
    # the city budget card is a present card, shown only when city/finance/ is built (as the county's Finance card);
    # this fixture build has no city budget books (test_city_budget_pages builds them)
    assert ("finance" in city) == (site / cfg_slug(site) / "finance" / "index.html").is_file()
    for key in ("finance-committee", "audit-committee"):          # one card per committee, as the county's has
        # coming while this build makes no committee pages (tests/test_committee_pages.py: present once it does)
        assert f'href="{config.SITE["city_committees"]["url"]}"' in city[key]
    assert '<p class="hub-kicker">City government</p>' in html[f"{cfg_slug(site)}/index.html"]
    rpc_page = html["rpc/index.html"]
    rpc = hub_cards(rpc_page)
    assert list(rpc)[:2] == ["meetings", "cases"]
    assert "No budget of the Regional Planning Commission is collected, so none is shown." in plain(rpc_page)
    # the full name once, in the kicker; a short h1 (onceover/rpc/hub-title-repeats)
    assert '<p class="hub-kicker">Clarksville-Montgomery County Regional Planning Commission</p>' in rpc_page
    assert "<h1>Regional Planning Commission</h1>" in rpc_page
    assert '<p class="lede">Records of the Regional Planning Commission, each linked' in rpc_page


def test_rpc_votes_card_is_coming_only_while_no_vote_is_shown(html, tmp_path, rpc_cfg, monkeypatch):  # noqa: F811
    votes = hub_cards(html["rpc/index.html"])["votes"]          # this build shows no RPC vote
    assert '<span class="chip chip-coming">Coming</span>' in votes
    assert "Votes are being checked against the minutes again and are not shown for now." in plain(votes)
    assert f'<a data-ext="record" href="{rpc_cfg["record_url"]}"' in votes
    from sitegen import rpc as rpc_mod
    monkeypatch.setattr(rpc_mod.Rpc, "votes_shown", property(lambda self: True))
    out = tmp_path / "shown" / "site"
    build(FIXTURE, out, seats_path=FIXTURE_SEATS, districts_path=FIXTURE_DISTRICTS, rpc=rpc_cfg)
    assert "votes" not in hub_cards((out / "rpc" / "index.html").read_text(encoding="utf-8"))


def test_school_board_hub_is_all_coming_with_the_configured_link(html):
    page = html["school-board.html"]
    cards = hub_cards(page)
    assert list(cards) == ["meetings", "votes", "budget"]
    sb = config.SITE["school_board"]
    tag = config.SITE["switch"]["not_collected_tag"]
    for key, card in cards.items():
        # votes and budget are not collected, under their own tag (Brian 2026-11-16); the meetings card is coming
        want = (f'<span class="chip chip-uncollected">{tag}</span>' if key in ("votes", "budget")
                else '<span class="chip chip-coming">Coming</span>')
        assert want in card and ("chip-coming" in card) == (key == "meetings"), key
        link = f'<a data-ext="school" href="{sb["url"]}" target="_blank" rel="noopener noreferrer">{sb["link_label"]}'
        assert link in card
        assert '<a href="' not in card
    assert "cmcss.net" in sb["url"]


def test_every_coming_link_is_a_url_already_in_the_config(site, html):
    allowed = SC.allowed_external(config.SITE, FIXTURE_SEATS, FIXTURE_DISTRICTS) | {
        bodies.official_link({"from": "rpc", "kind": "record"}, type("R", (), {"cfg": dict(
            record_url="https://www.cmcrpc.com/documents/agenda-minutes/", record_label="x")})())["url"]}
    n = 0
    for rel in ("montgomery-county.html", f"{cfg_slug(site)}/index.html", "school-board.html", "rpc/index.html"):
        for card in hub_cards(html[rel]).values():
            for url in re.findall(r'href="(https://[^"]+)"', card):
                n += 1
                assert url in allowed, (rel, url)
    assert n >= 6


def test_official_link_never_guesses(monkeypatch):
    assert bodies.official_link({"from": "no.such.path", "kind": "body"}) is None
    assert bodies.official_link({"from": "rpc", "kind": "record"}, None) is None
    monkeypatch.setattr(config, "SITE", {**config.SITE, "school_board": {"url": "http://example.org/", "link_label": "x"}})
    assert bodies.official_link({"from": "school_board", "kind": "school"}) is None


def test_home_overview_lists_each_body_with_the_same_coming_items(site, html):
    home = html["index.html"]
    sec = re.search(r'<section class="bodies".*?</section>', home, re.S).group(0)
    assert re.findall(r'<li class="bodies-card" data-hub="([a-z]+)">', sec) == ["county", "city", "school", "rpc"]
    for key, rel in (("county", "montgomery-county.html"), ("city", f"{cfg_slug(site)}/index.html"),
                     ("school", "school-board.html")):
        card = re.search(rf'<li class="bodies-card" data-hub="{key}">(.*?)</li>', sec, re.S).group(1)
        assert f'<a href="{rel}">' in card
        coming = [plain(re.search(r"<h\d>(.*?)<span", c, re.S).group(1)) for c in hub_cards(html[rel]).values()
                  if "chip-coming" in c]
        assert coming and f"Coming: {', '.join(coming)}." in plain(card)
        uncollected = [plain(re.search(r"<h\d>(.*?)<span", c, re.S).group(1)) for c in hub_cards(html[rel]).values()
                       if "chip-uncollected" in c]
        if uncollected:
            assert f"Not collected: {', '.join(uncollected)}." in plain(card)
        else:
            assert "Not collected" not in plain(card)
        assert uncollected == (["Votes", "Budget"] if key == "school" else []), key
    # owner, 2026-11-13: the county's and the city's coming lines are worded the same way (each committee by its name)
    county, city = (plain(re.search(rf'<li class="bodies-card" data-hub="{k}">(.*?)</li>', sec, re.S).group(1))
                    for k in ("county", "city"))
    assert county.endswith("Coming: Budget Committee.")
    assert city.endswith("Coming: Finance Committee, Audit Committee.")   # the city budget card is a present card


def test_home_has_the_line_slot_first_in_the_page(html):
    """The "Showing ... only" line (static/switch.js) goes first on the home page, before the welcome, so a choice
    remembered from an earlier visit is seen on the first screen; the wording is the same for every body."""
    home = html["index.html"]
    main = home[home.index('<main id="main">'):home.index("</main>")]
    assert main.count("<div data-body-line></div>") == 1
    assert main.index('<div class="landing">') < main.index("<div data-body-line></div>") < main.index('class="welcome"')
    js = SWITCH_JS.read_text(encoding="utf-8")
    assert 'b.textContent = "Showing " + label(choice) + " only";' in js and 'btn.textContent = "Show all";' in js
    assert 'line.setAttribute("role", "status");' in js
    assert re.search(r"\.bs-line button::after \{[^}]*height: 44px", CSS)


def test_rows_carry_their_body_for_the_filter(site, html):
    county = config.SITE["county_key"]
    today = html["today.html"]
    cards = re.findall(r'<article class="day-card day-card-([a-z]+)" id="[^"]+" data-body="([a-z]+)"', today)
    assert cards and len(cards) == today.count('<article class="day-card')
    want = {"county": county, "bids": county, "council": "city", "rpc": "rpc"}
    assert all(want[kind] == body for kind, body in cards)
    dots = re.findall(r'<i class="dot dot-[a-z]+" data-body="([a-z]+)"></i>', today)
    assert sorted(dots) == sorted(body for _, body in cards)             # the week strip's dots follow the filter
    assert today.count("<div data-body-line></div>") == 1
    # each day button carries the spoken count per body, so static/switch.js can swap it with the dots
    for btn in re.findall(r'<button type="button" class="day"[^>]*>', today):
        attrs = dict(re.findall(r'(aria-label|data-label-[a-z]+)="([^"]*)"', btn))
        assert attrs["aria-label"] == attrs["data-label-all"], btn
        assert sorted(k[11:] for k in attrs if k.startswith("data-label-") and k != "data-label-all") == sorted(
            bodies.ORDER), btn
    assert 'aria-label="Monday, November 4: 1 meeting" data-label-all="Monday, November 4: 1 meeting" ' \
           'data-label-county="Monday, November 4: 1 meeting" data-label-city="Monday, November 4: no meetings"' in today
    home = html["index.html"]
    rows = re.findall(r'<li data-iso="[^"]+" data-body="([a-z]+)"', home)
    assert len(rows) == home.count("<li data-iso=") and set(rows) <= {county, "city", "rpc"}
    assert f'<div data-body="{county}">' in html["meetings.html"]
    votes = [rel for rel in html if rel.startswith("votes/")]
    assert votes and all(f'<ol class="vote-list" data-body="{county}">' in html[rel] for rel in votes)
    assert 'data-body-live="county city rpc"' in html["search.html"]
    # the switch's own links are never rows
    assert "data-body=" not in SC.SWITCH_NAV.search(home).group(2)


def test_finance_note_text_and_links():
    note = bodies.finance_note()
    assert note["text"] == ("These are the Montgomery County budget books. "
                            "The school board budget is not shown on this site.")
    assert [x["url"] for x in note["links"]] == [config.SITE["school_board"]["url"]]
    assert "cmcss.net" in note["links"][0]["url"] and note["sibling"] is None
    # each body's budget index links the other's when it is built (finance-contracts 10), in the same words
    county = bodies.finance_note(sibling="city/finance/index.html")
    city = bodies.finance_note(key="city_finance_note", sibling="finance/index.html")
    assert county["sibling"] == {"lede": "The City of Clarksville budget books have their own pages:",
                                 "label": "City budget", "href": "city/finance/index.html"}
    assert city["sibling"] == {"lede": "The Montgomery County budget books have their own pages:",
                               "label": "County budget", "href": "finance/index.html"}
    assert city["text"] == ("These are the City of Clarksville budget books. "
                            "The school board budget is not shown on this site.")
    assert city["links"] == county["links"]
    tpl = (ROOT / "site" / "templates" / "fin_index.html.j2").read_text(encoding="utf-8")
    assert tpl.index("body_note.text") < tpl.index("coverage_sentence")     # the first line under the h1


def test_finance_page_shows_the_note_first_and_the_county_hub_links_finance(tmp_path):
    """With the finance fixture the Finance page is built: the note is the first paragraph under the h1, with both
    official links, the books and funds are tagged the county's, and the county hub links Finance as present."""
    from test_fin_pages import build_with, main_of
    pages = build_with(tmp_path)
    main = main_of(pages["finance/index.html"])
    first = re.search(r"</h1>\s*<p[^>]*>(.*?)</p>", main, re.S)
    assert 'class="note body-note"' in first.group(0)
    assert plain(first.group(1)).startswith("These are the Montgomery County budget books. The school board budget "
                                            "is not shown on this site. ")
    assert "City budget" not in first.group(1)          # this fixture build has no city budget pages to link
    assert f'<a data-ext="school" href="{config.SITE["school_board"]["url"]}"' in first.group(1)
    assert main.count(f'<div data-body="{config.SITE["county_key"]}">') == 1
    assert main.index("body-note") < main.index("data-body=")           # the note itself is never hidden
    cards = hub_cards(pages["montgomery-county.html"])
    assert 'href="finance/index.html"' in cards["finance"] and "is-coming" not in cards["finance"]
    assert "bids" in cards


def test_switch_script_storage_rules():
    js = SWITCH_JS.read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", js, flags=re.S)
    assert code.count("localStorage") == 1 and "try { return window.localStorage" in code   # only through store()
    assert code.count('"cr-body"') == 1
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "document.cookie",
                   "sessionStorage", "fetch(", "XMLHttpRequest", ".remove()", "removeChild(items", ".hidden = "):
        assert banned not in code, banned
    assert "classList.toggle(\"bs-off\"" in code
    assert re.search(r"\.bs-off \{ display: none !important; \}", CSS)


def test_method_page_lists_both_storage_keys(html):
    """Security L1: the Method page names every localStorage key the scripts use, and says cr-body stays on the device."""
    method = plain(html["method.html"])
    assert "cr-your-seats" in method and "cr-body" in method
    assert ("key cr-body ) so other pages show the same body. This choice stays on your device: no page or form "
            "sends it. Choosing All removes it.") in method
    keys = set()
    for js in (ROOT / "site" / "static").glob("*.js"):
        keys |= set(re.findall(r'"(cr-[a-z-]+)"', js.read_text(encoding="utf-8")))
    assert keys == {"cr-your-seats", "cr-body"}


def test_every_page_has_the_same_full_sky_whether_or_not_it_is_a_switch_target(site, html):
    """Owner, 2026-11-12: the sun at the top showed only on All. Owner, 2026-11-14: every page has a sun (small on
    all but the switch's own pages). Owner, 2026-11-18: "the header pane should be consistent across the whole
    site": one header, the home page's, with its full sky and its date line, on a switch target and on every other
    page alike (site/templates/_header.html.j2; tests/test_header.py compares the whole header)."""
    sun = '<div class="sky-sun-frame" aria-hidden="true"><div class="sky-sun" id="sky-sun"></div></div>'
    _, opts = switch_of(html["index.html"])
    targets = {SC.resolve("index.html", href) for href, _, _, _ in opts}
    assert len(targets) == 5 and targets <= set(html)
    headers, digest = {}, {}
    pages = SC.site_pages(html)            # the geo frame is a framed document with no header (digest/csp holds it)
    for rel, page in pages.items():
        depth = root_prefix(rel)
        header = page[page.index('<header class="site-header'):page.index("</header>")]
        assert sun in header and page.count('id="sky-sun"') == 1, rel
        assert page.count('<header class="site-header has-sky">') == 1 and "sky-small" not in page, rel
        assert page.count(f'<script src="{depth}static/sky.js" defer></script>') == 1, rel
        assert header.count('id="sky-hero"') == 1 and page.count('id="sky-hero"') == 1, rel
        header_norm = SC.site_header(page, rel)
        if rel in ROOT_ABSOLUTE_PAGES:                                  # its links start at "/"
            header_norm = header_norm.replace('="/', '="')
        # a Daylight Digest page (switch on) holds the one digest variant of it (7a), the sun and date line kept
        (digest if rel.startswith(SC.DIGEST) else headers).setdefault(header_norm, []).append(rel)
    assert len(headers) == 1, [rels[0] for rels in headers.values()]
    assert len(digest) == (1 if digest else 0), [rels[0] for rels in digest.values()]
    n_dig = sum(len(r) for r in digest.values())
    problems, note = SC.check_header(site, {rel: SC.parse(site / rel) for rel in pages})
    assert problems == [] and f"one header on {len(pages) - n_dig} of {len(pages)} pages" in note, problems[:5]
    assert (f"its digest variant on {n_dig} of {n_dig} {SC.DIGEST} pages" in note) == bool(n_dig), note
    # no page-by-page variants are left in the stylesheet: no small sun, and no rules for a header without the date
    assert ".sky-small" not in CSS and ":not(:has(#sky-hero))" not in CSS and "--sun-room" not in CSS
    phone = CSS[CSS.index("@media (max-width: 699px) {\n  .sky-in"):]
    phone = phone[:phone.index("\n}\n")]
    assert ".sky-sun { --sun-max: .5; }" in phone             # on a phone the sun stays under the name plate
    assert "html:not(.js) .has-sky:has(#sky-hero[hidden]) .sky-sun { --sun-max: .15; }" in phone     # no script: a sliver


def test_sky_js_draws_the_sun_on_a_page_with_nothing_else():
    """static/sky.js on a page with only #sky-sun (no place, no date line): it sets the sun by the viewer's clock, says
    whether it is up, and returns before the date line."""
    src = (ROOT / "site" / "static" / "sky.js").read_text(encoding="utf-8")
    assert src.index('getElementById("sky-sun")') < src.index("if (!hero || !weekday || !date) { return; }")
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    script = (
        "const els = {};"
        "global.document = {getElementById: (id) => id === 'sky-sun' ? (els[id] = els[id] || {style: {setProperty:"
        " (k, v) => { els[id][k] = v; }}, setAttribute: (k, v) => { els[id][k] = v; }}) : null};"
        "global.window = global; global.addEventListener = () => {};"
        f"const src = require('fs').readFileSync({json.dumps(str(ROOT / 'site' / 'static' / 'sky.js'))}, 'utf8');"
        "(function (module) { eval(src); })(undefined);"
        "console.log(JSON.stringify([els['sky-sun']['--sun-alt'], els['sky-sun']['data-at']]));")
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    alt, at = json.loads(out.stdout)
    assert -0.25 <= float(alt) <= 1 and at == ("up" if float(alt) >= 0 else "down")


def test_switch_css_targets_and_no_old_colors():
    block = CSS[CSS.index('==== "Show records from"'):]
    assert "min-height: 44px" in block and "overflow-x: auto" in block
    assert "var(--blue)" in block and "var(--sun)" in block
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b", block)          # tokens only: both themes follow
    assert ".hub-card.is-coming { border: 2px dashed" in block


def _lum(hexc: str) -> float:
    c = [int(hexc.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_focus_ring_on_the_chosen_chip_is_visible_in_both_themes():
    """switch-a11y/focus-on-current-chip: the chosen chip's focus ring is the orange of the other chips with a white
    band inside, so it stands 3:1 or more against the bar around it and against the navy fill (WCAG 2.4.7, 1.4.11)."""
    rule = re.search(r"\.bs-list a\[aria-current\]:focus-visible \{([^}]*)\}", CSS).group(1)
    assert "outline-color: var(--focus)" in rule and "box-shadow: inset 0 0 0 5px var(--on-blue)" in rule
    base = re.search(r"\.bs-list a:focus-visible \{([^}]*)\}", CSS).group(1)
    assert "outline: 3px solid var(--focus)" in base and "outline-offset: -3px" in base
    root_at = CSS.index(":root {")
    light = dict(re.findall(r"--([a-z-]+): (#[0-9A-Fa-f]{6})", CSS[root_at:CSS.index("}", root_at)]))
    dark_at = CSS.index(':root[data-theme="dark"] {')
    dark = {**light, **dict(re.findall(r"--([a-z-]+): (#[0-9A-Fa-f]{6})", CSS[dark_at:CSS.index("}", dark_at)]))}
    for theme in (light, dark):
        assert _ratio(theme["focus"], theme["surface"]) >= 3, theme      # ring against the bar
        assert _ratio(theme["focus"], theme["on-blue"]) >= 3, theme      # ring against its white band
        assert _ratio(theme["on-blue"], theme["blue"]) >= 3, theme       # the band against the navy fill


PROBE = r"""
const path = require('path');
let pw;
for (const r of ['', ...(process.env.NODE_PATH || '').split(path.delimiter).filter(Boolean)]) {
  try { pw = require(r ? path.join(r, 'playwright') : 'playwright'); break; } catch (e) { /* next */ }
}
(async () => {
  const site = 'file://' + process.argv[2] + '/';
  const browser = await pw.chromium.launch();
  const out = {};
  const state = (p) => p.evaluate(() => ({
    sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
    cur: [...document.querySelectorAll('#body-switch a[aria-current]')].map((a) => a.dataset.switch),
    line: (document.getElementById('bs-line') || {textContent: ''}).textContent.replace(/\s+/g, ' ').trim(),
    off: document.querySelectorAll('.bs-off').length, tagged: document.querySelectorAll('[data-body]').length,
    visible: [...document.querySelectorAll('#main [data-body]')].filter((e) => !e.classList.contains('bs-off'))
      .map((e) => e.dataset.body),
    minH: Math.min(...[...document.querySelectorAll('#body-switch a')].map((a) => a.getBoundingClientRect().height)),
    stored: (() => { try { return localStorage.getItem('cr-body'); } catch (e) { return 'blocked'; } })(),
    url: location.pathname.split('/').slice(-2).join('/'),
  }));
  // 1. desktop: a saved choice filters the day page; Show all restores every row
  let ctx = await browser.newContext({viewport: {width: 1280, height: 800}, deviceScaleFactor: 1});
  let p = await ctx.newPage();
  await p.goto(site + 'today.html');
  out.fresh = await state(p);
  await p.click('#body-switch a[data-switch="county"]');
  out.picked = await state(p);
  await p.goto(site + 'meetings.html');
  out.carried = await state(p);
  await p.goto(site + 'today.html');
  await p.click('#bs-line button');
  out.all = await state(p);
  // 2. a choice with no rows on this page goes to that body's hub, and the hub is then the choice
  await p.goto(site + 'meetings.html');
  await p.click('#body-switch a[data-switch="school"]');
  await p.waitForLoadState();
  out.hub = await state(p);
  await p.goto(site + 'meetings.html');
  out.other = await state(p);
  await ctx.close();
  // 3. phones: no sideways scroll, 44px chips
  for (const w of [320, 390]) {
    ctx = await browser.newContext({viewport: {width: w, height: 700}, deviceScaleFactor: 1, hasTouch: true,
                                    isMobile: true});
    p = await ctx.newPage();
    await p.goto(site + 'index.html');
    out['phone' + w] = await state(p);
    await ctx.close();
  }
  // 4. storage blocked: the page still filters, nothing throws
  ctx = await browser.newContext({viewport: {width: 1280, height: 800}});
  await ctx.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', {get() { throw new Error('SecurityError'); }});
  });
  p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  await p.goto(site + 'today.html');
  await p.click('#body-switch a[data-switch="county"]');
  out.blocked = await state(p);
  out.errors = errors;
  await ctx.close();
  // 5. no script: plain links
  ctx = await browser.newContext({viewport: {width: 1280, height: 800}, javaScriptEnabled: false});
  p = await ctx.newPage();
  await p.goto(site + 'today.html');
  await p.click('#body-switch a[data-switch="county"]');
  await p.waitForLoadState();
  out.nojs = p.url().split('/').pop();
  await ctx.close();
  // 6. Search: a ticked Body box wins over the remembered choice, and the "Showing ... only" line is hidden meanwhile;
  //    a remembered body the search index does not hold is ignored there
  ctx = await browser.newContext({viewport: {width: 1280, height: 800}});
  p = await ctx.newPage();
  const sstate = () => p.evaluate(() => {
    const l = document.getElementById('bs-line');
    return {line: l ? l.textContent.replace(/\s+/g, ' ').trim() : '', shown: !!l && !l.hidden && l.offsetParent !== null,
            count: document.getElementById('count').textContent,
            cur: [...document.querySelectorAll('#body-switch a[aria-current]')].map((a) => a.dataset.switch)};
  });
  await p.goto(site + 'search.html?q=a');
  out.searchAll = await sstate();
  await p.evaluate(() => localStorage.setItem('cr-body', 'city'));
  await p.goto(site + 'search.html?q=a&body=county');
  out.searchBox = await sstate();
  await p.evaluate(() => { const b = document.querySelector('input[name="body"][value="county"]'); b.checked = false;
                           b.dispatchEvent(new Event('change', {bubbles: true})); });
  out.searchPref = await sstate();
  await p.evaluate(() => localStorage.setItem('cr-body', 'school'));
  await p.goto(site + 'search.html?q=a');
  out.searchSchool = await sstate();
  // 7. opening a hub page shows that body there but never changes the saved choice
  await p.evaluate(() => localStorage.setItem('cr-body', 'county'));
  await p.goto(site + 'school-board.html');
  out.hubVisit = await state(p);
  await p.goto(site + 'meetings.html');
  out.afterHub = await state(p);
  await ctx.close();
  // 8. home page read after its build day: static/landing.js moves rows, then the "No meetings of the body you chose"
  //    flags follow the rows as shown
  ctx = await browser.newContext({viewport: {width: 1280, height: 800}});
  p = await ctx.newPage();
  await p.clock.setFixedTime(new Date('2025-01-01T18:00:00Z'));
  await p.goto(site + 'index.html');
  await p.evaluate(() => localStorage.setItem('cr-body', 'county'));
  await p.goto(site + 'index.html');
  out.landing = await p.evaluate(() => [...document.querySelectorAll('.meet-col')].map((c) => ({
    flagged: c.classList.contains('bs-all-off'),
    rows: [...c.querySelectorAll('li[data-body]')].filter((li) => !li.hidden && !li.classList.contains('bs-off'))
      .map((li) => li.dataset.iso),
    none: getComputedStyle(c.querySelector('.bs-none')).display !== 'none'})));
  await ctx.close();
  // 9. day buttons: the spoken count is the chosen body's, today's mark kept; Show all restores the full count
  ctx = await browser.newContext({viewport: {width: 1280, height: 800}});
  p = await ctx.newPage();
  await p.clock.setFixedTime(new Date('2024-11-04T18:00:00Z'));
  await p.goto(site + 'today.html');
  await p.evaluate(() => localStorage.setItem('cr-body', 'rpc'));
  await p.goto(site + 'today.html');
  const days = (k) => p.evaluate((k) => [...document.querySelectorAll('#day-strip button.day')].map((b) => ({
    label: b.getAttribute('aria-label'),
    want: b.getAttribute('data-label-' + k) + (b.getAttribute('data-label-suffix') || ''),
    dots: [...b.querySelectorAll('.dot')].filter((d) => getComputedStyle(d).display !== 'none').length})), k);
  out.daysRpc = await days('rpc');
  await p.click('#bs-line button');
  out.daysAll = await days('all');
  await ctx.close();
  // 10. Search with a Body box ticked: a click on a chip decides (boxes and the URL's body cleared); a box ticked
  //     later decides again
  ctx = await browser.newContext({viewport: {width: 1280, height: 800}});
  p = await ctx.newPage();
  await p.goto(site + 'search.html?q=a&body=county');
  const boxes = () => p.evaluate(() => ({
    ticked: [...document.querySelectorAll('input[name="body"]:checked')].map((b) => b.value),
    url: location.search, count: document.getElementById('count').textContent,
    line: (() => {
      const l = document.getElementById('bs-line');
      return l && !l.hidden ? l.textContent.replace(/\s+/g, ' ').trim() : '';
    })(),
    stored: localStorage.getItem('cr-body')}));
  out.pickBefore = await boxes();
  await p.click('#body-switch a[data-switch="city"]');
  out.pickAfter = await boxes();
  await p.evaluate(() => { const b = document.querySelector('input[name="body"][value="county"]'); b.checked = true;
                           b.dispatchEvent(new Event('change', {bubbles: true})); });
  out.pickBoxAgain = await boxes();
  await ctx.close();
  // 11. one status line and one bodychoice event per page load, though the choice is applied again after the other
  //     scripts ran
  ctx = await browser.newContext({viewport: {width: 1280, height: 800}});
  await ctx.addInitScript(() => {
    window.__bs = {lines: 0, events: 0};
    document.addEventListener('bodychoice', () => { window.__bs.events++; });
    new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => {
      if (n.id === 'bs-line') { window.__bs.lines++; }
    })))
      .observe(document, {childList: true, subtree: true});
  });
  p = await ctx.newPage();
  await p.goto(site + 'index.html');
  await p.evaluate(() => localStorage.setItem('cr-body', 'county'));
  out.once = {};
  for (const page of ['today.html', 'search.html?q=a', 'meetings.html', 'index.html']) {
    await p.goto(site + page);
    out.once[page] = await p.evaluate(() => window.__bs);
  }
  await ctx.close();
  // 12. the home page with a remembered choice: the line is first in the page, above the h1 on the first screen, the
  //     name and "Show all" in one row; 44px of that row takes the tap; "Show all" clears the choice
  out.home = {};
  for (const [name, w, h] of [['wide', 1280, 800], ['phone', 390, 844], ['phone320', 320, 568]]) {
    ctx = await browser.newContext({viewport: {width: w, height: h}});
    p = await ctx.newPage();
    await p.goto(site + 'index.html');
    await p.evaluate(() => localStorage.setItem('cr-body', 'county'));
    await p.reload();
    out.home[name] = await p.evaluate(() => {
      const l = document.getElementById('bs-line'), b = l.querySelector('button');
      const r = l.getBoundingClientRect(), rb = b.getBoundingClientRect();
      const hit = (dy) => document.elementFromPoint(rb.left + rb.width / 2, rb.top + rb.height / 2 + dy) === b;
      return {text: l.textContent.replace(/\s+/g, ' ').trim(), role: l.getAttribute('role'),
              first: document.querySelector('#main .landing').firstElementChild.contains(l),
              aboveH1: r.bottom <= document.querySelector('h1').getBoundingClientRect().top,
              firstScreen: r.top >= 0 && r.bottom <= window.innerHeight * 0.75,
              oneRow: rb.top >= r.top && rb.bottom <= r.bottom && Math.abs((r.top + r.bottom) - (rb.top + rb.bottom)) < 4,
              tap: hit(-21) && hit(21), sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth};
    });
    await p.click('#bs-line button');
    out.home[name].after = await p.evaluate(() => ({line: !!document.getElementById('bs-line'),
      stored: localStorage.getItem('cr-body'), focus: document.activeElement.getAttribute('data-switch')}));
    await ctx.close();
  }
  await browser.close();
  console.log(JSON.stringify(out));
})();
"""


def _browser_ok():
    return bool(shutil.which("node")) and (os.path.exists("/opt/pw-browsers") or bool(shutil.which("playwright")))


@pytest.mark.skipif(not _browser_ok(), reason="Playwright (node) not available")
def test_switch_in_a_browser(site, tmp_path):
    # The fixtures' dates do not overlap, so the day page here holds county cards only. In a copy of the site, one
    # card stands in for another body's (its tag only), so the script has rows to hide and rows to keep.
    copy = tmp_path / "site"
    shutil.copytree(site, copy)
    page = (copy / "today.html").read_text(encoding="utf-8")
    county_tag = f'data-body="{config.SITE["county_key"]}" aria-labelledby'
    assert page.count(county_tag) >= 2
    (copy / "today.html").write_text(page.replace(county_tag, 'data-body="rpc" aria-labelledby', 1), encoding="utf-8")
    # on the home page the recent row becomes another body's, so its column holds none of the county's until
    # static/landing.js moves the passed upcoming county row into it (scenario 8)
    home = (copy / "index.html").read_text(encoding="utf-8")
    row = f'<li data-iso="2024-11-04" data-body="{config.SITE["county_key"]}">'
    assert home.count(row) == 1 and home.count('<li data-iso="2024-12-09"') == 1
    (copy / "index.html").write_text(home.replace(row, '<li data-iso="2024-11-04" data-body="rpc">'), encoding="utf-8")
    site = copy
    script = tmp_path / "switch.js"
    script.write_text(PROBE, encoding="utf-8")
    env = dict(os.environ)
    env.setdefault("NODE_PATH", subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip())
    res = subprocess.run(["node", str(script), str(site.resolve())], capture_output=True, text=True, timeout=240, env=env)
    assert res.returncode == 0, res.stderr
    r = json.loads(res.stdout.strip().splitlines()[-1])
    county = config.SITE["county_key"]
    assert r["fresh"]["cur"] == ["all"] and r["fresh"]["off"] == 0 and r["fresh"]["line"] == "", r["fresh"]
    pk = r["picked"]
    assert pk["url"].endswith("today.html") and pk["cur"] == ["county"] and pk["stored"] == "county", pk
    assert pk["line"] == "Showing Montgomery County only Show all", pk
    assert pk["off"] > 0 and set(pk["visible"]) == {county}, pk
    assert pk["tagged"] == r["fresh"]["tagged"]                       # hidden, never removed
    ca = r["carried"]
    assert ca["cur"] == ["county"] and ca["off"] == 0 and ca["line"].startswith("Showing Montgomery County only"), ca
    al = r["all"]
    assert al["off"] == 0 and al["line"] == "" and al["cur"] == ["all"] and al["stored"] is None, al
    assert r["hub"]["url"].endswith("school-board.html") and r["hub"]["cur"] == ["school"], r["hub"]
    ot = r["other"]
    assert ot["cur"] == ["school"] and ot["visible"] == [], ot
    assert ot["line"] == ("Showing School board only Nothing on this page is from School board. School board page "
                          "Show all"), ot
    for w in ("phone320", "phone390"):
        assert r[w]["sw"] <= r[w]["cw"], (w, r[w])
        assert r[w]["minH"] >= 44, (w, r[w])
    assert r["errors"] == [], r["errors"]
    bl = r["blocked"]
    assert bl["cur"] == ["county"] and set(bl["visible"]) == {county} and bl["stored"] == "blocked", bl
    assert r["nojs"] == "montgomery-county.html"
    sa, sb, sp, ss = r["searchAll"], r["searchBox"], r["searchPref"], r["searchSchool"]
    assert sa["count"] and sa["count"] != "0 results" and not sa["shown"], sa
    assert sb["cur"] == ["city"] and not sb["shown"] and sb["count"] != "0 results", sb    # the Body box decides
    assert sp["shown"] and sp["line"].startswith("Showing Clarksville only"), sp               # no box: the choice
    assert ss["cur"] == ["all"] and ss["line"] == "" and ss["count"] == sa["count"], ss          # not in the index
    hv, ah = r["hubVisit"], r["afterHub"]
    assert hv["url"].endswith("school-board.html") and hv["cur"] == ["school"] and hv["stored"] == "county", hv
    assert ah["cur"] == ["county"] and ah["stored"] == "county" and ah["off"] == 0, ah
    up, rec = r["landing"]
    assert up == {"flagged": False, "rows": [], "none": False}, up                 # moved out: its own empty line
    assert rec == {"flagged": False, "rows": ["2024-12-09"], "none": False}, rec   # a county row is shown
    rpc_days, all_days = r["daysRpc"], r["daysAll"]
    assert rpc_days and all(d["label"] == d["want"] for d in rpc_days), rpc_days
    assert all(d["dots"] == 0 and re.search(r": no meetings( \(today\))?$", d["label"]) for d in rpc_days), rpc_days
    assert [d["label"] for d in rpc_days if d["label"].endswith("(today)")] == ["Monday, November 4: no meetings (today)"]
    assert all(d["label"] == d["want"] for d in all_days), all_days
    assert "Monday, November 4: 1 meeting (today)" in [d["label"] for d in all_days]
    pb, pa, pt = r["pickBefore"], r["pickAfter"], r["pickBoxAgain"]
    assert pb["ticked"] == ["county"] and "body=county" in pb["url"] and pb["line"] == "", pb
    assert pa["ticked"] == [] and "body=" not in pa["url"] and pa["stored"] == "city", pa       # the chip decides
    assert pa["line"].startswith("Showing Clarksville only") and pa["count"] != pb["count"], pa
    assert pt["ticked"] == ["county"] and pt["line"] == "" and pt["count"] == pb["count"], pt   # a box decides again
    assert r["once"] == {p: {"lines": 1, "events": 1} for p in r["once"]}, r["once"]
    assert set(r["home"]) == {"wide", "phone", "phone320"}
    for name, hm in r["home"].items():      # owner, 2026-11-13: a remembered choice was easy to miss on the home page
        assert hm["text"] == "Showing Montgomery County only Show all" and hm["role"] == "status", (name, hm)
        assert hm["first"] and hm["aboveH1"] and hm["firstScreen"], (name, hm)
        assert hm["oneRow"] and hm["tap"] and hm["sw"] <= hm["cw"], (name, hm)
        assert hm["after"] == {"line": False, "stored": None, "focus": "all"}, (name, hm)
