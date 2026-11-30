"""The seal the run-path fixtures are checked with (collector/tests/run_isolation.py, problem key
test-isolation/live-fetch-in-run-fixture) refuses and lists what it promises to, and nothing it does not."""
import socket

import pytest

from collector.tests import run_isolation as RI


def test_the_run_path_steps_are_read_from_cmd_run():
    steps = RI.run_path_steps()
    assert {"cmd_fetch", "cmd_build", "finance_fetcher", "run_finance", "run_agendas", "run_rpc",
            "run_county_committees", "run_school_videos", "run_city_books"} <= set(steps)
    assert set(RI.unreplaced_steps()) == set(steps)          # nothing replaced here


def test_a_write_under_the_real_data_folder_is_refused_and_listed():
    target = RI.ROOT / "data" / "run-isolation-probe.json"
    with RI.sealed() as tried:
        with pytest.raises(PermissionError, match="test-isolation/live-fetch-in-run-fixture"):
            target.write_text("{}")
        with pytest.raises(PermissionError):
            (RI.ROOT / "build" / "site" / "run-isolation-probe").mkdir(parents=True)
    assert not target.exists() and tried[0] == f"write: {target}" and tried[1].startswith("os.mkdir: ")
    assert (RI.ROOT / "data" / "facts.json").read_bytes()    # reading is fine


def test_a_connection_and_a_name_lookup_are_refused_and_listed():
    with RI.sealed() as tried:
        with pytest.raises(PermissionError):
            socket.getaddrinfo("www.montgomerytn.gov", 443)
        s = socket.socket()
        try:
            with pytest.raises(PermissionError):
                s.connect(("127.0.0.1", 9))
        finally:
            s.close()
    assert [t.split()[1] for t in tried] == ["socket.getaddrinfo", "socket.connect"]


def test_writes_elsewhere_and_after_the_seal_are_untouched(tmp_path):
    with RI.sealed() as tried:
        (tmp_path / "ok.json").write_text("{}")
    assert tried == []
    assert (tmp_path / "ok.json").read_text() == "{}"
