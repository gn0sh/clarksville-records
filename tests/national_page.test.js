// Node tests for the Daylight Digest entry page wiring, national.js mount() (daylight-national F2; architecture 4.1,
// 4.2, 4.2a, 3.8; UX docs/design/daylight-national.md sections 1 to 3). Usage: node tests/national_page.test.js (also
// run by tests/test_national_js.py). No browser, no network, no dependency: a small fake DOM below stands in for
// digest/index.html's mount points (site/templates/digest/index.html.j2), with a fake storage, fetch, counter and
// timers. The page directory, the lookup.*/form.*/count.* strings and the config are the real ones the builder embeds
// (sitegen/national.py page_directory, national_pages.load_page_labels, morning_page.settings), so the words and
// statuses tested are the shipped ones. Each test names the F2 "done when" clause it covers.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const ROOT = path.join(__dirname, '..');
const N = require(path.join(ROOT, 'site', 'static', 'national.js'));
const PUBLIC_SQ = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'national', 'census-1-public-sq.json'), 'utf8'));

const BLOCKS = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-c', [
  'import json',
  'from datetime import datetime, timezone',
  'from sitegen import national as n, national_pages as npg, morning_page',
  'd, f, l = n.load_all()',
  'pd = n.page_directory(d, f, l, built_at=datetime(2026, 11, 19, 15, tzinfo=timezone.utc),',
  '                      last_ok_at={"place-4715160": "2026-11-19T06:00:00Z"}, root="../",',
  '                      is_built=lambda _p: True)',
  'L = npg.load_page_labels()',
  'st = {k: v for k, v in L.items() if k.startswith(npg.SCRIPT_GROUPS)}',
  'note = morning_page.settings() or {}',
  'cfg = {"schema": "daylight-digest-config/1", "frame": "geo-frame.html", "covered": "covered.html",',
  '       "requested": "requested.html", "form_action": note.get("form_action"),',
  '       "privacy_url": note.get("privacy_url"), "morning": "alerts.html#note", "share_url": npg.share_url()}',
  'print(json.dumps({"pagedir": n.embed_json(pd), "strings": n.embed_json(st), "config": n.embed_json(cfg),',
  '                  "find": L["index.find"], "lookedUp": L["lookup.looked-up"]}))',
].join('\n')], { cwd: ROOT, encoding: 'utf8' }));
const STR = JSON.parse(BLOCKS.strings);
const CFG = JSON.parse(BLOCKS.config);
const ACTION = CFG.form_action;
// UX v1.2 lines: the builder adds election_url and census_url to #digest-config (another task); the tests give them
// here, and a config without them draws neither line.
const ELECTION = 'https://www.usa.gov/election-office';
const CENSUS_LOOKUP = 'https://geocoding.geo.census.gov/geocoder/geographies/address?form';
const V12 = { election_url: ELECTION, census_url: CENSUS_LOOKUP };
assert.ok(/^https:\/\/buttondown\.com\//.test(ACTION), 'the real form_action');

// --- a fake DOM: just what national.js and lookup() use ---------------------------------------------------------
class Node_ {
  constructor(doc, tag) {
    this.ownerDocument = doc; this.tagName = tag ? tag.toUpperCase() : '#text'; this.nodeType = tag ? 1 : 3;
    this.children = []; this.attrs = new Map(); this.listeners = new Map(); this.parentNode = null;
    this.hidden = false; this._text = ''; this.value = ''; this.checked = false;
  }
  get textContent() { return this.nodeType === 3 ? this._text : this.children.map((c) => c.textContent).join(''); }
  set textContent(v) {
    if (this.nodeType === 3) { this._text = String(v); return; }
    this.children.forEach((c) => { c.parentNode = null; });
    this.children = [];
    if (String(v) !== '') { this.appendChild(this.ownerDocument.createTextNode(String(v))); }
  }
  get innerHTML() { throw new Error('innerHTML read'); }
  set innerHTML(v) { throw new Error('innerHTML write'); }
  get firstChild() { return this.children[0] || null; }
  get nextSibling() {
    const sib = this.parentNode ? this.parentNode.children : [];
    return sib[sib.indexOf(this) + 1] || null;
  }
  insertBefore(c, ref) {
    if (!ref) { return this.appendChild(c); }
    if (c.parentNode) { c.parentNode.removeChild(c); }
    const i = this.children.indexOf(ref);
    assert.ok(i >= 0, 'insertBefore: ref is a child');
    c.parentNode = this; this.children.splice(i, 0, c); return c;
  }
  appendChild(c) {
    assert.ok(c instanceof Node_, 'appendChild takes a node');
    if (c.parentNode) { c.parentNode.removeChild(c); }
    c.parentNode = this; this.children.push(c); return c;
  }
  removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; return c; }
  setAttribute(k, v) { this.attrs.set(k, String(v)); }
  getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
  hasAttribute(k) { return this.attrs.has(k); }
  removeAttribute(k) { this.attrs.delete(k); }
  get id() { return this.getAttribute('id') || ''; }
  addEventListener(t, fn) { if (!this.listeners.has(t)) { this.listeners.set(t, []); } this.listeners.get(t).push(fn); }
  removeEventListener(t, fn) { this.listeners.set(t, (this.listeners.get(t) || []).filter((f) => f !== fn)); }
  focus() { this.ownerDocument.activeElement = this; this.ownerDocument.focusLog.push(this); }
  connected() { let n = this; while (n.parentNode) { n = n.parentNode; } return n === this.ownerDocument.root; }
  visible() { let n = this; while (n) { if (n.hidden) { return false; } n = n.parentNode; } return true; }
}
function fire(node, type, extra) {
  const e = Object.assign({ type, target: node, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } },
    extra || {});
  (node.listeners.get(type) || []).slice().forEach((fn) => fn(e));
  return e;
}
const walk = (n, out = []) => { out.push(n); n.children.forEach((c) => walk(c, out)); return out; };
const all = (n, pred) => walk(n).filter((x) => x.nodeType === 1 && pred(x));
const tags = (n, tag) => all(n, (x) => x.tagName === tag.toUpperCase());
const cls = (n, c) => all(n, (x) => (x.getAttribute('class') || '').split(' ').includes(c));
const byText = (n, t, tag) => all(n, (x) => (!tag || x.tagName === tag.toUpperCase()) && x.textContent === t);
const buttonNamed = (n, t) => {
  const got = tags(n, 'button').filter((b) => b.children.length && b.children[0].nodeType === 3 && b.children[0].textContent === t);
  return got;
};
const tick = () => new Promise((r) => setImmediate(r));
// Fake nodes hold cyclic references, so they are compared by identity with short messages (never a deep diff).
const desc = (x) => (x && x.tagName ? x.tagName + (x.id ? '#' + x.id : '') + ' "' + String(x.textContent).slice(0, 60) + '"' : String(x));
function focusedOnce(p, n, want) {
  const got = p.focusesSince(n);
  assert.ok(got.length === 1 && got[0] === want, 'focus moves: [' + got.map(desc).join(', ') + '], want [' + desc(want) + ']');
}
function none(arr, msg) {
  assert.ok(Array.isArray(arr) && arr.length === 0, (msg ? msg + ': ' : '') + 'expected none, got ' + (Array.isArray(arr) ? arr.length + ': ' + arr.slice(0, 3).map((x) => (x && x.tagName ? desc(x) : JSON.stringify(x))).join(', ') : String(arr)));
}

class FakeStorage {
  constructor(init, o) { this.m = new Map(Object.entries(init || {})); this.o = o || {}; this.writes = []; }
  getItem(k) { if (this.o.get) { throw new Error('blocked'); } return this.m.has(k) ? this.m.get(k) : null; }
  setItem(k, v) { if (this.o.set) { throw new Error('QuotaExceededError'); } this.writes.push([k, String(v)]); this.m.set(k, String(v)); }
  removeItem(k) { this.m.delete(k); }
}
const LIST = 'daylight.us.list', REQ = 'daylight.us.requested', CNT = 'daylight.us.counted';

/* The entry page's mount points, as site/templates/digest/index.html.j2 writes them. */
function makePage(o) {
  o = o || {};
  const doc = { focusLog: [], activeElement: null, titleWrites: [] };
  let title = 'Daylight Digest: Find your local governments';
  Object.defineProperty(doc, 'title', { get: () => title, set: (v) => { doc.titleWrites.push(v); title = v; } });
  doc.createElement = (t) => {
    const n = new Node_(doc, t);
    if (t === 'iframe') { n.posted = []; n.contentWindow = { postMessage: (m, to) => n.posted.push([m, to]) }; }
    return n;
  };
  doc.createTextNode = (s) => { const n = new Node_(doc, null); n._text = String(s); return n; };
  doc.root = new Node_(doc, 'html');
  doc.body = doc.root.appendChild(doc.createElement('body'));
  doc.getElementById = (id) => walk(doc.root).find((x) => x.nodeType === 1 && x.id === id) || null;
  const mk = (parent, tag, id, attrs) => {
    const n = parent.appendChild(doc.createElement(tag));
    if (id) { n.setAttribute('id', id); }
    Object.entries(attrs || {}).forEach(([k, v]) => n.setAttribute(k, v));
    return n;
  };
  // o.noFold: a page without the fold's parts (#digest-entry, #digest-folded, #digest-another): nothing folds
  const wrap = mk(doc.body, 'div', o.noFold ? null : 'digest-entry', { class: 'digest digest-entry', 'data-root': '../' });
  const form = mk(wrap, 'form', 'digest-form', { class: 'addr-form' });
  form.hidden = true;
  mk(form, 'label', null, { for: 'digest-q' }).textContent = 'Your street address';
  const row = mk(form, 'div', null, { class: 'search-row' });
  const input = mk(row, 'input', 'digest-q', { type: 'text', autocomplete: 'street-address', maxlength: '200' });
  const find = mk(row, 'button', null, { type: 'submit' });
  find.textContent = BLOCKS.find;
  mk(form, 'p', 'digest-privacy');
  const result = mk(form, 'p', 'digest-result', { role: 'status', 'aria-live': 'polite' });
  const noscript = mk(wrap, 'p', 'digest-noscript');
  let folded = null, another = null;
  if (!o.noFold) {
    folded = mk(wrap, 'div', 'digest-folded', { class: 'digest-folded' });
    folded.hidden = true;
    mk(folded, 'p').textContent = BLOCKS.lookedUp;
    another = mk(folded, 'button', 'digest-another', { type: 'button', class: 'more-btn' });
    another.textContent = STR['lookup.another'];
  }
  const list = mk(wrap, 'div', 'digest-list', { tabindex: '-1' });
  list.hidden = true;
  const saved = mk(wrap, 'section', 'digest-saved');
  saved.hidden = true;
  mk(wrap, 'script', 'digest-pagedir', { type: 'application/json' }).textContent = o.pagedir || BLOCKS.pagedir;
  mk(wrap, 'script', 'digest-strings', { type: 'application/json' }).textContent = BLOCKS.strings;
  mk(wrap, 'script', 'digest-config', { type: 'application/json' }).textContent =
    o.config ? JSON.stringify(Object.assign({}, CFG, o.config)) : BLOCKS.config;

  const listeners = new Set(), timers = [];
  const locationWrites = [];
  const win = {
    addEventListener(t, fn) { assert.strictEqual(t, 'message'); listeners.add(fn); },
    removeEventListener(t, fn) { listeners.delete(fn); },
  };
  // o.navigator: the share sheet and clipboard the "Tell your neighbors" button may use (unset: neither exists)
  if (o.navigator) { win.navigator = o.navigator; }
  Object.defineProperty(win, 'location', { get: () => ({ href: 'https://example.test/digest/' }),
    set: (v) => locationWrites.push(v) });
  // o.top: 'self' (the top page), 'other' (framed by another page) or 'throws' (reading top throws); unset: neither
  if (o.top) {
    Object.defineProperty(win, 'self', { get: () => win });
    Object.defineProperty(win, 'top', { get: () => {
      if (o.top === 'throws') { throw new Error('SecurityError'); }
      return o.top === 'self' ? win : {};
    } });
  }
  const posts = [];
  const fetchFn = o.fetch === null ? null : (o.fetch || ((url, opts) => { posts.push([url, opts]); return Promise.resolve({ type: 'opaque' }); }));
  const counts = [];
  const count = o.count === undefined ? { available: true, send: (id) => { counts.push(id); return Promise.resolve(); } } : o.count;
  const storage = o.storage === null ? null : (o.storage || new FakeStorage());
  const env = { document: doc, window: win, storage, fetch: fetchFn, count,
    setTimeout(fn, ms) { const t = { fn, ms, cleared: false }; timers.push(t); return t; },
    clearTimeout(t) { if (t) { t.cleared = true; } } };
  const api = N.mount(env);
  const page = { doc, win, env, api, form, input, find, result, noscript, list, saved, storage, posts, counts, timers,
    listeners, locationWrites, wrap, folded, another };
  page.frames = () => tags(doc.body, 'iframe');
  page.submit = (address) => { if (address !== undefined) { input.value = address; } return fire(form, 'submit'); };
  /* The frame says "ready", then the parent's {address} is answered with `ans` (an object, or a word). */
  page.answer = (ans) => {
    const fr = page.frames()[0];
    assert.ok(fr, 'a frame is open');
    const send = (data) => [...listeners].forEach((fn) => fn({ source: fr.contentWindow, origin: 'null', data }));
    send('"ready"');
    send(typeof ans === 'string' ? JSON.stringify(ans) : JSON.stringify(ans));
    return fr;
  };
  page.runTimers = (ms) => timers.filter((t) => !t.cleared && t.ms === ms && !t.ran).forEach((t) => { t.ran = true; t.fn(); });
  page.cards = (where) => tags(where || list, 'li').filter((li) => (li.getAttribute('class') || '').includes('digest-card'));
  page.card = (name, where) => page.cards(where).find((li) => tags(li, 'h3')[0].textContent === name);
  page.focusesSince = (n) => doc.focusLog.slice(n);
  return page;
}

// synthetic answers (same builders as tests/national.test.js)
const LAYER = { place: 'Incorporated Places', county: 'Counties', cousub: 'County Subdivisions',
  sdu: 'Unified School Districts', sds: 'Secondary School Districts', sde: 'Elementary School Districts' };
// `cc`: unused here (kept so the calls read like tests/national_answers.js); `basename`: the unit's Census BASENAME
function unit(layer, geoid, name, funcstat, cc, basename) {
  const u = { GEOID: geoid, NAME: name, STATE: geoid.slice(0, 2), FUNCSTAT: funcstat };
  if (basename !== undefined) { u.BASENAME = basename; }
  return [layer, u];
}
function match(addr, ...units) {
  const geographies = {};
  for (const [layer, u] of units) { (geographies[LAYER[layer]] = geographies[LAYER[layer]] || []).push(u); }
  return { matchedAddress: addr, geographies };
}
const answer = (...matches) => ({ result: { input: {}, addressMatches: matches } });
// Salem, OR: three governments, none in the directory (all "not covered yet")
const SALEM = answer(match('555 COURT ST NE, SALEM, OR, 97301',
  unit('place', '4164900', 'Salem city', 'A'), unit('county', '41047', 'Marion County', 'A'),
  unit('sdu', '4110040', 'Salem-Keizer School District 24J', 'A')));
const ADDRESS = '1 Public Sq, Clarksville, TN 37040';

const tests = [];
const test = (name, fn) => tests.push([name, fn]);

// --- the address form ---------------------------------------------------------------------------------------------
test('mount: the form shows and the no-script line hides; the input has no name and the form no action', () => {
  const p = makePage();
  assert.strictEqual(p.form.hidden, false);
  assert.strictEqual(p.noscript.hidden, true);
  assert.strictEqual(p.input.hasAttribute('name'), false);
  assert.strictEqual(p.form.hasAttribute('action'), false);
  assert.strictEqual(p.form.hasAttribute('method'), false);
  none(p.frames());
  assert.strictEqual(p.saved.hidden, true);       // nothing saved yet
});

// framed-parent (security, national/postmessage-hardening/framed-parent): framed by any page, nothing is wired
test('framed-parent: the top page mounts as usual', () => {
  const p = makePage({ top: 'self' });
  assert.ok(p.api && typeof p.api.run === 'function');
  assert.strictEqual(p.form.hidden, false);
  assert.strictEqual(p.noscript.hidden, true);
  p.submit(ADDRESS);
  assert.strictEqual(p.frames().length, 1);
});

test('framed-parent: framed (or top unreadable), the form stays hidden and the line links to the page as top', () => {
  const words = STR['lookup.framed'];
  assert.ok(/\[[^\]]+\]/.test(words), 'lookup.framed holds one [link]');
  for (const top of ['other', 'throws']) {
    const storage = new FakeStorage({ [LIST]: JSON.stringify({ v: 1, govs: [{ id: 'place-4715160', name: 'Clarksville city' }] }) });
    const p = makePage({ top, storage });
    assert.strictEqual(p.api, null, top);
    assert.strictEqual(p.form.hidden, true, top);
    assert.strictEqual(p.noscript.hidden, false, top);
    assert.strictEqual(p.noscript.textContent, words.replace(/\[([^\]]+)\]/, '$1'), top);
    const links = tags(p.noscript, 'a');
    assert.strictEqual(links.length, 1, top);
    assert.strictEqual(links[0].getAttribute('href'), 'index.html');
    assert.strictEqual(links[0].getAttribute('target'), '_top');
    assert.strictEqual(links[0].textContent, /\[([^\]]+)\]/.exec(words)[1]);
    none(p.form.listeners.get('submit') || [], 'no submit listener');
    none([...p.listeners], 'no message listener');
    p.input.value = ADDRESS;
    fire(p.form, 'submit');
    none(p.frames(), 'no geo frame');
    assert.strictEqual(p.saved.hidden, true, 'the saved list is not drawn');
    none(storage.writes, 'nothing stored');
    none(p.locationWrites);
  }
});

test('submit only on press: typing, keys, change and blur start nothing; a submit starts one lookup', () => {
  const p = makePage();
  p.input.value = ADDRESS;
  for (const t of ['input', 'keydown', 'keyup', 'keypress', 'change', 'blur', 'focus', 'paste']) { fire(p.input, t); }
  none(p.frames());
  none([...p.input.listeners.keys()]);  // no listener on the input at all
  const e = p.submit();
  assert.strictEqual(e.defaultPrevented, true);                // the form itself never navigates
  assert.strictEqual(p.frames().length, 1);
  assert.strictEqual(p.find.textContent, STR['lookup.button-busy']);
  assert.strictEqual(p.find.getAttribute('aria-disabled'), 'true');
  assert.strictEqual(p.result.textContent, STR['lookup.looking']);
  p.submit();                                                  // a second press while looking is ignored
  assert.strictEqual(p.frames().length, 1);
  const fr = p.frames()[0];
  assert.ok(!fr.getAttribute('src').includes('Public'), 'no address in the frame URL');
  assert.strictEqual(fr.getAttribute('src'), 'geo-frame.html');
});

test('empty submit: the inline line, focus in the input, nothing sent', () => {
  const p = makePage();
  const n = p.doc.focusLog.length;
  p.submit('   ');
  assert.strictEqual(p.result.textContent, STR['lookup.empty']);
  none(p.frames());
  focusedOnce(p, n, p.input);
});

test('15 s timeout: "not answering" with Try again (focused once) and the browse link; Try again resends the box text', () => {
  const p = makePage();
  p.submit(ADDRESS);
  p.runTimers(6000);                                           // "Still looking" at 6 s
  assert.strictEqual(p.result.textContent, STR['lookup.looking'] + ' ' + STR['lookup.still']);
  const n = p.doc.focusLog.length;
  const t15 = p.timers.find((t) => t.ms === 15000);
  assert.ok(t15, 'the lookup timer is 15 s');
  p.runTimers(15000);
  none(p.frames());                      // the frame is removed
  const retry = buttonNamed(p.result, STR['lookup.retry']);
  assert.strictEqual(retry.length, 1);
  assert.ok(p.result.textContent.startsWith(STR['lookup.down']));
  const a = tags(p.result, 'a');
  assert.strictEqual(a.length, 1);
  assert.strictEqual(a[0].getAttribute('href'), 'covered.html');
  assert.strictEqual(a[0].textContent, 'What we cover');
  focusedOnce(p, n, retry[0]);
  assert.strictEqual(p.find.textContent, BLOCKS.find);
  assert.strictEqual(p.find.hasAttribute('aria-disabled'), false);
  assert.strictEqual(p.input.value, ADDRESS);                  // a timeout never clears what was typed
  p.input.value = ADDRESS + ' ';
  const k = p.doc.focusLog.length;
  fire(retry[0], 'click');
  focusedOnce(p, k, p.result);                                 // the button is about to go: focus to the status line
  assert.strictEqual(p.result.getAttribute('tabindex'), '-1');
  assert.strictEqual(p.frames().length, 1);
  p.answer(PUBLIC_SQ);
  assert.strictEqual(p.cards().length, 3);
});

test('a blocked frame and a bad answer are the same "not answering" state, never a guessed place', () => {
  for (const ans of ['blocked', 'loaded', { nope: 1 }]) {
    const p = makePage();
    p.submit(ADDRESS);
    p.answer(ans);
    assert.ok(p.result.textContent.startsWith(STR['lookup.down']), JSON.stringify(ans));
    assert.strictEqual(p.list.hidden, true);
    assert.strictEqual(p.storage.m.size, 0);
  }
});

test('not found: the tips, focus back in the input with the text kept; more than 20 matches too', () => {
  const many = answer(...Array.from({ length: 21 }, (_, i) => match(i + ' MAIN ST')));
  for (const ans of [answer(), many]) {
    const p = makePage();
    p.submit(ADDRESS);
    const n = p.doc.focusLog.length;
    p.answer(ans);
    assert.strictEqual(p.result.textContent, STR['lookup.not-found'] + ' ' + STR['lookup.not-found-tip']);
    focusedOnce(p, n, p.input);
    assert.strictEqual(p.input.value, ADDRESS);
  }
});

test('several matches: "Which one is yours?" focused once, one button per match, "None of these" back to the input', () => {
  const p = makePage();
  p.submit('100 Main St');
  const n = p.doc.focusLog.length;
  p.answer(answer(match('100 MAIN ST, SALEM, OR, 97301', unit('place', '4164900', 'Salem city', 'A')),
    match('100 MAIN ST, SALEM, MA, 01970', unit('place', '2559105', 'Salem city', 'A'))));
  const h = tags(p.list, 'h2')[0];
  assert.strictEqual(h.textContent, STR['lookup.pick-h']);
  assert.strictEqual(h.getAttribute('tabindex'), '-1');
  focusedOnce(p, n, h);
  const picks = cls(p.list, 'digest-pick-btn').map((b) => b.textContent);
  assert.deepStrictEqual(picks, ['100 MAIN ST, SALEM, OR, 97301', '100 MAIN ST, SALEM, MA, 01970']);
  // choosing one draws its list (no second Census request) and moves focus once, to the list heading
  const m = p.doc.focusLog.length;
  fire(cls(p.list, 'digest-pick-btn')[1], 'click');
  none(p.frames());
  const h2 = tags(p.list, 'h2')[0];
  assert.strictEqual(h2.textContent, STR['lookup.greet-none']);     // this answer carries no BASENAME: no name greeted
  focusedOnce(p, m, h2);
  assert.ok(p.list.textContent.includes('Census matched: 100 MAIN ST, SALEM, MA, 01970'));
  // and "None of these" from a fresh picker
  const q = makePage();
  q.submit('100 Main St');
  q.answer(answer(match('A ST'), match('B ST')));
  const k = q.doc.focusLog.length;
  fire(buttonNamed(q.list, STR['lookup.pick-none'])[0], 'click');
  assert.strictEqual(q.list.hidden, true);
  focusedOnce(q, k, q.input);
});

// --- the list ---------------------------------------------------------------------------------------------------------
test('found (1 Public Sq): drawn on this page, URL and title never written, the address in no storage and no DOM', () => {
  const p = makePage();
  p.submit(ADDRESS);
  const n = p.doc.focusLog.length;
  const fr = p.answer(PUBLIC_SQ);
  assert.deepStrictEqual(fr.posted, [[{ address: ADDRESS }, '*']]);   // the address went to the frame only
  assert.strictEqual(p.list.hidden, false);
  const h = tags(p.list, 'h2')[0];
  assert.strictEqual(h.textContent, "Clarksville, here's who governs you.");
  assert.strictEqual(h.textContent, STR['lookup.greet'].replace('{place}', 'Clarksville'));
  focusedOnce(p, n, h);                       // exactly one focus move
  none(p.doc.titleWrites);
  none(p.locationWrites);
  assert.strictEqual(p.doc.title, 'Daylight Digest: Find your local governments');
  for (const [, v] of p.storage.writes) { assert.ok(!/public sq/i.test(v), v); assert.ok(!v.includes('37040'), v); }
  assert.deepStrictEqual([...p.storage.m.keys()], [LIST]);
  assert.deepStrictEqual(JSON.parse(p.storage.m.get(LIST)), { v: 1, govs: [
    { id: 'place-4715160', name: 'Clarksville city' }, { id: 'county-47125', name: 'Montgomery County' },
    { id: 'sdu-4703030', name: 'Clarksville-Montgomery County School System' }] });
  // the matched line is page text, not the typed address
  assert.ok(p.list.textContent.includes('Census matched: 1 PUBLIC SQ, CLARKSVILLE, TN, 37040'));
  assert.ok(!p.doc.root.textContent.includes(ADDRESS));
});

test('cards: slot, Census name (h3), board, pill text, and each status\'s actions in the fixed order', () => {
  const p = makePage();
  p.submit(ADDRESS);
  p.answer(PUBLIC_SQ);
  const cards = p.cards();
  assert.deepStrictEqual(cards.map((c) => cls(c, 'eyebrow')[0].textContent), ['CITY OR TOWN', 'COUNTY', 'SCHOOL DISTRICT']);
  assert.deepStrictEqual(cards.map((c) => c.getAttribute('data-status')), ['covered', 'covered', 'cant-cover']);
  const city = cards[0];
  assert.strictEqual(cls(city, 'digest-board')[0].textContent, 'Clarksville City Council');
  const chip = cls(city, 'digest-pill')[0];
  assert.strictEqual(chip.children[0].getAttribute('aria-hidden'), 'true');
  assert.ok(chip.textContent.endsWith(STR['lookup.status-covered']));
  const hrefs = tags(city, 'a').map((a) => [a.textContent, a.getAttribute('href')]);
  assert.deepStrictEqual(hrefs, [[STR['lookup.coming-up'], '../digest/tn/place-4715160.html'],
    [STR['lookup.full'], '../city/'], [STR['lookup.morning'], '../alerts.html#note']]);
  // "See what's coming up" is the card's one primary action: the same button-styled link on every Covered card
  for (const c of cards.slice(0, 2)) {
    const primary = cls(c, 'digest-primary');
    assert.strictEqual(primary.length, 1);
    assert.strictEqual(primary[0].tagName, 'A');
    assert.strictEqual(primary[0].textContent, STR['lookup.coming-up']);
  }
  none(cls(cards[2], 'digest-primary'));
  none(buttonNamed(city, STR['lookup.request']));   // no Request it on a covered card
  const school = cards[2];
  assert.ok(cls(school, 'digest-pill')[0].textContent.endsWith(STR['lookup.status-cant']));
  assert.strictEqual(cls(school, 'digest-reason')[0].textContent, "The school system's own records site, cmcss.net, blocks automated readers.");
  const checked = cls(school, 'digest-checked')[0];
  assert.ok(/^Checked [A-Z][a-z]+ \d{1,2}, 20\d\d\. Source$/.test(checked.textContent), checked.textContent);
  assert.strictEqual(tags(checked, 'a')[0].getAttribute('rel'), 'noopener noreferrer');
  const req = buttonNamed(school, STR['lookup.request'])[0];
  assert.strictEqual(req.textContent, STR['lookup.request'] + ': Clarksville-Montgomery County School System');
  assert.strictEqual(req.getAttribute('aria-expanded'), 'false');
  // summary: 3 found, 2 covered, 1 can't (zero parts left out)
  assert.strictEqual(cls(p.list, 'coverage')[0].textContent, "We found 3 local governments. 2 covered, 1 we can't cover.");
  // under the list: the AC2.9 line, the device line with Forget, Look up another address
  assert.ok(p.list.textContent.includes(STR['lookup.under-list']));
  assert.strictEqual(cls(p.list, 'your-seats-note')[0].textContent, STR['lookup.device-line']);
  assert.strictEqual(buttonNamed(p.list, STR['lookup.forget']).length, 1);
  assert.strictEqual(buttonNamed(p.list, STR['lookup.another']).length, 1);
});

test('nothing covered: the "None are covered yet" summary; not covered yet cards say so and have no official link', () => {
  const p = makePage();
  p.submit('555 Court St NE, Salem, OR');
  p.answer(SALEM);
  // no card here carries an official link, so the sentence that says the cards link one is left out
  assert.strictEqual(cls(p.list, 'coverage')[0].textContent,
    "We found 3 local governments. We don't read any of these yet. Request the ones you want and we'll email you if one opens.");
  for (const c of p.cards()) {
    assert.strictEqual(c.getAttribute('data-status'), 'not-covered-yet');
    assert.ok(c.textContent.includes(STR['lookup.not-yet-line']));
    assert.ok(c.textContent.includes(STR['lookup.no-official']));
    none(tags(c, 'a'));
  }
});

test('notes and nothing listable: unincorporated line; a found address with no government still says so', () => {
  const p = makePage();
  p.submit('1 Farm Rd');
  p.answer(answer(match('1 FARM RD, X, OR', unit('county', '41047', 'Marion County', 'A'))));
  assert.ok(cls(p.list, 'note').map((n) => n.textContent).includes('This address is not inside a city or town.'));
  const q = makePage();
  q.submit('1 Lake Rd');
  const n = q.doc.focusLog.length;
  q.answer(answer(match('1 LAKE RD, X, RI', unit('cousub', '4400100000', 'Nowhere', 'N'))));
  assert.ok(q.list.textContent.includes(STR['lookup.nothing-listable']));
  assert.ok(q.list.textContent.includes(STR['lookup.under-list']));
  assert.strictEqual(q.focusesSince(n).length, 1);
  assert.strictEqual(q.storage.m.size, 0);                   // an empty list is not saved
});

test('Census text reaches the page as text only: markup in a name is a text node, never an element', () => {
  const p = makePage();
  p.submit(ADDRESS);
  p.answer(answer(match('<img src=x onerror=alert(1)>', unit('place', '4164900', '<b>Salem</b> city', 'A'))));
  none(tags(p.list, 'img'));
  none(tags(p.list, 'b'));
  assert.strictEqual(tags(p.list, 'h3')[0].textContent, '<b>Salem</b> city');
});

// --- the in-card request form (4.2) ----------------------------------------------------------------------------------
function openSalem(o) {
  const p = makePage(o);
  p.submit('555 Court St NE, Salem, OR');
  p.answer(SALEM);
  const card = p.card('Marion County');
  const n = p.doc.focusLog.length;
  fire(buttonNamed(card, STR['lookup.request'])[0], 'click');
  const f = tags(card, 'form')[0];
  return { p, card, f, n };
}

test('Request it opens one form in that card: heading focused once, email field, own tag, others unticked', () => {
  const { p, card, f, n } = openSalem();
  const h4 = tags(f, 'h4')[0];
  assert.strictEqual(h4.textContent, STR['form.h']);
  focusedOnce(p, n, h4);
  assert.strictEqual(buttonNamed(card, STR['lookup.request'])[0].getAttribute('aria-expanded'), 'true');
  assert.strictEqual(f.getAttribute('method'), 'post');
  assert.strictEqual(f.getAttribute('action'), ACTION);
  const inputs = tags(f, 'input');
  const named = inputs.filter((i) => i.hasAttribute('name')).map((i) => [i.getAttribute('name'), i.getAttribute('type'), i.getAttribute('value')]);
  assert.deepStrictEqual(named, [['email', 'email', null], ['tag', 'hidden', 'req-county-41047'],
    ['tag', 'checkbox', 'req-place-4164900'], ['tag', 'checkbox', 'req-sdu-4110040']]);
  assert.strictEqual(inputs.every((i) => i.hasAttribute('name')), true);  // nothing unnamed, nothing else named
  assert.deepStrictEqual(inputs.filter((i) => i.getAttribute('type') === 'checkbox').map((i) => i.checked), [false, false]);
  const email = inputs[0];
  assert.strictEqual(email.getAttribute('autocomplete'), 'email');
  const lab = tags(f, 'label')[0];
  assert.strictEqual(lab.getAttribute('for'), email.getAttribute('id'));
  assert.strictEqual(tags(f, 'legend')[0].textContent, STR['form.also']);
  assert.ok(f.textContent.includes(STR['form.honest-not-yet']));
  const priv = tags(f, 'a')[0];
  assert.strictEqual(priv.getAttribute('href'), CFG.privacy_url);
  assert.strictEqual(priv.getAttribute('rel'), 'noopener noreferrer');
  // us13-counts/disclosure-copy: the threshold disclosure sits in the form, with What we cover as its one link
  const counts = tags(f, 'p').filter((q) => q.textContent.includes('5 or more requests and we have checked its name'))[0];
  assert.ok(counts, 'form.counts is shown');
  assert.strictEqual(counts.textContent, STR['form.counts'].replace(/\[([^\]]+)\]/, '$1'));
  assert.ok(!counts.textContent.includes('confirmed'), 'us13-counts/disclosure-copy (L3): no "confirmed"');
  assert.strictEqual(tags(counts, 'a')[0].getAttribute('href'), 'covered.html');
  // only one form open on the page: opening another card's closes this one
  fire(buttonNamed(p.card('Salem city'), STR['lookup.request'])[0], 'click');
  assert.strictEqual(tags(p.list, 'form').length, 1);
  assert.strictEqual(buttonNamed(card, STR['lookup.request'])[0].getAttribute('aria-expanded'), 'false');
});

test('Cancel closes the form and returns focus to Request it', () => {
  const { p, card, f } = openSalem();
  const n = p.doc.focusLog.length;
  fire(buttonNamed(f, STR['form.cancel'])[0], 'click');
  none(tags(card, 'form'));
  const req = buttonNamed(card, STR['lookup.request'])[0];
  focusedOnce(p, n, req);
  assert.strictEqual(req.getAttribute('aria-expanded'), 'false');
});

test('bad email: the line next to the field, aria-invalid, focus on the field, nothing posted', async () => {
  const { p, f } = openSalem();
  const email = tags(f, 'input')[0];
  for (const bad of ['', 'nope', 'a@b', 'a b@c.d', 'x@y.z'.repeat(60)]) {
    email.value = bad;
    const n = p.doc.focusLog.length;
    const e = fire(f, 'submit');
    assert.strictEqual(e.defaultPrevented, true, bad);
    const err = p.doc.getElementById(email.getAttribute('aria-describedby'));
    assert.strictEqual(err.textContent, STR['form.bad-email']);
    assert.strictEqual(err.hidden, false);
    assert.strictEqual(email.getAttribute('aria-invalid'), 'true');
    focusedOnce(p, n, email);
  }
  await tick();
  none(p.posts);
});

test('send: one no-cors POST of exactly email + one tag per ticked government (own always); ticked cards flip to Sent', async () => {
  const { p, card, f } = openSalem();
  const [email, , boxA, boxB] = tags(f, 'input');
  email.value = '  team@example.com ';
  boxB.checked = true;                                       // the school district; the city stays unticked
  boxB.setAttribute('value', 'req-evil');                    // a hand-edited value is not what is sent
  const e = fire(f, 'submit');
  assert.strictEqual(e.defaultPrevented, true);
  const send = cls(f, 'digest-send')[0];
  assert.strictEqual(send.textContent, STR['form.sending']);
  assert.strictEqual(send.getAttribute('aria-disabled'), 'true');
  fire(f, 'submit');                                         // a second press while sending is ignored
  assert.strictEqual(p.posts.length, 1);
  const [url, opts] = p.posts[0];
  assert.strictEqual(url, ACTION);
  assert.deepStrictEqual(Object.keys(opts).sort(), ['body', 'credentials', 'method', 'mode', 'referrerPolicy']);
  assert.strictEqual(opts.method, 'POST');
  assert.strictEqual(opts.mode, 'no-cors');
  assert.strictEqual(opts.credentials, 'omit');
  assert.strictEqual(opts.referrerPolicy, 'no-referrer');
  assert.ok(opts.body instanceof URLSearchParams);
  assert.deepStrictEqual([...opts.body.entries()], [['email', 'team@example.com'], ['tag', 'req-county-41047'],
    ['tag', 'req-sdu-4110040']]);
  const n = p.doc.focusLog.length;
  await tick();
  // Sent: the two ticked cards flip, the unticked one does not; focus moves once, to the sender card's message
  const sent = (c) => cls(c, 'digest-msg')[0].textContent;
  assert.strictEqual(sent(card), '✓ ' + STR['form.sent']);
  assert.strictEqual(sent(p.card('Salem-Keizer School District 24J')), '✓ ' + STR['form.sent']);
  assert.strictEqual(sent(p.card('Salem city')), '');
  assert.strictEqual(buttonNamed(card, STR['form.different']).length, 1);
  none(tags(p.list, 'form'));
  focusedOnce(p, n, cls(card, 'digest-msg')[0]);
  // the ids are stored; the email is never stored anywhere
  assert.deepStrictEqual(JSON.parse(p.storage.m.get(REQ)), { v: 1, ids: ['county-41047', 'sdu-4110040'] });
  for (const [k, v] of p.storage.writes) { assert.ok(!v.includes('@') && !v.includes('team'), k + ' ' + v); }
  // the email stays in page memory only: the next card's form is prefilled
  fire(buttonNamed(p.card('Salem city'), STR['lookup.request'])[0], 'click');
  assert.strictEqual(tags(tags(p.card('Salem city'), 'form')[0], 'input')[0].value, 'team@example.com');
  // "Use a different email" reopens the form
  fire(buttonNamed(card, STR['form.different'])[0], 'click');
  assert.strictEqual(tags(card, 'form').length, 1);
});

test('send failed: the form stays with its text, the Failed message is focused, nothing is stored', async () => {
  const { p, card, f } = openSalem({ fetch: () => Promise.reject(new TypeError('Failed to fetch')) });
  const email = tags(f, 'input')[0];
  email.value = 'team@example.com';
  fire(f, 'submit');
  const n = p.doc.focusLog.length;
  await tick();
  const msg = cls(card, 'digest-msg')[0];
  assert.strictEqual(msg.textContent, STR['form.failed']);
  focusedOnce(p, n, msg);
  assert.ok(tags(card, 'form')[0] === f, 'the same form stays');
  assert.strictEqual(email.value, 'team@example.com');
  const send = cls(f, 'digest-send')[0];
  assert.strictEqual(send.textContent, STR['form.send']);
  assert.strictEqual(send.hasAttribute('aria-disabled'), false);
  assert.strictEqual(p.storage.m.has(REQ), false);
  // a fetch that throws at once is the same Failed state
  const q = openSalem({ fetch: () => { throw new Error('blocked'); } });
  tags(q.f, 'input')[0].value = 'team@example.com';
  fire(q.f, 'submit');
  await tick();
  assert.strictEqual(cls(q.card, 'digest-msg')[0].textContent, STR['form.failed']);
});

test('no fetch: the native post is the fallback (the real form posts itself: method post, action, email + tag fields)', () => {
  const { p, f } = openSalem({ fetch: null });
  const [email, , , boxB] = tags(f, 'input');
  email.value = 'team@example.com';
  boxB.checked = true;
  const e = fire(f, 'submit');
  assert.strictEqual(e.defaultPrevented, false);             // the browser posts the form
  assert.strictEqual(f.getAttribute('method'), 'post');
  assert.strictEqual(f.getAttribute('action'), ACTION);
  assert.deepStrictEqual(JSON.parse(p.storage.m.get(REQ)), { v: 1, ids: ['county-41047', 'sdu-4110040'] });
  // a bad email still stops the post
  email.value = 'nope';
  assert.strictEqual(fire(f, 'submit').defaultPrevented, true);
});

test('Can\'t cover card: its own honest line in the form, and no "Also request" when it is the only one', () => {
  const p = makePage();
  p.submit(ADDRESS);
  p.answer(PUBLIC_SQ);
  const school = p.card('Clarksville-Montgomery County School System');
  fire(buttonNamed(school, STR['lookup.request'])[0], 'click');
  const f = tags(school, 'form')[0];
  assert.ok(f.textContent.includes(STR['form.honest-cant']));
  none(tags(f, 'fieldset'));
  assert.deepStrictEqual(tags(f, 'input').map((i) => i.getAttribute('name')), ['email', 'tag']);
});

// national/mixed-form-labels (AC5.2): the honest line covers every status the request includes, as requested.html does
function mixedSaved() {
  const storage = new FakeStorage({ [LIST]: JSON.stringify({ v: 1, govs: [
    { id: 'place-4715160', name: 'Clarksville city' },
    { id: 'sdu-4703030', name: 'Clarksville-Montgomery County School System' },
    { id: 'county-41047', name: 'Marion County' }] }) });
  const p = makePage({ storage });
  const cards = p.cards(p.saved);
  assert.deepStrictEqual(cards.map((c) => c.getAttribute('data-status')), ['covered', 'cant-cover', 'not-covered-yet']);
  return { p, cant: cards[1], notYet: cards[2] };
}
const honestLines = (f) => cls(f, 'digest-honest')[0].children.map((x) => x.textContent);

test('mixed-form-labels: Not covered yet card + ticked Can\'t cover government shows both honest lines', () => {
  const { notYet } = mixedSaved();
  fire(buttonNamed(notYet, STR['lookup.request'])[0], 'click');
  const f = tags(notYet, 'form')[0];
  assert.deepStrictEqual(honestLines(f), [STR['form.honest-not-yet']]);       // unticked: its own status only
  const box = tags(f, 'input').find((i) => i.getAttribute('value') === 'req-sdu-4703030');
  box.checked = true;
  fire(box, 'change');
  assert.deepStrictEqual(honestLines(f), [STR['form.honest-not-yet'], STR['form.honest-cant']]);
  box.checked = false;
  fire(box, 'change');
  assert.deepStrictEqual(honestLines(f), [STR['form.honest-not-yet']]);       // unticked again: back to one line
  // each line is one text node in its own p (textContent only, never markup)
  cls(f, 'digest-honest')[0].children.forEach((x) => {
    assert.strictEqual(x.tagName, 'P');
    assert.ok(x.children.length === 1 && x.children[0].nodeType === 3);
  });
});

test('mixed-form-labels: Can\'t cover card + ticked Not covered yet government shows both, in the fixed order', () => {
  const { cant } = mixedSaved();
  fire(buttonNamed(cant, STR['lookup.request'])[0], 'click');
  const f = tags(cant, 'form')[0];
  assert.deepStrictEqual(honestLines(f), [STR['form.honest-cant']]);
  const box = tags(f, 'input').find((i) => i.getAttribute('value') === 'req-county-41047');
  box.checked = true;
  fire(box, 'change');
  assert.deepStrictEqual(honestLines(f), [STR['form.honest-not-yet'], STR['form.honest-cant']]);
});

test('mixed-form-labels: ticking more of the same status adds no second copy of a line', () => {
  const { f } = openSalem();
  for (const box of tags(f, 'input').filter((i) => i.getAttribute('type') === 'checkbox')) {
    box.checked = true;
    fire(box, 'change');
  }
  assert.deepStrictEqual(honestLines(f), [STR['form.honest-not-yet']]);
});

test('returning: a requested id shows "Request sent from this device" and Request again', () => {
  const storage = new FakeStorage({ [REQ]: JSON.stringify({ v: 1, ids: ['county-41047'] }) });
  const p = makePage({ storage });
  p.submit('x');
  p.answer(SALEM);
  const card = p.card('Marion County');
  assert.strictEqual(cls(card, 'digest-msg')[0].textContent, STR['form.returning']);
  assert.strictEqual(buttonNamed(card, STR['form.again']).length, 1);
  assert.strictEqual(buttonNamed(p.card('Salem city'), STR['lookup.request']).length, 1);
});

test('no email service in the config: no Request it button (nothing to post to)', () => {
  const p = makePage({ config: { form_action: null, privacy_url: null } });
  p.submit('x');
  p.answer(SALEM);
  none(tags(p.list, 'form'));
  none(cls(p.list, 'digest-request-btn'));
  const q = makePage({ config: { form_action: 'javascript:alert(1)' } });
  q.submit('x');
  q.answer(SALEM);
  none(cls(q.list, 'digest-request-btn'));
});

// --- the counter button (4.2a) ---------------------------------------------------------------------------------------
test('"Just count me": shown only when DaylightCount.available; one event per tap; Done text, id stored', async () => {
  const p = makePage();
  p.submit('x');
  p.answer(SALEM);
  const card = p.card('Marion County');
  const b = buttonNamed(card, STR['count.button'])[0];
  assert.ok(b, 'the button shows');
  assert.strictEqual(b.textContent, STR['count.button'] + ': Marion County');
  fire(b, 'click');
  fire(b, 'click');                                          // a second tap while sending sends nothing more
  assert.deepStrictEqual(p.counts, ['county-41047']);
  const n = p.doc.focusLog.length;
  await tick();
  const msg = cls(cls(card, 'digest-count')[0], 'digest-msg')[0];
  assert.strictEqual(msg.textContent, STR['count.done']);
  focusedOnce(p, n, msg);
  none(buttonNamed(card, STR['count.button']));
  assert.deepStrictEqual(JSON.parse(p.storage.m.get(CNT)), { v: 1, ids: ['county-41047'] });
  none(p.posts);                       // the tap sends no email
  // coming back: the Done text, no button
  const q = makePage({ storage: p.storage });
  q.submit('x');
  q.answer(SALEM);
  assert.strictEqual(cls(cls(q.card('Marion County'), 'digest-count')[0], 'digest-msg')[0].textContent, STR['count.done']);
  assert.strictEqual(buttonNamed(q.card('Salem city'), STR['count.button']).length, 1);
});

test('"Just count me" failed: the Failed text, the button stays and can be tapped again; nothing stored', async () => {
  let fail = true;
  const sent = [];
  const p = makePage({ count: { available: true, send: (id) => { sent.push(id); return fail ? Promise.reject(new Error('x')) : Promise.resolve(); } } });
  p.submit('x');
  p.answer(SALEM);
  const card = p.card('Salem city');
  const b = buttonNamed(card, STR['count.button'])[0];
  fire(b, 'click');
  const n = p.doc.focusLog.length;
  await tick();
  const msg = cls(cls(card, 'digest-count')[0], 'digest-msg')[0];
  assert.strictEqual(msg.textContent, STR['count.failed']);
  focusedOnce(p, n, msg);
  assert.strictEqual(b.connected(), true);
  assert.strictEqual(b.hasAttribute('aria-disabled'), false);
  assert.strictEqual(p.storage.m.has(CNT), false);
  fail = false;
  fire(b, 'click');
  await tick();
  assert.deepStrictEqual(sent, ['place-4164900', 'place-4164900']);
  assert.strictEqual(cls(cls(card, 'digest-count')[0], 'digest-msg')[0].textContent, STR['count.done']);
});

test('analytics off (DaylightCount missing or not available): no counter button, and everything else works', async () => {
  for (const count of [null, { available: false, send: () => Promise.resolve() }, { available: 'yes', send: () => Promise.resolve() }]) {
    const p = makePage({ count });
    p.submit('x');
    p.answer(SALEM);
    none(cls(p.list, 'digest-count-btn'), JSON.stringify(count));
    none(cls(p.list, 'digest-count'));
    const card = p.card('Marion County');
    fire(buttonNamed(card, STR['lookup.request'])[0], 'click');
    const f = tags(card, 'form')[0];
    tags(f, 'input')[0].value = 'team@example.com';
    fire(f, 'submit');
    await tick();
    assert.strictEqual(cls(card, 'digest-msg')[0].textContent, '✓ ' + STR['form.sent']);
    assert.strictEqual(p.posts.length, 1);
  }
});

// --- Your saved list and Forget this list (3.8) ------------------------------------------------------------------------
test('Your saved list: drawn on load from storage, through strict layerOf checks; bad ids never become cards', () => {
  const storage = new FakeStorage({ [LIST]: JSON.stringify({ v: 1, govs: [
    { id: 'place-4715160', name: 'Clarksville city' },
    { id: 'place-12', name: 'Too short' },                   // passes the storage regex, not the layer length
    { id: 'county-4712', name: 'Wrong length' },
    { id: '__proto__', name: 'Proto' },
    { id: 'sdu-4703030', name: 'Clarksville-Montgomery County School System' },
    { id: 'county-41047', name: 'Marion County' }] }) });
  const p = makePage({ storage });
  assert.strictEqual(p.saved.hidden, false);
  assert.strictEqual(tags(p.saved, 'h2')[0].textContent, STR['lookup.saved-h']);
  const cards = p.cards(p.saved);
  assert.deepStrictEqual(cards.map((c) => tags(c, 'h3')[0].textContent),
    ['Clarksville city', 'Clarksville-Montgomery County School System', 'Marion County']);
  assert.deepStrictEqual(cards.map((c) => c.getAttribute('data-status')), ['covered', 'cant-cover', 'not-covered-yet']);
  assert.strictEqual(cls(p.saved, 'your-seats-note')[0].textContent, STR['lookup.device-line']);
  // its uncovered cards work as in a fresh list: Request it with the other uncovered one offered
  fire(buttonNamed(cards[2], STR['lookup.request'])[0], 'click');
  const values = tags(tags(cards[2], 'form')[0], 'input').map((i) => i.getAttribute('value'));
  assert.deepStrictEqual(values, [null, 'req-county-41047', 'req-sdu-4703030']);
});

test('saved list: bad or oversized stored values and a throwing storage show nothing and never break the page', () => {
  for (const storage of [new FakeStorage({ [LIST]: '{bad json' }), new FakeStorage({ [LIST]: 'x'.repeat(9000) }),
    new FakeStorage({}, { get: true, set: true }), null]) {
    const p = makePage({ storage });
    assert.strictEqual(p.saved.hidden, true);
    assert.strictEqual(p.form.hidden, false);
    p.submit(ADDRESS);
    p.answer(PUBLIC_SQ);
    assert.strictEqual(p.cards().length, 3);
  }
  // with storage blocked the list is not saved, so the device line (and Forget) is not shown either
  const q = makePage({ storage: new FakeStorage({}, { set: true }) });
  q.submit(ADDRESS);
  q.answer(PUBLIC_SQ);
  none(cls(q.list, 'your-seats-note'));
});

test('Forget this list removes all three keys and redraws (saved list gone, focus to the input)', () => {
  const storage = new FakeStorage({
    [LIST]: JSON.stringify({ v: 1, govs: [{ id: 'county-41047', name: 'Marion County' }] }),
    [REQ]: JSON.stringify({ v: 1, ids: ['county-41047'] }),
    [CNT]: JSON.stringify({ v: 1, ids: ['county-41047'] }),
    other: 'kept' });
  const p = makePage({ storage });
  assert.strictEqual(p.saved.hidden, false);
  const n = p.doc.focusLog.length;
  fire(buttonNamed(p.saved, STR['lookup.forget'])[0], 'click');
  assert.deepStrictEqual([...storage.m.keys()], ['other']);
  assert.strictEqual(p.saved.hidden, true);
  none(p.saved.children);
  focusedOnce(p, n, p.input);
  // from a fresh lookup's list too
  const q = makePage();
  q.submit(ADDRESS);
  q.answer(PUBLIC_SQ);
  assert.ok(q.storage.m.has(LIST));
  fire(buttonNamed(q.list, STR['lookup.forget'])[0], 'click');
  assert.strictEqual(q.storage.m.size, 0);
  assert.strictEqual(q.list.hidden, true);
});

test('a new lookup replaces the saved list view; "Look up another address" clears the list and focuses the input', () => {
  const storage = new FakeStorage({ [LIST]: JSON.stringify({ v: 1, govs: [{ id: 'county-41047', name: 'Marion County' }] }) });
  const p = makePage({ storage });
  p.submit(ADDRESS);
  p.answer(PUBLIC_SQ);
  assert.strictEqual(p.saved.hidden, true);
  assert.strictEqual(JSON.parse(storage.m.get(LIST)).govs.length, 3);
  const n = p.doc.focusLog.length;
  fire(buttonNamed(p.list, STR['lookup.another'])[0], 'click');
  assert.strictEqual(p.list.hidden, true);
  focusedOnce(p, n, p.input);
});


// --- review fixes and UX v1.2 wiring ---------------------------------------------------------------------------------
test('Forget while a post is in flight: the late answer writes nothing, draws nothing, moves no focus', async () => {
  let resolve;
  const { p, card, f } = openSalem({ fetch: () => new Promise((r) => { resolve = r; }) });
  tags(f, 'input')[0].value = 'team@example.com';
  fire(f, 'submit');
  fire(buttonNamed(p.list, STR['lookup.forget'])[0], 'click');
  assert.strictEqual(p.storage.m.size, 0);
  const n = p.doc.focusLog.length;
  resolve({ type: 'opaque' });
  await tick();
  assert.strictEqual(p.storage.m.size, 0, 'no key rewritten after Forget');
  none(p.focusesSince(n), 'focus moves');
  assert.notStrictEqual(cls(card, 'digest-msg')[0].getAttribute('data-state'), 'sent');
  // a failed post after Forget draws nothing either
  let reject;
  const q = openSalem({ fetch: () => new Promise((_, r) => { reject = r; }) });
  tags(q.f, 'input')[0].value = 'team@example.com';
  fire(q.f, 'submit');
  fire(buttonNamed(q.p.list, STR['lookup.forget'])[0], 'click');
  const m = q.p.doc.focusLog.length;
  reject(new Error('x'));
  await tick();
  none(q.p.focusesSince(m), 'focus moves');
  assert.strictEqual(cls(q.card, 'digest-msg')[0].textContent, '');
});

test('Forget while a count is in flight: counted is not written back', async () => {
  let resolve;
  const p = makePage({ count: { available: true, send: () => new Promise((r) => { resolve = r; }) } });
  p.submit('x');
  p.answer(SALEM);
  fire(buttonNamed(p.card('Salem city'), STR['count.button'])[0], 'click');
  fire(buttonNamed(p.list, STR['lookup.forget'])[0], 'click');
  const n = p.doc.focusLog.length;
  resolve();
  await tick();
  assert.strictEqual(p.storage.m.size, 0);
  none(p.focusesSince(n), 'focus moves');
});

test('one post per card: Request it is disabled and inert while sending; Cancel + reopen cannot post twice', async () => {
  let resolve;
  const { p, card, f } = openSalem({ fetch: (u, o) => { p.posts.push([u, o]); return new Promise((r) => { resolve = r; }); } });
  tags(f, 'input')[0].value = 'team@example.com';
  fire(f, 'submit');
  const req = buttonNamed(card, STR['lookup.request'])[0];
  assert.strictEqual(req.getAttribute('aria-disabled'), 'true');
  fire(req, 'click');                                        // would close (or reopen) the form: ignored
  assert.strictEqual(tags(card, 'form').length, 1);
  fire(buttonNamed(f, STR['form.cancel'])[0], 'click');
  fire(req, 'click');
  const forms = tags(card, 'form');
  if (forms.length) { tags(forms[0], 'input')[0].value = 'team@example.com'; fire(forms[0], 'submit'); }
  assert.strictEqual(p.posts.length, 1);
  resolve({});
  await tick();
  assert.strictEqual(cls(card, 'digest-msg')[0].getAttribute('data-state'), 'sent');
  assert.strictEqual(buttonNamed(card, STR['form.different'])[0].hasAttribute('aria-disabled'), false);
});

test('data-state on the message lines: sent, failed, returning, counted, and bad-email on the field line', async () => {
  const { p, card, f } = openSalem({ fetch: () => Promise.reject(new Error('x')) });
  const email = tags(f, 'input')[0];
  email.value = 'nope';
  fire(f, 'submit');
  assert.strictEqual(p.doc.getElementById(email.getAttribute('aria-describedby')).getAttribute('data-state'), 'bad-email');
  email.value = 'team@example.com';
  fire(f, 'submit');
  await tick();
  assert.strictEqual(cls(card, 'digest-msg')[0].getAttribute('data-state'), 'failed');
  fire(buttonNamed(f, STR['form.cancel'])[0], 'click');
  fire(buttonNamed(card, STR['lookup.request'])[0], 'click');   // reopening clears the failed line
  assert.strictEqual(cls(card, 'digest-msg')[0].hasAttribute('data-state'), false);
  const storage = new FakeStorage({ [REQ]: JSON.stringify({ v: 1, ids: ['county-41047'] }),
    [CNT]: JSON.stringify({ v: 1, ids: ['county-41047'] }) });
  const q = makePage({ storage });
  q.submit('x');
  q.answer(SALEM);
  const c = q.card('Marion County');
  assert.strictEqual(cls(cls(c, 'digest-request')[0], 'digest-msg')[0].getAttribute('data-state'), 'returning');
  assert.strictEqual(cls(cls(c, 'digest-count')[0], 'digest-msg')[0].getAttribute('data-state'), 'counted');
  const r = makePage({ count: { available: true, send: () => Promise.reject(new Error('x')) } });
  r.submit('x');
  r.answer(SALEM);
  fire(buttonNamed(r.card('Salem city'), STR['count.button'])[0], 'click');
  await tick();
  assert.strictEqual(cls(cls(r.card('Salem city'), 'digest-count')[0], 'digest-msg')[0].getAttribute('data-state'), 'failed');
});

test('summary: one government reads in the singular; with no email form the "Request ..." sentence is left out', () => {
  const one = answer(match('1 X ST', unit('county', '41047', 'Marion County', 'A')));
  const p = makePage();
  p.submit('x');
  p.answer(one);
  assert.strictEqual(cls(p.list, 'coverage')[0].textContent,
    STR['lookup.summary-found-one'] + " We don't read this one yet. Request it and we'll email you if it opens.");
  const q = makePage();
  q.submit(ADDRESS);
  q.answer(answer(match('1 PUBLIC SQ', unit('place', '4715160', 'Clarksville city', 'A'))));
  assert.strictEqual(cls(q.list, 'coverage')[0].textContent, STR['lookup.summary-found-one'] + ' 1 covered.');
  for (const [ans, head] of [[SALEM, 'We found 3 local governments.'], [one, STR['lookup.summary-found-one']]]) {
    const r = makePage({ config: { form_action: null, privacy_url: null } });
    r.submit('x');
    r.answer(ans);
    const t = cls(r.list, 'coverage')[0].textContent;
    assert.ok(!/Request/.test(t), t);
    assert.ok(t === head + " We don't read any of these yet." || t === head + " We don't read this one yet.", t);
  }
});

test('summary, nothing covered: three sentences; the "links" one only when every card has an official link', () => {
  // the two labels have the shape the script reads: exactly three sentences, each ending in a full stop
  for (const k of ['lookup.summary-none', 'lookup.summary-none-one']) {
    assert.strictEqual((STR[k].match(/[^.]+\./g) || []).length, 3, k);
    assert.ok(/\.$/.test(STR[k]) && !/\.\S/.test(STR[k]), k);
  }
  // one government we can't cover, with its official link: the whole label, word for word
  const cant = answer(match('1 X ST', unit('sdu', '4703030', 'Clarksville-Montgomery County School System', 'E')));
  const p = makePage();
  p.submit('x');
  p.answer(cant);
  assert.strictEqual(tags(p.cards()[0], 'a').some((a) => /^https:/.test(a.getAttribute('href'))), true);
  assert.strictEqual(cls(p.list, 'coverage')[0].textContent,
    STR['lookup.summary-found-one'] + ' ' + STR['lookup.summary-none-one']);
  // the same answer with no email form: the request sentence goes, the links sentence stays
  const q = makePage({ config: { form_action: null, privacy_url: null } });
  q.submit('x');
  q.answer(cant);
  assert.strictEqual(cls(q.list, 'coverage')[0].textContent, STR['lookup.summary-found-one'] +
    " We don't read this one yet. Its card links to the government's own agenda page where we have the link.");
  // several, one of them without a link: the links sentence is not said
  const mixed = answer(match('1 X ST', unit('county', '41047', 'Marion County', 'A'),
    unit('sdu', '4703030', 'Clarksville-Montgomery County School System', 'E')));
  const r = makePage();
  r.submit('x');
  r.answer(mixed);
  assert.strictEqual(cls(r.list, 'coverage')[0].textContent,
    "We found 2 local governments. We don't read any of these yet. Request the ones you want and we'll email you if one opens.");
});

// --- the greeting and the fold (docs/design/digest-warmth.md section 4) ---------------------------------------------
test('greeting: the Census matched line, then the h2 with the place by the rule, then the summary, in one block', () => {
  const p = makePage();
  p.submit(ADDRESS);
  p.answer(PUBLIC_SQ);
  const greet = cls(p.list, 'digest-greet');
  assert.strictEqual(greet.length, 1);
  assert.strictEqual(p.list.children[0], greet[0]);                      // the list starts with the greeting
  assert.deepStrictEqual(greet[0].children.map((c) => [c.tagName, c.getAttribute('class')]),
    [['P', 'addr-matched'], ['H2', null], ['P', 'coverage']]);
  assert.strictEqual(greet[0].children[0].textContent, 'Census matched: 1 PUBLIC SQ, CLARKSVILLE, TN, 37040');
  assert.strictEqual(greet[0].children[1].textContent, "Clarksville, here's who governs you.");
  assert.strictEqual(tags(p.list, 'h2').length, 1);                      // one heading for the list
  none(byText(p.list, STR['lookup.list-h']));                            // the old heading is not drawn
  // the place name is page text only: never the title, the URL or storage (the saved list keeps the Census NAME)
  none(p.doc.titleWrites);
  none(p.locationWrites);
  assert.deepStrictEqual([...p.storage.m.keys()], [LIST]);
  assert.deepStrictEqual(JSON.parse(p.storage.m.get(LIST)).govs.map((g) => Object.keys(g)), [['id', 'name'], ['id', 'name'], ['id', 'name']]);
  for (const [, v] of p.storage.writes) { assert.ok(!/"Clarksville"/.test(v) && !/governs/.test(v), v); }
});

test('greeting: the same sentence for every place; a county in full; no BASENAME or no government -> the fixed line', () => {
  const heading = (ans) => { const p = makePage(); p.submit('x'); p.answer(ans); return tags(p.list, 'h2')[0].textContent; };
  const said = (place) => STR['lookup.greet'].replace('{place}', place);
  assert.strictEqual(STR['lookup.greet'], "{place}, here's who governs you.");
  assert.strictEqual(STR['lookup.greet-none'], "Here's who governs this address.");
  assert.strictEqual(heading(answer(match('1 X ST', unit('place', '4164900', 'Salem city', 'A', 'C1', 'Salem'),
    unit('county', '41047', 'Marion County', 'A', 'H1', 'Marion')))), said('Salem'));
  assert.strictEqual(heading(answer(match('1 X ST', unit('place', '2507000', 'Boston city', 'A', 'C5', 'Boston')))), said('Boston'));
  assert.strictEqual(heading(answer(match('1 X ST', unit('county', '42091', 'Montgomery County', 'A', 'H1', 'Montgomery'),
    unit('cousub', '4209144976', 'Lower Merion township', 'A', 'T1', 'Lower Merion')))), said('Lower Merion'));
  assert.strictEqual(heading(answer(match('1 X ST', unit('county', '41047', 'Marion County', 'A', 'H1', 'Marion')))),
    said('Marion County'));
  // no BASENAME in the answer: no name, and never one cut from "Salem city" here
  const none_ = heading(answer(match('1 X ST', unit('place', '4164900', 'Salem city', 'A', 'C1'),
    unit('county', '41047', 'Marion County', 'A', 'H1', 'Marion'))));
  assert.strictEqual(none_, STR['lookup.greet-none']);
  // only a school district; and nothing listable at all
  assert.strictEqual(heading(answer(match('1 X ST', unit('sdu', '4110820', 'Salem-Keizer School District 24J', 'E', undefined,
    'Salem-Keizer School District 24J')))), STR['lookup.greet-none']);
  assert.strictEqual(heading(answer(match('1 LAKE RD, X, RI', unit('cousub', '4400100000', 'Nowhere', 'N')))),
    STR['lookup.greet-none']);
  // markup in a BASENAME is text, like every Census string
  const p = makePage();
  p.submit('x');
  p.answer(answer(match('1 X ST', unit('place', '4164900', '<b>Salem</b> city', 'A', 'C1', '<b>Salem</b>'))));
  assert.strictEqual(tags(p.list, 'h2')[0].textContent, said('<b>Salem</b>'));
  none(tags(p.list, 'b'));
});

test('fold: a result folds the page to one row; "Look up another address" (either button) and Forget bring the form back', () => {
  const p = makePage();
  assert.strictEqual(p.folded.hidden, true);
  assert.strictEqual(p.wrap.hasAttribute('data-folded'), false);
  p.submit(ADDRESS);
  assert.strictEqual(p.wrap.hasAttribute('data-folded'), false);          // looking: not folded
  p.answer(PUBLIC_SQ);
  assert.strictEqual(p.wrap.hasAttribute('data-folded'), true);
  assert.strictEqual(p.folded.hidden, false);
  assert.strictEqual(p.folded.textContent.includes(BLOCKS.lookedUp), true);
  // the folded row's button: unfolds, clears the list, focus to the input (once)
  let n = p.doc.focusLog.length;
  fire(p.another, 'click');
  assert.strictEqual(p.wrap.hasAttribute('data-folded'), false);
  assert.strictEqual(p.folded.hidden, true);
  assert.strictEqual(p.list.hidden, true);
  focusedOnce(p, n, p.input);
  // the button under the list does the same
  p.submit(ADDRESS);
  p.answer(PUBLIC_SQ);
  assert.strictEqual(p.wrap.hasAttribute('data-folded'), true);
  n = p.doc.focusLog.length;
  fire(buttonNamed(p.list, STR['lookup.another'])[0], 'click');
  assert.strictEqual(p.wrap.hasAttribute('data-folded'), false);
  assert.strictEqual(p.folded.hidden, true);
  focusedOnce(p, n, p.input);
  // Forget this list
  p.submit(ADDRESS);
  p.answer(PUBLIC_SQ);
  fire(buttonNamed(p.list, STR['lookup.forget'])[0], 'click');
  assert.strictEqual(p.wrap.hasAttribute('data-folded'), false);
  assert.strictEqual(p.folded.hidden, true);
});

test('fold: the picker, the saved list and every look-up state but a result leave the page unfolded; no parts, no fold', () => {
  const p = makePage();
  p.submit('100 Main St');
  p.answer(answer(match('A ST', unit('place', '4164900', 'Salem city', 'A')), match('B ST', unit('place', '2559105', 'Salem city', 'A'))));
  assert.strictEqual(p.wrap.hasAttribute('data-folded'), false);          // the picker
  fire(cls(p.list, 'digest-pick-btn')[0], 'click');
  assert.strictEqual(p.wrap.hasAttribute('data-folded'), true);           // a picked match is a result
  const s = makePage({ storage: new FakeStorage({ [LIST]: JSON.stringify({ v: 1, govs: [{ id: 'place-4715160', name: 'Clarksville city' }] }) }) });
  assert.strictEqual(s.saved.hidden, false);
  assert.strictEqual(s.wrap.hasAttribute('data-folded'), false);          // the saved list on arrival
  assert.strictEqual(tags(s.saved, 'h2')[0].textContent, STR['lookup.saved-h']);   // and it greets no place
  for (const ans of ['blocked', answer()]) {
    const q = makePage();
    q.submit('x');
    q.answer(ans);
    assert.strictEqual(q.wrap.hasAttribute('data-folded'), false);
    assert.strictEqual(q.folded.hidden, true);
  }
  // a page without the fold's parts: the list is drawn the same, nothing throws
  const bare = makePage({ noFold: true });
  bare.submit(ADDRESS);
  bare.answer(PUBLIC_SQ);
  assert.strictEqual(tags(bare.list, 'h2')[0].textContent, "Clarksville, here's who governs you.");
  assert.strictEqual(bare.wrap.hasAttribute('data-folded'), false);
  fire(buttonNamed(bare.list, STR['lookup.another'])[0], 'click');
  assert.strictEqual(bare.list.hidden, true);
});

test('election-office lines link election_url (under the list; nothing-listable has its own); missing -> no line', () => {
  const p = makePage({ config: V12 });
  p.submit('x');
  p.answer(SALEM);
  const a = tags(p.list, 'a').filter((x) => x.getAttribute('href') === ELECTION);
  assert.strictEqual(a.length, 1);
  assert.strictEqual(a[0].getAttribute('rel'), 'noopener noreferrer');
  assert.strictEqual(a[0].parentNode.textContent, STR['lookup.election'].replace(/[\[\]]/g, ''));
  const kids = p.list.children.map((c) => c.textContent);
  assert.strictEqual(kids.indexOf(a[0].parentNode.textContent), kids.indexOf(STR['lookup.under-list']) + 1);
  const q = makePage({ config: V12 });
  q.submit('x');
  q.answer(answer(match('1 LAKE RD', unit('cousub', '4400100000', 'Nowhere', 'N'))));
  assert.ok(q.list.textContent.includes(STR['lookup.election-none'].replace(/[\[\]]/g, '')));
  for (const config of [null, { election_url: 'http://www.usa.gov/x' }, { election_url: 'javascript:alert(1)' }]) {
    const r = makePage(config ? { config } : {});
    r.submit('x');
    r.answer(SALEM);
    none(tags(r.list, 'a').filter((x) => /usa\.gov|javascript/.test(x.getAttribute('href'))), JSON.stringify(config));
    assert.ok(!r.list.textContent.includes('election office'));
  }
});

test('down state: the Census lookup line after the browse line, linking census_url with no address; gone next time', () => {
  const p = makePage({ config: V12 });
  p.submit(ADDRESS);
  p.answer('blocked');
  const line = cls(p.form, 'digest-census');
  assert.strictEqual(line.length, 1);
  assert.strictEqual(line[0].tagName, 'P');
  assert.ok(line[0] === p.result.nextSibling, 'its own p right after #digest-result');
  const a = tags(line[0], 'a')[0];
  assert.strictEqual(a.getAttribute('href'), CENSUS_LOOKUP);
  assert.strictEqual(a.getAttribute('rel'), 'noopener noreferrer');
  assert.ok(!/Public|37040/i.test(a.getAttribute('href')));
  fire(buttonNamed(p.result, STR['lookup.retry'])[0], 'click');
  none(cls(p.form, 'digest-census'), 'after Try again');
  p.answer(PUBLIC_SQ);
  none(cls(p.doc.root, 'digest-census'), 'after a list');
  const q = makePage();
  q.submit(ADDRESS);
  q.answer('blocked');
  none(cls(q.form, 'digest-census'), 'no census_url');
});

test('saved list: an id now hidden by gov-flags `hide` is not drawn', () => {
  const pd = JSON.parse(BLOCKS.pagedir);
  assert.ok(pd.hide.includes('county-25017'));
  const storage = new FakeStorage({ [LIST]: JSON.stringify({ v: 1, govs: [
    { id: 'county-25017', name: 'Suffolk County' }, { id: 'county-41047', name: 'Marion County' }] }) });
  const p = makePage({ storage });
  assert.deepStrictEqual(p.cards(p.saved).map((c) => tags(c, 'h3')[0].textContent), ['Marion County']);
});

// --- focus: exactly one move after each result -----------------------------------------------------------------------
test('focus moves exactly once after each result (found, pick, not found, down, empty, sent, failed, counted)', async () => {
  const cases = [
    ['found', PUBLIC_SQ], ['pick', answer(match('A'), match('B'))], ['not found', answer()], ['down', 'blocked']];
  for (const [name, ans] of cases) {
    const p = makePage();
    p.submit(ADDRESS);
    const n = p.doc.focusLog.length;
    p.answer(ans);
    assert.strictEqual(p.focusesSince(n).length, 1, name);
  }
  const { p, f } = openSalem();
  tags(f, 'input')[0].value = 'team@example.com';
  fire(f, 'submit');
  const n = p.doc.focusLog.length;
  await tick();
  assert.strictEqual(p.focusesSince(n).length, 1, 'sent');
});

test('official link label: official_label county-site shows the labels.yml text; an entry without it keeps the default', () => {
  const COUNTY_SITE = "Official agenda page (opens the county's site, which posts the school board's agendas)";
  const officialLink = (page) => {
    page.submit(ADDRESS);
    page.answer(PUBLIC_SQ);
    const school = page.cards()[2];
    assert.strictEqual(school.getAttribute('data-status'), 'cant-cover');
    const links = tags(school, 'a').filter((a) => /^Official agenda page/.test(a.textContent));
    assert.strictEqual(links.length, 1);
    return links[0];
  };
  // the shipped CMCSS entry carries official_label: county-site
  const real = officialLink(makePage());
  assert.strictEqual(real.textContent, COUNTY_SITE);
  assert.ok(!real.textContent.includes("the government's own site"));
  assert.strictEqual(real.getAttribute('href'), 'https://montgomerytn.gov/code/webshare/commission-committees-agendas.php');
  // the same entry with no official_label keeps the default label
  const pd = JSON.parse(BLOCKS.pagedir);
  assert.strictEqual(pd.govs['sdu-4703030'].official_label, 'county-site');
  delete pd.govs['sdu-4703030'].official_label;
  const plain = officialLink(makePage({ pagedir: JSON.stringify(pd) }));
  assert.strictEqual(plain.textContent, STR['lookup.official']);
  assert.ok(plain.textContent.includes("the government's own site"));
  assert.ok(!plain.textContent.includes("county's site"));
});

// --- "Tell your neighbors" (share button after acting) ------------------------------------------------------------
const SHARE = CFG.share_url;
const shareBtns = (n) => buttonNamed(n, STR['share.button']);
const shareMsg = (card) => cls(cls(card, 'digest-share')[0], 'digest-msg')[0];
const shareLink = (card) => cls(card, 'digest-share-link')[0];
function sharePage(nav, o) {
  const p = makePage(Object.assign({ navigator: nav }, o || {}));
  p.submit('x');
  p.answer(SALEM);
  return p;
}

test('share: the config address is the plain Digest page (absolute https, no query, fragment or id)', () => {
  assert.ok(/^https:\/\/[a-z0-9.-]+\/([a-z0-9-]+\/)*digest\/$/.test(SHARE), SHARE);
  const u = new URL(SHARE);
  assert.strictEqual(u.search + u.hash, '');
  assert.ok(!/(place|county|cousub|sdu|sds|sde)-\d/.test(SHARE));
  for (const k of ['share.button', 'share.title', 'share.text', 'share.text-plain', 'share.copied', 'share.copy-failed']) { assert.ok(STR[k], k); }
  assert.ok(STR['share.text'].includes('{name}'));
  // no promise of coverage, numbers or dates in the new words
  const words = ['share.button', 'share.title', 'share.text', 'share.text-plain', 'share.copied', 'share.copy-failed'].map((k) => STR[k]).join(' ');
  assert.ok(!/\d|will (add|open|cover)|guarantee|promise|soon|by (january|february|march|april|may|june|july|august|september|october|november|december)/i.test(words), words);
});

test('share: hidden before acting; never on a Covered card; none without a share_url in the config', () => {
  const p = sharePage({ share: () => Promise.resolve() });
  none(shareBtns(p.list), 'before acting');
  none(cls(p.list, 'digest-share-link'));
  const q = makePage({ navigator: { share: () => Promise.resolve() },
    storage: new FakeStorage({ [REQ]: JSON.stringify({ v: 1, ids: ['place-4715160', 'county-47125', 'sdu-4703030'] }),
      [CNT]: JSON.stringify({ v: 1, ids: ['place-4715160', 'county-47125'] }) }) });
  q.submit(ADDRESS);
  q.answer(PUBLIC_SQ);
  const cards = q.cards();
  assert.deepStrictEqual(cards.map((c) => c.getAttribute('data-status')), ['covered', 'covered', 'cant-cover']);
  none(shareBtns(cards[0]), 'covered city');
  none(shareBtns(cards[1]), 'covered county');
  assert.strictEqual(shareBtns(cards[2]).length, 1, 'the Can\'t cover card that was requested shows it');
  for (const bad of [null, '', 'http://daylight.gnoshcodes.com/digest/', 'https://daylight.gnoshcodes.com/digest/?x=1',
    'https://daylight.gnoshcodes.com/digest/#a', 'https://daylight.gnoshcodes.com/digest/index.html', 'javascript:alert(1)']) {
    const r = makePage({ config: { share_url: bad }, navigator: { share: () => Promise.resolve() },
      storage: new FakeStorage({ [REQ]: JSON.stringify({ v: 1, ids: ['county-41047'] }) }) });
    r.submit('x');
    r.answer(SALEM);
    none(shareBtns(r.list), 'share_url ' + bad);
    none(cls(r.list, 'digest-share'), 'share_url ' + bad);
  }
});

test('share: shown after a request is sent (own card and each ticked card), and on return (returning)', async () => {
  const { p, card, f } = openSalem({ navigator: { share: () => Promise.resolve() } });
  tags(f, 'input')[0].value = 'team@example.com';
  tags(f, 'input').filter((i) => i.getAttribute('value') === 'req-sdu-4110040')[0].checked = true;
  fire(f, 'submit');
  none(shareBtns(card), 'not while sending');
  await tick();
  const b = shareBtns(card)[0];
  assert.ok(b, 'the button shows after Sent');
  assert.strictEqual(b.tagName, 'BUTTON');
  assert.strictEqual(b.getAttribute('type'), 'button');
  assert.ok(b.getAttribute('class').split(' ').includes('digest-share-btn'));
  assert.ok(b.getAttribute('class').split(' ').includes('more-btn'));
  assert.strictEqual(b.textContent, STR['share.button'] + ': Marion County');
  assert.strictEqual(shareBtns(p.card('Salem-Keizer School District 24J')).length, 1, 'ticked card');
  none(shareBtns(p.card('Salem city')), 'unticked card');
  const msg = shareMsg(card);
  assert.strictEqual(msg.getAttribute('role'), 'status');
  assert.strictEqual(msg.textContent, '');
  // a second Sent redraw (Use a different email, send again) never adds a second button
  const g = buttonNamed(card, STR['form.different'])[0];
  fire(g, 'click');
  const f2 = tags(card, 'form')[0];
  tags(f2, 'input')[0].value = 'team@example.com';
  fire(f2, 'submit');
  await tick();
  assert.strictEqual(shareBtns(card).length, 1);
  // coming back: the returning state shows it too
  const q = makePage({ storage: p.storage, navigator: {} });
  q.submit('x');
  q.answer(SALEM);
  assert.strictEqual(shareBtns(q.card('Marion County')).length, 1);
  none(shareBtns(q.card('Salem city')));
});

test('share: shown after "Just count me" (not after a failed count), and on return (counted)', async () => {
  let fail = true;
  const p = sharePage({}, { count: { available: true, send: () => (fail ? Promise.reject(new Error('x')) : Promise.resolve()) } });
  const card = p.card('Salem city');
  fire(buttonNamed(card, STR['count.button'])[0], 'click');
  await tick();
  none(shareBtns(card), 'a failed count is not acting');
  fail = false;
  fire(buttonNamed(card, STR['count.button'])[0], 'click');
  await tick();
  assert.strictEqual(shareBtns(card).length, 1);
  none(shareBtns(p.card('Marion County')));
  const q = makePage({ storage: p.storage, navigator: {} });
  q.submit('x');
  q.answer(SALEM);
  assert.strictEqual(shareBtns(q.card('Salem city')).length, 1);
  // the card order: request area, counter, then the share area
  const kids = q.card('Salem city').children.map((c) => c.getAttribute('class'));
  assert.ok(kids.indexOf('digest-share') > kids.indexOf('digest-count') && kids.indexOf('digest-count') > kids.indexOf('digest-request'), kids.join());
});

function actedPage(nav) {
  const p = makePage({ navigator: nav, storage: new FakeStorage({ [REQ]: JSON.stringify({ v: 1, ids: ['county-41047'] }) }) });
  p.submit('x');
  p.answer(SALEM);
  const card = p.card('Marion County');
  return { p, card, b: shareBtns(card)[0] };
}

test('share: with a share sheet, one call with the title, the filled text and the plain address; nothing else happens', async () => {
  const calls = [], copies = [];
  const { p, card, b } = actedPage({ share: (d) => { calls.push(d); return Promise.resolve(); },
    clipboard: { writeText: (t) => { copies.push(t); return Promise.resolve(); } } });
  const storeBefore = JSON.stringify([...p.storage.m]), writesBefore = p.storage.writes.length;
  const n = p.doc.focusLog.length;
  fire(b, 'click');
  await tick();
  assert.strictEqual(calls.length, 1);
  assert.deepStrictEqual(Object.keys(calls[0]).sort(), ['text', 'title', 'url']);
  assert.strictEqual(calls[0].title, STR['share.title']);
  assert.strictEqual(calls[0].text, STR['share.text'].replace('{name}', 'Marion County'));
  assert.strictEqual(calls[0].url, SHARE);
  const u = new URL(calls[0].url);
  assert.strictEqual(u.search + u.hash, '');
  assert.ok(!JSON.stringify(calls[0]).includes('41047'), 'no government id');
  assert.ok(!JSON.stringify(calls[0]).includes('example.test'), 'not the page location');
  none(copies, 'no clipboard when the sheet worked');
  assert.strictEqual(shareMsg(card).textContent, '');
  assert.strictEqual(shareLink(card).hidden, true);
  none(p.posts, 'no post');
  none(p.counts, 'no count');
  assert.strictEqual(JSON.stringify([...p.storage.m]), storeBefore);
  assert.strictEqual(p.storage.writes.length, writesBefore, 'no storage write');
  none(p.focusesSince(n), 'focus stays on the button');
});

test('share: cancelling the sheet (AbortError) is not an error: no message, no clipboard', async () => {
  const copies = [];
  const { card, b } = actedPage({ share: () => { const e = new Error('cancel'); e.name = 'AbortError'; return Promise.reject(e); },
    clipboard: { writeText: (t) => { copies.push(t); return Promise.resolve(); } } });
  fire(b, 'click');
  await tick();
  await tick();
  none(copies);
  assert.strictEqual(shareMsg(card).textContent, '');
  assert.strictEqual(shareMsg(card).hasAttribute('data-state'), false);
  assert.strictEqual(shareLink(card).hidden, true);
});

test('share: no share sheet, or a sheet that fails: text + address go to the clipboard and "Copied" is announced', async () => {
  for (const nav of [
    (cb) => ({ clipboard: cb }),
    (cb) => ({ share: () => { const e = new Error('no'); e.name = 'NotAllowedError'; return Promise.reject(e); }, clipboard: cb }),
    (cb) => ({ share: () => { throw new TypeError('bad'); }, clipboard: cb }),
  ]) {
    const copies = [];
    const { p, card, b } = actedPage(nav({ writeText: (t) => { copies.push(t); return Promise.resolve(); } }));
    const n = p.doc.focusLog.length;
    fire(b, 'click');
    await tick();
    await tick();
    assert.deepStrictEqual(copies, [STR['share.text'].replace('{name}', 'Marion County') + ' ' + SHARE]);
    const msg = shareMsg(card);
    assert.strictEqual(msg.textContent, STR['share.copied']);
    assert.strictEqual(msg.getAttribute('data-state'), 'copied');
    assert.strictEqual(msg.getAttribute('role'), 'status');
    assert.strictEqual(shareLink(card).hidden, true);
    none(p.focusesSince(n), 'focus stays on the button');
    none(p.posts);
    none(p.counts);
  }
});

test('share: no sheet and no clipboard (or the clipboard refuses): the address is shown as selectable text', async () => {
  for (const nav of [undefined, {}, { clipboard: { writeText: () => Promise.reject(new Error('denied')) } },
    { clipboard: { writeText: () => { throw new Error('denied'); } } }]) {
    const { card, b } = actedPage(nav);
    fire(b, 'click');
    await tick();
    await tick();
    const msg = shareMsg(card);
    assert.strictEqual(msg.textContent, STR['share.copy-failed']);
    assert.strictEqual(msg.getAttribute('data-state'), 'copy-failed');
    const link = shareLink(card);
    assert.strictEqual(link.hidden, false);
    assert.strictEqual(link.tagName, 'P');
    assert.strictEqual(link.textContent, SHARE);
    // a second tap redraws the same lines, never a second copy
    fire(b, 'click');
    await tick();
    await tick();
    assert.strictEqual(cls(card, 'digest-share-link').length, 1);
    assert.strictEqual(shareLink(card).textContent, SHARE);
  }
});

test('share: a second tap while the sheet is open does nothing (no second call, no clipboard); after it closes, a tap shares again', async () => {
  const calls = [], copies = [];
  let close;
  const { card, b } = actedPage({ share: (d) => { calls.push(d); return new Promise((r) => { close = r; }); },
    clipboard: { writeText: (t) => { copies.push(t); return Promise.resolve(); } } });
  fire(b, 'click');
  fire(b, 'click');
  await tick();
  assert.strictEqual(calls.length, 1);
  none(copies);
  close();
  await tick();
  fire(b, 'click');
  await tick();
  assert.strictEqual(calls.length, 2);
  none(copies);
  assert.strictEqual(shareMsg(card).textContent, '');
  // the clipboard path is guarded too while its write is pending
  let release;
  const writes = [];
  const q = actedPage({ clipboard: { writeText: (t) => { writes.push(t); return new Promise((r) => { release = r; }); } } });
  fire(q.b, 'click');
  fire(q.b, 'click');
  assert.strictEqual(writes.length, 1);
  release();
  await tick();
  assert.strictEqual(shareMsg(q.card).textContent, STR['share.copied']);
});

test('share: a card without a name shares share.text-plain (shareWords, the words shareCard uses)', () => {
  // the page never draws an unnamed card (classify and the saved list drop empty names), so the fallback is tested on
  // the one function shareCard calls for its words
  assert.strictEqual(N.shareWords(STR['share.text'], STR['share.text-plain'], ''), STR['share.text-plain']);
  assert.strictEqual(N.shareWords(STR['share.text'], STR['share.text-plain'], undefined), STR['share.text-plain']);
  assert.strictEqual(N.shareWords(STR['share.text'], STR['share.text-plain'], 'Salem city'),
    STR['share.text'].replace('{name}', 'Salem city'));
  assert.ok(!STR['share.text-plain'].includes('{'));
  const src = fs.readFileSync(path.join(ROOT, 'site', 'static', 'national.js'), 'utf8');
  assert.ok(src.includes('var words = shareWords(S("share.text"), S("share.text-plain"), c.name);'));
});

// --- source rules -----------------------------------------------------------------------------------------------------
test('source: the wiring sets text with textContent and links with setAttribute("href") from checked values only', () => {
  const src = fs.readFileSync(path.join(ROOT, 'site', 'static', 'national.js'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');
  assert.ok(!/\.href\s*=/.test(src) && !/\.src\s*=/.test(src) && !/\.action\s*=/.test(src));
  assert.ok(!/localStorage\.(setItem|getItem)/.test(src));   // storage only through the wrapped helpers
  assert.ok(!/sessionStorage|document\.cookie|indexedDB/.test(src));
  const hrefs = src.match(/setAttribute\("href", [^)]*\)/g);
  assert.deepStrictEqual(hrefs, ['setAttribute("href", href)']);
});

test('dayWords and goodEmail', () => {
  assert.strictEqual(N.dayWords('2026-11-07'), 'November 7, 2026');
  for (const bad of ['2026-13-01', '2026-1-1', 'x', null]) { assert.strictEqual(N.dayWords(bad), ''); }
  for (const ok of ['a@b.co', 'first.last+tag@sub.example.org']) { assert.strictEqual(N.goodEmail(ok), true, ok); }
  for (const bad of ['a@b', '@b.co', 'a@.co', 'a b@c.co', 'a@b.co\n', '<a@b.co>', 'a@b..co']) {
    assert.strictEqual(N.goodEmail(bad), false, bad);
  }
});

// --- run ---------------------------------------------------------------------------------------------------------
(async () => {
  let failed = 0;
  for (const [name, fn] of tests) {
    try { await fn(); console.log('ok   ' + name); } catch (e) { failed += 1; console.log('FAIL ' + name + '\n' + e.stack); }
  }
  console.log(`${tests.length - failed}/${tests.length} passed`);
  process.exit(failed ? 1 : 0);
})();
