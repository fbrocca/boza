/* Growth and traffic charts. Data: window.GROWTH (written into the page by tools/growth.py).
   Plain SVG, drawn at the container's width and redrawn on resize. Every chart has a table under it. */
(function () {
  'use strict';
  const G = window.GROWTH;
  if (!G) return;
  const NS = 'http://www.w3.org/2000/svg';
  const fmt = (n) => n.toLocaleString('en-US');
  const css = (v) => getComputedStyle(document.querySelector('.growth')).getPropertyValue(v).trim();

  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function nice(v) {
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }
  function tipFor(box) {
    let t = box.querySelector('.g-tip');
    if (!t) { t = document.createElement('div'); t.className = 'g-tip'; t.hidden = true; box.appendChild(t); }
    return t;
  }
  function showTip(box, x, y, html) {
    const t = tipFor(box);
    t.innerHTML = html; t.hidden = false;
    const w = box.clientWidth;
    t.style.left = Math.max(70, Math.min(w - 70, x)) + 'px';
    t.style.top = y + 'px';
  }
  function hideTip(box) { const t = box.querySelector('.g-tip'); if (t) t.hidden = true; }

  // y axis: recessive grid lines and labels on the left
  function yAxis(svg, y, max, ticks, left, width, f) {
    for (let i = 0; i <= ticks; i++) {
      const v = (max / ticks) * i, yy = y(v);
      el('line', { x1: left, x2: width, y1: yy, y2: yy, stroke: css('--g-grid'), 'stroke-width': 1 }, svg);
      el('text', { x: left - 6, y: yy + 4, 'text-anchor': 'end' }, svg).textContent = f(v);
    }
  }
  function short(v) { return v >= 1000 ? (v / 1000) + 'k' : String(v); }

  // a bar path with rounded top corners only (the data end), square at the baseline
  function barPath(x, y0, w, y1, r) {
    const h = y0 - y1;
    r = Math.min(r, w / 2, h);
    if (h <= 0) return '';
    return `M${x},${y0}V${y1 + r}Q${x},${y1} ${x + r},${y1}H${x + w - r}Q${x + w},${y1} ${x + w},${y1 + r}V${y0}Z`;
  }

  // ---------- bars (stacked when two keys) ----------
  function bars(id, rows, keys, opts) {
    const box = document.getElementById(id);
    box.querySelectorAll('svg,.g-legend').forEach((n) => n.remove());
    const W = box.clientWidth, H = opts.height || 260, L = 44, B = 24, T = 10;
    if (keys.length > 1) {
      const lg = document.createElement('div'); lg.className = 'g-legend';
      lg.innerHTML = keys.map((k) => `<span><i style="background:${css(k.color)}"></i>${k.label}</span>`).join('');
      box.prepend(lg);
    }
    const svg = el('svg', { width: W, height: H, 'aria-hidden': 'true' });
    box.appendChild(svg);
    const tot = (r) => keys.reduce((s, k) => s + r[k.key], 0);
    const max = nice(Math.max(...rows.map(tot)));
    const y = (v) => T + (H - T - B) * (1 - v / max);
    yAxis(svg, y, max, 4, L, W, short);
    const band = (W - L) / rows.length, bw = Math.max(3, band * 0.68);
    const every = [1, 2, 5, 10].find((n) => band * n >= 36) || 10; // a year label at least every 36px
    if (opts.mark) {
      const i = rows.findIndex((r) => r.year === opts.mark.year);
      if (i >= 0) {
        const xx = L + band * i;
        el('line', { x1: xx, x2: xx, y1: T, y2: H - B, stroke: css('--g-axis'), 'stroke-dasharray': '3 3' }, svg);
        el('text', { x: xx + 4, y: T + 10 }, svg).textContent = opts.mark.label;
      }
    }
    rows.forEach((r, i) => {
      const x = L + band * i + (band - bw) / 2;
      let cum = 0;
      const present = keys.filter((k) => r[k.key] > 0);
      present.forEach((k, j) => {
        const top = y(cum + r[k.key]);
        const y0 = j === 0 ? y(0) : y(cum) - 2; // 2px surface gap between stacked segments
        const d = j === present.length - 1 ? barPath(x, y0, bw, top, 4) : `M${x},${y0}V${top}H${x + bw}V${y0}Z`;
        if (d && y0 > top) el('path', { d, fill: css(k.color) }, svg);
        cum += r[k.key];
      });
      if (r.year % every === 0 || i === rows.length - 1) {
        el('text', { x: L + band * i + band / 2, y: H - 6, 'text-anchor': 'middle' }, svg).textContent = r.year;
      }
      const hit = el('rect', { x: L + band * i, y: T, width: band, height: H - T - B, fill: 'transparent' }, svg);
      const tip = () => showTip(box, L + band * i + band / 2, y(tot(r)) + (box.querySelector('.g-legend') ? 30 : 0),
        `<b>${r.year}</b>` + (keys.length > 1 ? keys.map((k) => `<br>${k.label}: ${fmt(r[k.key])}`).join('') + `<br>Total: ${fmt(tot(r))}`
          : `<br>${fmt(r[keys[0].key])} ${opts.unit || ''}`) + (opts.note && opts.note(r) ? `<br>${opts.note(r)}` : ''));
      hit.addEventListener('pointerenter', tip);
      hit.addEventListener('pointerdown', tip);
      hit.addEventListener('pointerleave', () => hideTip(box));
    });
  }

  // ---------- line with crosshair; breaks where a year is missing ----------
  function line(box, svg, pts, x, y, color, label) {
    let d = '';
    pts.forEach((p, i) => { d += (i && p.year === pts[i - 1].year + 1 ? 'L' : 'M') + x(p.year) + ',' + y(p.v); });
    el('path', { d, fill: 'none', stroke: color, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, svg);
    const last = pts[pts.length - 1];
    el('circle', { cx: x(last.year), cy: y(last.v), r: 4, fill: color, stroke: css('--g-surface'), 'stroke-width': 2 }, svg);
    const cross = el('line', { y1: y.top, y2: y.bottom, stroke: css('--g-axis'), 'stroke-width': 1, visibility: 'hidden' }, svg);
    const dot = el('circle', { r: 5, fill: color, stroke: css('--g-surface'), 'stroke-width': 2, visibility: 'hidden' }, svg);
    const hit = el('rect', { x: x.left, y: y.top, width: x.right - x.left, height: y.bottom - y.top, fill: 'transparent' }, svg);
    const move = (e) => {
      const r = svg.getBoundingClientRect(), mx = e.clientX - r.left;
      const p = pts.reduce((a, b) => (Math.abs(x(b.year) - mx) < Math.abs(x(a.year) - mx) ? b : a));
      cross.setAttribute('x1', x(p.year)); cross.setAttribute('x2', x(p.year)); cross.setAttribute('visibility', 'visible');
      dot.setAttribute('cx', x(p.year)); dot.setAttribute('cy', y(p.v)); dot.setAttribute('visibility', 'visible');
      const off = svg.getBoundingClientRect().top - box.getBoundingClientRect().top;
      showTip(box, x(p.year) + (r.left - box.getBoundingClientRect().left), y(p.v) + off, `<b>${p.year}</b><br>${label(p.v)}`);
    };
    hit.addEventListener('pointermove', move);
    hit.addEventListener('pointerdown', move);
    hit.addEventListener('pointerleave', () => { hideTip(box); cross.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); });
  }
  function frame(W, H, L, R, T, B, x0, x1, max) {
    const x = (v) => L + (W - L - R) * (v - x0) / Math.max(1, x1 - x0);
    x.left = L; x.right = W - R;
    const y = (v) => T + (H - T - B) * (1 - v / max);
    y.top = T; y.bottom = H - B;
    return { x, y };
  }

  function commute() {
    const box = document.getElementById('c-commute');
    box.querySelectorAll('svg').forEach((n) => n.remove());
    const pts = G.commute.map((r) => ({ year: r.year, v: r.minutes }));
    const W = box.clientWidth, H = 220, L = 44, R = 16, T = 10, B = 24;
    const x0 = pts[0].year, x1 = pts[pts.length - 1].year, max = 30;
    const { x, y } = frame(W, H, L, R, T, B, x0, x1, max);
    const svg = el('svg', { width: W, height: H, 'aria-hidden': 'true' }); box.appendChild(svg);
    yAxis(svg, y, max, 3, L, W - R, (v) => v + ' min');
    for (let yr = x0; yr <= x1; yr++) if (yr % (W < 500 ? 5 : 2) === 0 || yr === x1) el('text', { x: x(yr), y: H - 6, 'text-anchor': 'middle' }, svg).textContent = yr;
    line(box, svg, pts, x, y, css('--g-s1'), (v) => v + ' minutes');
  }

  function traffic() {
    const box = document.getElementById('c-traffic');
    box.innerHTML = '';
    const all = G.traffic.filter((s) => s.counts.length);
    const max = nice(Math.max(...all.flatMap((s) => s.counts.map((c) => c.aadt))));
    const years = all.flatMap((s) => s.counts.map((c) => c.year));
    const x0 = Math.min(...years), x1 = Math.max(...years);
    all.forEach((s) => {
      const c = s.counts, first = c[0], last = c[c.length - 1];
      const pct = Math.round((last.aadt - first.aadt) / first.aadt * 100);
      const panel = document.createElement('div'); panel.className = 'g-panel'; panel.style.position = 'relative';
      panel.innerHTML = `<h3>${s.road}</h3><p>${s.where} · <span class="g-delta">${fmt(last.aadt)}</span> a day in ${last.year}, ${pct >= 0 ? '+' : ''}${pct}% since ${first.year}</p>`;
      box.appendChild(panel);
      const W = panel.clientWidth, H = 120, L = 40, R = 10, T = 8, B = 20;
      const { x, y } = frame(W, H, L, R, T, B, x0, x1, max);
      const svg = el('svg', { width: W, height: H, 'aria-hidden': 'true' }); panel.appendChild(svg);
      yAxis(svg, y, max, 2, L, W - R, short);
      [x0, x1].forEach((yr) => el('text', { x: x(yr), y: H - 4, 'text-anchor': yr === x0 ? 'start' : 'end' }, svg).textContent = yr);
      line(panel, svg, c.map((r) => ({ year: r.year, v: r.aadt })), x, y, css('--g-s1'), (v) => fmt(v) + ' a day');
    });
  }

  function draw() {
    bars('c-permits', G.permits,
      [{ key: 'single', label: 'Single-family', color: '--g-s1' }, { key: 'multi', label: '2+ units (apartments, townhomes)', color: '--g-s2' }],
      { mark: { year: 2019, label: 'Permit allocation begins' } });
    traffic();
    commute();
    const thisYear = new Date().getFullYear();
    bars('c-approvals', G.approvals, [{ key: 'rezonings', label: 'Rezonings, annexations, PD changes', color: '--g-s1' }],
      { height: 200, unit: 'approved', note: (r) => (r.year === thisYear ? 'Year to date' : '') });
  }
  // draw once the page has a width, and again when that width changes
  const root = document.querySelector('.growth');
  let w = 0;
  const go = () => { const cw = document.getElementById('c-permits').clientWidth; if (cw > 0 && cw !== w) { w = cw; draw(); } };
  if ('ResizeObserver' in window) new ResizeObserver(go).observe(root); else window.addEventListener('resize', go);
  requestAnimationFrame(go);
})();
