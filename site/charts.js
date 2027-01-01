/* Small SVG charts. Each one is drawn at its container's width and redrawn when that changes. */
const Charts = (() => {
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const day = o => new Date((o - 719163) * 864e5);
  const fmtDay = (o, y = true) => day(o).toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short", ...(y ? { year: "numeric" } : {}) });
  const n1 = x => +x.toFixed(1);
  const tip = document.getElementById("tip");
  let owner = null;
  function showTip(e, html, from) {
    tip.innerHTML = html; tip.hidden = false; owner = from;
    const w = tip.offsetWidth, h = tip.offsetHeight, pad = 14;
    let x = e.clientX + pad, y = e.clientY - h - pad;
    if (x + w > innerWidth - 8) x = Math.max(8, e.clientX - w - pad);
    if (y < 8) y = e.clientY + pad;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  const hideTip = () => { tip.hidden = true; owner = null; };
  addEventListener("scroll", hideTip, { passive: true, capture: true });
  addEventListener("pointerdown", e => { if (owner && !owner.contains(e.target)) hideTip(); });

  const live = new Map();
  const ro = new ResizeObserver(es => { for (const e of es) { const d = live.get(e.target); if (!e.target.isConnected) { ro.unobserve(e.target); live.delete(e.target); } else if (d && Math.abs(d.w - e.contentRect.width) > 1) { d.w = e.contentRect.width; d.draw(d.w); } } });
  function mount(el, draw) { const w = el.clientWidth || 320; live.set(el, { w, draw }); draw(w); ro.observe(el); }
  function clear() { for (const el of live.keys()) ro.unobserve(el); live.clear(); hideTip(); }

  function ticks(lo, hi, n) {
    const span = hi - lo || 1, raw = span / n, p = 10 ** Math.floor(Math.log10(raw)), f = raw / p;
    const step = p * (f < 1.5 ? 1 : f < 3.5 ? 2 : f < 7.5 ? 5 : 10), out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-6; v += step) out.push(+v.toPrecision(12));
    return out;
  }
  function logTicks(lo, hi, n) {
    const all = [];
    for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) for (const m of [1, 1.5, 2, 3, 5, 7]) { const v = m * 10 ** e; if (v >= lo && v <= hi) all.push(v); }
    if (all.length < 3) return ticks(lo, hi, n);
    const k = Math.ceil(all.length / n);
    return all.filter((_, i) => i % k === 0);
  }
  const path = pts => { let d = "", on = false; for (const [x, y] of pts) { if (y == null || !isFinite(y)) { on = false; continue; } d += (on ? "L" : "M") + n1(x) + " " + n1(y); on = true; } return d; };
  function dateTicks(cal, a, b, w) {
    const n = (cal[b] - cal[a]) * 252 / 365, out = [], every = n > 1500 ? 24 : n > 700 ? 12 : n > 380 ? 6 : n > 180 ? 3 : 1;
    const want = Math.max(3, Math.floor(w / 62));
    let last = null;
    for (let i = a; i <= b; i++) {
      const d = day(cal[i]), key = d.getUTCFullYear() * 12 + d.getUTCMonth();
      if (last !== null && key !== last && d.getUTCMonth() % Math.min(every, 12) === 0 && (every < 24 || d.getUTCFullYear() % 2 === 0)) out.push([i, d]);
      last = key;
    }
    const k = Math.ceil(out.length / want);
    return out.filter((_, i) => i % k === 0).map(([i, d]) => [i, d.getUTCMonth() === 0 || every >= 12 ? String(d.getUTCFullYear()) : d.toLocaleDateString("en-GB", { timeZone: "UTC", month: "short" })]);
  }

  /* share of the list in an uptrend, week by week */
  function breadth(el, data) {
    const pts = data.map(([d, on, n]) => ({ d, v: 100 * on / n, on, n }));
    mount(el, w => {
      const h = Math.max(210, Math.min(300, w * 0.42)), L = 40, R = 56, T = 14, B = 26, iw = w - L - R, ih = h - T - B;
      const X = i => L + iw * i / (pts.length - 1), Y = v => T + ih * (1 - v / 100);
      const line = path(pts.map((p, i) => [X(i), Y(p.v)])), last = pts[pts.length - 1];
      let s = `<svg viewBox="0 0 ${w} ${h}" height="${h}" role="img" aria-label="Share of the list in an uptrend each week. Latest ${Math.round(last.v)}%.">`;
      for (const v of [25, 50, 75]) s += `<line x1="${L}" x2="${w - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--ink)" stroke-opacity=".16"/><text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end">${v}%</text>`;
      let seen = null;
      pts.forEach((p, i) => { const y = p.d.slice(0, 4); if (seen !== null && y !== seen && X(i) < w - R - 20) s += `<text x="${n1(X(i))}" y="${h - 6}" text-anchor="middle">${y}</text>`; seen = y; });
      s += `<path d="${line}L${n1(X(pts.length - 1))} ${T + ih}L${L} ${T + ih}Z" fill="var(--bg)" fill-opacity=".34"/><path d="${line}" fill="none" stroke="var(--ink)" stroke-width="2" stroke-linejoin="round"/>`;
      s += `<circle cx="${n1(X(pts.length - 1))}" cy="${n1(Y(last.v))}" r="6" fill="var(--accent)" stroke="var(--sky)" stroke-width="2"/><text class="on" x="${n1(X(pts.length - 1) + 11)}" y="${n1(Y(last.v) + 6)}" style="font-size:18px">${Math.round(last.v)}%</text>`;
      s += `<line class="cx" y1="${T}" y2="${T + ih}" stroke="var(--ink)" stroke-opacity="0"/></svg>`;
      el.innerHTML = s;
      const svg = el.firstChild, cx = svg.querySelector(".cx");
      svg.style.touchAction = "pan-y";
      svg.onpointermove = e => { const b = svg.getBoundingClientRect(), i = Math.max(0, Math.min(pts.length - 1, Math.round((e.clientX - b.left - L) / iw * (pts.length - 1)))), p = pts[i]; cx.setAttribute("x1", X(i)); cx.setAttribute("x2", X(i)); cx.setAttribute("stroke-opacity", ".5"); showTip(e, `<b>${p.on} of ${p.n}</b> stocks in an uptrend<br>Week to ${esc(new Date(p.d + "T00:00Z").toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }))}`, svg); };
      svg.onpointerleave = () => { cx.setAttribute("stroke-opacity", "0"); hideTip(); };
    });
  }

  /* golden crosses up, death crosses down, per week */
  function weekly(el, data) {
    mount(el, w => {
      const n = Math.min(data.length, Math.floor((w - 34) / 6.5)), d = data.slice(-n), h = 220, L = 30, T = 10, B = 24, ih = h - T - B, iw = w - L;
      const top = Math.max(4, ...d.map(x => x[1])), bot = Math.max(4, ...d.map(x => x[2])), Y = v => T + ih * (top - v) / (top + bot), step = iw / n, bw = Math.max(3, Math.min(16, step - 2));
      let s = `<svg viewBox="0 0 ${w} ${h}" height="${h}" role="img" aria-label="Golden and death crosses per week over the last ${n} weeks">`;
      for (const v of ticks(-bot, top, 4)) s += `<line x1="${L}" x2="${w}" y1="${n1(Y(v))}" y2="${n1(Y(v))}" stroke="var(--line)" ${v === 0 ? 'stroke="var(--ink2)"' : ""}/><text x="${L - 6}" y="${n1(Y(v) + 4)}" text-anchor="end">${Math.abs(v)}</text>`;
      let seen = null, lastX = -99;
      d.forEach(([day0, up, dn], i) => {
        const x = L + step * i + (step - bw) / 2, m = day0.slice(0, 7);
        if (up) s += `<path d="M${n1(x)} ${n1(Y(0) - 1)}V${n1(Y(up) + 3)}q0 -3 3 -3h${n1(bw - 6 > 0 ? bw - 6 : 0)}q3 0 3 3V${n1(Y(0) - 1)}Z" fill="var(--good)"/>`;
        if (dn) s += `<path d="M${n1(x)} ${n1(Y(0) + 1)}V${n1(Y(-dn) - 3)}q0 3 3 3h${n1(bw - 6 > 0 ? bw - 6 : 0)}q3 0 3 -3V${n1(Y(0) + 1)}Z" fill="var(--bad)"/>`;
        if (seen !== null && m !== seen && (+m.slice(5) - 1) % (step * 13 < 60 ? 6 : 3) === 0 && x < w - 30) { s += `<text x="${n1(x)}" y="${h - 6}">${esc(new Date(day0 + "T00:00Z").toLocaleDateString("en-GB", { timeZone: "UTC", month: "short", ...(m.endsWith("-01") || lastX < 0 ? { year: "numeric" } : {}) }))}</text>`; lastX = x; }
        seen = m;
      });
      el.innerHTML = s + "</svg>";
      const svg = el.firstChild;
      svg.onpointermove = e => { const b = svg.getBoundingClientRect(), i = Math.floor((e.clientX - b.left - L) / step), x = d[i]; if (!x) return hideTip(); showTip(e, `<b>${x[1]}</b> golden, <b>${x[2]}</b> death<br>Week to ${esc(new Date(x[0] + "T00:00Z").toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }))}`, svg); };
      svg.onpointerleave = hideTip;
    });
  }

  /* every stock as a dot on the sigma scale */
  function strip(el, items, onPick) {
    mount(el, w => {
      const r = w < 520 ? 3.6 : 4.6, X = z => w * (Math.max(-3.9, Math.min(4.9, z)) + 4) / 9, placed = [], T = 26;
      let half = 0;
      for (const it of [...items].sort((a, b) => a.z - b.z)) {
        const x = X(it.z); let y = 0;
        for (let k = 0; ; k++) { y = (k % 2 ? 1 : -1) * Math.ceil(k / 2) * r * 0.9; if (!placed.some(p => (p.x - x) ** 2 + (p.y - y) ** 2 < (2 * r + 1.2) ** 2)) break; }
        placed.push({ x, y, it }); half = Math.max(half, Math.abs(y));
      }
      const mid = T + half + r + 6, h = mid + half + r + 34;
      let s = `<svg viewBox="0 0 ${w} ${h}" height="${h}" role="img" aria-label="Each stock placed by its distance from the middle line in standard deviations">`;
      for (let k = -3; k <= 4; k++) s += `<line x1="${n1(X(k))}" x2="${n1(X(k))}" y1="${T - 6}" y2="${h - 24}" stroke="var(--ink)" stroke-opacity="${k === 0 ? .6 : .2}"/><text x="${n1(X(k))}" y="${h - 6}" text-anchor="middle" class="${k === 0 ? "on" : ""}">${k === 0 ? "Middle" : (k > 0 ? "+" : "−") + Math.abs(k) + "σ"}</text>`;
      for (const p of placed) s += `<circle cx="${n1(p.x)}" cy="${n1(mid + p.y)}" r="${r}" fill="${p.it.hot ? "var(--accent)" : "var(--ink)"}" fill-opacity="${p.it.hot ? 1 : .62}" stroke="var(--sky)" stroke-width="1"/>`;
      el.innerHTML = s + `<circle class="hit" r="${r + 3}" fill="none" stroke="var(--ink)" stroke-width="2" visibility="hidden"/></svg>`;
      const svg = el.firstChild, ring = svg.querySelector(".hit");
      const near = e => { const b = svg.getBoundingClientRect(), px = e.clientX - b.left, py = e.clientY - b.top; let best = null, bd = 24 ** 2; for (const p of placed) { const d = (p.x - px) ** 2 + (mid + p.y - py) ** 2; if (d < bd) { bd = d; best = p; } } return best; };
      svg.onpointermove = e => { const p = near(e); if (!p) { ring.setAttribute("visibility", "hidden"); return hideTip(); } ring.setAttribute("cx", p.x); ring.setAttribute("cy", mid + p.y); ring.setAttribute("visibility", "visible"); showTip(e, p.it.html, svg); };
      svg.onpointerleave = () => { ring.setAttribute("visibility", "hidden"); hideTip(); };
      svg.onclick = e => { const p = near(e); if (p && e.pointerType !== "touch") onPick(p.it.t); };
      svg.style.cursor = "pointer";
    });
  }

  /* quality of the business against upside to fair value */
  function scatter(el, items, onPick) {
    mount(el, w => {
      const h = w < 560 ? 340 : 400, L = 34, R = 10, T = 22, B = 42, iw = w - L - R, ih = h - T - B, x0 = -0.6, x1 = 0.8;
      const X = v => L + iw * (Math.max(x0, Math.min(x1, v)) - x0) / (x1 - x0), Y = v => T + ih * (1 - v / 100);
      const hot = p => p.x >= .15 && p.y >= 70 && !p.flag;
      let s = `<svg viewBox="0 0 ${w} ${h}" height="${h}" role="img" aria-label="Business score against upside to fair value"><rect x="${n1(X(.15))}" y="${T}" width="${n1(X(x1) - X(.15))}" height="${n1(Y(70) - T)}" fill="var(--bg)" fill-opacity=".34" rx="10"/>`;
      for (const v of [0, 25, 50, 75, 100]) s += `<line x1="${L}" x2="${w - R}" y1="${n1(Y(v))}" y2="${n1(Y(v))}" stroke="var(--ink)" stroke-opacity=".15"/><text x="${L - 6}" y="${n1(Y(v) + 4)}" text-anchor="end">${v}</text>`;
      for (const v of w < 560 ? [-.5, 0, .5] : [-.5, -.25, 0, .25, .5, .75]) s += `<text x="${n1(X(v))}" y="${h - 22}" text-anchor="middle">${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v * 100)}%</text>`;
      s += `<line x1="${n1(X(0))}" x2="${n1(X(0))}" y1="${T}" y2="${n1(Y(0))}" stroke="var(--ink)" stroke-opacity=".55"/><text x="${n1(L + iw / 2)}" y="${h - 4}" text-anchor="middle">Upside to fair value${w > 560 ? " (dots at the edges are beyond the scale)" : ""}</text><text x="${L - 26}" y="12">Business score</text>`;
      const P = items.map(p => ({ ...p, px: X(p.x), py: Y(p.y) })).sort((a, b) => hot(a) - hot(b));
      for (const p of P) s += `<circle cx="${n1(p.px)}" cy="${n1(p.py)}" r="${w < 560 ? 4 : 5}" fill="${hot(p) ? "var(--accent)" : "var(--ink)"}" fill-opacity="${hot(p) ? 1 : p.flag ? .22 : .5}" stroke="var(--sky)" stroke-width="1"/>`;
      const boxes = [];
      for (const p of P.filter(hot).sort((a, b) => (b.x + b.y / 100) - (a.x + a.y / 100))) {
        const tw = p.t.length * 8.4 + 4, opts = [[p.px + 8, p.py + 4], [p.px - tw - 6, p.py + 4], [p.px - tw / 2, p.py - 9], [p.px - tw / 2, p.py + 18]];
        for (const [bx, by] of opts) { const b = [bx, by - 11, bx + tw, by + 3]; if (b[0] < L || b[2] > w || b[1] < 14 || boxes.some(o => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]) || P.some(o => o !== p && o.px > b[0] - 4 && o.px < b[2] + 4 && o.py > b[1] - 3 && o.py < b[3] + 3)) continue; boxes.push(b); s += `<text class="on" x="${n1(bx)}" y="${n1(by)}">${esc(p.t)}</text>`; break; }
      }
      el.innerHTML = s + `<circle class="hit" r="9" fill="none" stroke="var(--ink)" stroke-width="2" visibility="hidden"/></svg>`;
      const svg = el.firstChild, ring = svg.querySelector(".hit");
      const near = e => { const b = svg.getBoundingClientRect(), qx = e.clientX - b.left, qy = e.clientY - b.top; let best = null, bd = 26 ** 2; for (const p of P) { const d = (p.px - qx) ** 2 + (p.py - qy) ** 2; if (d < bd) { bd = d; best = p; } } return best; };
      svg.onpointermove = e => { const p = near(e); if (!p) { ring.setAttribute("visibility", "hidden"); return hideTip(); } ring.setAttribute("cx", p.px); ring.setAttribute("cy", p.py); ring.setAttribute("visibility", "visible"); showTip(e, p.html, svg); };
      svg.onpointerleave = () => { ring.setAttribute("visibility", "hidden"); hideTip(); };
      svg.onclick = e => { const p = near(e); if (p && e.pointerType !== "touch") onPick(p.t); };
      svg.style.cursor = "pointer";
    });
  }

  /* groups: [{name, bars:[{v, label, color, html}]}] with an optional reference line */
  function columns(el, groups, { fmt, ref, height = 230, aria = "" }) {
    mount(el, w => {
      const h = height, L = 44, T = 22, B = 40, iw = w - L, ih = h - T - B, all = groups.flatMap(g => g.bars.map(b => b.v)).concat(ref ? [ref.v] : []), hi = Math.max(0, ...all) * 1.08 || 1, lo = Math.min(0, ...all) * 1.15;
      const Y = v => T + ih * (hi - v) / (hi - lo), gw = iw / groups.length;
      let s = `<svg viewBox="0 0 ${w} ${h}" height="${h}" role="img" aria-label="${esc(aria)}">`;
      for (const v of ticks(lo, hi, 4)) s += `<line x1="${L}" x2="${w}" y1="${n1(Y(v))}" y2="${n1(Y(v))}" stroke="${v === 0 ? "var(--ink2)" : "var(--line)"}"/><text x="${L - 7}" y="${n1(Y(v) + 4)}" text-anchor="end">${esc(fmt(v))}</text>`;
      if (ref) s += `<line x1="${L}" x2="${w}" y1="${n1(Y(ref.v))}" y2="${n1(Y(ref.v))}" stroke="var(--ink2)" stroke-width="1.5" stroke-dasharray="6 4"/>`;
      const hits = [];
      groups.forEach((g, i) => {
        const n = g.bars.length, bw = Math.min(24, (gw - 12) / n - 2), x0 = L + gw * i + (gw - n * (bw + 2)) / 2;
        g.bars.forEach((b, j) => {
          const x = x0 + j * (bw + 2), y = Y(Math.max(0, b.v)), hh = Math.abs(Y(b.v) - Y(0)), r = Math.min(4, bw / 2, hh);
          s += b.v >= 0 ? `<path d="M${n1(x)} ${n1(Y(0))}V${n1(y + r)}q0 ${-n1(r)} ${n1(r)} ${-n1(r)}h${n1(bw - 2 * r)}q${n1(r)} 0 ${n1(r)} ${n1(r)}V${n1(Y(0))}Z" fill="${b.color}"/>` : `<path d="M${n1(x)} ${n1(Y(0))}v${n1(hh - r)}q0 ${n1(r)} ${n1(r)} ${n1(r)}h${n1(bw - 2 * r)}q${n1(r)} 0 ${n1(r)} ${-n1(r)}V${n1(Y(0))}Z" fill="${b.color}"/>`;
          if (b.label) s += `<text class="on" x="${n1(x + bw / 2)}" y="${n1(b.v >= 0 ? y - 6 : Y(b.v) + 16)}" text-anchor="middle">${esc(b.label)}</text>`;
          hits.push([x - 3, x + bw + 3, b.html]);
        });
        g.name.split("\n").forEach((t, k) => { s += `<text x="${n1(L + gw * (i + .5))}" y="${h - 20 + k * 15}" text-anchor="middle">${esc(t)}</text>`; });
      });
      el.innerHTML = s + "</svg>";
      const svg = el.firstChild;
      svg.onpointermove = e => { const x = e.clientX - svg.getBoundingClientRect().left, hit = hits.find(q => x >= q[0] && x <= q[1]); hit && hit[2] ? showTip(e, hit[2], svg) : hideTip(); };
      svg.onpointerleave = hideTip;
    });
  }

  /* price with overlays. spec: {cal, a, b, close, lines:[{name,color,width,dash,at(i)}], marks:[{i,dir}], log, money, h} */
  let clips = 0;
  function price(el, spec) {
    const clip = "cp" + ++clips;
    mount(el, w => {
      const { cal, a, b, close, lines, marks = [], log, money } = spec, h = spec.h || (w < 560 ? 300 : 400), L = 2, R = 62, T = 14, B = 26, iw = w - L - R, ih = h - T - B, n = b - a;
      const stride = Math.max(1, Math.ceil(n / (iw * 1.3))), idx = [];
      for (let i = a; i < b; i += stride) idx.push(i);
      idx.push(b);
      let lo = Infinity, hi = -Infinity;
      for (const i of idx) for (const v of [close[i], ...lines.map(l => l.scale === false ? null : l.at(i))]) if (v != null && isFinite(v) && v > 0) { if (v < lo) lo = v; if (v > hi) hi = v; }
      const pad = log ? Math.log(hi / lo) * .05 : (hi - lo) * .06;
      const f = log ? Math.log : x => x, g0 = f(lo) - pad, g1 = f(hi) + pad;
      const X = i => L + iw * (i - a) / n, Y = v => v > 0 ? T + ih * (1 - (f(v) - g0) / (g1 - g0)) : null;
      let s = `<svg viewBox="0 0 ${w} ${h}" height="${h}" role="img" aria-label="${esc(spec.aria)}"><defs><clipPath id="${clip}"><rect x="${L}" y="${T}" width="${iw}" height="${ih}"/></clipPath></defs>`;
      for (const v of (log ? logTicks : ticks)(log ? Math.exp(g0) : g0, log ? Math.exp(g1) : g1, 5)) if (v > 0) s += `<line x1="${L}" x2="${w - R}" y1="${n1(Y(v))}" y2="${n1(Y(v))}" stroke="var(--line)"/><text x="${w - R + 7}" y="${n1(Y(v) + 4)}">${esc(money(v))}</text>`;
      for (const [i, t] of dateTicks(cal, a, b, iw)) if (X(i) > 14 && X(i) < w - R - 12) s += `<text x="${n1(X(i))}" y="${h - 6}" text-anchor="middle">${esc(t)}</text>`;
      s += `<g clip-path="url(#${clip})" fill="none" stroke-linejoin="round" stroke-linecap="round">`;
      for (const l of lines) s += `<path d="${path(idx.map(i => { const v = l.at(i); return [X(i), v == null ? null : Y(v)]; }))}" stroke="${l.color}" stroke-width="${l.width || 2}" ${l.dash ? `stroke-dasharray="${l.dash}"` : ""} stroke-opacity="${l.op || 1}"/>`;
      s += `<path d="${path(idx.map(i => [X(i), Y(close[i])]))}" stroke="var(--price)" stroke-width="2"/></g>`;
      for (const m of marks) if (m.i >= a && m.i <= b) { const x = X(m.i), y = Y(m.at); s += m.dir > 0 ? `<path d="M${n1(x)} ${n1(y + 8)}l7 12h-14z" fill="var(--good)" stroke="var(--panel)" stroke-width="1.5"/>` : `<path d="M${n1(x)} ${n1(y - 8)}l7 -12h-14z" fill="var(--bad)" stroke="var(--panel)" stroke-width="1.5"/>`; }
      let used = [];
      for (const l of lines) if (l.tag) {
        const i0 = idx.find(i => l.at(i) != null); if (i0 == null) continue;
        const x = X(i0) + 6, i1 = Math.min(b, Math.round(a + (x + 34 - L) / iw * n)), y = Y(l.at(i1) ?? l.at(i0));
        if (y == null || y < T + 8 || y > T + ih || used.some(u => Math.abs(u - y) < 14)) continue;
        s += `<text class="on" x="${n1(x)}" y="${n1(y - 5)}" style="paint-order:stroke;stroke:var(--panel);stroke-width:4px">${esc(l.tag)}</text>`; used.push(y);
      }
      s += `<line class="cx" y1="${T}" y2="${T + ih}" stroke="var(--ink2)" visibility="hidden"/><circle class="dot" r="5" fill="var(--price)" stroke="var(--panel)" stroke-width="2" visibility="hidden"/></svg>`;
      el.innerHTML = s;
      const svg = el.firstChild, cx = svg.querySelector(".cx"), dot = svg.querySelector(".dot");
      svg.style.touchAction = "pan-y";
      svg.onpointermove = e => {
        const q = svg.getBoundingClientRect(), i = Math.max(a, Math.min(b, Math.round(a + (e.clientX - q.left - L) / iw * n)));
        cx.setAttribute("x1", X(i)); cx.setAttribute("x2", X(i)); dot.setAttribute("cx", X(i)); dot.setAttribute("cy", Y(close[i])); cx.setAttribute("visibility", "visible"); dot.setAttribute("visibility", "visible");
        const mk = marks.find(m => Math.abs(m.i - i) <= Math.ceil(n / iw * 4));
        showTip(e, `<b>${esc(money(close[i]))}</b> on ${esc(fmtDay(cal[i]))}` + lines.filter(l => l.name).map(l => { const v = l.at(i); return v == null ? "" : `<br>${esc(l.name)} ${esc(money(v))}`; }).join("") + (mk ? `<br><b>${mk.dir > 0 ? "Golden" : "Death"} cross</b> ${esc(fmtDay(cal[mk.i]))}` : ""), svg);
      };
      svg.onpointerleave = () => { cx.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); hideTip(); };
    });
  }

  /* one row: marks on a shared money scale */
  function range(el, { marks, price, lo, hi, money, aria }) {
    mount(el, w => {
      const all = marks.map(m => m.v).concat([price, lo, hi]).filter(v => v != null && isFinite(v)), a = Math.min(...all), b = Math.max(...all), pad = (b - a) * .08 || 1, L = 10, iw = w - 20, X = v => L + iw * (v - a + pad) / (b - a + 2 * pad), rowH = 24, h = 58 + marks.length * rowH;
      let s = `<svg viewBox="0 0 ${w} ${h}" height="${h}" role="img" aria-label="${esc(aria)}">`;
      if (lo != null && hi != null) s += `<rect x="${n1(X(lo))}" y="30" width="${n1(Math.max(2, X(hi) - X(lo)))}" height="${marks.length * rowH + 6}" rx="8" fill="var(--sky2)"/>`;
      s += `<line x1="${n1(X(price))}" x2="${n1(X(price))}" y1="20" y2="${h - 18}" stroke="var(--ink)" stroke-width="2"/><text class="on" x="${n1(Math.max(40, Math.min(w - 48, X(price))))}" y="13" text-anchor="middle">Price ${esc(money(price))}</text>`;
      marks.forEach((m, i) => {
        const x = X(m.v), y = 46 + i * rowH, t = `${m.name} ${money(m.v)}`, tw = t.length * 6.9 + 14, right = x + tw < w;
        s += `<line x1="${L}" x2="${w - 10}" y1="${y}" y2="${y}" stroke="var(--line)"/><circle cx="${n1(x)}" cy="${y}" r="${m.main ? 7 : 5}" fill="${m.main ? "var(--accent)" : "var(--slow)"}" stroke="var(--panel)" stroke-width="2"/><text class="${m.main ? "on" : ""}" x="${n1(right ? x + 11 : x - 11)}" y="${y + 4}" text-anchor="${right ? "start" : "end"}" style="paint-order:stroke;stroke:var(--panel);stroke-width:5px">${esc(t)}</text>`;
      });
      el.innerHTML = s + "</svg>";
    });
  }
  return { esc, fmtDay, day, mount, clear, showTip, hideTip, breadth, weekly, strip, scatter, columns, price, range };
})();
