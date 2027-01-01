// node tests/check_site.js site/data : stops a broken build from replacing the live site
const fs = require("fs"), path = require("path"), M = require("../site/model.js"), dir = process.argv[2] || "site/data";
const { meta, rows } = JSON.parse(fs.readFileSync(path.join(dir, "stocks.json")));
const problems = [], say = (ok, msg) => { if (!ok) problems.push(msg); };
M.apply(rows, meta);
const share = f => rows.filter(f).length / rows.length, days = (Date.now() - Date.parse(meta.asof)) / 864e5;
say(rows.length >= 150, `only ${rows.length} stocks`);
say(days < 6, `prices are ${days.toFixed(0)} days old`);
say(share(r => M.has(r.gap)) > .9, "EMAs missing for many stocks");
say(share(r => r.fv.ok) > .8, "fair value missing for many stocks");
say(share(r => r.lt !== null) > .8, "long-term scores missing for many stocks");
say(share(r => r.news.n > 0) > .6, "headlines missing for many stocks");
const ema = (c, n) => { let e = c.slice(0, n).reduce((a, b) => a + b) / n; const a = 2 / (n + 1); for (let i = n; i < c.length; i++) e = a * c[i] + (1 - a) * e; return e; };
const files = {}; let bad = 0;
for (const r of rows) { const f = String(r.f).padStart(2, "0"); files[f] ??= JSON.parse(fs.readFileSync(path.join(dir, "px", f + ".json"))); const c = files[f][r.t].c; if (Math.abs(c[c.length - 1] / r.price - 1) > .002 || (r.e200 && Math.abs(ema(c, 50) / r.e50 - 1) > .002)) bad++; }
say(bad <= 3, `${bad} stocks where the chart and the table disagree`);
const up = rows.filter(r => r.up).length;
console.log(`${rows.length} stocks to ${meta.asof}: ${up} in an uptrend, ${rows.filter(r => r.fv.ok).length} fair values, ${rows.reduce((a, r) => a + r.news.n, 0)} headlines, ${rows.filter(r => r.reddit).length} with Reddit counts, stale: ${JSON.stringify(Object.fromEntries(Object.entries(meta.stale || {}).map(([k, v]) => [k, v.length])))}`);
try { // the Put spreads page says so itself when its file is missing or damaged, so that never holds the rest of the site back
  const { meta: m, rows: q } = JSON.parse(fs.readFileSync(path.join(dir, "spreads.json")));
  console.log(`Put spreads from ${m.at}: ${q.length} stocks, ${q.filter(r => r.stage === 2).length} near support, ${q.filter(r => r.sp.length).length} with a spread`);
} catch (e) { console.log(`! Put spreads not checked: ${e.message}`); }
if (problems.length) { console.error("Not publishing: " + problems.join("; ")); process.exit(1); }
