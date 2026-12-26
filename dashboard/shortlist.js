/* The Shortlist: node dashboard/shortlist.js [--data site/data] [--log data] [--extra cache/extra_px.json]

   1. Picks the stocks that pass three fixed rules at the last close. No opinion, no manual choice.
   2. Writes, for each one, what speaks for it and the main arguments against it.
   3. Logs every pick when it first appears, and compares it later with the average stock that was on the list that day.

   Reads what dashboard.build wrote. Writes site/data/shortlist.json for the page, and the logs data/picks.csv,
   data/option_picks.csv and data/members.csv, which the workflow commits so that the record cannot be rewritten. */
const fs = require("fs"), path = require("path"), M = require("../site/model.js");
const { has } = M;

/* ---------- the rules ---------- */
const ownPE = r => { const m = r.fv.ok && r.fv.methods.find(x => x.id === "own"); return m && m.v ? m.v / r.price - 1 : null; };
const estimatesUp = r => r.rev90 >= 0 && r.revup > r.revdn;
const RULES = {
  // cheap on most methods and against its own past, estimates not being cut, and no longer falling
  long: r => r.lt >= 75 && r.fv.ok && r.fv.up >= .10 && r.fv.agree >= 3 && ownPE(r) >= .05 && estimatesUp(r) && !r.flag && r.vs50 > 0,
  // the strongest tenth of the list, in an uptrend, with a sound business behind it
  swing: r => !!r.up && r.vs200 > 0 && r.rs >= 90 && r.lt >= 70 && estimatesUp(r) && !r.flag,
};
const MIN_POINTS = 3, MIN_SHARE = .10, MIN_OI = 500, PER_SIDE = 5;
/* Options: today's reading, taken while the market was open, still out of line after the bid-ask cost. */
function optionSide(r, asof) {
  const v = r.vol;
  if (!v || !v.live || v.date !== asof || !has(v.fcc) || !(v.oi >= MIN_OI)) return null;
  if (v.fcc - v.buy >= MIN_POINTS && v.fcc >= v.buy * (1 + MIN_SHARE)) return { side: "cheap", paid: v.buy, gap: v.fcc / v.buy - 1 };
  if (v.sell - v.fcc >= MIN_POINTS && v.fcc <= v.sell * (1 - MIN_SHARE)) return { side: "dear", paid: v.sell, gap: v.sell / v.fcc - 1 };
  return null;
}

/* ---------- words ---------- */
const pct = (x, d = 0) => (Math.abs(x) * 100).toFixed(d) + "%", p1 = x => pct(x, Math.abs(x) < .1 ? 1 : 0);
const day = iso => new Date(iso + "T00:00Z").toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "long" });
const dayShort = iso => new Date(iso + "T00:00Z").toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short" });
const ord = iso => Math.floor(Date.parse(iso + "T00:00Z") / 864e5) + 719163, isoOf = o => new Date((o - 719163) * 864e5).toISOString().slice(0, 10);
const best = (list, n) => list.filter(x => x && x[1]).sort((a, b) => b[0] - a[0]).slice(0, n).map(x => x[1]);
const commodity = r => { const i = r.industry || ""; return /Oil|Gas/.test(i) ? "oil and gas prices" : /Gold/.test(i) ? "the gold price" : /Steel|Copper|Alumin|Metal/.test(i) ? "metal prices" : r.sector === "Basic Materials" ? "commodity prices" : /Semiconductor/.test(i) ? "the chip cycle" : null; };
const earningsIn = (r, asof) => r.earn ? ord(r.earn) - ord(asof) : null;
const due = r => `Earnings are due on ${day(r.earn)}${r.earn_est ? ", an estimated date" : ""}.`;
const FALLBACK = "No single weakness stands out in the data, so check the news before acting.";

function wordsLong(r, asof) {
  const s = has(r.floor) ? r.price / r.floor - 1 : null, lo = r.fv.lo / r.price - 1, d = earningsIn(r, asof), c = commodity(r), cn = /China|Hong Kong/.test(r.country || "") || r.cur === "CNY";
  return {
    why: best([
      r.up && r.vs200 > 0 ? [90, "It's in an uptrend."] : [60, "The price is back above its 50-day EMA."],
      r.rev90 >= .03 ? [80 + Math.min(15, r.rev90 * 100), `EPS estimates are up ${p1(r.rev90)} in 90 days.`] : r.revup >= 10 && r.revup >= 3 * r.revdn && [70, `Analysts raised ${r.revup} EPS estimates in 30 days and cut ${r.revdn}.`],
      has(s) && s <= 0 ? [85 + Math.min(10, -50 * s), `The price is ${p1(s)} below EPS support.`] : has(s) && s <= .05 && [75, "The price is at EPS support."],
      r.chan && r.chan.z <= -1.5 && [78, `It's near the bottom of its ten-year channel, at −${Math.abs(r.chan.z).toFixed(1)}σ.`],
      r.an.buy_share >= .75 && r.an.upside >= .15 && [72, `${pct(r.an.buy_share)} of analysts say buy, and their average target is ${pct(r.an.upside)} higher.`],
      r.nde < 0 && [68, "It holds more cash than debt."],
      r.pts.fpe >= 66 && [66, `It costs ${r.fpe.toFixed(1)} times next year's EPS.`],
      r.pts.roic >= 66 && r.roic >= .15 && [64, `It earns ${pct(r.roic)} on its capital.`],
      r.fcfy >= .05 && [62, `Free cash flow is ${p1(r.fcfy)} of its market value.`],
    ], 3),
    but: best([
      c && [92, `Profits depend on ${c}.`],
      cn && [91, "It's a Chinese company, so regulation and its US listing are extra risks."],
      r.fv.up > 1 && [90, `Fair value is ${pct(r.fv.up)} above the price. A gap that wide often means a risk the formula can't see.`],
      !r.up && [88, "The 50-day EMA is below the 200-day, so the trend is still down."],
      r.fv.up <= 1 && lo < .5 * r.fv.up && [86, `Its most cautious fair-value method is ${lo < 0 ? `${p1(lo)} below` : `only ${p1(lo)} above`} the price.`],
      r.pts.nde !== null && r.pts.nde < 34 && [84, `Debt is ${r.nde.toFixed(1)} times EBITDA.`],
      r.geps < 0 && [83, "EPS is forecast to fall next year."],
      has(d) && d >= 0 && d <= 21 && [82, due(r)],
      has(r.an.buy_share) && r.an.buy_share < .4 && [80, `Only ${pct(r.an.buy_share)} of analysts say buy.`],
      r.rg < 0 && [79, "Sales are shrinking."],
      has(r.moodp) && r.moodp < 40 && [77, `Mood is weak, at ${r.moodp}.`],
      r.rsi > 70 && [74, `It has just run up: RSI is ${r.rsi.toFixed(0)}.`],
      r.beta > 1.5 && [60, "It swings much more than the market."],
    ], 3),
  };
}
function wordsSwing(r, asof) {
  const d = earningsIn(r, asof), c = commodity(r), n = r.revup + r.revdn;
  return {
    why: best([
      r.y1 > 0 && [90, r.m3 > 0 ? `Up ${pct(r.m3)} in three months and ${pct(r.y1)} in a year.` : `Up ${pct(r.y1)} in a year.`],
      r.rev90 >= .01 && [80 + Math.min(15, r.rev90 * 100), `EPS estimates are up ${p1(r.rev90)} in 90 days.`],
      r.fv.ok && r.fv.up >= .05 && r.fv.agree >= 3 && [74, `Fair value is still ${p1(r.fv.up)} above the price.`],
      r.off_hi > -.03 && [72, "It's within 3% of its 52-week high."],
      r.an.buy_share >= .75 && [68, `${pct(r.an.buy_share)} of analysts say buy.`],
      [50, `Its long-term score is ${r.lt}.`],
    ], 3),
    but: best([
      c && [92, `Profits depend on ${c}.`],
      r.vs50 >= .08 && [90, `It's already ${p1(r.vs50)} above its 50-day EMA.`],
      r.an.upside < 0 && [88, "The price has passed analysts' average target."],
      has(d) && d >= 0 && d <= 45 && [86, due(r)],
      r.fv.ok && r.fv.up < -.1 && [84, `The price is ${pct(1 / (1 + r.fv.up) - 1)} above fair value.`],
      r.rsi > 70 && [80, `It has just run up: RSI is ${r.rsi.toFixed(0)}.`],
      r.pts.nde !== null && r.pts.nde < 34 && [78, `Debt is ${r.nde.toFixed(1)} times EBITDA.`],
      n <= 3 && [76, `Only ${n === 1 ? "one analyst estimate" : n + " analyst estimates"} changed in 30 days, so that signal is thin.`],
      r.chan && r.chan.z >= 1.5 && [75, `It's stretched against its ten-year trend, at +${r.chan.z.toFixed(1)}σ.`],
      has(r.floor) && r.price / r.floor > 1.5 && [72, `EPS support is ${pct(1 - r.floor / r.price)} lower.`],
    ], 3),
  };
}
function wordsOption(r, o) {
  const v = r.vol, cheap = o.side === "cheap", vol = x => x.toFixed(0) + "%", trend = `Its 50-day EMA is ${r.up ? "above" : "below"} the 200-day.`;
  return {
    why: best([
      [95, `After the bid-ask cost, ${cheap ? "buyers pay for" : "sellers are paid for"} ${vol(o.paid)} volatility. The corrected forecast is ${vol(v.fcc)}.`],
      has(v.hv10) && (cheap ? v.hv10 > o.paid : v.hv10 < o.paid) && [80, `Its volatility over the last 10 days was ${vol(v.hv10)}.`],
      [60, trend],
    ], 3),
    but: best([
      !cheap && /Biotech/.test(r.industry || "") && [93, "Biotech options often price in trial or approval news."],
      has(v.hv10) && (cheap ? v.hv10 < o.paid : v.hv10 > o.paid) && [92, `The last 10 days were ${cheap ? "calmer" : "wilder"} than that: volatility was ${vol(v.hv10)}.`],
      cheap && has(v.fcap) && v.fc - v.fcap >= .15 * v.fc && [88, "A few jump days lift the forecast."],
      cheap && Math.abs(r.m1) >= .15 && [86, `The stock has moved ${pct(r.m1)} in a month, and volatility often fades after a run like that.`],
      !cheap && [85, "The market may expect news that the forecast can't see."],
      v.spread >= .07 && [84, `The bid-ask spread is wide, at ${p1(v.spread)}.`],
      v.oi < 1500 && [80, `Only ${Math.round(v.oi).toLocaleString("en-US")} contracts are open at this strike.`],
      cheap && [70, "The option loses value every day the stock stays quiet."],
    ], 3),
  };
}

/* ---------- today's lists ---------- */
function lists(rows, meta) {
  const card = (r, w, stats, extra) => ({ t: r.t, n: r.n, stats, why: w.why, but: w.but.length ? w.but : [FALLBACK], earn: r.earn || null, est: !!r.earn_est, ...extra });
  const usd = v => "$" + (v >= 1000 ? Math.round(v).toLocaleString("en-US") : v.toFixed(2));
  const opt = rows.map(r => ({ r, o: optionSide(r, meta.asof) })).filter(x => x.o).sort((a, b) => b.o.gap - a.o.gap);
  const side = s => opt.filter(x => x.o.side === s).slice(0, PER_SIDE).map(({ r, o }) => card(r, wordsOption(r, o),
    [["Implied volatility", r.vol.iv.toFixed(0) + "%"], ["Corrected forecast", r.vol.fcc.toFixed(0) + "%"], ["Expiry", dayShort(r.vol.exp)]], { exp: r.vol.exp, paid: o.paid, fcc: r.vol.fcc }));
  const readings = rows.filter(r => r.vol && r.vol.date === meta.asof && r.vol.live).length;
  return {
    long: rows.filter(RULES.long).sort((a, b) => b.lt - a.lt || b.mcap - a.mcap).map(r => card(r, wordsLong(r, meta.asof), [["Price", usd(r.price)], ["Fair value", usd(r.fv.v)], ["Long-term", String(r.lt)]])),
    swing: rows.filter(RULES.swing).sort((a, b) => b.rs - a.rs || b.mcap - a.mcap).map(r => card(r, wordsSwing(r, meta.asof), [["Price", usd(r.price)], ["Relative strength", String(r.rs)], ["Long-term", String(r.lt)]])),
    cheap: side("cheap"), dear: side("dear"), readings,
  };
}

/* ---------- the record ---------- */
const HORIZONS = [20, 60, 120, 250], REJOIN = 20; // a stock back within 20 sessions is the same pick, not a new one
const PICK_COLS = ["list", "t", "signal", "entry", "price", ...HORIZONS.flatMap(h => ["r" + h, "avg" + h]), "seen", "last_date", "last", "last_avg"];
const OPT_COLS = ["side", "t", "signal", "expiry", "paid", "corrected", "seen", "realised", "gain"];
const MEMBER_COLS = ["t", "first", "latest"];
const NUM = /^(price|r\d+|avg\d+|last|last_avg|paid|corrected|realised|gain)$/;
const readCsv = f => { if (!fs.existsSync(f)) return []; const [h, ...l] = fs.readFileSync(f, "utf8").trim().split(/\r?\n/); const k = h.split(","); return l.filter(Boolean).map(x => { const c = x.split(","); return Object.fromEntries(k.map((n, i) => [n, c[i] === "" || c[i] === undefined ? null : NUM.test(n) ? +c[i] : c[i]])); }); };
const writeCsv = (f, cols, rows) => fs.writeFileSync(f, [cols.join(","), ...rows.map(r => cols.map(c => r[c] ?? "").join(","))].join("\n") + "\n");
const round = (x, d = 4) => has(x) ? +x.toFixed(d) : null;

/* px: { ticker: { s, c } } on the calendar `cal` (day numbers). */
function track({ picks, options, members, today, asof, cal, px, tickers }) {
  const end = cal.length - 1, at = iso => { const o = ord(iso); let lo = 0, hi = end; while (lo < hi) { const m = (lo + hi + 1) >> 1; cal[m] <= o ? lo = m : hi = m - 1; } return lo; };
  const close = (t, i) => { const p = px[t]; const v = p && i >= p.s ? p.c[i - p.s] : null; return v > 0 ? v : null; };
  const change = (t, a, b) => { const x = close(t, a), y = close(t, b); return x && y ? y / x - 1 : null; };
  // who was on the list, and when
  const mem = new Map(members.map(m => [m.t, { ...m }]));
  for (const t of tickers) { const m = mem.get(t); m ? m.latest = asof > m.latest ? asof : m.latest : mem.set(t, { t, first: asof, latest: asof }); }
  const averages = new Map();
  const average = (signal, a, b) => { // the average stock that was on the list on the day of the pick
    const key = signal + a + "-" + b;
    if (!averages.has(key)) { const x = [...mem.values()].filter(m => m.first <= signal && m.latest >= signal).map(m => change(m.t, a, b)).filter(has); averages.set(key, x.length ? x.reduce((p, q) => p + q, 0) / x.length : null); }
    return averages.get(key);
  };
  // log today's picks
  for (const list of ["long", "swing"]) for (const c of today[list]) {
    const old = picks.filter(p => p.list === list && p.t === c.t).pop();
    if (old && at(asof) - at(old.seen) <= REJOIN) { if (asof > old.seen) old.seen = asof; } else picks.push({ list, t: c.t, signal: asof, seen: asof });
  }
  for (const side of ["cheap", "dear"]) for (const c of today[side]) {
    const old = options.find(p => p.side === side && p.t === c.t && p.expiry >= asof);
    old ? old.seen = asof > old.seen ? asof : old.seen : options.push({ side, t: c.t, signal: asof, expiry: c.exp, paid: round(c.paid, 2), corrected: round(c.fcc, 2), seen: asof });
  }
  // stocks: bought at the close after the pick appeared, results fixed once each horizon is reached
  for (const p of picks) {
    const i = at(p.signal) + 1;
    if (i > end) continue;
    if (!p.entry) p.entry = isoOf(cal[i]);
    if (!has(p.price)) p.price = round(close(p.t, i), 2);
    const now = change(p.t, i, end);
    if (has(now)) { p.last_date = isoOf(cal[end]); p.last = round(now); }
    p.last_avg = round(average(p.signal, i, end)) ?? p.last_avg;
    for (const h of HORIZONS) if (!has(p["r" + h]) && i + h <= end) { p["r" + h] = round(change(p.t, i, i + h)) ?? p.last ?? null; p["avg" + h] = round(average(p.signal, i, i + h)); } // a stock that stopped trading keeps its last known result
  }
  // options: the volatility that followed, on the same calendar-day basis as the price paid
  for (const p of options) if (!has(p.realised) && p.expiry <= isoOf(cal[end])) {
    const a = at(p.signal), b = at(p.expiry), x = [];
    for (let i = a + 1; i <= b; i++) { const u = close(p.t, i - 1), v = close(p.t, i); if (u && v) x.push(Math.log(v / u)); }
    if (x.length < 5) continue;
    const m = x.reduce((u, v) => u + v, 0) / x.length, sd = Math.sqrt(x.reduce((u, v) => u + (v - m) ** 2, 0) / (x.length - 1));
    p.realised = round(sd * Math.sqrt(252) * 100 * Math.sqrt((b - a) / 252 / ((ord(p.expiry) - ord(p.signal)) / 365)), 2);
    p.gain = round((p.side === "cheap" ? 1 : -1) * (p.realised - p.paid), 2);
  }
  return { picks, options, members: [...mem.values()].sort((a, b) => a.t < b.t ? -1 : 1), session: p => end - at(p.signal) - 1 };
}
function summary(picks, options) {
  const out = {}, mean = a => a.reduce((x, y) => x + y, 0) / a.length;
  for (const list of ["long", "swing"]) {
    const mine = picks.filter(p => p.list === list);
    out[list] = { n: mine.length, h: Object.fromEntries(HORIZONS.map(h => { const d = mine.filter(p => has(p["r" + h]) && has(p["avg" + h])).map(p => p["r" + h] - p["avg" + h]); return [h, d.length ? { n: d.length, lead: round(mean(d)), ahead: d.filter(x => x > 0).length } : null]; })) };
  }
  for (const side of ["cheap", "dear"]) { const mine = options.filter(p => p.side === side), d = mine.filter(p => has(p.gain)); out[side] = { n: mine.length, done: d.length, right: d.filter(p => p.gain > 0).length, gain: d.length ? round(mean(d.map(p => p.gain)), 1) : null }; }
  return out;
}

function main(argv) {
  const arg = (k, d) => { const i = argv.indexOf("--" + k); return i < 0 ? d : argv[i + 1]; };
  const data = arg("data", "site/data"), log = arg("log", "data"), extra = arg("extra", "cache/extra_px.json");
  const { meta, rows } = JSON.parse(fs.readFileSync(path.join(data, "stocks.json")));
  M.apply(rows, meta); // the default assumptions, whatever a visitor has set in the browser
  const px = fs.existsSync(extra) ? JSON.parse(fs.readFileSync(extra)) : {};
  for (const f of fs.readdirSync(path.join(data, "px"))) for (const [t, p] of Object.entries(JSON.parse(fs.readFileSync(path.join(data, "px", f))))) px[t] = { s: p.s, c: p.c };
  const F = { picks: path.join(log, "picks.csv"), options: path.join(log, "option_picks.csv"), members: path.join(log, "members.csv") };
  const today = lists(rows, meta);
  const t = track({ picks: readCsv(F.picks), options: readCsv(F.options), members: readCsv(F.members), today, asof: meta.asof, cal: meta.cal, px, tickers: rows.map(r => r.t) });
  writeCsv(F.picks, PICK_COLS, t.picks); writeCsv(F.options, OPT_COLS, t.options); writeCsv(F.members, MEMBER_COLS, t.members);
  const first = t.picks.concat(t.options).map(p => p.signal).sort()[0] || meta.asof, names = Object.fromEntries(rows.map(r => [r.t, r.n]));
  const since = (list, c) => { const p = (list === "cheap" || list === "dear" ? t.options.filter(x => x.side === list) : t.picks.filter(x => x.list === list)).filter(x => x.t === c.t).pop(); return { ...c, since: p.signal, fresh: p.signal === meta.asof && p.signal !== first }; };
  const out = { asof: meta.asof, first, readings: today.readings, lists: Object.fromEntries(["long", "swing", "cheap", "dear"].map(k => [k, today[k].map(c => since(k, c))])), record: summary(t.picks, t.options),
    picks: t.picks.map(p => ({ ...p, n: names[p.t] || p.t, day: Math.max(0, t.session(p)), on: p.seen === meta.asof })).reverse(), options: t.options.map(p => ({ ...p, n: names[p.t] || p.t, on: p.seen === meta.asof })).reverse() };
  fs.writeFileSync(path.join(data, "shortlist.json"), JSON.stringify(out));
  console.log(`Shortlist at ${meta.asof}: ` + ["long", "swing", "cheap", "dear"].map(k => `${k} ${today[k].map(c => c.t).join(" ") || "none"}`).join(" | ") + ` | ${t.picks.length} stock picks and ${t.options.length} option picks on record`);
  return out;
}
module.exports = { RULES, optionSide, lists, track, summary, readCsv, writeCsv, ord, isoOf, main, wordsLong, wordsSwing, wordsOption, HORIZONS };
if (require.main === module) main(process.argv.slice(2));
