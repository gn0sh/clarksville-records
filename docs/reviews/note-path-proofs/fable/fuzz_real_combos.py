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
