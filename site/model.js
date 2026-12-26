/* Fair value, colour rules and scores. Runs in the page (so the sliders are live) and in node for the tests.
   Every rule is a pair [bad, good]: at or past `good` a number is green, at or past `bad` it is red. */
const Model = (() => {
  const DEFAULTS = { rate: 0, growth: 1, terminal: 0.03, premium: 0.046, w: { value: 50, trend: 30, mood: 20 } };
  const has = v => typeof v === "number" && isFinite(v);
  const clip = (x, lo, hi) => Math.max(lo, Math.min(hi, x));
  const median = a => { a = a.filter(has).sort((x, y) => x - y); const n = a.length; return n ? (a[(n - 1) >> 1] + a[n >> 1]) / 2 : null; };
  const mean = a => { a = a.filter(has); return a.length ? a.reduce((x, y) => x + y, 0) / a.length : null; };
  const isBank = r => r.sector === "Financial Services", isReit = r => r.sector === "Real Estate";
  const isUtility = r => r.sector === "Utilities" || /midstream/i.test(r.industry || "");

  /* ---------- fair value ---------- */
  function discountRate(r, rf, a) {
    const beta = has(r.beta) ? clip(0.33 + 0.67 * r.beta, 0.7, 1.5) : 1;
    return clip(rf + beta * a.premium + a.rate, 0.05, 0.16);
  }
  /* Ten years of earnings, of which the share not needed to pay for growth (1 - growth / return on equity)
     goes to shareholders, then steady growth for good. */
  function dcf(eps, g, rate, r, a) {
    if (!(eps > 0)) return null;
    const ret = isReit(r) ? null : clip(has(r.roe) && r.roe > 0 ? r.roe : 0.25, 0.12, 0.5);
    const pay = x => ret === null ? 0.8 : 1 - x / Math.max(ret, x * 1.25);
    const gt = Math.min(a.terminal, rate - 0.02);
    let e = eps, v = 0;
    for (let t = 1; t <= 10; t++) {
      const next = t < 5 ? g : g + (gt - g) * (t - 4) / 6; // growth from year t to t + 1
      v += e * pay(next) / (1 + rate) ** t;
      e *= 1 + next;
    }
    const payT = ret === null ? 0.8 : 1 - gt / Math.min(ret, 0.25);
    return v + e * payT / (rate - gt) / (1 + rate) ** 10;
  }
  /* Berkshire's EPS leaves out what its stock portfolio and cash are worth, so no earnings method can price it. */
  const NO_FAIR_VALUE = new Set(["BRK-A", "BRK-B"]);
  function fairValue(r, ctx, over = {}) {
    const a = { ...DEFAULTS, ...ctx.assume, ...over };
    const eps = r.ntm, rate = has(over.rateAbs) ? over.rateAbs : discountRate(r, ctx.rf, a);
    const g = has(over.g) ? over.g : clip((r.g ?? 0.03) * a.growth, 0, 0.3);
    if (!has(eps) || eps <= 0 || NO_FAIR_VALUE.has(r.t)) return { ok: false, rate, g, methods: [] };
    const pe = has(over.pe) ? over.pe : r.band && r.band.mid, peer = ctx.sector[r.sector] && ctx.sector[r.sector].fpe;
    const m = [];
    m.push({ id: "dcf", name: "Discounted earnings", v: dcf(eps, g, rate, r, a) });
    if (has(pe)) m.push({ id: "own", name: "Its usual P/E", v: eps * pe });
    if (has(peer) && !isReit(r)) m.push({ id: "peer", name: "Sector P/E", v: eps * peer });
    if (!isReit(r)) m.push({ id: "graham", name: "Graham formula", v: eps * (8.5 + 2 * Math.min(g * 100, 10)) * 4.4 / ((ctx.rf + 0.01) * 100) });
    const vals = m.map(x => x.v).filter(v => has(v) && v > 0);
    if (!vals.length) return { ok: false, rate, g, methods: m };
    const v = median(vals);
    return { ok: true, v, lo: Math.min(...vals), hi: Math.max(...vals), up: v / r.price - 1, rate, g, methods: m,
      agree: vals.filter(x => (x > r.price) === (v > r.price)).length, n: vals.length };
  }

  /* ---------- colour rules ---------- */
  const sect = (c, k, r) => { const s = c.sector[r.sector]; return s ? s[k] : null; };
  const rel = (k, lo, hi) => (r, c) => { const m = sect(c, k, r); return has(m) && m > 0 ? [m * hi, m * lo] : null; };
  const fix = (bad, good) => () => [bad, good];
  const slow = (a, b) => r => (isUtility(r) || isReit(r) ? b : a); // regulated and property companies carry more debt by design
  const M = {
    // value
    fpe:   { g: "value", n: "Forward P/E", f: "x", rule: rel("fpe", 0.75, 1.4), why: "against its sector" },
    vsown: { g: "value", n: "P/E vs its usual", f: "pct+", get: r => r.band && has(r.fpe) ? r.fpe / r.band.mid - 1 : null, rule: fix(0.25, -0.2), why: "against its own range" },
    eve:   { g: "value", n: "EV / EBITDA", f: "x", rule: rel("eve", 0.75, 1.4), why: "against its sector" },
    fcfy:  { g: "value", n: "Free cash flow yield", s: "FCF yield", f: "pct", rule: fix(0.01, 0.05) },
    up:    { g: "value", n: "Upside to fair value", f: "pct+", get: r => r.fv && r.fv.ok ? r.fv.up : null, rule: fix(-0.25, 0.2) },
    pe:    { g: "value", n: "Trailing P/E", f: "x", rule: rel("pe", 0.75, 1.4), why: "against its sector", w: 0 },
    pb:    { g: "value", n: "Price / book", f: "x", rule: (r, c) => isBank(r) ? rel("pb", 0.7, 1.5)(r, c) : null, w: r => isBank(r) ? 1 : 0, why: "scored for financials only" },
    ps:    { g: "value", n: "Price / sales", f: "x", rule: rel("ps", 0.6, 1.8), why: "against its sector", w: 0 },
    // growth
    rg:    { g: "growth", n: "Sales growth, latest quarter", s: "Sales, latest quarter", f: "pct+", rule: fix(0.01, 0.14) },
    rcagr: { g: "growth", n: "Sales growth, 3 years", s: "Sales, 3 years", f: "pct+", rule: fix(0.01, 0.12) },
    epsg1: { g: "growth", n: "EPS growth, past year", s: "EPS, past year", f: "pct+", rule: fix(0, 0.18) },
    geps:  { g: "growth", n: "EPS growth, next year", s: "EPS, next year", f: "pct+", rule: fix(0.01, 0.15) },
    rev90: { g: "growth", n: "EPS estimate, 90-day change", s: "EPS estimate, 90 days", f: "pct+", rule: fix(-0.05, 0.03) },
    // quality
    om:    { g: "quality", n: "Operating margin", f: "pct", rule: fix(0.06, 0.25) },
    roic:  { g: "quality", n: "Return on capital", f: "pct", rule: slow([0.06, 0.18], [0.035, 0.07]) },
    roe:   { g: "quality", n: "Return on equity", f: "pct", rule: fix(0.07, 0.17), w: r => isBank(r) ? 1 : 0.5 },
    fcfm:  { g: "quality", n: "Free cash flow margin", s: "FCF margin", f: "pct", rule: fix(0.04, 0.18), skip: r => isUtility(r) || isReit(r) },
    gm:    { g: "quality", n: "Gross margin", f: "pct", rule: rel("gm", 1.2, 0.7), why: "against its sector", w: 0 },
    // safety
    nde:   { g: "safety", n: "Net debt / EBITDA", f: "x", rule: slow([3.5, 1], [6.5, 4]) },
    icov:  { g: "safety", n: "Interest cover", f: "x", rule: slow([3, 10], [1.8, 4]) },
    cr:    { g: "safety", n: "Current ratio", f: "x", rule: fix(0.7, 1.5), w: 0.5, skip: isUtility },
    pay:   { g: "safety", n: "Dividend payout", s: "Payout", f: "pct", rule: fix(0.95, 0.55), skip: r => isReit(r) || isUtility(r) || !r.dy },
    // shareholders
    dy:    { g: "owners", n: "Dividend yield", f: "pct2", rule: null },
    shr:   { g: "owners", n: "Share count, 1 year", s: "Share count", f: "pct+", rule: fix(0.02, -0.015) },
    // EPS support
    floor: { g: "support", n: "Price against EPS support", s: "From EPS support", f: "pct+", get: r => has(r.floor) ? r.price / r.floor - 1 : null, rule: fix(0.5, 0.05) },
    led:   { g: "support", n: "EPS growth minus price gain", s: "EPS minus price gain", f: "pp", get: r => has(r.epsg1) && has(r.y1) ? clip(r.epsg1, -1, 2) - r.y1 : null, rule: fix(-0.25, 0.05) },
  };
  for (const k in M) M[k].id = k;
  const GROUPS = { value: ["Value", 30], growth: ["Growth", 20], quality: ["Quality", 25], safety: ["Safety", 15], support: ["EPS support", 10], owners: ["Shareholders", 0] };

  const RESTS_ON_EPS = new Set(["fpe", "pe", "vsown", "eve", "up", "floor"]);
  const get = (r, k) => { const m = M[k], v = m.get ? m.get(r) : r[k]; return has(v) ? v : null; };
  /* 0 (red) to 100 (green), or null when the number is missing or not meaningful for this kind of company */
  function points(r, k, c) {
    const m = M[k], v = get(r, k);
    if (v === null || !m.rule || (m.skip && m.skip(r))) return null;
    if ((k === "fpe" || k === "pe" || k === "eve") && v <= 0) return 0;
    const t = m.rule(r, c);
    if (!t) return null;
    const p = 100 * clip((v - t[0]) / (t[1] - t[0]), 0, 1);
    // a low P/E on unusually high earnings is not cheapness, so it can never be green
    return (r.flag === "peak" || r.flag === "new") && RESTS_ON_EPS.has(k) ? Math.min(p, 50) : p;
  }
  /* where a [bad, good] rule turns green and red on screen */
  const edges = ([bad, good]) => [bad + .66 * (good - bad), bad + .34 * (good - bad)];
  const colour = p => p === null ? "na" : p >= 66 ? "good" : p >= 34 ? "mid" : "bad";

  function trendScore(r) {
    if (!has(r.gap)) return null;
    let s = (r.up ? 25 : 0) + (r.vs50 > 0 ? 15 : 0) + (r.vs200 > 0 ? 15 : 0) + 0.25 * (r.rs ?? 50);
    s += has(r.gap5) ? (r.gap > r.gap5 ? 10 : 0) : 5;
    return Math.round(s + 10 * clip(1 + (r.off_hi ?? -0.25) / 0.25, 0, 1));
  }

  function sectorMedians(rows) {
    const by = {};
    for (const r of rows) (by[r.sector] = by[r.sector] || []).push(r);
    const out = {};
    for (const s in by) out[s] = Object.fromEntries(["fpe", "pe", "eve", "pb", "ps", "gm"].map(k => [k, median(by[s].map(r => r[k]).filter(v => v > 0 && v < 150))]).concat([["n", by[s].length]]));
    return out;
  }

  /* Adds fv, floor, groups, lt, trend, moodp, score to every row. Call again after a slider moves. */
  function apply(rows, meta, assume = {}) {
    const a = { ...DEFAULTS, ...assume, w: { ...DEFAULTS.w, ...(assume.w || {}) } };
    const c = { rf: meta.rf, assume: a, sector: sectorMedians(rows) };
    for (const r of rows) {
      r.floor = r.band && r.ntm > 0 ? r.band.lo * r.ntm : null;
      r.fv = fairValue(r, c);
      // why the fair value deserves less trust: hardly any profitable years, earnings far above their past, or a price
      // that looks so far ahead that next year's EPS says little
      r.flag = !(r.ntm > 0) ? null : r.fpe > 70 ? "early" : r.peak === 99 || (r.peak == null && r.bars < 1000) ? "new" : r.peak > 3 ? "peak" : null;
      r.pts = {}; r.grp = {};
      for (const k in M) r.pts[k] = points(r, k, c);
      let sum = 0, wsum = 0;
      for (const g in GROUPS) {
        let s = 0, w = 0;
        for (const k in M) if (M[k].g === g && r.pts[k] !== null) { const x = typeof M[k].w === "function" ? M[k].w(r) : M[k].w ?? 1; s += x * r.pts[k]; w += x; }
        r.grp[g] = w >= 1 ? Math.round(s / w) : null;
        if (r.grp[g] !== null && GROUPS[g][1]) { sum += GROUPS[g][1] * r.grp[g]; wsum += GROUPS[g][1]; }
      }
      r.lt = wsum >= 60 ? Math.round(sum / wsum) : null;
      const b = [["growth", 20], ["quality", 25], ["safety", 15]].filter(([k]) => r.grp[k] !== null);
      r.biz = b.length > 1 ? Math.round(b.reduce((x, [k, w]) => x + w * r.grp[k], 0) / b.reduce((x, [, w]) => x + w, 0)) : null;
      r.trend = trendScore(r);
      r.moodp = has(r.sent) ? Math.round(50 + r.sent / 2) : null;
      let t = 0, tw = 0;
      for (const [v, w] of [[r.lt, a.w.value], [r.trend, a.w.trend], [r.moodp, a.w.mood]]) if (has(v)) { t += v * w; tw += w; }
      r.score = tw > 0 && has(r.lt) && has(r.trend) ? Math.round(t / tw) : null;
    }
    return c;
  }
  return { M, GROUPS, DEFAULTS, has, clip, median, mean, get, points, edges, colour, dcf, discountRate, fairValue, apply, sectorMedians, isBank, isReit };
})();
if (typeof module !== "undefined") module.exports = Model;
