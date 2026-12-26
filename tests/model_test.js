// node tests/model_test.js
const assert = require("node:assert/strict"), M = require("../site/model.js");
const base = { t: "X", sector: "Technology", price: 100, ntm: 5, g: 0.08, roe: 0.25, beta: 1, band: { lo: 14, mid: 20, hi: 26 }, news: {}, an: {}, short: {}, gap: 0.02, gap5: 0.01, up: true, vs50: 0.01, vs200: 0.03, rs: 60, off_hi: -0.05, sent: 10, peak: 1.2, bars: 3000, fpe: 20 };
const rows = [base, { ...base, t: "Y", fpe: 30 }, { ...base, t: "Z", fpe: 10, peak: 6 }, { ...base, t: "BRK-A" }].map(r => ({ ...r }));
const ctx = M.apply(rows, { rf: 0.045 });

// fair value by hand
const rate = 0.045 + (0.33 + 0.67) * 0.046, ret = 0.25; let e = 5, v = 0;
for (let t = 1; t <= 10; t++) { const n = t < 5 ? 0.08 : 0.08 + (0.03 - 0.08) * (t - 4) / 6; v += e * (1 - n / ret) / (1 + rate) ** t; e *= 1 + n; }
v += e * (1 - 0.03 / 0.25) / (rate - 0.03) / (1 + rate) ** 10;
const m = Object.fromEntries(rows[0].fv.methods.map(x => [x.id, x.v]));
assert.ok(Math.abs(m.dcf - v) < 1e-9); assert.equal(m.own, 100); assert.equal(m.peer, 5 * ctx.sector.Technology.fpe);
assert.ok(Math.abs(m.graham - 5 * (8.5 + 16) * 4.4 / 5.5) < 1e-9);
assert.equal(rows[0].fv.v, M.median(Object.values(m)));

// sliders move it the right way
const at = o => M.fairValue(rows[0], ctx, o).v;
assert.ok(at({ rateAbs: 0.12 }) < at({ rateAbs: 0.08 })); assert.ok(at({ g: 0.15 }) > at({ g: 0.02 })); assert.ok(at({ pe: 30 }) >= at({ pe: 10 }));

// a low P/E on peak earnings is flagged and never green, and Berkshire has no fair value
assert.equal(rows[2].flag, "peak"); assert.ok(rows[2].pts.fpe <= 50 && rows[2].pts.up <= 50); assert.equal(rows[3].fv.ok, false);
// colours: thresholds work in both directions
assert.equal(M.colour(M.points({ ...base, fcfy: 0.06 }, "fcfy", ctx)), "good"); assert.equal(M.colour(M.points({ ...base, nde: 5 }, "nde", ctx)), "bad");
assert.equal(M.points({ ...base, sector: "Utilities", nde: 5 }, "nde", ctx) > 34, true);
for (const r of rows) for (const k of ["lt", "trend", "moodp", "score"]) if (r[k] !== null) assert.ok(r[k] >= 0 && r[k] <= 100);
// the levels quoted on the Method page are where the colour really changes
for (const k of ["fcfy", "nde", "floor", "shr", "rev90"]) {
  const t = M.M[k].rule({ sector: "Technology" }, ctx), [g, b] = M.edges(t), e = (t[1] - t[0]) * 1e-6, at = v => M.colour(M.points(k === "floor" ? { ...base, floor: 100 / (1 + v) } : { ...base, [k]: v }, k, ctx));
  assert.deepEqual([at(g + e), at(g - e), at(b + e), at(b - e)], ["good", "mid", "mid", "bad"], k);
}
console.log("model tests passed");
