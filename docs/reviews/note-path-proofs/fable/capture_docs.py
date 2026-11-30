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
