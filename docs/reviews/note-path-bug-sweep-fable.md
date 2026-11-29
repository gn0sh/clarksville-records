# Bug sweep: the morning-note path, gn0sh/clarksville-records at 772552d

Read-only sweep, 2026-11-29. Copy: `/tmp/claude-0/review-fable` (detached at 772552d; nothing committed or pushed;
GitHub only read, by `scripts/fetch-data.sh`). Data: records-data 63b9d032 (23 files). Proofs:
`/tmp/claude-0/review-fable-tests/` (sources copied at the end of this file); they read build outputs kept in
`/tmp/claude-0/rf-out/`. The sender was never run with `--live` or a key and opened no connection. I tried one
plain, unauthenticated request for the mail provider's public API description (no project detail in it); it did
not connect.

**Single most serious problem: `audience-reach/default-signup-seatless` (bug 1).** A person who signs up with the
form as it loads, on a device with no saved seats, is in no edition on any day, and every run still ends
`sent`, exit 0.

Already known and not re-reported: Nov 26's note lost by trigger changes; Nov 28's note job skipped after a test
failure with no note-failed issue. One line on that family's width is under "Same family as the known skip".

## Proven bugs, most severe first

### 1. HIGH. The default sign-up never gets an email, and every run is green
Key: `audience-reach/default-signup-seatless`. Owner: product-manager (decide the rule), then frontend-engineer
(form) and backend-engineer (sender).

- `sitegen/morning_page.py:25`: `DEFAULT_PICKS = ("zoning", "seats")`: the two boxes ticked when the form loads.
- `sitegen/morning.py:913-919` (`_seat_match`): with district and ward both None, "zoning" and "seats" match nothing.
- `sender/plan.py:126-129`: a shape that selects nothing gets no signature. `sender/deliver.py:696-698`: such a
  subscriber joins no edition. `sender/deliver.py:803`: the run ends `sent`, exit 0.
- The form posts seat tags only when seats are saved on the device (`site/static/morning.js:110-115`). The hint it
  shows without seats is about feeds ("every feed for this list is shown"); nothing says no email will come.

Impact: anyone who types an address and presses the button, without first using the address finder on the home page
and without ticking Budget or Contracts, becomes a confirmed subscriber who is mailed nothing, ever. The `no-tags`
guard does not fire (they carry `note-` tags). Nothing in a run log or an issue shows it.

Proof: `test_seatless_default_signup.py` (3 passed). On the real Nov 26 plan, `seats,zoning|-|-` is not among its
2,112 signatures; three confirmed subscribers tagged exactly as the form posts them give
`morning note 2026-11-26: sent; emails created 0; recipients in total 0`, exit 0, no `create_email` call.

### 2. MEDIUM. Every recipient skipped at the re-read is a green run with no email
Key: `sender-silent-zero/reread-mismatch` (second hole of `sender/tags-silent-zero`). Owner: backend-engineer.

- `sender/deliver.py:709-713`: `stamp()` returns False when the one-subscriber answer has no lists or another shape.
- `sender/deliver.py:754-756`: `if not stamped: continue`. `:803`: `sent`, exit 0.
- `sender/buttondown.py:116-117`: `tags` is optional in the one-subscriber answer; `:279-280`: a 404 is `None`.

Impact: the listing is guarded ("no-tags", exit 2, "a green run would hide it"), the re-read is not. If
`GET /v1/subscribers/{id}` does not carry the same tag names as the listing (platform-facts line 304: how the API
returns `tags` is "checked by the sender's first real run"), the first live morning stamps nobody, creates no email
and looks green.

Proof: `test_reread_mismatch_silent_zero.py` (2 passed, showing the bug): five due recipients, a provider whose
one-subscriber answer has no `tags` (and one that answers 404): `Outcome(0, "sent", 0, 0)`, no `set_metadata`, no
email. Control with a matching re-read: `Outcome(0, "sent", 1, 5)`. The second test runs the shipped adapter
over the tests' fake HTTP layer: same result, the only requests are the two listings and the re-reads. Regression test (fails now):
`test_wanted_behaviour.py::test_wanted_recipients_due_but_none_stamped_is_not_a_green_run`.

### 3. MEDIUM. A morning whose only news nobody can select fails the note job
Key: `plan-contract/send-true-no-edition`. Owner: backend-engineer.

- `sender/plan.py:126-129` leaves every shape out; `:160` still writes `send: true, reason: ok` with no edition.
- `sender/deliver.py:372-373` refuses that plan: "send is true with no edition", exit 2.
- `.github/workflows/daily-update.yml:1815-1825` ("Check the plan (dry run, no secret)") fails; note-failed
  (`:1864-1885`) opens "Daily update: morning note failed".

Impact: a false alarm on a morning with nothing to send, and it will recur: 74 of the 628 real zoning entries print
no district or ward, and 4 real RPC agendas hold only such cases (the "Common Design Review" agendas of 2024-09-23,
2025-06-23, 2025-08-25, 2026-03-23). No mail is lost; the alarm loses its meaning.

Proof: `fuzz_real_docs.py` (each of the 837 real documents with a listed entry as one morning's only news: 833
fine, these 4 refused). `test_unplaced_only_day_fails_note.py` (passes, showing the bug) runs the two real commands:
`python -m sender plan --rehearse` exits 0 and writes `send true, editions []`; `python -m sender deliver` prints
`morning note: the plan file is not valid (send is true with no edition); nothing sent`, exit 2. Regression test
(fails now): `test_wanted_behaviour.py::test_wanted_a_morning_nobody_can_select_is_quiet_not_a_failed_note`.

### 4. MEDIUM-LOW. A document posted again under a new URL is mailed again the next morning
Key: `note-window/reposted-url-renotifies`. Owner: backend-engineer (rule from the architect: what counts as new).

- `sitegen/morning.py:384-391` and `:855-861`: "new" is decided by the source URL's `first_fetched_at`; an entry id
  is de-duplicated only inside one day.

Real data: the city posted the Dec 1 Executive Session agenda as CivicClerk `fileId=3368` (first fetched
2026-11-25T09:17Z, the clock's run; records-data e760809c) and again as `fileId=3369` (19:14Z; 63b9d032). The
Nov 25 note built from e760809c and the Nov 26 note built from the head both hold entry
`city/meeting/2026-12-01-executive/agenda`, "Agenda posted", subject "A new record: your Clarksville morning
note", for the same 2,112 shapes. Had both mornings sent, every "My two seats" subscriber with a ward got the same
record twice. A second re-post in the same six days of collection: Finance Committee agenda for Nov 23
(`fileId=3363` then `3365`; committees are not mailed). An itemised agenda or minutes re-posted this way would
repeat every item or vote. Side effect: `morning/2026-11-25.json` rebuilt on Nov 26 has no entry, so the site's own
file for that day no longer shows what the day's email held.

Proof: `test_reposted_document_mailed_twice.py` (2 passed); `build_nov25.sh` made the Nov 25 build.

### 5. LOW. `MORNING_NOTE_SEND` set to `True` or `TRUE`: a green run that sends nothing, and a silent alarm
Key: `note-lock/switch-case-silent-dry-run`. Owner: devops-engineer.

- `.github/workflows/daily-update.yml:1684` and `:1922`: `vars.MORNING_NOTE_SEND == 'true'` in an `if:` ignores
  case (the file says so itself at `:1651`). `:1849`: bash compares exactly, leaves `--live` out, exit 0.
  `:1938`: clock-missed prints "nothing checked", exit 0. The deploy lock's twin step (`:1653-1656`) fails instead.

Impact: one capital letter in a variable Brian types by hand gives green note jobs, no email and no issue.

Proof: `sim_send_switch_case.py` runs the real `run:` blocks with a stub `python`: `true` passes `--live`; `True`
and `TRUE` call the sender without `--live`, exit 0; clock-missed exits 0 unchecked; the deploy lock exits 1.
Regression test (fails now): `test_wanted_behaviour.py::test_wanted_the_deliver_step_refuses_a_send_switch_that_is_not_exactly_true`.
Assumption: the case rule is GitHub's documented one and the workflow's own comment; not run on GitHub.

### 6. LOW. A recovery run after a partial send can end green having sent nothing
Key: `day-claim/recovery-collects-again`. Owner: backend-engineer with the architect (the claim rule is by design;
the exit code and the forced collect are the gap).

- `.github/workflows/daily-update.yml:1683`: the only send route needs `collect == true`, so a recovery run
  (`docs/ops/morning-note.md:632-636`) always collects and rebuilds the note.
- `sender/deliver.py:560-561` and `:665-666`: any difference in the note or plan digest is "claimed", exit 0.

Impact: if the first run created some emails and then failed, and the rebuilt note differs at all (one more
document in the window; a link whose page number moved), the recovery run is green and the editions the first run
never reached go to nobody. The first run's issue is open, but the recovery looks like success.

Proof: `test_recovery_run_green_but_unsent.py` (1 passed): run 1 `failed ... emails created 1`; run 2 with another
note digest: `claimed (the day belongs to an earlier, different plan); emails created 0`, exit 0.

### 7. LOW. Records first fetched between the clock's build and 07:00 are in no email
Key: `note-window/built-before-cutoff`. Owner: software-architect.

- `config/site.yml:127` (`cutoff: "07:00"`), `sitegen/morning.py:423-429` and `:853-856`: day D's window ends at D
  07:00. The one sending run starts at 03:07 and fixes D's emails by about 04:40 (ADR 0014).

Impact: a document first fetched after that build and before 07:00 (a hand-started run, a backstop run more than
20 hours late) falls in D's window, already mailed, and never in D+1's. Not seen in the data yet: no manifest row
since the clock began (Nov 24) falls in that band.

Proof: `test_window_blind_band.py` (2 passed): a document first fetched at 05:30 on D is in D's note only when it is
rebuilt, and not in D+1's. The same file checks that windows tile time with no gap or overlap across both 2027 DST
changes (they do: no DST bug found in `window()` or `note_day()`).

## Same family as the known skip (not re-reported; for the fix's consumer list)
`note-skip/silent`: the note job has no status function in its `if:` (`daily-update.yml:1681-1685`), note-failed
fires only on failure or cancelled (`:1866`), and clock-missed counts the run as fired (`:1945`; checked with `jq`
on a sample run list). Besides a failed update job, the note is skipped without its issue after a failed push job
and a tripwire hold (`:1639`); each opens its own issue, which does not mention the note. A failed deploy job,
or a deploy lock that is not exactly `true` (`:1653-1656`), opens no issue at all (`:1622-1659` has no failure
step).

## Suspected, unproven
1. `docs/platform-facts.md:304`: that the API returns `tags` as tag names is unverified. If it returns ids, the
   first live run ends `no-tags`, exit 2 (loud, but that morning is lost). The provider's hosts were not reachable
   from here.
2. `scripts/register-morning-clock.ps1:75`: `New-ScheduledTaskTrigger -Daily -At` is widely reported to write a
   start time with a UTC offset ("Synchronize across time zones"), so the task would move to 04:07 or 02:07 local
   after a DST change, against the header's "daylight saving time needs no edit". Still inside the send window.
   No PowerShell on this machine.
3. `scripts/register-morning-clock.ps1:76-77`: `-WakeToRun` with no network condition and no restart count: `gh`
   run the moment the PC wakes, before the network is up, fails once and is not tried again that day.
4. `sitegen/morning.py:867` with `backfill.max_entries: 100`: the largest real documents are city minutes with 58
   and 47 votes; a real morning over 100 entries is written as a backfill day and mails nothing, exit 0. Nov 12
   (135 entries, not a first run) was one, most likely a true catch-up.
5. Observation: records-data has not moved since 63b9d032 (2026-11-25T21:03Z), four days at the time of this sweep.
   Not looked into (the Actions runs were not read).

## What was checked and held up
- The real build for Nov 26 (and Nov 25 from e760809c), `python -m sender plan`, and the note job's four bash steps
  (`sim_note_job.py`: stage, validate, dry-run check, deliver without the switch) on the real plan: all pass under
  `python -I -S`.
- Plan and deliver checks over all 837 real documents one at a time and 150 random groups of 2 to 9 real documents
  on a day with a meeting "today": no crash, no `PlanError`, no body or subject the deliver stage refuses, other
  than bug 3.
- Same-day duplicates: none found by reading `sender/deliver.py` (day claim, stamps, re-runs) and its tests. I ran
  only the fake-provider scenarios in the proofs, not every re-run case. The 07:00 and 10:00 edges and DST days in
  deliver were checked by reading; the note's windows across both 2027 DST changes by test.
- `sender/settings.py` reads the shipped `config/site.yml`; `scripts/fetch-data.sh` ran clean in a worktree;
  `fetch-data.ps1`, `morning-note-probe.ps1` and `register-morning-clock.ps1` were read for PowerShell 5.1 syntax
  and error handling only (nothing found by reading; not run).
- clock-missed: its `date` line run for three days (both 2027 DST days included) and its `jq` filter on a sample
  run list; the rest by reading. The gate's cost is 3 API calls for each of the 20 commits after the baseline (the
  architecture doc already says to move the baseline before a few hundred).
- The full test suite was started as the daily job runs it and stopped by me after 17 minutes on a shared machine:
  2,143 tests had run (21% by its own progress figure), none failed. So "the suite is green at 772552d on today's data" is not
  established here.

## Assumptions
- GitHub's rules for `if:` (case-blind `==`, a job skipped when a needed job did not succeed) are taken from its
  documentation, the workflow's own comments and the Nov 28 run; nothing was run on GitHub.
- Bug 1 is reported as a bug because no spec, design or architecture page says a seatless default sign-up gets
  nothing; if that is intended, the form still needs to say so.
- The task fitted the default model and effort.
- The review copy and `/tmp/claude-0/rf-out/` are left in place so the proofs can be re-run; removing the worktree
  is the manager's call.

## Proof sources

### test_seatless_default_signup.py
```python
"""audience-reach/default-signup-seatless: a confirmed subscriber who sent the Alerts form as it loads (the two
boxes ticked by default, "Zoning near me" and "My two seats", and no seats saved on the device, so no district or
ward tag) is in no edition on any day, and the live run still ends `sent`, exit 0, with 0 emails.

Run from the repo root:  python -m pytest -q /tmp/claude-0/review-fable-tests/test_seatless_default_signup.py -p no:cacheprovider
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]

from sender import common, deliver, plan as plan_mod, settings as settings_mod  # noqa: E402
from sitegen import morning, morning_page  # noqa: E402
from test_morning_sender_deliver import Fake, SECRET  # noqa: E402

REAL_PLAN = Path("/tmp/claude-0/rf-out/q2/2026-11-26/plan.json")     # python -m sender plan on the real Nov 26 build


def test_the_forms_default_boxes_are_the_two_seat_lists():
    assert morning_page.DEFAULT_PICKS == ("zoning", "seats")


def test_no_note_can_ever_select_anything_for_the_default_picks_without_seats():
    """Structural: with district and ward both None, _seat_match is False for zoning and for seats, whatever the entry."""
    for e in ({"district": 5, "ward": 3, "seat_body": "district"}, {"district": None, "ward": 9, "seat_body": "ward"},
              {"district": None, "ward": None, "seat_body": None}):
        for key in ("zoning", "seats"):
            assert morning._seat_match(e, key, {"district": None, "ward": None}) is False


def test_real_nov_26_plan_sends_the_default_signup_nothing_and_reports_sent():
    plan = json.loads(REAL_PLAN.read_text(encoding="utf-8"))
    assert plan["send"] is True and len(plan["editions"]) == 1
    default_shape = common.signature(morning_page.DEFAULT_PICKS, None, None)
    assert default_shape == "seats,zoning|-|-" and default_shape not in plan["signatures"]
    # three confirmed subscribers exactly as the form posts them: tags note-zoning + note-seats, no seat tag
    people = [{"id": f"sub-{n}", "type": "regular", "tags": ["note-zoning", "note-seats"], "metadata": {}}
              for n in range(3)]
    fake, lines = Fake(people), []
    cfg = settings_mod.load(ROOT / "config" / "site.yml")
    res = deliver.run(plan, cfg, provider=fake, live=True, stamp_secret=SECRET, sleep=lambda _s: None,
                      now=datetime(2026, 11, 26, 4, 40, tzinfo=ZoneInfo("America/Chicago")), out=lines.append)
    print("\n".join(lines))
    # the run is green and says "sent", yet nobody is mailed and nothing was created
    assert res == deliver.Outcome(0, "sent", 0, 0)
    assert fake.created == [] and "create_email" not in fake.calls
```

### test_reread_mismatch_silent_zero.py
```python
"""sender/tags-silent-zero (second hole): deliver ends non-zero ("no-tags") when the LISTING shows confirmed
subscribers with no note- tag, because "a green run would hide it". The same doubt on the per-subscriber re-read
(GET /subscribers/{id}, just before each stamp) is not guarded: when that answer does not carry the same tags as
the listing row for anyone (platform-facts: how the API returns `tags` is still unverified, "checked by the sender's
first real run"), or answers 404, stamp() skips every recipient, no email is created, and the run ends `sent`,
exit 0, "emails created 0". The first live morning would look green and reach nobody.
"""
import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
from sender import deliver, settings as settings_mod  # noqa: E402
from test_morning_sender_deliver import Fake, SECRET  # noqa: E402

PLAN = Path("/tmp/claude-0/rf-out/q2/2026-11-26/plan.json")           # the real Nov 26 plan
NOW = datetime(2026, 11, 26, 4, 40, tzinfo=ZoneInfo("America/Chicago"))


class DetailWithoutTags(Fake):
    """The listing carries tag names; the one-subscriber answer does not (or carries them in another form)."""
    def subscriber(self, subscriber_id):
        row = super().subscriber(subscriber_id)
        row.pop("tags", None)
        return row


class DetailNotFound(Fake):
    def subscriber(self, subscriber_id):
        self._hit("subscriber")
        return None


def _run(fake):
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    lines = []
    res = deliver.run(plan, settings_mod.load(ROOT / "config" / "site.yml"), provider=fake, live=True,
                      stamp_secret=SECRET, now=NOW, sleep=lambda _s: None, out=lines.append)
    return res, lines


def test_every_recipient_skipped_at_the_reread_is_a_green_run_with_no_email():
    people = [{"id": f"sub-{n}", "type": "regular", "tags": ["note-seats", "note-budget", f"note-ward-{n + 1}"],
               "metadata": {}} for n in range(5)]
    for kind in (DetailWithoutTags, DetailNotFound):
        fake = kind(copy.deepcopy(people))
        res, lines = _run(fake)
        print(kind.__name__, lines)
        assert fake.calls.count("subscriber") == 5 and "set_metadata" not in fake.calls and fake.created == []
        assert res == deliver.Outcome(0, "sent", 0, 0)          # green; 5 people were due the day's one edition
    # control: the same people with a matching re-read get the email
    ok = Fake(copy.deepcopy(people))
    assert _run(ok)[0] == deliver.Outcome(0, "sent", 1, 5)


def test_same_through_the_real_adapter_over_a_fake_http_layer():
    """sender/buttondown.py accepts a one-subscriber answer with no `tags` key (only a present `tags` is checked) and
    turns a 404 into None, so the hole is in the shipped adapter + deliver pair, not only in the tests' fake."""
    from sender import buttondown
    from test_morning_sender_buttondown import FakeHTTP, Resp
    people = [{"id": f"sub-{n}", "type": "regular", "tags": ["note-seats", f"note-ward-{n + 1}"], "metadata": {},
               "email_address": f"p{n}@example.com"} for n in range(3)]
    for answer in (lambda p: Resp(200, {k: v for k, v in p.items() if k != "tags"}), lambda p: Resp(404, {"detail": "Not found."})):
        http = FakeHTTP(people, faults={("GET", "/subscribers/{id}"): [answer(p) for p in people]})
        key = "made-up-test-key-not-a-real-one-36ch"
        provider = buttondown.Buttondown(key, opener=http, sleep=lambda _s: None, monotonic=lambda: 0.0)
        plan = json.loads(PLAN.read_text(encoding="utf-8"))
        lines = []
        res = deliver.run(plan, settings_mod.load(ROOT / "config" / "site.yml"), provider=provider, live=True,
                          stamp_secret=key.encode(), now=NOW, sleep=lambda _s: None, out=lines.append)
        methods = [(m, FakeHTTP.route(u.split("?")[0].split("api.buttondown.com")[1])) for m, u, *_ in http.requests]
        print(lines, methods)
        assert res == deliver.Outcome(0, "sent", 0, 0)
        assert ("POST", "/emails") not in methods and not any(m == "PATCH" for m, _ in methods)
```

### test_unplaced_only_day_fails_note.py
```python
"""plan-contract/send-true-no-edition: a day whose only new entries nobody can select (a real RPC agenda whose zoning
cases print no district or ward) makes the plan stage write `send: true, reason: ok` with no edition; the deliver
stage's own check then refuses that plan ("send is true with no edition"), exit 2: the note job fails at "Check the
plan (dry run, no secret)" and note-failed opens "Daily update: morning note failed" on a morning with nothing to send.

Needs /tmp/claude-0/rf-out/docs.pkl (capture_docs.py: what the real build hands morning.write).
Run from the repo root: RECORDS_SITE_URL=https://daylight.gnoshcodes.com/ python -m pytest -q <this file> -p no:cacheprovider -s
"""
import json
import pickle
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT)]

from sender import __main__ as cli, deliver, plan as plan_mod, settings as settings_mod  # noqa: E402
from sitegen import config, morning  # noqa: E402

URL = "https://www.cmcrpc.com/wp-content/uploads/2024/09/Agenda-9-23-2024-Common-Design-Review.pdf"
D = date(2026, 11, 26)


def test_real_rpc_agenda_alone_gives_a_plan_the_deliver_stage_refuses(tmp_path, capsys):
    p = pickle.load(open("/tmp/claude-0/rf-out/docs.pkl", "rb"))
    doc = next(d for d in p["docs"] if d["url"] == URL)
    when = datetime(2026, 11, 25, 12, 0, tzinfo=ZoneInfo("America/Chicago"))        # inside Nov 26's window
    note = morning.day(D, [doc], {URL: when}, config.SITE, data_as_of="2026-11-25", meetings=p["meetings"])
    assert note["backfill"] is False and note["entries"], "a normal day with entries"
    assert all(e["lists"] == ["zoning"] and e["district"] is None and e["ward"] is None for e in note["entries"])
    (tmp_path / "site" / "morning").mkdir(parents=True)
    (tmp_path / "site" / "morning" / f"{D}.json").write_text(json.dumps(note, ensure_ascii=False), encoding="utf-8")
    # the update job's step: python -m sender plan --rehearse --site build/site --out build/morning-send
    assert cli.main(["plan", "--rehearse", "--site", str(tmp_path / "site"), "--out", str(tmp_path / "out"),
                     "--date", str(D)]) == 0
    plan_path = tmp_path / "out" / str(D) / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert plan["send"] is True and plan["reason"] == "ok" and plan["editions"] == [] and plan["signatures"] == {}
    # the note job's step "Check the plan (dry run, no secret)": python -m sender deliver --plan ... --config ...
    capsys.readouterr()
    code = cli.main(["deliver", "--plan", str(plan_path), "--config", str(ROOT / "config" / "site.yml")])
    out = capsys.readouterr().out
    print(out)
    assert code == 2 and "the plan file is not valid (send is true with no edition); nothing sent" in out
    # what it should be: a quiet morning (exit 0), as for a note with no entries
```

### test_reposted_document_mailed_twice.py
```python
"""note-window/reposted-url-renotifies: "new" is decided per source URL (first_fetched_at by URL, sitegen/morning.py
window rule), so a file the clerk posts again under a new URL is new again. Real data: the city posted the Dec 1
Executive Session agenda as CivicClerk fileId=3368 (first fetched 2026-11-25 03:17 CT, by the clock's run) and again
as fileId=3369 (first fetched 13:14 CT the same day). The Nov 25 note (data commit e760809c) and the Nov 26 note
(data commit 63b9d032) both carry entry city/meeting/2026-12-01-executive/agenda, "Agenda posted", for the same 2112
subscriber shapes, under the subject "A new record".

Needs: /tmp/claude-0/rf-out/y25 (build of records-data e760809c, today=2026-11-25; build_nov25.sh),
/tmp/claude-0/rf-out/y26 (build of the head, today=2026-11-26), and their `python -m sender plan` outputs q25, q2.
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
from sender import deliver, settings as settings_mod  # noqa: E402
from test_morning_sender_deliver import Fake, SECRET  # noqa: E402

OUT = Path("/tmp/claude-0/rf-out")
TZ = ZoneInfo("America/Chicago")
ENTRY = "city/meeting/2026-12-01-executive/agenda"


def _note(site, day):
    return json.loads((OUT / site / "morning" / f"{day}.json").read_text(encoding="utf-8"))


def test_the_same_record_is_new_on_two_consecutive_real_mornings():
    n25, n26 = _note("y25", "2026-11-25"), _note("y26", "2026-11-26")
    assert [e["id"] for e in n25["entries"]] == [ENTRY] == [e["id"] for e in n26["entries"]]
    assert {n25["entries"][0]["recorded"], n26["entries"][0]["recorded"]} == {"Agenda posted"}
    assert "fileId=3368" in n25["entries"][0]["source"]["url"] and "fileId=3369" in n26["entries"][0]["source"]["url"]
    # and the site's own archive of Nov 25, rebuilt a day later, no longer shows what was mailed that day
    assert _note("y26", "2026-11-25")["entries"] == []


def test_one_subscriber_gets_it_on_both_mornings():
    cfg = settings_mod.load(ROOT / "config" / "site.yml")
    person = {"id": "sub-1", "type": "regular", "tags": ["note-seats", "note-ward-3"], "metadata": {}}
    fake = Fake([person])
    got = []
    for folder, day in (("q25", "2026-11-25"), ("q2", "2026-11-26")):
        plan = json.loads((OUT / folder / day / "plan.json").read_text(encoding="utf-8"))
        y, m, d = (int(x) for x in day.split("-"))
        res = deliver.run(plan, cfg, provider=fake, live=True, stamp_secret=SECRET, sleep=lambda _s: None,
                          now=datetime(y, m, d, 4, 40, tzinfo=TZ), out=lambda _l: None)
        assert res == deliver.Outcome(0, "sent", 1, 1)
        got.append((fake.created[-1]["subject"], plan["editions"][0]["entry_ids"], fake.audience(fake.created[-1])))
    print(got)
    assert got[0] == got[1] == ("A new record: your Clarksville morning note", [ENTRY], {"sub-1"})
```

### test_recovery_run_green_but_unsent.py
```python
"""day-claim/recovery-collects-again: the only send route needs collect=true (note job `if:`; runbook "When the note
job fails": recovery = one more run with collect and send_note true). So the recovery run always collects and
rebuilds the note. If the first run died after creating some of the day's emails and the rebuilt note differs at all
(one more document fetched in the window, a moved page number in a link), the recovery run reads the day as
"claimed by an earlier, different plan": exit 0, nothing created. The note job is green and the editions the first
run never reached go to nobody.
"""
import copy
import sys
from pathlib import Path

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
from sender import deliver  # noqa: E402
from test_morning import D, inputs  # noqa: E402,F401
from test_morning_sender_plan import msite  # noqa: E402,F401
from test_morning_sender_deliver import Fake, go, people, plan  # noqa: E402,F401


def test_recovery_after_a_partial_send_is_green_and_sends_nothing(plan):  # noqa: F811
    fake = Fake(people(plan), fail={"create_email": [None, deliver.ProviderError("timeout")]})
    first, text1 = go(plan, fake)
    assert (first.code, first.status, first.editions) == (1, "failed", 1), text1       # 1 of 3 editions created
    wanted = {e["key"] for e in plan["editions"]
              if any(k == e["key"] for k in plan["signatures"].values())}
    # the recovery run collected again: the same day's note, one document more (any change gives another digest)
    again = copy.deepcopy(plan)
    again["note_sha256"] = "f" * 64
    fake.fail = {}
    second, text2 = go(again, fake)
    print(text1, text2, sep="\n")
    assert second == deliver.Outcome(0, "claimed", 0, 0)
    assert len(fake.created) == 1 and len(wanted) > 1          # the other editions were never created, by either run
```

### test_window_blind_band.py
```python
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
```

### test_wanted_behaviour.py
```python
"""The fixes' regression tests: each FAILS at 772552d and should pass once its bug is fixed.
Run from the repo root: RECORDS_SITE_URL=https://daylight.gnoshcodes.com/ python -m pytest -q <this file> -p no:cacheprovider
"""
import copy
import json
import os
import pickle
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path("/tmp/claude-0/review-fable")
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
from sender import __main__ as cli, deliver, settings as settings_mod  # noqa: E402
from sitegen import config, morning  # noqa: E402
from test_morning_sender_deliver import Fake, SECRET  # noqa: E402

TZ = ZoneInfo("America/Chicago")


def test_wanted_a_morning_nobody_can_select_is_quiet_not_a_failed_note(tmp_path):
    """plan-contract/send-true-no-edition"""
    url = "https://www.cmcrpc.com/wp-content/uploads/2024/09/Agenda-9-23-2024-Common-Design-Review.pdf"
    p = pickle.load(open("/tmp/claude-0/rf-out/docs.pkl", "rb"))
    doc = next(d for d in p["docs"] if d["url"] == url)
    day = date(2026, 11, 26)
    note = morning.day(day, [doc], {url: datetime(2026, 11, 25, 12, 0, tzinfo=TZ)}, config.SITE,
                       data_as_of="2026-11-25", meetings=p["meetings"])
    (tmp_path / "site" / "morning").mkdir(parents=True)
    (tmp_path / "site" / "morning" / f"{day}.json").write_text(json.dumps(note, ensure_ascii=False), encoding="utf-8")
    assert cli.main(["plan", "--rehearse", "--site", str(tmp_path / "site"), "--out", str(tmp_path / "out"),
                     "--date", str(day)]) == 0
    plan_path = tmp_path / "out" / str(day) / "plan.json"
    assert cli.main(["deliver", "--plan", str(plan_path), "--config", str(ROOT / "config" / "site.yml")]) == 0


def test_wanted_recipients_due_but_none_stamped_is_not_a_green_run():
    """sender-silent-zero/reread-mismatch"""
    class DetailWithoutTags(Fake):
        def subscriber(self, subscriber_id):
            row = super().subscriber(subscriber_id)
            row.pop("tags", None)
            return row
    plan = json.loads(Path("/tmp/claude-0/rf-out/q2/2026-11-26/plan.json").read_text(encoding="utf-8"))
    people = [{"id": f"sub-{n}", "type": "regular", "tags": ["note-seats", f"note-ward-{n + 1}"], "metadata": {}}
              for n in range(5)]
    res = deliver.run(plan, settings_mod.load(ROOT / "config" / "site.yml"), provider=DetailWithoutTags(people),
                      live=True, stamp_secret=SECRET, now=datetime(2026, 11, 26, 4, 40, tzinfo=TZ),
                      sleep=lambda _s: None, out=lambda _l: None)
    assert res.code != 0, res


def test_wanted_the_deliver_step_refuses_a_send_switch_that_is_not_exactly_true(tmp_path):
    """note-lock/switch-case-silent-dry-run: the job's `if:` let it run (== ignores case), so anything but exactly
    'true' here must stop the step, as the deploy lock's step does."""
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "daily-update.yml").read_text(encoding="utf-8"))
    run = next(s for s in wf["jobs"]["note"]["steps"] if s["name"] == "Deliver the morning note")["run"]
    lib = tmp_path / "lib"; lib.mkdir(); bin_ = tmp_path / "bin"; bin_.mkdir()
    (bin_ / "python").write_text("#!/bin/sh\nexit 0\n"); (bin_ / "python").chmod(0o755)
    digest = subprocess.run(["bash", "-c", "cd \"$1\" && { find . -printf '%y %m %p\\n' | LC_ALL=C sort && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum; } | sha256sum", "_", str(lib)],
                            capture_output=True, text=True).stdout.split()[0]
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "NOTE_LIB": str(lib), "NOTE_LIB_SUM": digest, "PLAN": "/x/plan.json",
           "GITHUB_EVENT_NAME": "workflow_dispatch", "SEND_NOTE": "true", "COLLECT": "true", "DISPATCH_ACTOR": "gn0sh",
           "TRIGGERING_ACTOR": "gn0sh", "MORNING_NOTE_SEND": "True"}
    assert subprocess.run(["bash", "-e", "-c", run], env=env, capture_output=True, text=True).returncode != 0
```

### sim_send_switch_case.py
```python
"""note-lock/switch-case-silent-dry-run: GitHub's `==` in an `if:` ignores case (the workflow says so itself at the
deploy lock), so MORNING_NOTE_SEND = 'True' or 'TRUE' passes the note job's `if:` and clock-missed's `if:`. The
Deliver step's bash then compares exactly, leaves `--live` out and exits 0 (a dry run), and clock-missed says
"nothing checked" and exits 0. Every job is green and nobody is mailed. The deploy lock's twin step fails instead.

Runs the two real `run:` blocks from .github/workflows/daily-update.yml with a stub `python`, `find`, `gh`.
"""
import os, subprocess, sys, tempfile, textwrap
from pathlib import Path
import yaml
wf = yaml.safe_load(Path('/tmp/claude-0/review-fable/.github/workflows/daily-update.yml').read_text())
jobs = wf['jobs']
print("note if:        ", jobs['note']['if'])
print("clock-missed if:", jobs['clock-missed']['if'])
deliver = next(s for s in jobs['note']['steps'] if s['name'] == 'Deliver the morning note')['run']
clock = jobs['clock-missed']['steps'][0]['run']
lock = next(s for s in jobs['deploy']['steps'] if s['name'].startswith('Check the deploy lock'))
with tempfile.TemporaryDirectory() as t:
    t = Path(t); bin_ = t / 'bin'; bin_.mkdir(); lib = t / 'lib'; lib.mkdir()
    (bin_ / 'python').write_text('#!/bin/sh\necho "STUB python called with: $*"\nexit 0\n'); (bin_ / 'python').chmod(0o755)
    (bin_ / 'gh').write_text('#!/bin/sh\necho "STUB gh called: $*" >&2\nexit 0\n'); (bin_ / 'gh').chmod(0o755)
    # the staged-lib digest the step re-checks: compute it the way the workflow does
    sum_ = subprocess.run(['bash', '-c', "cd \"$1\" && { find . -printf '%y %m %p\\n' | LC_ALL=C sort && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum; } | sha256sum", '_', str(lib)],
                          capture_output=True, text=True).stdout.split()[0]
    base = {'PATH': f"{bin_}:{os.environ['PATH']}", 'NOTE_LIB': str(lib), 'NOTE_LIB_SUM': sum_, 'PLAN': '/x/plan.json',
            'GITHUB_EVENT_NAME': 'workflow_dispatch', 'SEND_NOTE': 'true', 'COLLECT': 'true',
            'DISPATCH_ACTOR': 'gn0sh', 'TRIGGERING_ACTOR': 'gn0sh', 'BUTTONDOWN_API_KEY': '', 'MORNING_NOTE_CANARY_IDS': ''}
    for value in ('true', 'True', 'TRUE'):
        r = subprocess.run(['bash', '-e', '-c', deliver], env={**base, 'MORNING_NOTE_SEND': value}, capture_output=True, text=True)
        print(f"\nDeliver step, MORNING_NOTE_SEND={value!r}: exit {r.returncode}\n  " + r.stdout.strip().replace('\n', '\n  '))
        r = subprocess.run(['bash', '-e', '-c', clock], env={**base, 'SEND': value, 'GH_TOKEN': 'x', 'GITHUB_REPOSITORY': 'o/r',
                           'SITE_TZ': 'America/Chicago', 'CLOCK_TITLE': 't', 'CLOCK_RUN': 'Daily update (morning note)',
                           'GITHUB_SERVER_URL': 'https://github.com', 'GITHUB_RUN_ID': '1'}, capture_output=True, text=True)
        print(f"clock-missed step, SEND={value!r}: exit {r.returncode}: {r.stdout.strip()[:120]} {r.stderr.strip()[:160]}")
        r = subprocess.run(['bash', '-e', '-c', lock['run']], env={**base, 'E': value}, capture_output=True, text=True)
        print(f"deploy lock step, RECORDS_DEPLOY_ENABLED={value!r}: exit {r.returncode}")
```

### sim_note_job.py
```python
"""Throwaway: run the note job's real bash steps (stage, validate, dry-run check, deliver WITHOUT the send switch,
so it stays a dry run) on the real Nov 26 plan. No key, no --live."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
import yaml
ROOT = Path('/tmp/claude-0/review-fable')
steps = {s['name']: s for s in yaml.safe_load((ROOT / '.github/workflows/daily-update.yml').read_text())['jobs']['note']['steps']}
plan_src = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as t:
    t = Path(t); rt = t / 'runner-temp'; rt.mkdir(); genv = t / 'github-env'; genv.write_text('')
    bin_ = t / 'bin'; bin_.mkdir(); os.symlink(shutil.which('python3'), bin_ / 'python')
    shutil.copytree(plan_src, rt / 'morning-send')
    env = {'PATH': f"{bin_}:{os.environ['PATH']}", 'RUNNER_TEMP': str(rt), 'GITHUB_ENV': str(genv), 'HOME': str(t),
           'GITHUB_EVENT_NAME': 'workflow_dispatch', 'MORNING_NOTE_SEND': '', 'SEND_NOTE': 'true', 'COLLECT': 'true',
           'DISPATCH_ACTOR': 'gn0sh', 'TRIGGERING_ACTOR': 'gn0sh', 'MORNING_NOTE_CANARY_IDS': ''}
    for name in ('Stage the sender outside the checkout', 'Validate the plan files', 'Check the plan (dry run, no secret)',
                 'Deliver the morning note'):
        for line in genv.read_text().splitlines():
            k, _, v = line.partition('='); env[k] = v
        r = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', steps[name]['run']], cwd=ROOT, env=env, capture_output=True, text=True)
        print(f"== {name}: exit {r.returncode}\n{(r.stdout + r.stderr).strip()[:900]}")
        if r.returncode: break
```

### fuzz_real_docs.py
```python
"""Throwaway: every real document as "the one new document of a day": does the plan stage build, and does the
deliver stage's own check accept the plan? (A PlanError or bad-plan here is a morning that would send nothing.)"""
import json, pickle, sys, tempfile, time, collections
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT = Path('/tmp/claude-0/review-fable')
sys.path[:0] = [str(ROOT)]
from sitegen import config, morning
from sender import plan as plan_mod, deliver, settings as settings_mod
P = pickle.load(open('/tmp/claude-0/rf-out/docs.pkl', 'rb'))
docs, first, meetings = P['docs'], P['first'], P['meetings']
cfg = config.SITE
D = date(2026, 11, 26)
zone = ZoneInfo('America/Chicago')
at = datetime(2026, 11, 25, 12, 0, tzinfo=zone)          # inside Nov 26's window
s = settings_mod.load(ROOT / 'config' / 'site.yml')
step = int(sys.argv[1]) if len(sys.argv) > 1 else 1
todo = [d for d in docs if any(e['lists'] for e in d['entries'])][::step]
bad = collections.Counter(); examples = {}
t0 = time.time()
with tempfile.TemporaryDirectory() as tmp:
    site = Path(tmp); (site / 'morning').mkdir()
    for n, d in enumerate(todo):
        note = morning.day(D, [d], {d['url']: at}, cfg, data_as_of='2026-11-25', meetings=meetings)
        (site / 'morning' / f'{D.isoformat()}.json').write_text(json.dumps(note, ensure_ascii=False), encoding='utf-8')
        try:
            built = plan_mod.build(site, D, cfg, rehearse=True)
        except plan_mod.PlanError as exc:
            k = 'PlanError: ' + str(exc)[:60]; bad[k] += 1; examples.setdefault(k, d['url']); continue
        except Exception as exc:
            k = 'CRASH ' + type(exc).__name__ + ': ' + str(exc)[:80]; bad[k] += 1; examples.setdefault(k, d['url']); continue
        plan = json.loads(plan_mod.dumps(built['plan']))
        if note['entries'] and not plan['editions']:
            bad['no edition for a non-empty note'] += 1; examples.setdefault('no edition', d['url'])
        res = deliver.run(plan, s, live=False, out=lambda _l: None)
        if res.status != 'dry-run':
            bad['deliver refuses: ' + res.status] += 1; examples.setdefault('deliver ' + res.status, d['url'])
print('documents tried', len(todo), 'seconds', round(time.time() - t0), 'problems', dict(bad))
for k, v in examples.items(): print(' ', k, '->', v)
```

### fuzz_real_combos.py
```python
"""Throwaway: random groups of real documents as one morning's news, on a day with a meeting "today"."""
import json, pickle, random, sys, tempfile, time, collections
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT = Path('/tmp/claude-0/review-fable'); sys.path[:0] = [str(ROOT)]
from sitegen import config, morning
from sender import plan as plan_mod, deliver, settings as settings_mod
P = pickle.load(open('/tmp/claude-0/rf-out/docs.pkl', 'rb'))
docs, meetings = [d for d in P['docs'] if any(e['lists'] for e in d['entries'])], P['meetings']
cfg = config.SITE; s = settings_mod.load(ROOT / 'config' / 'site.yml')
D = date(2026, 12, 1); at = datetime(2026, 11, 30, 12, 0, tzinfo=ZoneInfo('America/Chicago'))
rnd = random.Random(7); bad = collections.Counter(); ex = {}; subjects = collections.Counter(); t0 = time.time(); sizes = []
with tempfile.TemporaryDirectory() as tmp:
    site = Path(tmp); (site / 'morning').mkdir()
    for n in range(int(sys.argv[1])):
        pick = rnd.sample(docs, rnd.choice([2, 2, 3, 4, 6, 9]))
        note = morning.day(D, pick, {d['url']: at for d in pick}, cfg, data_as_of='2026-11-30', meetings=meetings)
        if note['backfill']: continue
        (site / 'morning' / f'{D}.json').write_text(json.dumps(note, ensure_ascii=False), encoding='utf-8')
        try:
            built = plan_mod.build(site, D, cfg, rehearse=True)
        except Exception as exc:
            k = type(exc).__name__ + ': ' + str(exc)[:90]; bad[k] += 1; ex.setdefault(k, [d['url'][-60:] for d in pick]); continue
        plan = json.loads(plan_mod.dumps(built['plan']))
        sizes.append(len(plan['editions']))
        for e in plan['editions']: subjects[e['subject'].split(':')[0][:40]] += 1
        res = deliver.run(plan, s, live=False, out=lambda _l: None)
        if res.status != 'dry-run' and plan['editions']:
            bad['deliver refuses: ' + res.status] += 1
print('tried', sys.argv[1], 'seconds', round(time.time() - t0), 'max editions', max(sizes), 'problems', dict(bad))
for k, v in ex.items(): print(' ', k, v)
print('coming_up today rows:', sum(1 for r in note['coming_up'] if r['date'] == str(D)), '| sample subjects:', subjects.most_common(4))
```

### capture_docs.py
```python
"""Throwaway: run the real build and capture what morning.write() is given (docs, first, bulk)."""
import pickle, sys, os
sys.path.insert(0, '/tmp/claude-0/review-fable')
os.chdir('/tmp/claude-0/review-fable')
from datetime import date
from sitegen import build, morning
orig = morning.write
def spy(out, today, docs, first, cfg=None, data_as_of="", bulk=frozenset(), data_as_of_utc=False, meetings=None):
    pickle.dump({"docs": docs, "first": first, "bulk": bulk, "data_as_of": data_as_of, "meetings": meetings,
                 "data_as_of_utc": data_as_of_utc}, open('/tmp/claude-0/rf-out/docs.pkl', 'wb'))
    return orig(out, today, docs, first, cfg, data_as_of, bulk, data_as_of_utc, meetings)
morning.write = spy
build.morning_mod.write = spy
build.build('data/facts.json', '/tmp/claude-0/rf-out/y26b', target='pages', today=date(2026, 11, 26))
print("done")
```

### build_nov25.sh
```bash
#!/usr/bin/env bash
# Throwaway: build the Nov 25 note from the data commit the Nov 25 clock run pushed (records-data e760809c),
# inside the review copy only; data/ is put back afterwards.
set -uo pipefail
cd /tmp/claude-0/review-fable || exit 1
rm -rf /tmp/claude-0/rf-out/data-e760 && mkdir -p /tmp/claude-0/rf-out/data-e760
git archive e760809c data | tar -x -C /tmp/claude-0/rf-out/data-e760 || exit 1
mv data /tmp/claude-0/rf-out/data-head || exit 1
mv /tmp/claude-0/rf-out/data-e760/data data
RECORDS_SITE_URL=https://daylight.gnoshcodes.com/ RECORDS_BUILD_TARGET=pages python3 -c "from sitegen import build; from datetime import date; build.build('data/facts.json','/tmp/claude-0/rf-out/y25',target='pages',today=date(2026,11,25))"
rc=$?
rm -rf /tmp/claude-0/rf-out/data-e760-used && mv data /tmp/claude-0/rf-out/data-e760-used
mv /tmp/claude-0/rf-out/data-head data
echo "build rc=$rc; data restored: $(git -C /tmp/claude-0/review-fable status --short | wc -l) changed files"
```
