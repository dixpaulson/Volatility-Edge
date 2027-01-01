/* 50B+ dashboard. Data comes from data/stocks.json (one row per stock) and data/px/NN.json (history, loaded per stock). */
(() => {
  const { M, GROUPS, get, colour, has, median, clip } = Model, { esc, fmtDay } = Charts;
  const $ = (s, e = document) => e.querySelector(s), $$ = (s, e = document) => [...e.querySelectorAll(s)];
  const main = $("#main"), KEY = "fifty-b-1";

  /* ---------- what the viewer has set, remembered in this browser ---------- */
  const S = { stars: [], mode: "chan", scope: "outer", cols: "overview", preset: "all", sector: "", filters: [], sort: null, saved: [], look: 10, busy: 1e5,
    rate: 0, growth: 1, w: { value: 50, trend: 30, mood: 20 }, chart: "crosses", span: {} };
  try { Object.assign(S, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch { }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch { } };
  let D, R, SL = null, ON = new Map(), BY = {}, CTX, shown = 60, lastList = [], backTo = "screener";
  const files = {};
  const recalc = () => { CTX = Model.apply(R, D.meta, { rate: S.rate, growth: S.growth, w: S.w }); };

  /* ---------- number formats ---------- */
  const sg = (v, d) => { const s = Math.abs(v).toFixed(d); return (+s === 0 ? "" : v > 0 ? "+" : "−") + s; };
  const un = (v, d) => { const s = Math.abs(v).toFixed(d); return (v < 0 && +s !== 0 ? "−" : "") + s; };
  const comma = (v, d = 0) => v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  const money = v => !has(v) ? "–" : (v < 0 ? "−$" : "$") + (Math.abs(v) >= 1000 ? comma(Math.abs(v), Math.abs(v) < 10000 && v % 1 ? 0 : 0) : Math.abs(v).toFixed(2));
  const axis = v => "$" + (v >= 1000 ? comma(v) : v >= 10 ? comma(v, v % 1 ? 1 : 0) : v.toFixed(v < 1 ? 2 : 1));
  const bigMoney = v => !has(v) ? "–" : v >= 1e12 ? "$" + (v / 1e12).toFixed(2) + "T" : "$" + comma(v / 1e9) + "B";
  const FMT = { x: v => un(v, Math.abs(v) >= 100 ? 0 : 1) + "×", pct: v => un(v * 100, 1) + "%", pct2: v => un(v * 100, 2) + "%", "pct+": v => sg(v * 100, Math.abs(v) >= 1 ? 0 : 1) + "%", pp: v => sg(v * 100, 0) + " pts", z: v => sg(v, 2) + "σ", n: v => comma(v), sg0: v => sg(v, 0) };
  const f = (k, v) => has(v) ? FMT[k](v) : "–";
  const plural = (n, a, b = a + "s") => `${comma(n)} ${n === 1 ? a : b}`;
  const lineName = k => k === 0 ? (S.mode === "chan" ? "the trend line" : "the average") : (k > 0 ? "+" : "−") + Math.abs(k) + "σ";
  const ago = n => n === 0 ? "at the last close" : n === 1 ? "1 session ago" : n + " sessions ago";
  const iso = d => new Date(d + "T00:00Z").toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" });
  const isoShort = d => new Date(d + "T00:00Z").toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short" });
  const daysTo = d => d ? Math.round((new Date(d + "T00:00Z") - new Date(D.meta.asof + "T00:00Z")) / 864e5) : null;
  const href = t => "#s-" + t, name = r => esc(r.n);
  const pill = p => has(p) ? `<span class="pill ${colour(p)}">${p}</span>` : "–";
  const FLAG = { peak: "Next year's EPS is over three times its three-year average. The fair value only holds if that lasts.", new: "Few or no profitable years behind it, so the fair value rests on forecasts.", early: "The price looks many years ahead, so next year's EPS says little about its value." };
  const warn = r => r.flag ? ` <span class="warn" title="${esc(FLAG[r.flag])}">!</span>` : "";

  /* ---------- the 2,500-day reading in words ---------- */
  const L = r => r[S.mode] || null;
  function lineWords(r, recent = 5) {
    const l = L(r);
    if (!l) return r.bars < 1000 ? "Needs four years of history" : "–";
    if (l.cross && l.cross.ago <= recent) return `${l.cross.dir > 0 ? "Rose" : "Fell"} through ${lineName(l.cross.k)} ${ago(l.cross.ago)}`;
    if (l.closing) return `Closing in on ${lineName(l.next.k)}, ${f("pct+", l.next.pct)} away`;
    const lo = Math.floor(l.z), hi = lo + 1;
    return l.z >= 3 ? "Above +3σ" : l.z < -3 ? "Below −3σ" : `Between ${lineName(lo)} and ${lineName(hi)}`;
  }
  const zClass = z => !has(z) ? "na" : z <= -1.5 ? "good" : z >= (S.mode === "chan" ? 1.5 : 3) ? "bad" : "";
  function sigma(z) {
    if (!has(z)) return "";
    const X = v => 4 + 80 * (clip(v, -3.4, 3.4) + 3.4) / 6.8;
    return `<svg class="sig" viewBox="0 0 88 18" aria-hidden="true"><line x1="4" x2="84" y1="9" y2="9" stroke="var(--line)" stroke-width="2"/>${[-3, -2, -1, 0, 1, 2, 3].map(k => `<line x1="${X(k)}" x2="${X(k)}" y1="${k ? 6 : 3}" y2="${k ? 12 : 15}" stroke="var(--ink2)" stroke-opacity="${k ? .45 : .9}"/>`).join("")}<circle cx="${X(z).toFixed(1)}" cy="9" r="5" fill="var(--accent)" stroke="var(--panel)" stroke-width="1.5"/></svg>`;
  }
  const crossWords = r => !r.cross ? (has(r.gap) ? "No cross on record" : "Too new for a 200-day EMA") : `${r.cross.dir > 0 ? "Golden" : "Death"} cross ${r.cross.ago <= 60 ? ago(r.cross.ago) : "on " + iso(r.cross.date)}`;
  const etaWords = r => has(r.eta) ? (r.eta < 1.5 ? "next session" : `about ${Math.round(r.eta)} sessions`) : "–";
  /* what is left between the corrected forecast and the price of volatility once the bid-ask cost is paid */
  const volGap = r => { const v = r.vol; return !v || !has(v.fcc) || !has(v.buy) ? null : v.fcc > v.buy ? v.fcc - v.buy : v.fcc < v.sell ? v.fcc - v.sell : 0; };
  const volSide = r => { const g = volGap(r); return !has(g) ? null : g >= 3 && r.vol.fcc >= 1.1 * r.vol.buy ? 1 : g <= -3 && r.vol.fcc <= .9 * r.vol.sell ? -1 : 0; };
  const VOL = { cheap: ["Cheap", "good"], expensive: ["Expensive", "bad"], none: ["No edge", ""] };

  /* ---------- columns ---------- */
  const COL = {
    price: { n: "Price", t: "Last close and the day's change", v: r => r.d1, h: r => `${money(r.price)}<small class="${r.d1 >= 0 ? "good" : "bad"}">${f("pct+", r.d1)}</small>` },
    mcap: { n: "Market cap", t: "Market value", v: r => r.mcap, h: r => bigMoney(r.mcap) },
    score: { n: "Overall", t: "Long-term, trend and mood scores blended with your weights", v: r => r.score, h: r => pill(r.score) },
    lt: { n: "Long‑term", t: "Value 30%, quality 25%, growth 20%, safety 15%, EPS support 10%", v: r => r.lt, h: r => pill(r.lt) },
    trend: { n: "Trend", t: "EMA position, relative strength, distance from the 52-week high", v: r => r.trend, h: r => pill(r.trend) },
    moodp: { n: "Mood", t: "Analysts 45%, headlines 40%, short interest 15%. 50 is neutral.", v: r => r.moodp, h: r => pill(r.moodp) },
    ema: { n: "50 vs 200 EMA", t: "Gap between the 50-day and 200-day EMA", v: r => r.gap, h: r => has(r.gap) ? `${r.up ? "▲ Above" : "▼ Below"}<small>${f("pct+", r.gap)}</small>` : "–", c: r => has(r.gap) ? (r.up ? "good" : "bad") : "na" },
    cross: { n: "Last cross", t: "Most recent EMA 50/200 cross", v: r => r.cross ? -r.cross.ago : null, h: r => r.cross ? `${r.cross.dir > 0 ? "▲ Golden" : "▼ Death"}<small>${r.cross.ago <= 60 ? ago(r.cross.ago) : iso(r.cross.date)}</small>` : "–" },
    eta: { n: "Next cross", t: "Sessions until the EMAs cross if the price stays where it is", v: r => has(r.eta) ? -r.eta : null, h: r => has(r.eta) ? `${r.up ? "▼" : "▲"} ${r.eta < 1.5 ? "Next session" : "~" + Math.round(r.eta) + " sessions"}` : "–" },
    vs50: { n: "Price vs 50 EMA", v: r => r.vs50, h: r => f("pct+", r.vs50) },
    vs200: { n: "Price vs 200 EMA", v: r => r.vs200, h: r => f("pct+", r.vs200) },
    rs: { n: "Relative strength", t: "Rank within this list over 3, 6 and 12 months, 99 is strongest", v: r => r.rs, h: r => has(r.rs) ? r.rs : "–", c: r => has(r.rs) ? (r.rs >= 75 ? "good" : r.rs <= 25 ? "bad" : "") : "na" },
    rsi: { n: "RSI 14", v: r => r.rsi, h: r => has(r.rsi) ? r.rsi.toFixed(0) : "–" },
    w1: { n: "1 week", v: r => r.w1, h: r => f("pct+", r.w1) }, m1: { n: "1 month", v: r => r.m1, h: r => f("pct+", r.m1) }, m3: { n: "3 months", v: r => r.m3, h: r => f("pct+", r.m3) },
    y1: { n: "1 year", v: r => r.y1, h: r => f("pct+", r.y1) }, ytd: { n: "This year", v: r => r.ytd, h: r => f("pct+", r.ytd) }, off: { n: "From 52-week high", v: r => r.off_hi, h: r => f("pct+", r.off_hi) },
    z: { n: "2,500-day σ", t: "Distance from the middle line in standard deviations", v: r => L(r) && L(r).z, h: r => L(r) ? `${sigma(L(r).z)}<small>${f("z", L(r).z)}</small>` : "–", c: r => zClass(L(r) && L(r).z) },
    zw: { n: "Line status", t: "Crossed in the last 5 sessions, or within 0.25σ and moving toward a line", l: 1, v: r => { const l = L(r); return !l ? null : l.cross && l.cross.ago <= 5 ? 100 - l.cross.ago : l.closing ? 50 - l.next.dist : 0; }, h: r => esc(lineWords(r)) },
    zn: { n: "To next line", t: "Price move that would reach the line it is heading for", v: r => { const l = L(r); return l && l.next ? -Math.abs(l.next.pct) : null; }, h: r => { const l = L(r); return l && l.next ? `${f("pct+", l.next.pct)}<small>${esc(lineName(l.next.k))}</small>` : "–"; } },
    z5: { n: "5-session move", t: "Change in σ over five sessions", v: r => { const l = L(r); return l && has(l.z5) ? l.z - l.z5 : null; }, h: r => { const l = L(r); return l && has(l.z5) ? f("z", l.z - l.z5) : "–"; } },
    gro: { n: "10-year trend", t: "Yearly growth of the trend line", v: r => r.chan && r.chan.growth, h: r => r.chan ? f("pct+", r.chan.growth) + (r.chan.len < 2500 ? `<small>${(r.chan.len / 252).toFixed(1)} years only</small>` : "") : "–" },
    r2: { n: "Trend fit", t: "How closely the price has followed its trend line, 1 is perfect", v: r => r.chan && r.chan.r2, h: r => r.chan ? r.chan.r2.toFixed(2) : "–" },
    fv: { n: "Fair value", t: "Middle of up to four methods", v: r => r.fv.ok ? r.fv.v : null, h: r => r.fv.ok ? money(r.fv.v) + warn(r) : "–" },
    epsS: { n: "EPS support price", t: "Next year's EPS at the low end of its usual P/E", v: r => r.floor, h: r => money(r.floor) },
    news: { n: "Headline tone", t: "−100 to +100 from headlines of the last three weeks", v: r => r.news.tone, h: r => has(r.news.tone) ? `${sg(r.news.tone, 0)}<small>${plural(r.news.n, "headline")}</small>` : "–", c: r => !has(r.news.tone) ? "na" : r.news.tone >= 20 ? "good" : r.news.tone <= -10 ? "bad" : "" },
    an: { n: "Analysts", t: "−100 to +100 from ratings, targets and recent changes", v: r => r.an.score, h: r => has(r.an.score) ? `${sg(r.an.score, 0)}<small>${has(r.an.buy_share) ? Math.round(r.an.buy_share * 100) + "% buy" : ""}</small>` : "–", c: r => !has(r.an.score) ? "na" : r.an.score >= 40 ? "good" : r.an.score <= 0 ? "bad" : "" },
    tgt: { n: "Analyst target", t: "Average price target against the price", v: r => r.an.upside, h: r => has(r.an.upside) ? `${f("pct+", r.an.upside)}<small>${money(r.an.target)}</small>` : "–", c: r => !has(r.an.upside) ? "na" : r.an.upside >= .15 ? "good" : r.an.upside < 0 ? "bad" : "" },
    chg: { n: "Target changes", t: "Targets raised and cut in 60 days", v: r => r.an.raises - r.an.cuts, h: r => r.an.raises + r.an.cuts ? `${r.an.raises} up, ${r.an.cuts} down` : "–", c: r => r.an.raises > r.an.cuts + 1 ? "good" : r.an.cuts > r.an.raises + 1 ? "bad" : "" },
    short: { n: "Short interest", t: "Share of the float sold short, and its monthly change", v: r => r.short.pct, h: r => has(r.short.pct) ? `${f("pct", r.short.pct)}<small>${has(r.short.chg) ? f("pct+", r.short.chg) + " in a month" : ""}</small>` : "–", c: r => !has(r.short.pct) ? "na" : r.short.pct >= .05 ? "bad" : r.short.pct <= .015 ? "good" : "" },
    reddit: { n: "Reddit mentions", t: "Last 24 hours, and the day before", v: r => r.reddit && r.reddit.n, h: r => r.reddit ? `${r.reddit.n}<small>${r.reddit.prev} the day before</small>` : "–" },
    vsig: { n: "Volatility Edge", t: "Volatility Edge forecast against the options' implied volatility", v: r => r.vol && r.vol.edge, h: r => r.vol ? `${VOL[r.vol.sig] ? VOL[r.vol.sig][0] : "–"}<small>${sg(r.vol.edge, 1)} pts</small>` : "–", c: r => r.vol && VOL[r.vol.sig] ? VOL[r.vol.sig][1] : "na" },
    iv: { n: "Implied volatility", v: r => r.vol && r.vol.iv, h: r => r.vol ? r.vol.iv.toFixed(1) + "%" : "–" }, fc: { n: "Forecast", v: r => r.vol && r.vol.fc, h: r => r.vol ? r.vol.fc.toFixed(1) + "%" : "–" },
    fcc: { n: "Corrected forecast", t: "The forecast without its habit of running high for volatile stocks, for the trading days left", v: r => r.vol && r.vol.fcc, h: r => r.vol && has(r.vol.fcc) ? r.vol.fcc.toFixed(1) + "%" : "–" },
    gapc: { n: "Gap after costs", t: "Corrected forecast against implied volatility once the bid-ask cost is paid. Plus means options still look cheap, minus still expensive", v: r => volGap(r), h: r => { const g = volGap(r); return !has(g) ? "–" : g === 0 ? "None" : sg(g, 1) + " pts"; }, c: r => { const s = volSide(r); return s === null ? "na" : s > 0 ? "good" : s < 0 ? "bad" : ""; } },
    ivp: { n: "IV vs past year", t: "Share of the past year's days with lower 20-day volatility than today's IV", v: r => r.vol && r.vol.ivp, h: r => r.vol && has(r.vol.ivp) ? Math.round(r.vol.ivp) + "%" : "–" },
    hv: { n: "20-day volatility", v: r => r.hv20, h: r => has(r.hv20) ? r.hv20.toFixed(0) + "%" : "–" },
    exp: { n: "Expiry checked", v: r => r.vol && -r.vol.dte, h: r => r.vol ? `${isoShort(r.vol.exp)}<small>read ${isoShort(r.vol.date)}</small>` : "–" },
    earn: { n: "Next earnings", v: r => has(daysTo(r.earn)) ? -daysTo(r.earn) : null, h: r => r.earn ? `${isoShort(r.earn)}<small>in ${plural(daysTo(r.earn), "day")}${r.earn_est ? ", estimated" : ""}</small>` : "–" },
  };
  for (const k in M) COL[k] = { n: M[k].s || M[k].n, t: M[k].n + (M[k].why ? ", judged " + M[k].why : ""), v: r => get(r, k), h: r => { const v = get(r, k); return has(v) ? f(M[k].f, v) + (k === "up" ? warn(r) : "") : "–"; }, c: r => get(r, k) === null ? "na" : r.pts[k] === null ? "" : colour(r.pts[k]) };
  const SETS = {
    overview: ["Overview", ["price", "score", "ema", "cross", "z", "up", "floor", "moodp", "lt", "trend", "vsig", "mcap"]],
    trend: ["Trend", ["price", "trend", "ema", "cross", "eta", "vs50", "vs200", "rs", "rsi", "w1", "m1", "m3", "y1", "off"]],
    lines: ["2,500-day", ["price", "z", "zw", "zn", "z5", "gro", "r2", "y1"]],
    value: ["Value", ["price", "fv", "up", "fpe", "vsown", "eve", "fcfy", "pb", "epsS", "floor", "dy", "lt"]],
    business: ["Business", ["lt", "rg", "rcagr", "epsg1", "geps", "rev90", "om", "roic", "roe", "fcfm", "nde", "icov", "shr"]],
    mood: ["Mood", ["price", "moodp", "news", "an", "tgt", "chg", "short", "reddit"]],
    options: ["Options", ["price", "vsig", "iv", "fc", "fcc", "gapc", "ivp", "hv", "exp", "earn"]],
  };

  /* ---------- ready-made screens ---------- */
  const crossedOuter = r => { const l = L(r); return !!(l && l.cross && l.cross.ago <= 5 && Math.abs(l.cross.k) >= 2); };
  const nearOuter = r => { const l = L(r); return !!(l && l.closing && Math.abs(l.next.k) >= 2 && !crossedOuter(r)); };
  const near = r => has(r.floor) && r.price / r.floor - 1 <= .05;
  const PRE = {
    all: ["All stocks", () => true, "overview", ["mcap", -1]],
    short: ["On the Shortlist", r => ON.has(r.t), "overview", ["lt", -1]],
    golden: ["Golden cross, 20 sessions", r => r.cross && r.cross.dir > 0 && r.cross.ago <= 20, "trend", ["cross", -1]],
    death: ["Death cross, 20 sessions", r => r.cross && r.cross.dir < 0 && r.cross.ago <= 20, "trend", ["cross", -1]],
    soon: ["On course to cross", r => has(r.eta) && r.eta <= 20, "trend", ["eta", -1]],
    outer: ["At a ±2σ or ±3σ line", r => crossedOuter(r) || nearOuter(r), "lines", ["zw", -1]],
    linex: ["Crossed any 2,500-day line", r => L(r) && L(r).cross && L(r).cross.ago <= 5, "lines", ["zw", -1]],
    linen: ["Closing in on any line", r => L(r) && L(r).closing && !(L(r).cross && L(r).cross.ago <= 5), "lines", ["zn", -1]],
    low: ["Below −2σ", r => L(r) && L(r).z <= -2, "lines", ["z", 1]],
    high: ["Above +2σ", r => L(r) && L(r).z >= 2, "lines", ["z", -1]],
    quality: ["Good business, below fair value", r => r.biz >= 70 && r.fv.ok && r.fv.up >= .15 && !r.flag, "value", ["up", -1]],
    dip: ["Good business, low in its channel", r => r.biz >= 70 && r.chan && r.chan.z <= -1.5, "lines", ["z", 1]],
    both: ["Uptrend and below fair value", r => r.up && r.fv.ok && r.fv.up >= .1 && !r.flag, "value", ["up", -1]],
    eps: ["At EPS support", r => near(r) && !r.flag && r.rev90 >= 0, "value", ["floor", 1]],
    rising: ["EPS estimates rising", r => r.rev90 >= .03 && r.revup > r.revdn, "business", ["rev90", -1]],
    strong: ["Long-term score 75+", r => r.lt >= 75, "business", ["lt", -1]],
    moodup: ["Best mood", r => r.sent >= 35, "mood", ["moodp", -1]],
    mooddn: ["Worst mood", r => has(r.sent) && r.sent <= 0, "mood", ["moodp", 1]],
    cheap: ["Cheap options", r => r.vol && r.vol.sig === "cheap", "options", ["vsig", -1]],
    dear: ["Expensive options", r => r.vol && r.vol.sig === "expensive", "options", ["vsig", 1]],
    soonE: ["Reports within 14 days", r => { const d = daysTo(r.earn); return has(d) && d >= 0 && d <= 14; }, "options", ["earn", -1]],
    stars: ["★ Starred", r => S.stars.includes(r.t), null, null],
  };
  /* anything numeric can be a filter. [label, value in display units, unit] */
  const P100 = g => r => { const v = g(r); return has(v) ? v * 100 : null; };
  const FIELD = {
    Scores: { score: ["Overall score", r => r.score], lt: ["Long-term score", r => r.lt], trend: ["Trend score", r => r.trend], moodp: ["Mood score", r => r.moodp], biz: ["Business score", r => r.biz] },
    "EMA 50/200": { ago: ["Sessions since last cross", r => r.cross ? r.cross.ago : null], eta: ["Sessions to next cross", r => r.eta], gap: ["Gap between EMAs", P100(r => r.gap), "%"], vs50: ["Price vs 50 EMA", P100(r => r.vs50), "%"], vs200: ["Price vs 200 EMA", P100(r => r.vs200), "%"] },
    "2,500-day lines": { z: ["Distance from the middle", r => L(r) && L(r).z, "σ"], zn: ["Distance to the next line", r => { const l = L(r); return l && l.next ? Math.abs(l.next.pct) * 100 : null; }, "%"], gro: ["10-year trend growth", P100(r => r.chan && r.chan.growth), "%"] },
    Momentum: { d1: ["1-day change", P100(r => r.d1), "%"], w1: ["1-week change", P100(r => r.w1), "%"], m1: ["1-month change", P100(r => r.m1), "%"], m3: ["3-month change", P100(r => r.m3), "%"], y1: ["1-year change", P100(r => r.y1), "%"], rs: ["Relative strength", r => r.rs], rsi: ["RSI 14", r => r.rsi], off: ["From 52-week high", P100(r => r.off_hi), "%"] },
    Fundamentals: Object.fromEntries(Object.keys(M).map(k => [k, [M[k].n, M[k].f === "x" ? r => get(r, k) : P100(r => get(r, k)), M[k].f === "x" ? "×" : M[k].f === "pp" ? "pts" : "%"]])),
    Mood: { tone: ["Headline tone", r => r.news.tone], ans: ["Analyst score", r => r.an.score], buy: ["Analysts saying buy", P100(r => r.an.buy_share), "%"], tgt: ["Analyst target upside", P100(r => r.an.upside), "%"], sh: ["Short interest", P100(r => r.short.pct), "%"], rd: ["Reddit mentions", r => r.reddit ? r.reddit.n : null] },
    "Options and size": { iv: ["Implied volatility", r => r.vol ? r.vol.iv : null, "%"], edge: ["Volatility Edge", r => r.vol ? r.vol.edge : null, "pts"], gapc: ["Gap after costs", volGap, "pts"], hv: ["20-day volatility", r => r.hv20, "%"], de: ["Days to earnings", r => daysTo(r.earn)], beta: ["Beta", r => r.beta], mc: ["Market cap", r => r.mcap / 1e9, "$B"] },
  };
  const fieldOf = id => { for (const g in FIELD) if (FIELD[g][id]) return FIELD[g][id]; return null; };
  const filterWords = x => { const d = fieldOf(x.k); return d ? `${d[0]} ${x.op === "min" ? "≥" : "≤"} ${un(x.v, x.v % 1 ? 1 : 0)}${d[2] ? (d[2] === "%" || d[2] === "σ" || d[2] === "×" ? "" : " ") + d[2] : ""}` : x.k; };
  const passes = r => S.filters.every(x => { const d = fieldOf(x.k), v = d ? d[1](r) : null; return has(v) && (x.op === "min" ? v >= x.v : v <= x.v); });

  /* ---------- tables ---------- */
  function sortRows(rows, [k, dir]) {
    const c = COL[k] || COL.mcap;
    return [...rows].sort((a, b) => { const x = c.v(a), y = c.v(b); return (has(y) - has(x)) || (dir * (x - y)) || (b.mcap - a.mcap); });
  }
  function tableHTML(rows, cols, sort, { sortable = true, limit = 1e9 } = {}) {
    const th = k => { const c = COL[k], on = sort && sort[0] === k; return `<th scope="col" class="${c.l ? "l" : ""}"${on ? ` aria-sort="${sort[1] < 0 ? "descending" : "ascending"}"` : ""} title="${esc(c.t || "")}">${sortable ? `<button data-sort="${k}">${esc(c.n)}</button>` : esc(c.n)}</th>`; };
    return `<div class="scroll"><table><thead><tr><th scope="col" class="name">Stock</th>${cols.map(th).join("")}</tr></thead><tbody>${rows.slice(0, limit).map(r =>
      `<tr><td class="name"><button class="star" data-star="${esc(r.t)}" aria-pressed="${S.stars.includes(r.t)}" aria-label="Star ${esc(r.t)}">${S.stars.includes(r.t) ? "★" : "☆"}</button><a href="${href(esc(r.t))}"><b>${esc(r.t)}</b><i>${name(r)}</i></a></td>${cols.map(k => { const c = COL[k], cl = [c.l ? "l" : "", c.c ? c.c(r) : ""].join(" ").trim(); return `<td${cl ? ` class="${cl}"` : ""}>${c.h(r)}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  const KEYLINE = `<div class="keyline"><span><i class="sw" style="background:var(--good-bg)"></i>Favours the stock</span><span><i class="sw" style="background:var(--bad-bg)"></i>Counts against it</span><span><b class="warn">!</b> Fair value rests on unusual earnings</span></div>`;

  const fill = e => e && e.style.setProperty("--p", 100 * (e.value - e.min) / (e.max - e.min) + "%");
  document.addEventListener("input", e => { if (e.target.type === "range") fill(e.target); });
  /* ---------- small building blocks ---------- */
  const list = (rows, line, val, none = "Nothing today.") => rows.length ? `<ul class="rows">${rows.map(r => `<li><a href="${href(esc(r.t))}"><span><b>${esc(r.t)}</b> <span class="sub small">${name(r)}</span><i>${line(r)}</i></span><span class="v">${val(r)}</span></a></li>`).join("")}</ul>` : `<p class="none">${none}</p>`;
  const panel = (id, title, sub, body, pre) => `<section class="panel" id="${id}"><h3>${title}</h3><p class="sub">${sub}</p>${body}${pre ? `<a class="more" href="#screener" data-pre="${pre}">Open in the screener</a>` : ""}</section>`;
  const seg = (id, opts, cur, label) => `<div class="seg" id="${id}" role="group" aria-label="${esc(label)}">${opts.map(([v, t]) => `<button data-v="${v}" aria-pressed="${String(v) === String(cur)}">${esc(t)}</button>`).join("")}</div>`;
  const onSeg = (id, fn) => { const e = $("#" + id); if (e) e.onclick = ev => { const b = ev.target.closest("button"); if (b) fn(b.dataset.v); }; };
  const copyList = async (b, tickers, box) => {
    const t = tickers.join(",");
    try { await navigator.clipboard.writeText(t); b.textContent = `Copied ${tickers.length} tickers`; }
    catch { box.innerHTML = `<div class="build"><label for="cp-t" style="flex-basis:100%">Copy this list, then paste it into a TradingView watchlist</label><textarea id="cp-t" rows="3" style="width:100%;border-radius:10px;padding:10px;font:inherit" readonly>${esc(t)}</textarea></div>`; $("#cp-t").select(); }
    setTimeout(() => { b.textContent = "Copy for TradingView"; }, 2500);
  };
  const modeSeg = id => seg(id, [["chan", "Trend channel"], ["flat", "Flat average"]], S.mode, "How the 2,500-day lines are drawn");

  /* ---------- Today ---------- */
  function today() {
    const wk = R.filter(r => r.cross && r.cross.ago <= 4), up = wk.filter(r => r.cross.dir > 0).length, dn = wk.length - up;
    const b = D.meta.breadth, now = b[b.length - 1], mo = b[b.length - 5], p = x => Math.round(100 * x[1] / x[2]);
    const soon = R.filter(PRE.soon[1]), rec = sortRows(R.filter(r => r.cross && r.cross.ago <= 9), ["cross", -1]);
    const outer = R.filter(PRE.outer[1]).sort((x, y) => Math.abs(L(y).z) - Math.abs(L(x).z));
    const mood = R.filter(r => has(r.sent)).sort((x, y) => y.sent - x.sent), rep = sortRows(R.filter(r => daysTo(r.earn) >= 0 && r.earn), ["earn", -1]);
    const vol = R.filter(r => r.vol && r.vol.sig !== "none" && r.vol.robust).sort((x, y) => Math.abs(y.vol.edge) - Math.abs(x.vol.edge)), red = R.filter(r => r.reddit).sort((x, y) => y.reddit.n - x.reddit.n);
    main.innerHTML = `<section class="band"><div class="wrap hero"><div>
      <h1>${wk.length ? `${plural(wk.length, "stock")} crossed in the last five sessions: ${up} up, ${dn} down` : "No EMA crosses in the last five sessions"}</h1>
      <p>${p(now)}% of the list is in an uptrend, with the 50-day EMA above the 200-day. A month ago it was ${p(mo)}%.</p>
      <div class="figs num"><a href="#crosses"><b>${rec.length}</b><span>crossed in 10 sessions</span></a><a href="#screener" data-pre="soon"><b>${soon.length}</b><span>on course to cross</span></a><a href="#screener" data-pre="outer"><b>${outer.length}</b><span>at a ±2σ or ±3σ line</span></a>${SL ? `<a href="#shortlist"><b>${ON.size}</b><span>on the Shortlist</span></a>` : ""}</div></div>
      <div><div id="breadth"></div></div></div></section>
      <section class="sec wrap"><div class="grid">
      ${panel("p-cross", "Fresh crosses", "EMA 50/200, last 10 sessions", list(rec.slice(0, 6), r => crossWords(r), r => `<span class="${r.cross.dir > 0 ? "good" : "bad"}">${r.cross.dir > 0 ? "▲" : "▼"}</span> ${f("pct+", r.cross.since)}<i>since</i>`), rec.length ? (up >= dn ? "golden" : "death") : null)}
      ${panel("p-soon", "On course to cross", "If the price stays where it is", list(sortRows(soon, ["eta", -1]).slice(0, 6), r => r.up ? "Heading for a death cross" : "Heading for a golden cross", r => `${etaWords(r)}<i>gap ${f("pct+", r.gap)}</i>`), "soon")}
      ${panel("p-lines", "At an outer 2,500-day line", S.mode === "chan" ? "±2σ and ±3σ of the trend channel" : "±2σ and ±3σ of the flat average", list(outer.slice(0, 6), r => esc(lineWords(r)), r => `${f("z", L(r).z)}`), "outer")}
      ${panel("p-value", "Good businesses below fair value", "Growth, quality and safety score 70 or more", list(sortRows(R.filter(PRE.quality[1]), ["up", -1]).slice(0, 6), r => `Fair value ${money(r.fv.v)}, price ${money(r.price)}`, r => `<span class="good">${f("pct+", r.fv.up)}</span><i>business ${r.biz}</i>`), "quality")}
      ${panel("p-eps", "At EPS support", "At the low end of its usual P/E, estimates steady or rising", list(sortRows(R.filter(PRE.eps[1]), ["lt", -1]).slice(0, 6), r => `Support ${money(r.floor)}, price ${money(r.price)}`, r => `${f("pct", Math.abs(r.price / r.floor - 1))}<i>${r.price < r.floor ? "below" : "above"} support</i>`), "eps")}
      ${panel("p-mood", "Best and worst mood", "Analysts, headlines and short interest", list([...mood.slice(0, 3), ...mood.slice(-3)], r => `Headlines ${has(r.news.tone) ? sg(r.news.tone, 0) : "–"}, analysts ${has(r.an.score) ? sg(r.an.score, 0) : "–"}`, r => pill(r.moodp)), "moodup")}
      ${panel("p-vol", "Options out of line", `Volatility Edge forecast against implied volatility${vol.length ? ", last read " + isoShort(vol.map(r => r.vol.date).sort().pop()) : ""}`, list(vol.slice(0, 6), r => `IV ${r.vol.iv.toFixed(0)}%, forecast ${r.vol.fc.toFixed(0)}%${has(r.vol.fcc) ? `, corrected ${r.vol.fcc.toFixed(0)}%` : ""}`, r => `${VOL[r.vol.sig][0]}<i>${sg(r.vol.edge, 1)} pts</i>`, "No readings in the last 10 days."), "cheap")}
      ${panel("p-earn", "Next to report", "Earnings dates", list(rep.slice(0, 6), r => r.earn_est ? "Date is an estimate" : "Date confirmed", r => `${isoShort(r.earn)}<i>in ${plural(daysTo(r.earn), "day")}</i>`), rep.length && daysTo(rep[0].earn) <= 14 ? "soonE" : null)}
      ${red.length ? panel("p-reddit", "Talked about on Reddit", "Mentions in 24 hours. This measures attention, not approval.", list(red.slice(0, 6), r => `${r.reddit.prev} the day before`, r => `${r.reddit.n}`), null) : ""}
      </div></section>`;
    Charts.breadth($("#breadth"), b);
  }

  /* ---------- Shortlist ---------- */
  const LIST = { long: "Long-term", swing: "Swing", cheap: "Cheap options", dear: "Expensive options" };
  let allPicks = false;
  function shortlist() {
    if (!SL) { main.innerHTML = `<section class="band slim"><div class="wrap"><h1>The Shortlist did not load</h1><p>Reload the page to try again.</p></div></section>`; return; }
    const q = SL.lists, opts = q.cheap.length + q.dear.length, rec = SL.record, H = [20, 60, 120, 250];
    lastList = [...new Set([...q.long, ...q.swing, ...q.cheap, ...q.dear].map(c => c.t))];
    const say = (cls, mark, title, lines) => `<div class="say"><i class="${cls}" aria-hidden="true">${mark}</i><b>${title}</b><p>${lines.map(esc).join(" ")}</p></div>`;
    const card = c => `<article class="panel pick"><h3><a href="${href(esc(c.t))}"><b>${esc(c.t)}</b>${c.n === c.t ? "" : ` <span>${esc(c.n)}</span>`}</a>${c.fresh ? `<span class="pill new">New</span>` : ""}</h3>
      <dl class="mini num">${c.stats.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>${say("good", "✓", "For", c.why)}${say("bad", "✕", "Against", c.but)}
      <p class="small sub">On the list since ${isoShort(c.since)}.${c.earn ? ` Next earnings ${isoShort(c.earn)}${c.est ? ", estimated" : ""}.` : ""}</p></article>`;
    const cards = (list, none) => list.length ? `<div class="cards">${list.map(card).join("")}</div>` : `<div class="note">${none}</div>`;
    const pts = v => sg(v * 100, 1) + " pts", tone = v => !has(v) ? "" : v > 0 ? "good" : v < 0 ? "bad" : "";
    const cell = h => h ? `<td>${pts(h.lead)}<small>${h.ahead} of ${h.n} ahead</small></td>` : `<td class="na">–</td>`;
    const anyDone = H.some(h => rec.long.h[h] || rec.swing.h[h]), oldest = SL.picks.length ? Math.max(...SL.picks.map(p => p.day)) : 0;
    const waiting = !SL.picks.length ? "No picks yet." : anyDone || oldest >= 20 ? "" : oldest > 0 ? `No results yet. The first picks are on session ${oldest} of 20.` : "No results yet. The first picks count as bought at the next close, and results start 20 sessions later.";
    main.innerHTML = `<section class="band"><div class="wrap"><h1>${ON.size ? `${plural(ON.size, "stock passes", "stocks pass")} the Shortlist rules` : "Nothing passes the Shortlist rules today"}</h1>
      <p>Three lists made by fixed rules at the closing prices of ${iso(SL.asof)}, each with the case against it. They're ideas to research, not advice.</p>
      <div class="figs num">${[["long", q.long.length, "long-term"], ["swing", q.swing.length, "swing trades"], ["options", opts, "options"], ["record", SL.picks.length + SL.options.length, "picks on record"]].map(([k, n, w]) => `<a href="#shortlist" data-to="sl-${k}"><b>${n}</b><span>${w}</span></a>`).join("")}</div></div></section>
      <section class="sec wrap anchor" id="sl-long"><div class="head"><div><h2>Long-term</h2><p>Long-term score of 75 or more, at least 10% below fair value with three of four methods agreeing, cheaper than its own usual P/E, EPS estimates holding or rising, and a price above its 50-day EMA.</p></div></div>
        <p class="small sub">This rule is untested, because old analyst estimates aren't available. The record below is its test.</p>${cards(q.long, "No stock passes every test today.")}</section>
      <section class="sec wrap anchor" id="sl-swing"><div class="head"><div><h2>Swing trades</h2><p>Relative strength of 90 or more in an uptrend, a long-term score of 70 or more, and EPS estimates holding or rising.</p></div></div>
        <p class="small sub">Since 2002, stocks this strong beat the average stock here by 5.6 points over 120 sessions. Expect less: companies that failed aren't on this list, and two real momentum funds led the S&amp;P 500 by only 0.7 and 2.2 points. About half the picks were ahead, so a few big winners did most of the work.</p>${cards(q.swing, "No stock passes every test today.")}</section>
      <section class="sec wrap anchor" id="sl-options"><div class="head"><div><h2>Options</h2><p>Still at least 10% and 3 points out of line with the corrected forecast after the bid-ask cost. Up to five on each side, all expiring before the next earnings report.</p></div></div>
        <p class="small sub">The corrected forecast hasn't been tested against real options yet. Cheap options favour buying and expensive ones favour selling, but a seller can lose far more than the premium unless a spread caps the loss.</p>
        ${!SL.readings ? `<div class="note">No option prices from market hours at this close. The list fills in after the next weekday screen.</div>` : !opts ? `<div class="note">None of today's ${SL.readings} readings is far enough out of line.</div>` : `${q.cheap.length ? `<h3 style="margin-bottom:12px">Cheap</h3>${cards(q.cheap)}` : ""}${q.dear.length ? `<h3 style="margin:${q.cheap.length ? 24 : 0}px 0 12px">Expensive</h3>${cards(q.dear)}` : ""}`}</section>
      <section class="sec wrap anchor" id="sl-record"><div class="head"><div><h2>The record</h2><p>Every pick is logged the day it first appears and counts as bought at the next close. It's then compared with the average stock that was on the list that day.</p></div></div>
        ${waiting ? `<div class="note">${waiting}</div>` : ""}
        <h3 style="margin-bottom:12px">Lead over the average stock</h3><div class="scroll"><table><thead><tr><th scope="col" class="name">List</th><th scope="col">Picks</th>${H.map(h => `<th scope="col">${h} sessions</th>`).join("")}</tr></thead><tbody>${["long", "swing"].map(k => `<tr><td class="name"><b>${LIST[k]}</b></td><td>${rec[k].n}</td>${H.map(h => cell(rec[k].h[h])).join("")}</tr>`).join("")}</tbody></table></div>
        ${SL.options.length ? `<h3 style="margin:26px 0 12px">Volatility that followed, against the price paid</h3><div class="scroll"><table><thead><tr><th scope="col" class="name">Side</th><th scope="col">Picks</th><th scope="col">Expired</th><th scope="col">Right</th><th scope="col">Average gain</th></tr></thead><tbody>${[["cheap", "Cheap"], ["dear", "Expensive"]].map(([k, w]) => `<tr><td class="name"><b>${w}</b></td><td>${rec[k].n}</td><td>${rec[k].done}</td><td>${rec[k].done ? `${rec[k].right} of ${rec[k].done}` : "–"}</td><td>${has(rec[k].gain) ? sg(rec[k].gain, 1) + " pts" : "–"}</td></tr>`).join("")}</tbody></table></div>` : ""}
        <h3 style="margin:26px 0 12px">Every pick</h3><div id="sl-all"></div></section>`;
    const draw = () => {
      const P = SL.picks, n = allPicks ? P.length : 30, link = p => `<td class="name"><a href="${href(esc(p.t))}"><b>${esc(p.t)}</b><i>${esc(p.n)}</i></a></td>`;
      const lead = p => has(p.last) && has(p.last_avg) ? p.last - p.last_avg : null;
      const stocks = P.length ? `<div class="scroll"><table><thead><tr><th scope="col" class="name">Stock</th>${["List", "Lead", "So far", "Average stock", "Picked", "Bought at", "Sessions", "Now"].map(x => `<th scope="col">${x}</th>`).join("")}</tr></thead><tbody>${P.slice(0, n).map(p => `<tr>${link(p)}<td>${LIST[p.list]}</td><td class="${tone(lead(p)) || "na"}">${has(lead(p)) ? pts(lead(p)) : "–"}</td><td>${f("pct+", p.last)}</td><td>${f("pct+", p.last_avg)}</td><td>${isoShort(p.signal)}</td><td>${has(p.price) ? `${money(p.price)}<small>${isoShort(p.entry)}</small>` : "Next close"}</td><td>${p.entry ? p.day : "–"}</td><td>${p.on ? "On the list" : "Left"}</td></tr>`).join("")}</tbody></table></div>${P.length > n ? `<p style="margin-top:14px"><button class="btn" id="sl-more">Show all ${P.length}</button></p>` : ""}` : `<p class="none">None yet.</p>`;
      const O = SL.options, options = O.length ? `<div class="scroll" style="margin-top:14px"><table><thead><tr><th scope="col" class="name">Option pick</th>${["Side", "Picked", "Expiry", "Volatility paid", "Corrected forecast", "What followed", "Gain"].map(x => `<th scope="col">${x}</th>`).join("")}</tr></thead><tbody>${O.slice(0, n).map(p => `<tr>${link(p)}<td>${p.side === "cheap" ? "Cheap" : "Expensive"}</td><td>${isoShort(p.signal)}</td><td>${isoShort(p.expiry)}</td><td>${p.paid.toFixed(1)}%</td><td>${p.corrected.toFixed(1)}%</td><td>${has(p.realised) ? p.realised.toFixed(1) + "%" : "–"}</td><td class="${tone(p.gain) || "na"}">${has(p.gain) ? sg(p.gain, 1) + " pts" : "–"}</td></tr>`).join("")}</tbody></table></div>` : "";
      $("#sl-all").innerHTML = stocks + options + `<p class="small sub" style="margin-top:12px">Price changes, without dividends or trading costs. A result is fixed once its sessions are up. <a href="#method">How it works</a> · <a href="#screener" data-pre="short">Open the Shortlist in the screener</a></p>`;
      const m = $("#sl-more"); if (m) m.onclick = () => { allPicks = true; draw(); };
    };
    draw();
    $$("[data-to]").forEach(a => { a.onclick = e => { e.preventDefault(); $("#" + a.dataset.to).scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" }); }; });
  }

  /* ---------- Put spreads ---------- */
  /* The list is made during market hours and the site is rebuilt in the evening, so the newest copy is read from the repository. */
  const SPREADS = ["data/spreads.json", "https://raw.githubusercontent.com/dixpaulson/Volatility-Edge/main/data/spreads/latest.json"];
  let SP, asked = null, extra = null, allRows = false;
  const kindOf = {};
  const loadSpreads = () => asked ||= Promise.all(SPREADS.map(u => fetch(u, { signal: AbortSignal.timeout(6000) }).then(r => r.ok ? r.json() : null).catch(() => null)))
    .then(a => { SP = a.filter(x => x && x.rows && x.meta).sort((x, y) => Date.parse(y.meta.at) - Date.parse(x.meta.at))[0] || null; });
  const STAGE = { 2: ["Near support", "good"], 1: ["Getting close", ""], 0: ["Wait", ""], "-1": ["Below support", "bad"] };
  const KIND = { best: "Best fit", half: "Half the risk", safer: "Safer" };
  const WHY = { thin: "too thinly traded", "no quotes": "no quotes", "none fits": "none fits the limits" };
  const cash = v => (v < 0 ? "−$" : "$") + comma(Math.abs(Math.round(v))), gain = v => `<span class="${v > 0 ? "good" : v < 0 ? "bad" : ""}">${v > 0 ? "+" : ""}${cash(v)}</span>`;
  const strike = k => "$" + (k % 1 ? comma(k, 2).replace(/0$/, "") : comma(k)), pc = v => Math.round(100 * v) + "%";
  const whyNot = r => r.why === "earnings" ? `reports ${isoShort(r.earn)}` : WHY[r.why] || "none today";
  const signs = r => [[r.stage === 2, "not near support"], [r.w1 > 0, "no bounce yet"], [r.iv_up, "IV not raised"]];

  function spreads() {
    if (SP === undefined) {
      main.innerHTML = `<section class="band"><div class="wrap"><h1>Put spreads</h1><p>Loading the latest option prices.</p></div></section>`;
      loadSpreads().then(() => { if (location.hash === "#spreads") spreads(); });
      return;
    }
    if (!SP) { asked = null; SP = undefined; main.innerHTML = `<section class="band"><div class="wrap"><h1>The spread list did not load</h1><p>Check your connection and open this page again.</p></div></section>`; return; }
    Charts.clear();
    const m = SP.meta, busy = m.option_volume.includes(S.busy) ? S.busy : m.option_volume[0], rows = SP.rows.filter(r => r.ov >= busy), [day, clock] = m.at.split("T"), hh = +clock.slice(0, 2);
    const near = rows.filter(r => r.stage === 2), close = rows.filter(r => r.stage === 1), first = rows.filter(r => r.sp.length).slice(0, m.shown), before = first.length ? rows.slice(0, rows.indexOf(first[first.length - 1])).filter(r => !r.sp.length) : [];
    const age = (Date.now() - Date.parse(m.at)) / 864e5, gone = Object.keys(m.missing || {}).filter(t => m.missing[t] >= busy);
    if (extra && (!rows.some(r => r.t === extra) || first.some(r => r.t === extra))) extra = null;
    lastList = rows.map(r => r.t).filter(t => BY[t]);
    main.innerHTML = `<section class="band"><div class="wrap"><h1>${near.length ? `${plural(near.length, "stock is", "stocks are")} near support` : "No stock is near support"}</h1>
      <p>Stocks that pass step 1 of the put spread checklist, closest to an entry first. ${m.live ? `Option prices from ${hh > 12 ? hh - 12 : hh}:${clock.slice(3, 5)} ${hh < 12 ? "am" : "pm"} ET on ${iso(day)}.` : `Option prices from the close on ${iso(day)}, when quotes are wide.`}</p>
      <div class="figs num">${[["list", rows.length, "pass step 1"], ["five", near.length, "near support"], ["list", close.length, "getting close"]].map(([k, n, w]) => `<a href="#spreads" data-to="ps-${k}"><b>${n}</b><span>${w}</span></a>`).join("")}</div></div></section>
      <section class="sec wrap anchor" id="ps-list"><div class="head"><div><h2>The list</h2><p>Worth ${bigMoney(m.min_market_cap)} or more, implied volatility of ${m.iv[0]}% to ${m.iv[1]}%, and a rising ${m.weeks}-week average. Tap a stock for its spreads.</p></div>
        <div>${seg("busy", m.option_volume.map(v => [v, comma(v) + "+"]), busy, "Option contracts traded a day")}<p class="small" style="margin-top:4px">option contracts a day</p></div></div>
        ${age > 4.5 ? `<div class="note">These prices are ${Math.floor(age)} days old, so the daily run has missed some sessions.</div>` : ""}${gone.length ? `<div class="note">Yahoo gave no usable answer for ${esc(gone.join(", "))}, so ${gone.length === 1 ? "it is" : "they are"} missing today.</div>` : ""}<div id="ps-table"></div><p style="margin-top:14px"><button class="btn ghost" id="ps-copy">Copy for TradingView</button></p><div id="ps-box"></div></section>
      <section class="sec wrap anchor" id="ps-five"><div class="head"><div><h2>${first.length === 1 ? "The closest one" : `The first ${["", "", "two", "three", "four", "five"][first.length] || first.length}`}</h2><p>Per contract, in US dollars, sold at the middle of the quotes. Check the live price before you trade.</p></div></div>
        ${before.length ? `<p class="small sub">Skipped for now: ${before.map(r => `${esc(r.t)} (${esc(whyNot(r))})`).join(", ")}.</p>` : ""}<div class="spreads" id="ps-cards"></div>${first.length ? "" : `<div class="note">No stock on this list has a spread that fits the limits today.</div>`}</section>
      <section class="sec wrap"><div class="two"><div class="panel"><h3>How to read the odds</h3><p style="margin-top:8px">They come from the option prices, so a spread sold at the middle breaks even on average before costs. What can tip it your way is support that holds, or options that cost more than the stock's swings justify.</p><p style="margin-top:10px">Losses are bigger than wins. A $5 spread sold for $1.00 makes $100 or loses up to $400, so one full loss takes four wins to earn back. The stop is there to keep losses smaller, but a stock that gaps down overnight can jump past it.</p></div>
        <div class="panel" id="ps-test"><h3>Does waiting for support help?</h3><p style="margin-top:8px">Only a little. Replayed every week since 2006 with modelled option prices, spreads opened near support made money 70% of the time, against 67% for any week that passed step 1. They kept $14 of every $100 collected, against $8.</p><p style="margin-top:10px">Waiting for a bounce or for raised volatility added nothing, and opening at an old one-year low did worse, at 62%. All of these figures are flattered, because companies that failed aren't on today's list. If trading costs 10% of the credit each way instead of 5%, the $14 shrinks to $4. <a href="#method">How it works</a></p></div></div></section>`;
    const list = () => {
      const n = allRows || rows.length < 16 ? rows.length : 12, num = v => `<td>${v}</td>`;
      $("#ps-table").innerHTML = rows.length ? `<div class="scroll"><table><thead><tr><th scope="col" class="name">Stock</th>${[["To support", `Price against its ${m.weeks}-week average`], ["Step 2", "Near support, up over five sessions, and implied volatility raised"], ["Best spread", "Sell the first strike, buy the second"], ["You collect", "Per contract, at the middle of the quotes"], ["Most you lose", "Per contract"], ["Chance", "Chance of any profit at expiry, from the option prices"], ["IV", "Implied volatility for this expiry, which leaves out earnings"], ["1 week", ""], ["1 month", ""], ["Averages", "Whether the 20, 50 and 200-day averages are rising"], ["Contracts a day", "Average over " + m.month], ["Next earnings", ""]].map(([h, t]) => `<th scope="col" title="${esc(t)}">${h}</th>`).join("")}</tr></thead><tbody>${rows.slice(0, n).map(r => {
        const b = r.sp[0], sg3 = signs(r), miss = sg3.filter(x => !x[0]).map(x => x[1]), dim = r.stage === 2 ? "" : ` class="na"`;
        return `<tr><td class="name"><a href="#spreads" data-card="${esc(r.t)}"><b>${esc(r.t)}</b><i>${esc(r.n)}</i></a></td><td class="${r.stage === 2 ? "good" : ""}">${f("pct+", r.dist)}<small>${STAGE[r.stage][0]}</small></td><td>${r.stage === 2 ? `${3 - miss.length} of 3<small>${miss[0] || "all there"}</small>` : `–`}</td>
          ${b ? `<td${dim}>${strike(b.s)} / ${strike(b.l)}<small>${isoShort(r.exp)}</small></td>${[cash(b.c * 100), cash(b.loss), pc(b.pop)].map(v => `<td${dim}>${v}</td>`).join("")}` : `<td class="na">–<small>${esc(whyNot(r))}</small></td>${num("–").repeat(3)}`}
          <td>${r.iv.toFixed(0)}%<small>${has(r.fc) ? `forecast ${r.fc.toFixed(0)}%` : ""}</small></td>${num(f("pct+", r.w1))}${num(f("pct+", r.m1))}<td>${r.up.map(u => `<span class="${u ? "good" : "bad"}">${u ? "▲" : "▼"}</span>`).join(" ")}<small>20, 50, 200</small></td>${num(r.ov >= 1e6 ? (r.ov / 1e6).toFixed(1) + "M" : comma(Math.round(r.ov / 1e3)) + "k")}<td>${r.earn ? isoShort(r.earn) : "–"}</td></tr>`;
      }).join("")}</tbody></table></div>${rows.length > n ? `<p style="margin-top:14px"><button class="btn" id="ps-more">Show all ${rows.length}</button></p>` : ""}` : `<div class="note">No stock passes step 1 at this volume.</div>`;
      const b = $("#ps-more"); if (b) b.onclick = () => { allRows = true; list(); };
    };
    const card = r => {
      const k = r.sp.find(x => x.kind === kindOf[r.t]) || r.sp[0], tick = (ok, text, v) => `<li><span class="d ${ok === null ? "" : ok ? "good" : "bad"}" aria-label="${ok === null ? "Neutral" : ok ? "Yes" : "No"}">${ok === null ? "•" : ok ? "✓" : "✕"}</span><span>${text}</span><b>${v}</b></li>`;
      const gap = has(r.fc) ? r.iv - r.fc : null, tv = `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(r.tv)}&interval=W`;
      const head = `<h3><a href="${BY[r.t] ? href(esc(r.t)) : tv}"${BY[r.t] ? "" : ` target="_blank" rel="noopener"`}><b>${esc(r.t)}</b> <span>${esc(r.n)}, ${money(r.price)}</span></a><span class="pill ${STAGE[r.stage][1]}">${STAGE[r.stage][0]}</span></h3>
        ${r.stage === 2 ? "" : `<div class="note">${r.stage < 0 ? `It has already fallen through its average, so there is no support to lean on. The checklist says stay out.` : `It would have to fall ${f("pct", 1 - r.avg / r.price)} to reach its average, so the checklist says wait.`}${k ? " This is what a spread would look like today." : ""}</div>`}`;
      const check = `<ul class="check">${tick(r.stage === 2, `${f("pct", Math.abs(r.dist))} ${r.dist >= 0 ? "above" : "below"} its ${m.weeks}-week average`, money(r.avg))}${tick(r.w1 > 0, r.w1 > 0 ? "Bounced: up over five sessions" : "No bounce yet: down over five sessions", f("pct+", r.w1))}${r.why === "earnings" ? tick(null, "Implied volatility, including the report", r.iv.toFixed(0) + "%") : tick(!!r.iv_up, `Implied volatility ${r.iv_up ? "is raised" : "isn't raised"}${has(r.ivp) ? `: above ${Math.round(r.ivp)}% of the past year` : ""}`, r.iv.toFixed(0) + "%") + (gap === null ? "" : tick(gap >= 3 ? true : gap <= -3 ? false : null, `Options look ${gap >= 3 ? "expensive, which suits a seller" : gap <= -3 ? "cheap, so a seller is underpaid" : "fairly priced"}`, `forecast ${r.fc.toFixed(0)}%`))}</ul>
        <div class="ps-chart"></div><p class="small sub">Five years by week. <span class="ps-avg">${m.weeks}-week average</span>${k ? `, <span class="ps-k">${strike(k.s)} strike</span>` : ""}. Earlier low: ${money(r.low)} on ${iso(r.low_on)}.</p>
        <p class="small"><a href="${tv}" target="_blank" rel="noopener">Weekly chart in TradingView</a>${BY[r.t] ? ` · <a href="${href(esc(r.t))}">${esc(r.t)} page</a>` : ""}</p>`;
      if (!k) return head + `<p>${r.why === "earnings" ? `It reports on ${iso(r.earn)}, before any expiry about a month away. The checklist keeps spreads out of earnings week, so look again after the report.` : `No spread today: ${esc(whyNot(r))}.`}</p>` + check;
      const got = k.c * 100, full = Math.round(100 * k.full), low = Math.round(100 * k.max), fits = Math.floor(m.max_loss / k.loss), wide = (k.c - k.lo) / k.c > .5;
      return head + `${r.sp.length > 1 ? seg("k-" + r.t, r.sp.map(x => [x.kind, KIND[x.kind]]), k.kind, "Which spread") : ""}
        <div><p class="big">Sell ${strike(k.s)}, buy ${strike(k.l)}</p><p class="sub">Puts expiring ${iso(r.exp)}, ${r.dte} days</p></div>
        <dl class="mini num"><div><dt>You collect</dt><dd>${cash(got)}</dd></div><div><dt>Most you lose</dt><dd>${cash(k.loss)}</dd></div><div><dt>Chance of profit</dt><dd>${pc(k.pop)}</dd></div></dl>
        <table class="scen num"><thead><tr><th scope="col">If ${esc(r.t)} ends ${isoShort(r.exp)}</th><th scope="col">Odds</th><th scope="col">Result</th></tr></thead><tbody>
          <tr><td>above ${strike(k.s)}, a fall of less than ${f("pct", 1 - k.s / r.price)}</td><td>${full}%</td><td>${gain(got)}</td></tr><tr><td>between the strikes, even at ${money(k.be)}</td><td>${Math.max(0, 100 - full - low)}%</td><td>in between</td></tr><tr><td>below ${strike(k.l)}</td><td>${low}%</td><td>${gain(-k.loss)}</td></tr></tbody>
          <thead><tr><th scope="col" colspan="2">If you close early</th><th scope="col">Result</th></tr></thead><tbody>
          <tr><td colspan="2">75% earned: closing costs ${money(k.c / 4)}</td><td>${gain(got * .75)}</td></tr><tr><td colspan="2">Stop: closing costs ${money(k.c * 2)}, or ${esc(r.t)} falls below ${strike(k.s)}</td><td>about ${gain(-got)}</td></tr></tbody></table>
        <p class="small">${k.stop[0] > k.s ? `Set a price alert near ${k.stop[0] >= 50 ? cash(Math.ceil(k.stop[0])) : money(k.stop[0])}. That's where the stop would be in a week.` : `Set a price alert at ${strike(k.s)}, the strike you sell.`}</p>
        <p class="small sub">${wide ? `The quotes run from ${money(k.lo)} to ${money(k.hi)}, so ${money(k.c)} is only a guide. Check the live quote.` : `Start a limit order near ${money(k.c)}. The quotes run from ${money(k.lo)} to ${money(k.hi)}.`} ${fits > 1 ? `${fits} of these fit inside a ${cash(m.max_loss)} loss. ` : ""}${r.earn ? `Next earnings ${isoShort(r.earn)}, after it expires.` : "No earnings date found, so check it."}</p>` + check;
    };
    const fill = (e, r) => {
      e.innerHTML = card(r);
      const k = r.sp.find(x => x.kind === kindOf[r.t]) || r.sp[0], w = r.wk, cal = m.cal.slice(w.s);
      Charts.price($(".ps-chart", e), { cal, a: 0, b: w.c.length - 1, close: w.c, h: 210, log: true, money: v => v >= 10 ? axis(v) : money(v), aria: `${r.t} by week with its ${m.weeks}-week average`,
        lines: [{ name: `${m.weeks}-week average`, color: "var(--slow)", at: j => w.a[j] }, ...(k ? [{ name: "Strike you sell", color: "var(--accent)", dash: "6 5", at: () => k.s }] : [])] });
      onSeg("k-" + r.t, v => { kindOf[r.t] = v; fill(e, r); });
    };
    const cards = () => {
      const show = [...(extra ? [rows.find(r => r.t === extra)] : []), ...first];
      $("#ps-cards").innerHTML = show.map(r => `<article class="panel pick anchor" id="c-${esc(r.t)}"></article>`).join("");
      show.forEach(r => fill($(`#c-${CSS.escape(r.t)}`), r));
    };
    const jump = e => e && e.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
    list(); cards();
    onSeg("busy", v => { S.busy = +v; extra = null; save(); const y = scrollY; spreads(); scrollTo(0, y); });
    $("#ps-copy").onclick = e => copyList(e.target, rows.map(r => r.tv), $("#ps-box"));
    $("#ps-table").onclick = e => { const a = e.target.closest("[data-card]"); if (!a) return; e.preventDefault(); const t = a.dataset.card; if (!first.some(r => r.t === t)) { extra = t; cards(); } jump($(`#c-${CSS.escape(t)}`)); };
    $$("[data-to]").forEach(a => { a.onclick = e => { e.preventDefault(); jump($("#" + a.dataset.to)); }; });
  }

  /* ---------- Screener ---------- */
  const applyPreset = k => { S.preset = k; const p = PRE[k]; if (p[2]) S.cols = p[2]; S.sort = p[3] || S.sort; shown = 60; save(); };
  function screener() {
    const chips = Object.keys(PRE).map(k => `<button class="chip" data-p="${k}" aria-pressed="${S.preset === k}">${esc(PRE[k][0])}</button>`).join("");
    const secs = [...new Set(R.map(r => r.sector))].sort();
    main.innerHTML = `<section class="band slim"><div class="wrap"><h1>Screener</h1><p id="count"></p></div></section>
      <section class="sec wrap"><div class="chips" id="pre">${chips}</div>
      <div class="tools one"><select id="sec" aria-label="Sector"><option value="">All sectors</option>${secs.map(s => `<option${S.sector === s ? " selected" : ""}>${esc(s)}</option>`).join("")}</select>
      <button class="btn ghost" id="add">Add a filter</button><button class="btn ghost" id="weights">Score weights</button><button class="btn ghost" id="copy">Copy for TradingView</button></div>
      <div id="panel"></div><div class="chips wrapit" id="active"></div>
      <div class="tools">${seg("cols", Object.entries(SETS).map(([k, v]) => [k, v[0]]), S.cols, "Columns")}<span id="modebox"></span></div>
      <div id="out"></div></section>`;
    const draw = () => {
      let rows = R.filter(r => PRE[S.preset][1](r) && passes(r) && (!S.sector || r.sector === S.sector));
      const sort = S.sort || ["mcap", -1];
      rows = sortRows(rows, sort); lastList = rows.map(r => r.t);
      $("#count").textContent = `${comma(rows.length)} of ${R.length} stocks. Closing prices of ${iso(D.meta.asof)}.`;
      $("#out").innerHTML = rows.length ? tableHTML(rows, SETS[S.cols][1], sort, { limit: shown }) + (rows.length > shown ? `<p style="margin-top:14px"><button class="btn" id="more">Show ${Math.min(60, rows.length - shown)} more</button></p>` : "") + KEYLINE : `<div class="note">No stock passes all of these. Remove a filter or pick another screen.</div>`;
      $("#active").innerHTML = [...S.filters.map((x, i) => `<button class="chip" data-del="${i}" aria-label="Remove filter ${esc(filterWords(x))}">${esc(filterWords(x))}<span class="x">✕</span></button>`), S.filters.length || S.sector ? `<button class="chip" id="savescr">Save this screen</button>` : "", ...S.saved.map((s, i) => `<button class="chip" data-load="${i}">${esc(s.name)}</button>`), S.saved.length ? `<button class="chip" id="forget">Delete saved screens</button>` : ""].join("");
      $("#active").hidden = !$("#active").innerHTML;
      $("#modebox").innerHTML = S.cols === "lines" || S.cols === "overview" ? modeSeg("mode") : "";
      onSeg("mode", v => { S.mode = v; save(); draw(); });
      $$("#pre .chip").forEach(b => b.setAttribute("aria-pressed", b.dataset.p === S.preset));
      $$("#cols button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === S.cols));
    };
    $("#pre").onclick = e => { const b = e.target.closest("[data-p]"); if (b) { applyPreset(b.dataset.p); draw(); } };
    $("#sec").onchange = e => { S.sector = e.target.value; shown = 60; save(); draw(); };
    onSeg("cols", v => { S.cols = v; save(); draw(); });
    $("#out").onclick = e => {
      const s = e.target.closest("[data-sort]");
      if (s) { const k = s.dataset.sort, c = S.sort || ["mcap", -1]; S.sort = [k, c[0] === k ? -c[1] : -1]; save(); draw(); }
      if (e.target.id === "more") { shown += 60; draw(); }
    };
    $("#active").onclick = e => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.del) S.filters.splice(+b.dataset.del, 1);
      else if (b.dataset.load) { const s = S.saved[+b.dataset.load]; Object.assign(S, JSON.parse(JSON.stringify(s.state))); return save(), screener(); }
      else if (b.id === "forget") S.saved = [];
      else if (b.id === "savescr") return nameBox();
      save(); draw();
    };
    const box = $("#panel");
    const nameBox = () => { box.innerHTML = `<form class="build" id="nm"><label for="nmi">Name this screen</label><input id="nmi" style="width:220px" maxlength="40" required><button class="btn">Save</button></form>`; $("#nmi").focus(); $("#nm").onsubmit = e => { e.preventDefault(); S.saved.push({ name: $("#nmi").value.trim(), state: { preset: S.preset, sector: S.sector, filters: S.filters, cols: S.cols, sort: S.sort } }); box.innerHTML = ""; save(); draw(); }; };
    $("#add").onclick = () => {
      if ($("#flt")) return void (box.innerHTML = "");
      box.innerHTML = `<form class="build" id="flt"><select id="fk" aria-label="Measure">${Object.entries(FIELD).map(([g, o]) => `<optgroup label="${esc(g)}">${Object.entries(o).map(([k, d]) => `<option value="${k}">${esc(d[0])}</option>`).join("")}</optgroup>`).join("")}</select><select id="fo" aria-label="Condition"><option value="min">at least</option><option value="max">at most</option></select><input id="fv" type="number" step="any" required aria-label="Value"><span id="fu"></span><button class="btn">Add</button><span class="small sub" id="fr"></span></form>`;
      const upd = () => { const d = fieldOf($("#fk").value), v = R.map(d[1]).filter(has).sort((a, b) => a - b), at = p => un(v[Math.floor(p * (v.length - 1))], Math.abs(v[v.length >> 1]) < 10 ? 1 : 0); $("#fu").textContent = d[2] || ""; $("#fr").textContent = v.length ? `Middle half of the list: ${at(.25)} to ${at(.75)}${d[2] ? " " + d[2] : ""}` : ""; };
      $("#fk").onchange = upd; upd(); $("#fk").focus();
      $("#flt").onsubmit = e => { e.preventDefault(); S.filters.push({ k: $("#fk").value, op: $("#fo").value, v: +$("#fv").value }); $("#fv").value = ""; shown = 60; save(); draw(); };
    };
    $("#weights").onclick = () => {
      if ($("#wt")) return void (box.innerHTML = "");
      box.innerHTML = `<div class="build" id="wt" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:6px 24px">${[["value", "Long-term"], ["trend", "Trend"], ["mood", "Mood"]].map(([k, t]) => `<label class="slider"><span>${t}</span><output id="o-${k}">${S.w[k]}</output><input id="w-${k}" type="range" min="0" max="100" step="5" value="${S.w[k]}"></label>`).join("")}</div>`;
      $$("#wt input").forEach(fill);
      $("#wt").oninput = e => { const k = e.target.id.slice(2); S.w[k] = +e.target.value; $("#o-" + k).textContent = S.w[k]; if (S.w.value + S.w.trend + S.w.mood === 0) S.w.value = 5; recalc(); save(); draw(); };
    };
    $("#copy").onclick = e => copyList(e.target, lastList.map(x => BY[x].tv), box);
    draw();
  }

  /* ---------- EMA crosses ---------- */
  function crosses() {
    const E = D.meta.evidence, soon = sortRows(R.filter(PRE.soon[1]), ["eta", -1]);
    const g = E.golden[60], d = E.death[60], a = E.any[60], c1 = x => (100 * x).toFixed(1) + "%";
    main.innerHTML = `<section class="band slim"><div class="wrap"><h1>${soon.length ? `${plural(soon.length, "stock")} on course to cross` : "No stock is about to cross"}</h1><p>A golden cross is the 50-day EMA rising above the 200-day. A death cross is the opposite.</p></div></section>
      <section class="sec wrap"><div class="head"><div><h2>On course to cross within 20 sessions</h2><p>How long until the two EMAs meet if the price stays exactly where it closed.</p></div></div>${soon.length ? tableHTML(soon, ["price", "eta", "ema", "vs50", "vs200", "trend", "lt", "moodp"], null, { sortable: false }) : `<p class="none">None right now.</p>`}</section>
      <section class="sec wrap"><div class="head"><div><h2>Crossed recently</h2><p id="xc"></p></div>${seg("look", [[5, "5 sessions"], [10, "10"], [20, "20"], [60, "60"]], S.look, "How far back")}</div><div id="xt"></div></section>
      <section class="sec wrap"><div class="side"><div class="panel"><h3>Crosses per week</h3><p class="sub">Golden above the line, death below</p><div id="wk"></div><div class="keyline"><span><i class="sw" style="background:var(--good)"></i>Golden</span><span><i class="sw" style="background:var(--bad)"></i>Death</span></div></div>
      <div class="panel" id="p-evidence"><h3>${g.med - a.med > .01 && d.med < a.med ? "Crosses have pointed the right way" : "A cross on its own has not been an edge"}</h3><p class="sub">Median price change afterwards, these stocks since ${E.from.slice(0, 4)}</p><div id="ev"></div>
      <div class="keyline"><span><i class="sw" style="background:var(--good)"></i>Golden</span><span><i class="sw" style="background:var(--bad)"></i>Death</span><span><i class="sw" style="background:var(--ink2)"></i>Any day</span></div>
      <p class="small" style="margin-top:12px">Sixty sessions after ${comma(g.n)} golden crosses the median stock was ${g.med >= 0 ? "up" : "down"} ${c1(Math.abs(g.med))}. After ${comma(d.n)} death crosses it was ${d.med >= 0 ? "up" : "down"} ${c1(Math.abs(d.med))}. After any day, ${a.med >= 0 ? "up" : "down"} ${c1(Math.abs(a.med))}. All three are flattered because the list only holds companies that went on to be worth $50 billion.</p></div></div></section>`;
    const draw = () => {
      const x = sortRows(R.filter(r => r.cross && r.cross.ago < S.look), ["cross", -1]), u = x.filter(r => r.cross.dir > 0).length;
      $("#xc").textContent = `${u} golden and ${x.length - u} death in the last ${S.look} sessions.`;
      COL._since = { n: "Since the cross", v: r => r.cross.since, h: r => f("pct+", r.cross.since) };
      $("#xt").innerHTML = x.length ? tableHTML(x, ["cross", "_since", "price", "ema", "vs50", "vs200", "rs", "trend", "lt", "moodp"], null, { sortable: false }) : `<p class="none">None.</p>`;
      $$("#look button").forEach(b => b.setAttribute("aria-pressed", +b.dataset.v === S.look));
      lastList = [...x, ...soon].map(r => r.t);
    };
    onSeg("look", v => { S.look = +v; save(); draw(); }); draw();
    Charts.weekly($("#wk"), D.meta.weekly);
    const bar = (s, n, col) => h => { const q = E[s][h]; return { v: q.med, label: "", color: col, html: `<b>${f("pct+", q.med)}</b> median<br>${n}, ${h} sessions later<br>Up ${Math.round(q.win * 100)}% of the time, ${comma(q.n)} cases` }; };
    Charts.columns($("#ev"), [20, 60, 120].map(h => ({ name: `${h} sessions`, bars: [bar("golden", "Golden cross", "var(--good)")(h), bar("death", "Death cross", "var(--bad)")(h), bar("any", "Any day", "var(--ink2)")(h)] })), { fmt: v => Math.round(v * 100) + "%", height: 220, aria: "Median price change 20, 60 and 120 sessions after golden crosses, death crosses and any day" });
  }

  /* ---------- 2,500-day lines ---------- */
  function lines() {
    Charts.clear();
    const outer = S.scope === "outer", x = sortRows(R.filter(outer ? crossedOuter : PRE.linex[1]), ["zw", -1]), n = sortRows(R.filter(outer ? nearOuter : PRE.linen[1]), ["zn", -1]);
    const all = R.filter(r => L(r)), E = D.meta.evidence[S.mode], chan = S.mode === "chan", what = outer ? "an outer line" : "a line";
    const lowZ = E && E.zones.find(z => z.lo === -3), c0 = v => Math.round(v * 100) + "%", cols = ["price", "z", "zw", "zn", "z5", "lt", "trend"];
    main.innerHTML = `<section class="band"><div class="wrap"><h1>${plural(x.length, "stock")} crossed ${what} this week, ${n.length} ${n.length === 1 ? "is" : "are"} close</h1>
      <p>${chan ? "Each stock's own 10-year growth line, with standard deviation lines above and below. Left is low against its trend, right is stretched." : "Distance from the plain 2,500-day average. Most stocks sit well above it, because prices grow over ten years."}</p>
      <div class="tools">${modeSeg("mode2")}${seg("scope", [["outer", "±2σ and ±3σ"], ["all", "Every line"]], S.scope, "Which lines count")}</div><div id="strip"></div><div class="keyline" style="color:var(--ink)"><span><i class="sw" style="background:var(--accent);border-radius:50%;width:12px"></i>Crossed ${what} in the last 5 sessions</span></div></div></section>
      <section class="sec wrap"><div class="head"><div><h2>Crossed ${what}</h2><p>Last 5 sessions, newest first.</p></div></div>${x.length ? tableHTML(x, cols, null, { sortable: false, limit: 30 }) : `<p class="none">None this week.</p>`}</section>
      <section class="sec wrap"><div class="head"><div><h2>Closing in on ${what}</h2><p>Within 0.25σ and moving toward it, nearest first.</p></div></div>${n.length ? tableHTML(n, cols, null, { sortable: false, limit: 30 }) : `<p class="none">None right now.</p>`}<p style="margin-top:12px"><a href="#screener" data-pre="${outer ? "outer" : "linex"}">Open in the screener</a></p></section>
      ${E ? `<section class="sec wrap"><div class="side"><div class="panel" id="p-zones"><h3>The next year from each zone</h3><p class="sub">Median 12-month price change, these stocks since ${+D.meta.evidence.from.slice(0, 4) + 9}</p><div id="zones"></div><div class="keyline"><span><i class="ln" style="border-top:2px dashed var(--ink2)"></i>Any day, ${c0(E.any.med)}</span></div></div>
      <div class="panel"><h3>How to read it</h3>${lowZ ? `<p style="margin-top:8px">Stocks more than 2σ below their ${chan ? "trend" : "average"} went on to gain a median ${c0(lowZ.med)} over the next year, against ${c0(E.any.med)} from any day.</p><p style="margin-top:10px">Treat that gap with care. Companies that fell below −2σ and never recovered are not worth $50 billion today, so they are missing here. The ${comma(lowZ.spells)} spells also bunch together in market-wide falls, so they are not ${comma(lowZ.spells)} separate tests.</p>` : ""}</div></div></section>` : ""}`;
    onSeg("mode2", v => { S.mode = v; save(); lines(); });
    onSeg("scope", v => { S.scope = v; save(); lines(); });
    const hot = new Set(x.map(r => r.t));
    Charts.strip($("#strip"), all.map(r => ({ t: r.t, z: L(r).z, hot: hot.has(r.t), html: `<b>${esc(r.t)}</b> ${f("z", L(r).z)}<br>${esc(lineWords(r))}` })), t => { location.hash = href(t); });
    if (E) { const nm = { "-3": "Below\n−2σ", "-2": "−2σ to\n−1σ", "-1": "−1σ to\n0", "0": "0 to\n+1σ", "1": "+1σ to\n+2σ", "2": "Above\n+2σ" };
      Charts.columns($("#zones"), E.zones.map(z => ({ name: nm[z.lo], bars: [{ v: z.med, label: c0(z.med), color: z.lo === -3 ? "var(--accent)" : "var(--slow)", html: `<b>${f("pct+", z.med)}</b> median next year<br>Up ${c0(z.win)} of the time<br>${comma(z.spells)} spells in ${z.stocks} stocks` }] })), { fmt: v => Math.round(v * 100) + "%", ref: { v: E.any.med }, height: 250, aria: "Median next-year change by sigma zone" }); }
    lastList = [...x, ...n].map(r => r.t);
  }

  /* ---------- Fundamentals ---------- */
  const FCOLS = ["fv", "up", "lt", "fpe", "vsown", "eve", "fcfy", "rg", "epsg1", "geps", "rev90", "om", "roic", "fcfm", "nde", "icov", "floor", "led", "dy", "shr"];
  let fsort = ["lt", -1], fsec = "", fshow = 40;
  function fundamentals() {
    const secs = [...new Set(R.map(r => r.sector))].sort();
    main.innerHTML = `<section class="band"><div class="wrap"><h1 id="fh"></h1><p>Right means more upside to fair value. Up means better growth, quality and safety. Orange dots have both. Pale dots rest on unusual earnings.</p><div id="scat" style="margin-top:14px"></div></div></section>
      <section class="sec wrap"><div class="side"><div class="panel" id="p-assume"><h3>Change the assumptions</h3><p class="sub">Every fair value, colour and score on the site follows.</p>
        <label class="slider"><span>Discount rate, added to each stock's own</span><output id="or"></output><input id="ar" type="range" min="-2" max="3" step="0.25" value="${S.rate * 100}"></label>
        <label class="slider"><span>Growth, share of the estimate used</span><output id="og"></output><input id="ag" type="range" min="0" max="150" step="5" value="${S.growth * 100}"></label>
        <button class="btn ghost" id="areset">Reset</button></div>
        <div class="panel"><h3>How fair value is worked out</h3><p class="small" style="margin-top:8px">The middle of up to four answers: ten years of discounted earnings, its own usual P/E since about 2022, its sector's P/E, and Graham's growth formula. A spread of answers means less certainty, so open a stock to see all four. These are estimates to compare stocks with, not price targets.</p></div></div></section>
      <section class="sec wrap"><div class="head"><div><h2>Colour-coded fundamentals</h2><p>P/E and EV/EBITDA are judged against the sector. Tap a heading to sort.</p></div><select id="fsec" aria-label="Sector" style="height:42px;border:1px solid var(--line);border-radius:12px;background:var(--panel);padding:0 12px"><option value="">All sectors</option>${secs.map(s => `<option${fsec === s ? " selected" : ""}>${esc(s)}</option>`).join("")}</select></div><div id="ft"></div></section>`;
    const draw = chart => {
      const good = R.filter(PRE.quality[1]);
      $("#fh").textContent = `${plural(good.length, "good business", "good businesses")} priced below fair value`;
      $("#or").textContent = sg(S.rate * 100, 2) + " pts"; $("#og").textContent = Math.round(S.growth * 100) + "%";
      const rows = sortRows(R.filter(r => !fsec || r.sector === fsec), fsort); lastList = rows.map(r => r.t);
      $("#ft").innerHTML = tableHTML(rows, FCOLS, fsort, { limit: fshow }) + (rows.length > fshow ? `<p style="margin-top:14px"><button class="btn" id="fmore">Show ${Math.min(60, rows.length - fshow)} more</button></p>` : "") + KEYLINE;
      if (chart) Charts.scatter($("#scat"), R.filter(r => r.fv.ok && has(r.biz)).map(r => ({ t: r.t, x: r.fv.up, y: r.biz, flag: r.flag, html: `<b>${esc(r.t)}</b> ${name(r)}<br>${f("pct+", r.fv.up)} to fair value ${money(r.fv.v)}<br>Business score ${r.biz}` })), t => { location.hash = href(t); });
    };
    let tm; const later = () => { recalc(); save(); draw(false); clearTimeout(tm); tm = setTimeout(() => draw(true), 120); };
    $("#ar").oninput = e => { S.rate = e.target.value / 100; later(); };
    $("#ag").oninput = e => { S.growth = e.target.value / 100; later(); };
    $("#areset").onclick = () => { S.rate = 0; S.growth = 1; $("#ar").value = 0; $("#ag").value = 100; fill($("#ar")); fill($("#ag")); later(); };
    fill($("#ar")); fill($("#ag"));
    $("#fsec").onchange = e => { fsec = e.target.value; fshow = 40; draw(false); };
    $("#ft").onclick = e => { const s = e.target.closest("[data-sort]"); if (s) { const k = s.dataset.sort; fsort = [k, fsort[0] === k ? -fsort[1] : -1]; draw(false); } if (e.target.id === "fmore") { fshow += 60; draw(false); } };
    draw(true);
  }

  /* ---------- one stock ---------- */
  const load = async i => files[i] || (files[i] = fetch(`data/px/${String(i).padStart(2, "0")}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).catch(e => { delete files[i]; throw e; }));
  function emaSeries(c, n) { const o = new Array(c.length).fill(null); if (c.length < n) return o; let e = 0; for (let i = 0; i < n; i++) e += c[i]; e /= n; o[n - 1] = e; const a = 2 / (n + 1); for (let i = n; i < c.length; i++) o[i] = e = a * c[i] + (1 - a) * e; return o; }
  const SPANS = { crosses: ["1Y", [["6M", 126], ["1Y", 252], ["2Y", 504], ["5Y", 1260], ["10Y", 2520]]], lines: ["10Y", [["2Y", 504], ["5Y", 1260], ["10Y", 2520], ["15Y", 3780]]], eps: ["All", [["1Y", 252], ["2Y", 504], ["All", 1e9]]] };
  async function stock(t) {
    const r = BY[t];
    if (!r) { main.innerHTML = `<section class="band slim"><div class="wrap"><h1>${esc(t)} is not on the list</h1><p><a href="#screener">Back to the screener</a></p></div></section>`; return; }
    const i = lastList.indexOf(t), prev = i > 0 ? lastList[i - 1] : null, next = i >= 0 && i < lastList.length - 1 ? lastList[i + 1] : null;
    const l = L(r), cf = r.chan, fv0 = r.fv, back = { screener: "Screener", crosses: "EMA crosses", lines: "2,500-day", fundamentals: "Fundamentals", shortlist: "Shortlist", spreads: "Put spreads", today: "Today" }[backTo] || "Screener";
    const sec = CTX.sector[r.sector];
    const bench = k => ({ fpe: sec.fpe, pe: sec.pe, eve: sec.eve, pb: sec.pb, ps: sec.ps, gm: sec.gm }[k]);
    const item = k => { const v = get(r, k); if (v === null) return ""; const p = r.pts[k], c = p === null ? "" : colour(p), b = bench(k); return `<li><span class="d ${c === "mid" ? "" : c}" aria-label="${{ good: "Good", bad: "Weak", mid: "Average" }[c] || "Not scored"}">${{ good: "✓", bad: "✕", mid: "•" }[c] || ""}</span><span>${esc(M[k].n)}${has(b) ? `<small>Sector middle ${f(M[k].f, b)}</small>` : ""}</span><b>${f(M[k].f, v)}</b></li>`; };
    const group = g => { const li = Object.keys(M).filter(k => M[k].g === g && !["up", "floor", "led"].includes(k)).map(item).join(""); return li ? `<div><h3>${GROUPS[g][0]} ${has(r.grp[g]) && GROUPS[g][1] ? pill(r.grp[g]) : ""}</h3><ul class="check">${li}</ul></div>` : ""; };
    const eg = r.epsg1, pg = r.y1;
    const ledWords = has(eg) && has(pg) ? (eg - pg >= .05 ? "Earnings grew faster than the price, so the P/E came down." : eg - pg <= -.15 ? "The price ran ahead of earnings, so the P/E did most of the work." : "Price and earnings moved about together.") : "";
    main.innerHTML = `<section class="band slim"><div class="wrap"><div class="crumb"><a href="#${backTo}">← ${back}</a><span>${prev ? `<a href="${href(esc(prev))}">Previous: ${esc(prev)}</a>` : ""}${prev && next ? " &nbsp; " : ""}${next ? `<a href="${href(esc(next))}">Next: ${esc(next)}</a>` : ""}</span></div>
      <h1>${name(r)} <span style="font-weight:500">${esc(r.t)}</span></h1>
      <div class="quote num"><span class="p">${money(r.price)}</span><b>${f("pct+", r.d1)} on the day</b><span>${esc(r.sector)}, ${esc(r.industry || "")}</span><span>${bigMoney(r.mcap)}</span></div>
      <div class="tools" style="margin-bottom:0"><button class="btn" data-star="${esc(t)}" aria-pressed="${S.stars.includes(t)}">${S.stars.includes(t) ? "★ Starred" : "☆ Star"}</button><a class="btn ghost" style="display:inline-flex;align-items:center;text-decoration:none;border-color:var(--ink)" href="https://www.tradingview.com/chart/?symbol=${encodeURIComponent(r.tv)}" target="_blank" rel="noopener">Open in TradingView</a>${ON.has(t) ? `<a class="btn ghost" style="display:inline-flex;align-items:center;text-decoration:none;border-color:var(--ink)" href="#shortlist">On the Shortlist: ${ON.get(t).map(k => LIST[k].toLowerCase()).join(", ")}</a>` : ""}</div></div></section>
      <section class="sec wrap"><div class="scores num"><div><span>Overall</span><b>${r.score ?? "–"}</b><span>of 100</span></div><div><span>Long-term</span><b>${r.lt ?? "–"}</b><span>${has(r.grp.value) ? `value ${r.grp.value}, business ${r.biz ?? "–"}` : ""}</span></div><div><span>Trend</span><b>${r.trend ?? "–"}</b><span>relative strength ${r.rs ?? "–"}</span></div><div><span>Mood</span><b>${r.moodp ?? "–"}</b><span>50 is neutral</span></div><div><span>Options</span><b>${r.vol ? VOL[r.vol.sig][0] : "–"}</b><span>${r.vol ? `edge ${sg(r.vol.edge, 1)} pts` : "no recent reading"}</span></div></div></section>
      <section class="sec wrap"><div class="head">${seg("cm", [["crosses", "EMA crosses"], ["lines", "2,500-day lines"], ["eps", "EPS support"]], S.chart, "Chart")}<span id="sp"></span></div><p class="lead" id="cl"></p><div class="panel" style="padding:12px"><div id="chart" style="min-height:300px"></div></div><div class="keyline" id="ck"></div></section>
      <section class="sec wrap"><div class="two">
        <div class="panel" id="p-fair"><h3>Fair value</h3>${fv0.ok ? `<p class="big num" id="fvv"></p><p class="sub" id="fvs"></p>${r.flag ? `<div class="note">${esc(FLAG[r.flag])}</div>` : ""}<div id="fvr" style="margin-block:8px"></div>
          <label class="slider"><span>Growth, next five years</span><output id="f-go"></output><input id="f-g" type="range" min="0" max="30" step="0.5"></label>
          <label class="slider"><span>Discount rate</span><output id="f-ro"></output><input id="f-r" type="range" min="6" max="16" step="0.25"></label>
          ${r.band ? `<label class="slider"><span>Usual P/E</span><output id="f-po"></output><input id="f-p" type="range" min="4" max="${Math.max(60, Math.ceil(r.band.hi * 1.3))}" step="0.5"></label>` : ""}
          <button class="btn ghost" id="f-reset">Reset</button><p class="small sub" style="margin-top:10px">Based on ${money(r.ntm)} of ${r.basis === "cash" ? "operating cash flow per share" : "analysts' EPS"} for the next 12 months.</p>` : `<p class="none">${r.t.startsWith("BRK") ? "Not shown. Berkshire's EPS leaves out what its stock portfolio and cash are worth." : "Not shown, because no profit is forecast for the next 12 months."}</p>`}</div>
        <div class="panel" id="p-eps"><h3>EPS support</h3>${has(r.floor) ? `<p class="big num">${money(r.floor)}</p><p class="sub">${r.price >= r.floor ? `The price is ${f("pct", r.price / r.floor - 1)} above it.` : `The price is ${f("pct", 1 - r.price / r.floor)} below it.`} This is next year's ${r.basis === "cash" ? "cash flow" : "EPS"} at ${r.band.lo.toFixed(1)}×, the low end of its P/E since ${r.band.from.slice(0, 4)}.</p>${r.flag ? `<div class="note">It rests on the same unusual earnings as the fair value, so treat it as a weak floor.</div>` : ""}` : `<p class="none">Not enough profitable years to know its usual P/E.</p>`}
          <dl class="facts"><div><dt>EPS, past year</dt><dd>${f("pct+", eg)}</dd></div><div><dt>Price, past year</dt><dd>${f("pct+", pg)}</dd></div><div><dt>Next year's EPS estimate</dt><dd>${f("pct+", r.rev90)} in 90 days</dd></div><div><dt>Estimates changed, 30 days</dt><dd>${r.revup} up, ${r.revdn} down</dd></div></dl>
          <p style="margin-top:12px">${ledWords}${has(r.rev90) && r.rev90 < -.03 ? " Estimates are being cut, which moves the support price down." : ""}</p><div id="sur" style="margin-top:14px"></div></div></div></section>
      <section class="sec wrap"><div class="panel" id="p-fund"><h3>Fundamentals</h3><p class="sub">✓ favours the stock, ✕ counts against it, • is average</p><div class="grid" style="margin-top:10px">${["value", "growth", "quality", "safety", "owners"].map(group).join("")}</div></div></section>
      <section class="sec wrap"><div class="two"><div class="panel" id="p-years"><h3>Sales, profit and free cash flow</h3><p class="sub">Billions of US dollars, fiscal years</p><div id="yrs"></div></div>
        <div class="panel" id="p-opt"><h3>Options</h3>${r.vol ? `<p class="big">${VOL[r.vol.sig][0]}</p><p class="sub">The forecast is ${r.vol.fc.toFixed(1)}%${has(r.vol.fcc) ? `, the corrected forecast ${r.vol.fcc.toFixed(1)}%` : ""} and implied volatility ${r.vol.iv.toFixed(1)}%, for ${iso(r.vol.exp)}. ${has(volGap(r)) ? (volSide(r) ? `After the correction and the bid-ask cost, options still look ${volSide(r) > 0 ? "cheap" : "expensive"} by ${Math.abs(volGap(r)).toFixed(1)} points. ` : volGap(r) ? `After the correction and the bid-ask cost, the gap is ${Math.abs(volGap(r)).toFixed(1)} points, too small to count on. ` : "After the correction and the bid-ask cost, no gap is left. ") : ""}${r.vol.sig !== "none" ? (r.vol.robust ? "The reading holds when jump days are capped." : "The reading weakens when jump days are capped.") : ""} Read on ${iso(r.vol.date)}.</p>` : `<p class="none">Volatility Edge has no usable reading from the last 10 days. Wide quotes or earnings before every expiry are the usual reasons.</p>`}
          <dl class="facts"><div><dt>Next earnings</dt><dd>${r.earn ? iso(r.earn) : "–"}${r.earn_est ? ", estimated" : ""}</dd></div><div><dt>20-day volatility</dt><dd>${has(r.hv20) ? r.hv20.toFixed(0) + "%" : "–"}</dd></div><div><dt>Beta</dt><dd>${has(r.beta) ? r.beta.toFixed(2) : "–"}</dd></div><div><dt>Dividend yield</dt><dd>${f("pct2", r.dy)}</dd></div><div><dt>From 52-week high</dt><dd>${f("pct+", r.off_hi)}</dd></div><div><dt>RSI 14</dt><dd>${has(r.rsi) ? r.rsi.toFixed(0) : "–"}</dd></div></dl></div></div></section>
      <section class="sec wrap"><div class="two"><div class="panel" id="p-news"><h3>Headlines ${has(r.news.tone) ? pill(Math.round(50 + r.news.tone / 2)) : ""}</h3><p class="sub">${r.news.n ? `${r.news.pos} positive and ${r.news.neg} negative of ${r.news.n} in three weeks. ▲ and ▼ are an automatic reading of the wording.` : ""}</p><div id="nw"><p class="none">Loading.</p></div></div>
        <div class="panel" id="p-an"><h3>Analysts and short sellers</h3><p class="sub">${r.an.buy + r.an.hold + r.an.sell ? `${r.an.buy} say buy, ${r.an.hold} hold, ${r.an.sell} sell` : "No ratings"}${has(r.an.buy_share_3m) ? `. Three months ago ${Math.round(r.an.buy_share_3m * 100)}% said buy, now ${Math.round(r.an.buy_share * 100)}%.` : ""}</p><div id="tg"></div>
          <dl class="facts"><div><dt>Average target</dt><dd>${money(r.an.target)}, ${f("pct+", r.an.upside)}</dd></div><div><dt>Targets, 60 days</dt><dd>${r.an.raises} raised, ${r.an.cuts} cut</dd></div><div><dt>Ratings, 60 days</dt><dd>${r.an.ups} up, ${r.an.downs} down</dd></div><div><dt>Short interest</dt><dd>${f("pct", r.short.pct)} of the float</dd></div><div><dt>Change in a month</dt><dd>${f("pct+", r.short.chg)}</dd></div><div><dt>Days to cover</dt><dd>${has(r.short.days) ? r.short.days.toFixed(1) : "–"}</dd></div>${r.reddit ? `<div><dt>Reddit, 24 hours</dt><dd>${plural(r.reddit.n, "mention")}, ${r.reddit.prev} before</dd></div>` : ""}</dl><div id="cls"></div></div></div></section>`;

    if (fv0.ok) {
      const gI = $("#f-g"), rI = $("#f-r"), pI = $("#f-p");
      const reset = () => { gI.value = (fv0.g * 100).toFixed(1); rI.value = (fv0.rate * 100).toFixed(2); if (pI) pI.value = r.band.mid; [gI, rI, pI].forEach(fill); };
      const drawF = touched => {
        const o = touched ? { g: gI.value / 100, rateAbs: rI.value / 100, ...(pI ? { pe: +pI.value } : {}) } : {}, v = Model.fairValue(r, CTX, o);
        $("#f-go").textContent = (+gI.value).toFixed(1) + "% a year"; $("#f-ro").textContent = (+rI.value).toFixed(2) + "%"; if (pI) $("#f-po").textContent = (+pI.value).toFixed(1) + "×";
        $("#fvv").innerHTML = `${money(v.v)} <span class="${v.up >= 0 ? "good" : "bad"}" style="font-size:20px">${f("pct+", v.up)}</span>`;
        $("#fvs").textContent = v.n > 1 ? `Middle of ${v.n} methods. ${v.agree === v.n ? "All agree it is " + (v.up >= 0 ? "worth more than" : "worth less than") + " the price." : `${v.agree} of ${v.n} agree with the direction.`}` : "Only one method applies.";
        Charts.range($("#fvr"), { marks: [{ name: "Fair value", v: v.v, main: true }, ...v.methods.filter(m => m.v > 0)], price: r.price, lo: v.lo, hi: v.hi, money, aria: "Fair value by method against the price" });
      };
      reset(); drawF(false);
      for (const e of [gI, rI, pI]) if (e) e.oninput = () => drawF(true);
      $("#f-reset").onclick = () => { reset(); drawF(false); };
    }
    if (has(r.an.target_lo) && has(r.an.target_hi)) Charts.range($("#tg"), { marks: [{ name: "Average", v: r.an.target, main: true }], price: r.price, lo: r.an.target_lo, hi: r.an.target_hi, money, aria: "Range of analyst targets against the price" });

    let d;
    try { d = (await load(r.f))[t]; } catch { if (location.hash === href(t)) $("#chart").innerHTML = `<p class="none">The price history did not load. Check your connection and reopen this stock.</p>`; return; }
    if (location.hash !== href(t)) return;
    const cal = D.meta.cal.slice(d.s), c = d.c, N = c.length, e50 = emaSeries(c, 50), e200 = emaSeries(c, 200), marks = [];
    for (let j = 200; j < N; j++) if (e50[j - 1] != null && e200[j - 1] != null && (e50[j] > e200[j]) !== (e50[j - 1] > e200[j - 1])) marks.push({ i: j, dir: e50[j] > e200[j] ? 1 : -1, at: e200[j] });
    const px = (d.path || []).map(([a, v]) => [Date.parse(a + "T00:00Z") / 864e5 + 719163, v]);
    const epsAt = o => { if (px.length < 2 || o < px[0][0] || o > px[px.length - 1][0] + 1) return null; for (let k = 1; k < px.length; k++) if (o <= px[k][0] + 1) { const [a, x] = px[k - 1], [b, y] = px[k]; return x + (y - x) * clip((o - a) / (b - a), 0, 1); } return null; };
    const drawChart = () => {
      const m = S.chart, conf = SPANS[m], cur = conf[1].some(x => x[0] === S.span[m]) ? S.span[m] : conf[0], len = conf[1].find(x => x[0] === cur)[1];
      let a = Math.max(0, N - 1 - len), ls = [], words = "", key = "", log = false, mk = [];
      if (m === "crosses") {
        ls = [{ name: "50-day EMA", color: "var(--fast)", at: j => e50[j] }, { name: "200-day EMA", color: "var(--slow)", at: j => e200[j] }]; mk = marks; log = len > 600;
        words = has(r.gap) ? `${r.up ? "Uptrend" : "Downtrend"}. The 50-day EMA is ${f("pct", Math.abs(r.gap))} ${r.up ? "above" : "below"} the 200-day. ${crossWords(r)}.${has(r.eta) && r.eta <= 60 ? ` If the price stays at ${money(r.price)}, they cross again in ${etaWords(r)}.`.replace("in next session", "at the next session") : ""}` : `Listed ${plural(r.bars, "session")} ago, so there is no 200-day EMA yet.`;
        key = `<span><i class="ln" style="border-color:var(--price)"></i>Price</span><span><i class="ln" style="border-color:var(--fast)"></i>50-day EMA</span><span><i class="ln" style="border-color:var(--slow)"></i>200-day EMA</span><span><b class="good">▲</b>Golden cross</span><span><b class="bad">▼</b>Death cross</span>`;
      } else if (m === "lines") {
        const q = L(r); log = true;
        if (q) {
          const st = N - q.len, at = k => S.mode === "chan" ? j => j < st ? null : Math.exp(Math.log(q.mid) + q.slope * (j - (N - 1)) + k * q.sd) : j => j < st || q.mid + k * q.sd <= 0 ? null : q.mid + k * q.sd;
          ls = [-3, -2, -1, 0, 1, 2, 3].map(k => ({ name: k === 0 ? (S.mode === "chan" ? "Trend line" : "Average") : lineName(k), color: k === 0 ? "var(--accent)" : "var(--slow)", width: k === 0 ? 2 : 1.5, op: k === 0 ? 1 : .85 - .15 * Math.abs(k), at: at(k), tag: k === 0 ? (S.mode === "chan" ? "Trend" : "Average") : lineName(k) }));
          words = `${f("z", q.z)} from the middle. ${lineWords(r)}. ${S.mode === "chan" ? `Its trend line grows ${f("pct", q.growth)} a year${q.len < 2500 ? `, measured over ${(q.len / 252).toFixed(1)} years because it listed recently` : ""}.` : ""}`;
        } else words = "Listed less than four years ago, so there are no 2,500-day lines yet.";
        key = modeSeg("mode3");
      } else if (r.band && px.length) {
        const first = c.findIndex((_, j) => epsAt(cal[j] + 365) != null && epsAt(cal[j] + 365) > 0); a = Math.max(a, first < 0 ? 0 : first);
        const at = k => j => { const e = epsAt(cal[j] + 365); return e > 0 ? e * r.band[k] : null; };
        ls = [{ name: `Low end, ${r.band.lo.toFixed(1)}×`, color: "var(--good)", at: at("lo"), tag: "EPS support" }, { name: `Usual, ${r.band.mid.toFixed(1)}×`, color: "var(--accent)", at: at("mid"), tag: "Usual P/E" }, { name: `High end, ${r.band.hi.toFixed(1)}×`, color: "var(--bad)", at: at("hi"), tag: "High P/E" }];
        words = `The lines show the next 12 months of ${r.basis === "cash" ? "cash flow" : "EPS"} at its low, usual and high P/E since ${r.band.from.slice(0, 4)}. Rising lines mean growing earnings are lifting the floor.`;
        key = `<span><i class="ln" style="border-color:var(--price)"></i>Price</span><span><i class="ln" style="border-color:var(--good)"></i>EPS support</span><span><i class="ln" style="border-color:var(--accent)"></i>Usual P/E</span><span><i class="ln" style="border-color:var(--bad)"></i>High P/E</span>`;
      } else words = "Not enough profitable years to draw its P/E range.";
      $("#cl").textContent = words; $("#ck").innerHTML = key;
      $("#sp").innerHTML = seg("span", conf[1].map(x => [x[0], x[0]]), cur, "Time span");
      onSeg("span", v => { S.span[m] = v; save(); drawChart(); });
      onSeg("mode3", v => { S.mode = v; save(); drawChart(); });
      $$("#cm button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === m));
      Charts.price($("#chart"), { cal, a, b: N - 1, close: c, lines: ls, marks: mk, log, money: v => v >= 10 ? axis(v) : money(v), aria: `${r.t} price, ${conf[0]}` });
    };
    onSeg("cm", v => { S.chart = v; save(); drawChart(); }); drawChart();
    const yrs = d.years || [];
    if (yrs.length) Charts.columns($("#yrs"), yrs.map(y => ({ name: "FY" + y[0].slice(2, 4), bars: [["Sales", 1, "var(--slow)"], ["Net profit", 2, "var(--accent)"], ["Free cash flow", 3, "var(--good)"]].filter(q => has(y[q[1]])).map(([n, k, col]) => ({ v: y[k], color: col, html: `<b>${y[k] < 0 ? "−" : ""}$${Math.abs(y[k]).toFixed(1)}B</b> ${n}<br>Year to ${esc(iso(y[0]))}` })) })), { fmt: v => (v < 0 ? "−" : "") + "$" + comma(Math.abs(v), Math.abs(v) < 10 && v % 1 ? 1 : 0), aria: "Sales, net profit and free cash flow by fiscal year" }), $("#yrs").insertAdjacentHTML("afterend", `<div class="keyline"><span><i class="sw" style="background:var(--slow)"></i>Sales</span><span><i class="sw" style="background:var(--accent)"></i>Net profit</span><span><i class="sw" style="background:var(--good)"></i>Free cash flow</span></div>`);
    else $("#yrs").innerHTML = `<p class="none">No yearly figures.</p>`;
    const sur = d.sur || [], beats = sur.filter(q => q[1] >= q[2]).length;
    if (sur.length) $("#sur").innerHTML = `<h3>Beat estimates in ${beats} of the last ${sur.length} quarters</h3><div class="scroll" style="margin-top:8px"><table><thead><tr><th class="l">Quarter to</th>${sur.map(q => `<th>${esc(isoShort(q[0]))}</th>`).join("")}</tr></thead><tbody><tr><td class="l">Reported</td>${sur.map(q => `<td class="${q[1] >= q[2] ? "good" : "bad"}">${un(q[1], 2)}</td>`).join("")}</tr><tr><td class="l">Expected</td>${sur.map(q => `<td>${un(q[2], 2)}</td>`).join("")}</tr></tbody></table></div>`;
    const nw = d.news || [];
    $("#nw").innerHTML = nw.length ? `<ul class="news">${nw.map(q => { const link = /^https:\/\//.test(q.u || ""), w = q.s > .1 ? ["▲", "good", "Positive"] : q.s < -.1 ? ["▼", "bad", "Negative"] : ["•", "sub", "Neutral"]; return `<li><span class="${w[1]}" aria-label="${w[2]}">${w[0]}</span><span>${link ? `<a href="${esc(q.u)}" target="_blank" rel="noopener">${esc(q.h)}</a>` : esc(q.h)}<i>${esc(q.p)}, ${new Date(q.t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</i></span></li>`; }).join("")}</ul>` : `<p class="none">No headline named this company in the last three weeks.</p>`;
    const cl = (d.calls || []).filter(q => q.firm).slice(0, 5);
    if (cl.length) $("#cls").innerHTML = `<h3 style="margin-top:16px">Latest calls</h3><ul class="check">${cl.map(q => { const up = q.act === "up" || (q.pt && q.prev && q.pt > q.prev), dn = q.act === "down" || (q.pt && q.prev && q.pt < q.prev); return `<li><span class="d ${up ? "good" : dn ? "bad" : ""}">${up ? "▲" : dn ? "▼" : "•"}</span><span>${esc(q.firm)}<small>${new Date(q.t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${esc(q.to || "")}</small></span><b>${q.pt ? money(q.pt) : ""}${q.prev && q.pt && q.prev !== q.pt ? `<small>from ${money(q.prev)}</small>` : ""}</b></li>`; }).join("")}</ul>`;
  }

  /* ---------- Method ---------- */
  function method() {
    const m = D.meta, th = k => { const q = M[k].rule({ sector: "Technology" }, CTX); return q; };
    main.innerHTML = `<section class="band slim"><div class="wrap"><h1>How each number is worked out</h1><p>Closing prices of ${iso(m.asof)}. Built ${iso(m.built.slice(0, 10))} at ${m.built.slice(11, 16)} UTC.</p></div></section><section class="sec wrap method">
      <h2>The list</h2><p>${m.universe} US-listed stocks and ADRs worth $50 billion or more, from ${m.source === "saved list" ? "the saved Volatility Edge list" : "TradingView's screener"}. Companies enter and leave as their value changes.</p>
      <h2>EMA crosses</h2><p>EMAs of the daily close, split-adjusted and not dividend-adjusted, calculated the way TradingView does. The time to the next cross assumes the price stays at its last close, which gives an exact answer because both averages then close a fixed share of their distance to the price each day.</p>
      <h2>2,500-day lines</h2><p><b>Trend channel:</b> a straight line fitted to the logarithm of the last 2,500 closes, about ten years. σ is the standard deviation of the closes around that line. <b>Flat average:</b> the simple average of the same closes with plain standard deviation bands. A stock is closing in when it is within 0.25σ of a line and has moved toward it over five sessions. Stocks with 1,000 to 2,499 closes use what they have. Past crossings use only what was known that day.</p>
      <h2>Fair value</h2><p>All methods start from analysts' EPS for the next 12 months. The result is the middle of those that apply.</p><ul>
      <li><b>Discounted earnings:</b> growth for five years, fading to 3% by year ten, then 3% for good. The part of earnings needed to pay for growth (growth ÷ return on equity) is held back. The discount rate is the 10-year Treasury yield, ${(m.rf * 100).toFixed(2)}%, plus the stock's beta × 4.6%, with beta pulled toward 1.</li>
      <li><b>Its usual P/E:</b> the median of price ÷ the next 12 months of EPS since about 2022. Past years use income without one-offs, scaled to match the analysts' basis.</li><li><b>Sector P/E:</b> the middle forward P/E of its sector on this list.</li><li><b>Graham formula:</b> EPS × (8.5 + 2 × growth) × 4.4 ÷ bond yield, with growth capped at 10%.</li></ul>
      <p>Growth is the middle one of three readings: next year's EPS growth, next year's sales growth and past sales growth, capped at 20%. Property companies use operating cash flow per share. Berkshire is left out.</p>
      <h2>EPS support</h2><p>Next year's EPS × the P/E the stock has traded above 90% of the time since about 2022. It moves when estimates move, so check whether they are rising.</p>
      <h2>Scores and colours</h2><p>Each number scores 0 to 100. A score of 66 or more is green and one below 34 is red. Forward P/E and EV/EBITDA are green when at least 3% below the sector's middle and red when more than 18% above it. The other numbers change colour here:</p><ul>${["vsown", "fcfy", "up", "rg", "rcagr", "epsg1", "geps", "rev90", "om", "roic", "roe", "fcfm", "nde", "icov", "floor", "led", "shr"].map(k => { const [g, b] = Model.edges(th(k)), low = g < b; return `<li>${esc(M[k].n)}: green ${low ? "below" : "above"} ${f(M[k].f, g)}, red ${low ? "above" : "below"} ${f(M[k].f, b)}</li>`; }).join("")}</ul><p>Utilities, pipelines and property companies get looser debt thresholds. A low P/E on unusually high earnings cannot score green for value.</p>
      <h2>Shortlist</h2><p>Three lists made by fixed rules at every update. Nobody picks the stocks by hand. They always use the default assumptions, whatever you set on the Fundamentals page.</p><ul>
      <li><b>Long-term:</b> score of 75 or more, at least 10% below fair value with three of four methods agreeing, 5% or more below what its own usual P/E implies, a next-year EPS estimate that hasn't fallen in 90 days, more estimates raised than cut in 30 days, a price above its 50-day EMA, and no orange mark.</li>
      <li><b>Swing:</b> 50-day EMA above the 200-day, price above the 200-day, relative strength of 90 or more, long-term score of 70 or more, the same two tests on estimates, and no orange mark. Golden crosses are not used: they lagged the average stock.</li>
      <li><b>Options:</b> that day's reading, taken during market hours, with at least 500 contracts open at the strike. The corrected forecast must differ from the price of volatility by 3 points and 10%, after half the bid-ask spread.</li></ul>
      <p>The arguments for and against are written from the same data by fixed rules, strongest first. A pick counts as bought at the close after it appears. Its results after 20, 60, 120 and 250 sessions are compared with the average of every stock that was on the list that day, including those that have left since. A stock that drops off and returns within 20 sessions is the same pick. Option picks are right when the volatility that follows is above the price paid, or below the price received.</p>
      <p>The 5.6 points quoted for strong stocks come from the monthly record of companies already worth $20 billion at the time. The rule was chosen from about 30 that were tried, which flatters it too. The two funds are MTUM since 2013 and SPMO since 2015, against SPY.</p>
      <h2>Put spreads</h2><p>The list is made once a day while the market is open. It covers US listings worth $30 billion or more, foreign companies included, so it is wider than the rest of the site.</p><ul>
      <li><b>Step 1, the stock:</b> implied volatility of 30% to 55%, a 200-week average higher than it was 13 weeks ago, and options that trade at least as often as the level you pick. That is the average over the last full month, from the Options Clearing Corporation. The checklist wants the 20, 50 and 200-period averages all rising, but a stock that has just dropped to support nearly always fails that on the short ones. So the list shows the daily averages without requiring them.</li>
      <li><b>Step 2, the entry:</b> near support means from 5% below the 200-week average to 10% above it, and getting close means up to 25% above it. Near support, stocks that are up over five sessions or have raised volatility come first, then the closest. Volatility counts as raised when it is above 70% of the past year's 20-day readings.</li>
      <li><b>Step 3, the spread:</b> the expiry closest to 30 days that ends before the next earnings report, from 18 to 45 days. The best fit is as wide as three limits allow: $5, a $500 loss, and 0.6 of the stock's expected move. Among those it is the one closest to a 75% chance of profit, allowing for the cost of trading it. Half the risk is at most half as wide. Safer sits further below the price, with a chance of up to 85%.</li></ul>
      <p>Credits are the middle of the bid and ask. The odds are Black-Scholes at each option's own implied volatility. That volatility is for the expiry used, which leaves out earnings, so it can be lower than the figure your broker shows. The alert price is where closing would cost twice the credit in a week if volatility stayed the same. A jump in volatility brings it closer.</p>
      <p>The test opened one 28-day spread a week on every stock that passed step 1 that day, 63,217 in all, with the checklist's exits and 5% of the credit lost to trading costs each way. Old option prices aren't available, so they were modelled with a formula that explains 90% of the differences between the real implied volatilities of 231 stocks on 31 December 2026. Near support, results beat the average stock of the same month by $6 per $100 collected, which is borderline evidence (t 2.1). <code>research/put_spreads.py</code> repeats it.</p>
      <h2>Volatility forecasts</h2><p>The <b>forecast</b> blends the stock's own volatility over 10, 20, 60 and 250 days, like the Volatility Edge indicator. It includes past earnings jumps, but the options checked expire before the next report, and volatile spells fade. So it runs high for volatile stocks. The <b>corrected forecast</b> is 1.38 × (forecast × the same forecast with jump days capped)<sup>0.451</sup>, adjusted for the trading days left before expiry. For stocks with a forecast of 35% or more, from 2008 to 2026, the forecast averaged 52% and the corrected one 45%, and 46% followed. Weeks with earnings were left out of that test, going by unusual volume.</p>
      <h2>Mood</h2><p>45% analysts (ratings, targets, changes in 60 days), 40% headlines, 15% short interest. Where Yahoo has no usable short interest, as for several big banks, the other two carry the score. Yahoo's list of analyst changes can run weeks behind, so recent ones are also read from headlines. Headline tone is a word-and-pattern score on headlines that name the company, so it misses sarcasm and context. On 100 headlines read by hand it matched 77 times and was flatly wrong once. Some rules were adjusted on that same sample, so expect a little worse. ${m.reddit ? "Reddit counts come from ApeWisdom and show attention only, so they are not part of the score. Tickers that are everyday words (ALL, NOW, ICE) have no count." : "Reddit counts were not available for this update."}</p>
      <h2>Sources</h2><p>Prices, statements, estimates, ratings and headlines: Yahoo Finance. Options readings: the Volatility Edge screen in the same repository. Option volumes: the Options Clearing Corporation. ${m.stale && Object.keys(m.stale).length ? "Some stocks are on earlier data because Yahoo refused a request: " + esc([...new Set(Object.values(m.stale).flat())].slice(0, 30).join(", ")) + "." : ""} Yahoo's figures can be late or wrong, so check the company's filing before acting on one. This is a research tool, not advice.</p></section>`;
  }

  /* ---------- search, stars, routing ---------- */
  const find = $("#find"), fl = $("#find-list");
  let hits = [], sel = 0;
  const closeFind = () => { fl.hidden = true; find.setAttribute("aria-expanded", "false"); };
  const drawFind = () => { fl.innerHTML = hits.map((r, i) => `<li role="option" id="fo-${i}" aria-selected="${i === sel}" data-t="${esc(r.t)}"><b>${esc(r.t)}</b><span>${name(r)}</span></li>`).join(""); fl.hidden = !hits.length; find.setAttribute("aria-expanded", String(!!hits.length)); find.setAttribute("aria-activedescendant", hits.length ? "fo-" + sel : ""); };
  const go = t => { find.value = ""; closeFind(); find.blur(); location.hash = href(t); };
  find.oninput = () => { const q = find.value.trim().toLowerCase(); hits = !q || !R ? [] : R.map(r => { const t = r.t.toLowerCase(), n = r.full.toLowerCase(); return [t === q ? 0 : t.startsWith(q) ? 1 : n.startsWith(q) ? 2 : n.includes(" " + q) ? 3 : n.includes(q) || t.includes(q) ? 4 : 9, r]; }).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0] || b[1].mcap - a[1].mcap).slice(0, 8).map(x => x[1]); sel = 0; drawFind(); };
  find.onkeydown = e => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); sel = (sel + (e.key === "ArrowDown" ? 1 : -1) + hits.length) % (hits.length || 1); drawFind(); } else if (e.key === "Enter" && hits[sel]) go(hits[sel].t); else if (e.key === "Escape") closeFind(); };
  find.onblur = () => setTimeout(closeFind, 150);
  fl.onpointerdown = e => { const li = e.target.closest("li"); if (li) { e.preventDefault(); go(li.dataset.t); } };
  document.addEventListener("click", e => {
    const s = e.target.closest("[data-star]");
    if (s) { const t = s.dataset.star, i = S.stars.indexOf(t); i < 0 ? S.stars.push(t) : S.stars.splice(i, 1); save(); const on = i < 0; $$(`[data-star="${CSS.escape(t)}"]`).forEach(b => { b.setAttribute("aria-pressed", on); b.textContent = b.classList.contains("star") ? (on ? "★" : "☆") : on ? "★ Starred" : "☆ Star"; }); }
    const p = e.target.closest("[data-pre]");
    if (p) { S.filters = []; S.sector = ""; applyPreset(p.dataset.pre); if (location.hash === "#screener") route(); }
  });
  const VIEWS = { today, shortlist, spreads, screener, crosses, lines, fundamentals, method };
  function route() {
    const h = location.hash.slice(1) || "today", st = h.startsWith("s-"), v = st ? null : VIEWS[h] ? h : "today";
    Charts.clear();
    if (v) { if (v !== "method") backTo = v; VIEWS[v](); } else stock(decodeURIComponent(h.slice(2)));
    $$("#tabs a").forEach(a => { const on = a.getAttribute("href") === "#" + (v || backTo); on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); if (on && a.offsetParent) { const T = $("#tabs"), x = a.offsetLeft - T.offsetLeft; if (x < T.scrollLeft || x + a.offsetWidth > T.scrollLeft + T.clientWidth) T.scrollLeft = x - 60; } });
    scrollTo(0, 0);
  }
  addEventListener("hashchange", () => { if (R) route(); });

  const start = kept => { if (kept && kept.S) Object.assign(S, kept.S); Promise.all([fetch("data/stocks.json").then(r => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); }), fetch("data/shortlist.json").then(r => r.ok ? r.json() : null).catch(() => null)]).then(([j, sl]) => {
    D = j; R = j.rows; R.forEach(r => { BY[r.t] = r; }); SL = sl; recalc();
    if (SL) for (const k in LIST) for (const c of SL.lists[k]) ON.set(c.t, [...(ON.get(c.t) || []), k]);
    $("#foot").innerHTML = `${R.length} stocks. Closing prices of ${iso(D.meta.asof)}. Data from Yahoo Finance${D.meta.reddit ? ", ApeWisdom" : ""} and the Volatility Edge screen. Estimates for research, not advice. <a href="#method">How it works</a>`;
    route();
  }).catch(e => { $("#main h1").textContent = "The stock data did not load"; $("#load").textContent = "Check your connection and reload the page. (" + e.message + ")"; }); };
  const hot = window.claude && window.claude.hot;
  if (hot && hot.snapshot) hot.snapshot(() => ({ S }));
  hot && hot.ready ? hot.ready(start) : start(hot && hot.data);
})();
