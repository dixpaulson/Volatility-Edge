// node tests/shortlist_test.js
const assert = require("node:assert/strict"), fs = require("fs"), os = require("os"), path = require("path");
const SL = require("../dashboard/shortlist.js"), M = require("../site/model.js");

/* ---------- the record, on made-up prices ---------- */
// 40 sessions from Monday 5 January 2026, weekends skipped
const cal = []; for (let o = SL.ord("2026-01-05"); cal.length < 40; o++) if (((o - SL.ord("2026-01-05")) % 7) < 5) cal.push(o);
const on = i => SL.isoOf(cal[i]), line = (g, from = 0, n = 40) => ({ s: from, c: Array.from({ length: n - from }, (_, i) => 100 * (1 + g) ** (i + from)) });
const px = { UP: line(.01), FLAT: line(0), DOWN: line(-.01) }, none = { long: [], swing: [], cheap: [], dear: [] };
const run = (state, i, today, prices = px, tickers = Object.keys(prices)) => { // the world as it looked at session i
  const cut = Object.fromEntries(Object.entries(prices).map(([t, p]) => [t, { s: p.s, c: p.c.slice(0, i + 1 - p.s) }]).filter(([, p]) => p.c.length));
  return SL.track({ ...state, today: { ...none, ...today }, asof: on(i), cal: cal.slice(0, i + 1), px: cut, tickers });
};
let s = { picks: [], options: [], members: [] };
s = run(s, 3, { long: [{ t: "UP" }] });
assert.equal(s.picks.length, 1); assert.equal(s.picks[0].entry, undefined); assert.equal(s.members.length, 3); // nothing can be bought at the close that produced the pick
s = run(s, 4, { long: [{ t: "UP" }] });
assert.equal(s.picks.length, 1); assert.equal(s.picks[0].entry, on(4)); assert.equal(s.picks[0].last, 0); assert.equal(s.picks[0].seen, on(4));
s = run(s, 24, {});
const p = s.picks[0], avg = (1.01 ** 20 + 1 + .99 ** 20) / 3 - 1;
assert.ok(Math.abs(p.r20 - (1.01 ** 20 - 1)) < 1e-4); assert.ok(Math.abs(p.avg20 - avg) < 1e-4); assert.equal(p.r60, undefined); assert.equal(p.seen, on(4));
// a result never changes once it is in, even if the price history does
s = run(s, 26, {}, { ...px, UP: line(.05) }); assert.ok(Math.abs(s.picks[0].r20 - (1.01 ** 20 - 1)) < 1e-4);
// back within 20 sessions of the last sighting: the same pick. Later: a new one
let a = run({ picks: [{ list: "long", t: "UP", signal: on(0), seen: on(5) }], options: [], members: [] }, 25, { long: [{ t: "UP" }] }); assert.equal(a.picks.length, 1);
a = run({ picks: [{ list: "long", t: "UP", signal: on(0), seen: on(5) }], options: [], members: [] }, 26, { long: [{ t: "UP" }] }); assert.equal(a.picks.length, 2);
// the same stock can be on both lists
a = run({ picks: [], options: [], members: [] }, 5, { long: [{ t: "UP" }], swing: [{ t: "UP" }] }); assert.equal(a.picks.length, 2);
// a stock that leaves the list still counts in the average; one that joined later does not
let b = run({ picks: [], options: [], members: [] }, 2, { swing: [{ t: "FLAT" }] });
const more = { ...px, LATE: line(.2) };
b = run(b, 23, {}, more, ["UP", "FLAT", "LATE"]); assert.ok(Math.abs(b.picks[0].avg20 - avg) < 1e-4);
// a stock that stops trading keeps its last known result instead of vanishing
let g = run({ picks: [], options: [], members: [] }, 2, { long: [{ t: "UP" }] }); g = run(g, 13, {});
const { UP, ...left } = px; g = run(g, 30, {}, left, ["FLAT", "DOWN"]); assert.ok(Math.abs(g.picks[0].r20 - (1.01 ** 10 - 1)) < 1e-4);

/* options: realised volatility against the volatility paid */
const zig = { s: 0, c: Array.from({ length: 40 }, (_, i) => 100 * (i % 2 ? 1.02 : 1)) };
let o = run({ picks: [], options: [], members: [] }, 5, { cheap: [{ t: "ZIG", exp: on(20), paid: 25, fcc: 33 }], dear: [{ t: "FLAT", exp: on(20), paid: 40, fcc: 30 }] }, { ...px, ZIG: zig });
o = run(o, 8, { cheap: [{ t: "ZIG", exp: on(20), paid: 20, fcc: 33 }] }, { ...px, ZIG: zig }); assert.equal(o.options.length, 2); assert.equal(o.options[0].paid, 25); // one open pick per stock and side, at its first price
o = run(o, 19, {}, { ...px, ZIG: zig }); assert.equal(o.options[0].realised, undefined);
o = run(o, 20, {}, { ...px, ZIG: zig });
const r = Math.log(1.02), x = Array.from({ length: 15 }, (_, i) => (i % 2 ? r : -r)), m = x.reduce((q, w) => q + w) / 15, sd = Math.sqrt(x.reduce((q, w) => q + (w - m) ** 2, 0) / 14), want = sd * Math.sqrt(252) * 100 * Math.sqrt(15 / 252 / (21 / 365));
assert.ok(Math.abs(o.options[0].realised - want) < .01); assert.ok(o.options[0].gain > 0); assert.ok(o.options[1].gain > 0); assert.equal(o.options[1].realised, 0);
const sum = SL.summary(s.picks, o.options); assert.equal(sum.long.h[20].n, 1); assert.equal(sum.long.h[20].ahead, 1); assert.equal(sum.cheap.right, 1); assert.equal(sum.long.h[60], null);

/* ---------- the rules ---------- */
const base = { t: "X", n: "X", sector: "Technology", industry: "Software", price: 100, ntm: 8, g: .15, roe: .3, beta: 1, band: { lo: 14, mid: 20, hi: 26 }, news: {}, an: { buy_share: .8, upside: .2 }, short: {}, gap: .02, gap5: .01, up: true, vs50: .01, vs200: .03, rs: 95, off_hi: -.05, sent: 10, peak: 1.2, bars: 3000, fpe: 12.5, rev90: .02, revup: 9, revdn: 2, om: .3, roic: .25, rg: .15, epsg1: .2, geps: .16, fcfm: .2, fcfy: .06, nde: .5, icov: 20, cr: 2, y1: .1, m1: .02, m3: .05, rsi: 55, chan: { z: 0 }, mcap: 9e10, earn: "2026-04-20" };
const meta = { rf: .05, asof: "2026-03-02" }, peer = { ...base, t: "P", fpe: 25, price: 200, ntm: 8, rs: 50 };
const passes = (k, over = {}) => { const rows = [{ ...base, ...over }, { ...peer }]; M.apply(rows, meta); return !!SL.RULES[k](rows[0]); };
assert.ok(passes("long")); assert.ok(passes("swing"));
for (const bad of [{ rev90: -.001 }, { revup: 2 }, { peak: 5 }]) { assert.ok(!passes("long", bad), JSON.stringify(bad)); assert.ok(!passes("swing", bad), JSON.stringify(bad)); }
assert.ok(!passes("long", { vs50: -.01 })); assert.ok(!passes("long", { price: 180, fpe: 22.5 }));
assert.ok(!passes("swing", { rs: 89 })); assert.ok(!passes("swing", { up: false })); assert.ok(!passes("swing", { vs200: -.01 }));
const vol = { iv: 30, fc: 45, fcc: 38, fcap: 42, buy: 31, sell: 29, oi: 900, spread: .06, hv10: 40, live: true, date: "2026-03-02", exp: "2026-04-10", dte: 39 };
const side = over => { const q = SL.optionSide({ vol: { ...vol, ...over } }, "2026-03-02"); return q && q.side; };
assert.equal(side({}), "cheap"); assert.equal(side({ fcc: 24 }), "dear"); assert.equal(side({ fcc: 33.9 }), null);          // under 3 points
assert.equal(side({ buy: 60, fcc: 64 }), null);                                                                          // 4 points, but under 10%
for (const bad of [{ live: false }, { date: "2026-02-27" }, { oi: 499 }, { fcc: null }]) assert.equal(side(bad), null);

/* ---------- the words, and the whole run on files ---------- */
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "sl-")); fs.mkdirSync(path.join(dir, "px"));
const rows = [{ ...base, vol }, { ...peer }]; const c60 = Array.from({ length: 60 }, (_, i) => SL.ord("2026-03-02") - 59 + i);
fs.writeFileSync(path.join(dir, "stocks.json"), JSON.stringify({ meta: { ...meta, cal: c60 }, rows }));
fs.writeFileSync(path.join(dir, "px", "00.json"), JSON.stringify({ X: { s: 0, c: Array(60).fill(100) }, P: { s: 0, c: Array(60).fill(200) } }));
const args = ["--data", dir, "--log", dir, "--extra", path.join(dir, "none.json")], first = SL.main(args), before = fs.readFileSync(path.join(dir, "picks.csv"), "utf8");
for (const k of ["long", "swing", "cheap"]) { assert.equal(first.lists[k].length, 1, k); const c = first.lists[k][0]; assert.ok(c.why.length >= 2 && c.but.length >= 1, k); for (const w of [...c.why, ...c.but]) assert.ok(/^[A-Z0-9].*\.$/.test(w) && !/undefined|NaN|null/.test(w), w); }
assert.equal(SL.main(args).picks.length, 2); assert.equal(fs.readFileSync(path.join(dir, "picks.csv"), "utf8"), before); // running twice changes nothing
// a month later, from the saved files: the entry, the result and the average of everything that was on the list
const later = [...c60, ...Array.from({ length: 25 }, (_, i) => SL.ord("2026-03-03") + i)], grown = g => [...Array(60).fill(100), ...Array.from({ length: 25 }, (_, i) => 100 * (1 + g) ** (i + 1))];
fs.writeFileSync(path.join(dir, "stocks.json"), JSON.stringify({ meta: { ...meta, asof: "2026-03-27", cal: later }, rows: [{ ...base, rs: 10, vol: null }] }));
fs.writeFileSync(path.join(dir, "px", "00.json"), JSON.stringify({ X: { s: 0, c: grown(.01) } })); fs.writeFileSync(path.join(dir, "none.json"), JSON.stringify({ P: { s: 0, c: grown(-.01) } })); // P left the list, and still counts
const end = SL.main(args), w = end.picks.find(q => q.list === "swing"), l = end.picks.filter(q => q.list === "long");
assert.equal(w.entry, "2026-03-03"); assert.equal(w.day, 24); assert.equal(w.on, false); assert.equal(l.length, 2); assert.equal(l[1].on, false); // not seen for 25 sessions, so today's is a new pick

assert.ok(Math.abs(w.r20 - (1.01 ** 20 - 1)) < 1e-3); assert.ok(Math.abs(w.avg20 - ((1.01 ** 20 + .99 ** 20) / 2 - 1)) < 1e-3); assert.equal(end.record.swing.h[20].ahead, 1); assert.equal(end.lists.long[0].since, "2026-03-27"); assert.equal(end.lists.long[0].fresh, true);
const mem = SL.readCsv(path.join(dir, "members.csv")); assert.deepEqual(mem.map(q => [q.t, q.first, q.latest]), [["P", "2026-03-02", "2026-03-02"], ["X", "2026-03-02", "2026-03-27"]]);
for (const file of ["picks.csv", "members.csv", "option_picks.csv"]) assert.ok(!/NaN|undefined|null/.test(fs.readFileSync(path.join(dir, file), "utf8")), file);
fs.rmSync(dir, { recursive: true });
console.log("shortlist tests passed");
