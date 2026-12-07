/* AI analytics dashboard: every widget is computed in the browser from the AI request log (analytics/data/). */
(function () {
  const COLORS = ['#14532d', '#84cc16', '#0ea5e9', '#f59e0b'];
  const FEATURE = { tutor_chat: 'AI tutor chat', problem_diagnosis: 'Problem-log diagnosis', plant_summary: 'Plant guide summary', grow_next: 'Grow-next recommendation' };
  const PATTERN = { text_short: 'Short text', text_long: 'Long text (200+ chars)', with_photo: 'Text + photo' };
  const featName = (v) => FEATURE[v] || v;
  const patName = (v) => PATTERN[v] || v;
  const $ = (id) => document.getElementById(id);
  const fN = d3.format(',');
  const fS = (ms) => (ms == null ? '—' : ms >= 1000 ? (ms / 1000).toFixed(1) + ' s' : Math.round(ms) + ' ms');
  const fP = (v, d = 0) => (v == null ? '—' : (v * 100).toFixed(d) + '%');
  const fU = (v, d = 4) => (v == null ? '—' : '$' + v.toFixed(d));
  const fSg = (v, d = 1) => (v >= 0 ? '+' : '−') + Math.abs(v * 100).toFixed(d) + '%';
  const parse = d3.utcParse('%Y-%m-%d'), fD = d3.utcFormat('%b %-d');
  const fH = (h) => (h === 0 ? '12 am' : h < 12 ? h + ' am' : h === 12 ? '12 pm' : h - 12 + ' pm');
  const quantile = (a, p) => {
    if (!a.length) return null;
    const s = a.slice().sort((x, y) => x - y), i = (s.length - 1) * p, lo = Math.floor(i);
    return s[lo] + (s[Math.min(lo + 1, s.length - 1)] - s[lo]) * (i - lo);
  };

  let ALL = [];

  /* ---------- aggregates ---------- */
  function compute(rows) {
    const ok = rows.filter((r) => r.status === 'ok');
    const lat = (a) => a.filter((r) => r.status === 'ok').map((r) => r.latency_ms);
    const dates = [...new Set(rows.map((r) => r.date))].sort();
    const seg = (set) => {
      const a = rows.filter((r) => set.has(r.date));
      return { n: a.length, p95: quantile(lat(a), 0.95), err: a.filter((r) => r.status !== 'ok').length / (a.length || 1), cpr: d3.sum(a, (r) => r.cost_usd) / (a.length || 1) };
    };
    const L = seg(new Set(dates.slice(-7))), P = seg(new Set(dates.slice(-14, -7)));
    const cost = d3.sum(rows, (r) => r.cost_usd), n = rows.length;
    const kpis = {
      days: dates.length, requests: n, users: new Set(rows.map((r) => r.user_id).filter((u) => u != null)).size,
      p50: quantile(lat(rows), 0.5), p95: quantile(lat(rows), 0.95), err: rows.filter((r) => r.status !== 'ok').length / n,
      cost, cpr: cost / n, per1k: (cost / n) * 1000,
      req_d: P.n ? L.n / P.n - 1 : null, p95_d: P.p95 ? L.p95 / P.p95 - 1 : null, err_d: L.err - P.err, cpr_d: P.cpr ? L.cpr / P.cpr - 1 : null,
    };
    const daily = [...d3.group(rows, (r) => r.date)].sort((a, b) => (a[0] < b[0] ? -1 : 1)).map(([date, a]) => {
      const c = d3.sum(a, (r) => r.cost_usd);
      return { date, requests: a.length, p50: quantile(lat(a), 0.5), p95: quantile(lat(a), 0.95), cost: c };
    });
    daily.forEach((d, i) => { d.ma7 = d3.mean(daily.slice(Math.max(0, i - 6), i + 1), (x) => x.requests); });
    const hist = d3.range(13).map((i) => ({ bin: i, label: i < 12 ? i + '–' + (i + 1) + ' s' : '12 s+', count: 0 }));
    ok.forEach((r) => { hist[Math.min(12, Math.floor(r.latency_ms / 1000))].count++; });
    const totalCost = cost;
    const byFeature = [...d3.group(rows, (r) => r.feature)].map(([feature, a]) => {
      const o = lat(a), c = d3.sum(a, (r) => r.cost_usd), photo = a.filter((r) => r.input_type !== 'text').length;
      return {
        feature, requests: a.length, share_req: a.length / n, p50: quantile(o, 0.5), p95: quantile(o, 0.95),
        cv: (d3.deviation(o) || 0) / (d3.mean(o) || 1), avg_out: d3.mean(a, (r) => r.output_tokens), avg_cost: c / a.length,
        total_cost: c, share_cost: totalCost ? c / totalCost : 0, photo_n: photo, text_n: a.length - photo,
        cache_rate: d3.mean(a, (r) => r.cache_hit), err_rate: a.filter((r) => r.status !== 'ok').length / a.length,
      };
    }).sort((x, y) => y.requests - x.requests);
    const order = ['text_short', 'text_long', 'with_photo'];
    const byPattern = [...d3.group(rows, (r) => r.pattern)].map(([pattern, a]) => ({
      pattern, requests: a.length, p50: quantile(lat(a), 0.5), p95: quantile(lat(a), 0.95), avg_cost: d3.mean(a, (r) => r.cost_usd),
    })).sort((x, y) => order.indexOf(x.pattern) - order.indexOf(y.pattern));
    const byIntent = [...d3.group(rows, (r) => r.intent)].map(([intent, a]) => {
      const up = a.filter((r) => r.feedback === 'up').length, dn = a.filter((r) => r.feedback === 'down').length;
      return { intent, requests: a.length, share: a.length / n, avg_tokens: d3.mean(a, (r) => r.total_tokens), avg_cost: d3.mean(a, (r) => r.cost_usd), total_cost: d3.sum(a, (r) => r.cost_usd), up_rate: up + dn ? up / (up + dn) : null };
    }).sort((x, y) => y.requests - x.requests);
    const hc = d3.rollup(rows, (a) => a.length, (r) => r.hour);
    const hourly = d3.range(24).map((h) => ({ hour: h, requests: hc.get(h) || 0 }));
    const topQueries = [...d3.group(rows, (r) => r.query)].map(([query, a]) => ({
      query, intent: a[0].intent, requests: a.length, p50: quantile(lat(a), 0.5), avg_cost: d3.mean(a, (r) => r.cost_usd),
    })).sort((x, y) => y.requests - x.requests).slice(0, 10);
    const sc = ok.filter((r) => !r.cache_hit && r.output_tokens > 0);
    let fit = null;
    if (sc.length >= 3) {
      const x = sc.map((r) => r.output_tokens), y = sc.map((r) => r.latency_ms), mx = d3.mean(x), my = d3.mean(y);
      const sxy = d3.sum(x, (v, i) => (v - mx) * (y[i] - my)), sxx = d3.sum(x, (v) => (v - mx) ** 2), syy = d3.sum(y, (v) => (v - my) ** 2);
      fit = { r: sxy / Math.sqrt(sxx * syy), slope: sxy / sxx, intercept: my - (sxy / sxx) * mx };
    }
    return { kpis, daily, hist, byFeature, byPattern, byIntent, hourly, topQueries, sc, fit };
  }

  /* ---------- drawing helpers ---------- */
  const NS = 'http://www.w3.org/2000/svg';
  function el(parent, tag, attrs) {
    const e = document.createElementNS(NS, tag);
    Object.entries(attrs || {}).forEach(([k, v]) => e.setAttribute(k, v));
    parent.appendChild(e);
    return e;
  }
  const txt = (parent, attrs, s) => { const t = el(parent, 'text', attrs); t.textContent = s; return t; };
  function legend(box, items) {
    const d = document.createElement('div');
    d.className = 'an-legend';
    items.forEach((it) => { const s = document.createElement('span'), i = document.createElement('i'); i.style.background = it.color; s.append(i, it.label); d.append(s); });
    box.append(d);
  }
  function tooltip(box) {
    const t = document.createElement('div');
    t.className = 'an-tip'; t.hidden = true; box.append(t);
    return {
      show(lines, x, y) {
        t.replaceChildren(...lines.map((s) => { const d = document.createElement('div'); d.textContent = s; return d; }));
        t.hidden = false;
        t.style.left = Math.max(0, Math.min(box.clientWidth - t.offsetWidth, x + 12)) + 'px';
        t.style.top = Math.max(0, y - t.offsetHeight - 8) + 'px';
      },
      hide() { t.hidden = true; },
    };
  }
  const pt = (ev, node) => { const r = node.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
  const svgIn = (box, w, h, label) => el(box, 'svg', { width: w, height: h, role: 'img', 'aria-label': label });

  function dailyChart(box, rows, o) {
    const w = box.clientWidth || 320, h = 240, m = { t: 10, r: 10, b: 24, l: o.left || 46 };
    const keys = [...(o.bars ? [o.bars] : []), ...(o.lines || [])];
    box.replaceChildren();
    if (keys.length > 1) legend(box, keys.map((k, i) => ({ label: k.label, color: COLORS[i] })));
    const dates = rows.map((d) => d.date), x = d3.scaleBand(dates, [m.l, w - m.r]).paddingInner(0.25).paddingOuter(0.1), bw = x.bandwidth();
    const y = d3.scaleLinear([0, (d3.max(rows, (d) => d3.max(keys, (k) => d[k.key])) || 1) * 1.05], [h - m.b, m.t]).nice(4);
    const svg = svgIn(box, w, h, o.aria), tip = tooltip(box);
    y.ticks(4).forEach((t) => { el(svg, 'line', { x1: m.l, x2: w - m.r, y1: y(t), y2: y(t), stroke: '#e4e9e4' }); txt(svg, { x: m.l - 6, y: y(t) + 4, 'text-anchor': 'end' }, o.yFmt(t)); });
    const step = Math.max(1, Math.ceil(dates.length / Math.max(1, Math.floor((w - m.l) / 64))));
    dates.forEach((d, i) => { const cx = x(d) + bw / 2; if (i % step === 0 && cx > m.l + 14 && cx < w - 18) txt(svg, { x: cx, y: h - 6, 'text-anchor': 'middle' }, fD(parse(d))); });
    if (o.bars) rows.forEach((d) => { const v = d[o.bars.key]; el(svg, 'rect', { x: x(d.date), width: bw, y: y(v), height: Math.max(0, h - m.b - y(v)), rx: 2, fill: COLORS[0] }); });
    (o.lines || []).forEach((k, j) => {
      const line = d3.line().defined((d) => d[k.key] != null).x((d) => x(d.date) + bw / 2).y((d) => y(d[k.key]));
      el(svg, 'path', { d: line(rows), fill: 'none', 'stroke-width': 2, stroke: COLORS[(o.bars ? 1 : 0) + j] });
    });
    const cur = el(svg, 'line', { y1: m.t, y2: h - m.b, stroke: '#9aa89e' }); cur.style.display = 'none';
    const hit = el(svg, 'rect', { x: m.l, y: m.t, width: w - m.l - m.r, height: h - m.t - m.b, fill: 'transparent' });
    hit.addEventListener('mousemove', (ev) => {
      const [px, py] = pt(ev, box), sx = pt(ev, svg)[0];
      const d = rows[Math.max(0, Math.min(rows.length - 1, Math.floor((sx - m.l) / x.step())))];
      cur.setAttribute('x1', x(d.date) + bw / 2); cur.setAttribute('x2', x(d.date) + bw / 2); cur.style.display = '';
      tip.show([fD(parse(d.date)), ...keys.map((k) => k.label + ': ' + k.fmt(d[k.key]))], px, py);
    });
    hit.addEventListener('mouseleave', () => { cur.style.display = 'none'; tip.hide(); });
  }

  function hbars(box, rows, o) {
    const w = box.clientWidth || 320, S = o.series, bh = 12, gap = 3, gh = 18, pad = 14, rw = 62;
    const per = o.stacked ? 1 : S.length, gH = gh + per * bh + (per - 1) * gap + pad, h = rows.length * gH;
    box.replaceChildren();
    if (S.length > 1) legend(box, S.map((s, i) => ({ label: s.label, color: COLORS[i] })));
    const tot = (d) => d3.sum(S, (s) => d[s.key]);
    const max = d3.max(rows, (d) => (o.stacked ? tot(d) : d3.max(S, (s) => d[s.key]))) || 1, x = d3.scaleLinear([0, max], [0, Math.max(40, w - rw)]);
    const svg = svgIn(box, w, h, o.aria), tip = tooltip(box);
    rows.forEach((d, i) => {
      const y0 = i * gH;
      txt(svg, { x: 0, y: y0 + 12, class: 'cat' }, o.label(d));
      if (o.stacked) {
        let acc = 0;
        S.forEach((s, j) => { el(svg, 'rect', { x: x(acc), y: y0 + gh, width: Math.max(0, x(d[s.key]) - 2), height: bh, rx: 2, fill: COLORS[j] }); acc += d[s.key]; });
        txt(svg, { x: x(acc) + 6, y: y0 + gh + 10, class: 'val' }, o.fmt(acc));
      } else {
        S.forEach((s, j) => {
          const yy = y0 + gh + j * (bh + gap);
          el(svg, 'rect', { x: 0, y: yy, width: Math.max(0, x(d[s.key])), height: bh, rx: 2, fill: COLORS[j] });
          txt(svg, { x: x(d[s.key]) + 6, y: yy + 10, class: 'val' }, o.fmt(d[s.key]));
        });
      }
      const hit = el(svg, 'rect', { x: 0, y: y0, width: w, height: gH - 4, fill: 'transparent' });
      hit.addEventListener('mousemove', (ev) => { const [px, py] = pt(ev, box); tip.show([o.label(d), ...S.map((s) => s.label + ': ' + o.fmt(d[s.key]))], px, py); });
      hit.addEventListener('mouseleave', () => tip.hide());
    });
  }

  function vbars(box, rows, o) {
    const w = box.clientWidth || 320, h = 240, m = { t: 12, r: 8, b: 26, l: 40 };
    box.replaceChildren();
    const x = d3.scaleBand(rows.map((d, i) => i), [m.l, w - m.r]).paddingInner(0.2), bw = x.bandwidth();
    const y = d3.scaleLinear([0, d3.max(rows, (d) => d[o.key]) * 1.08 || 1], [h - m.b, m.t]).nice(4);
    const svg = svgIn(box, w, h, o.aria), tip = tooltip(box);
    y.ticks(4).forEach((t) => { el(svg, 'line', { x1: m.l, x2: w - m.r, y1: y(t), y2: y(t), stroke: '#e4e9e4' }); txt(svg, { x: m.l - 6, y: y(t) + 4, 'text-anchor': 'end' }, fN(t)); });
    rows.forEach((d, i) => {
      if (i % o.every === 0) txt(svg, { x: x(i) + bw / 2, y: h - 8, 'text-anchor': 'middle' }, o.tick(d));
      const r = el(svg, 'rect', { x: x(i), y: y(d[o.key]), width: bw, height: Math.max(0, h - m.b - y(d[o.key])), rx: 2, fill: COLORS[0] });
      r.addEventListener('mousemove', (ev) => { const [px, py] = pt(ev, box); tip.show([o.name(d), fN(d[o.key]) + ' requests'], px, py); });
      r.addEventListener('mouseleave', () => tip.hide());
    });
    (o.refs || []).forEach((r, j) => {
      const i = Math.min(r.bin, rows.length - 1), px = x(i) + (r.bin >= rows.length - 1 ? bw / 2 : r.frac * bw);
      el(svg, 'line', { x1: px, x2: px, y1: m.t, y2: h - m.b, stroke: '#0b1a10', 'stroke-dasharray': '4 3' });
      txt(svg, { x: px + (j ? -4 : 4), y: m.t + 10 + j * 14, 'text-anchor': j ? 'end' : 'start', class: 'val' }, r.label);
    });
  }

  function scatter(box, rows, fit) {
    const w = box.clientWidth || 320, h = 300, m = { t: 10, r: 12, b: 34, l: 46 };
    box.replaceChildren();
    legend(box, [{ label: 'Text only', color: COLORS[0] }, { label: 'Text + photo', color: COLORS[2] }]);
    const x = d3.scaleLinear([0, d3.max(rows, (d) => d.output_tokens) * 1.03], [m.l, w - m.r]).nice();
    const y = d3.scaleLinear([0, (d3.max(rows, (d) => d.latency_ms) * 1.03) / 1000], [h - m.b, m.t]).nice();
    const svg = svgIn(box, w, h, 'Scatter of output tokens against latency in seconds'), tip = tooltip(box);
    y.ticks(5).forEach((t) => { el(svg, 'line', { x1: m.l, x2: w - m.r, y1: y(t), y2: y(t), stroke: '#e4e9e4' }); txt(svg, { x: m.l - 6, y: y(t) + 4, 'text-anchor': 'end' }, t + ' s'); });
    x.ticks(Math.max(3, Math.floor(w / 90))).forEach((t) => txt(svg, { x: x(t), y: h - 16, 'text-anchor': 'middle' }, t));
    txt(svg, { x: (m.l + w - m.r) / 2, y: h - 2, 'text-anchor': 'middle' }, 'Output tokens');
    rows.forEach((d) => {
      const c = el(svg, 'circle', { cx: x(d.output_tokens), cy: y(d.latency_ms / 1000), r: 3, 'fill-opacity': 0.45, fill: COLORS[d.input_type === 'text' ? 0 : 2] });
      c.addEventListener('mousemove', (ev) => { const [px, py] = pt(ev, box); tip.show([featName(d.feature), fN(d.output_tokens) + ' output tokens', fS(d.latency_ms)], px, py); });
      c.addEventListener('mouseleave', () => tip.hide());
    });
    if (fit) {
      const [x0, x1] = x.domain();
      el(svg, 'line', { x1: x(x0), x2: x(x1), y1: y((fit.intercept + fit.slope * x0) / 1000), y2: y((fit.intercept + fit.slope * x1) / 1000), stroke: '#0b1a10', 'stroke-width': 1.5, 'stroke-dasharray': '5 4' });
    }
  }

  function fillTable(tb, rows, cells) {
    tb.replaceChildren();
    rows.forEach((d) => {
      const tr = document.createElement('tr');
      cells.forEach((c) => { const td = document.createElement('td'); if (c.n) td.className = 'n'; td.textContent = c.f(d); tr.append(td); });
      tb.append(tr);
    });
  }
  function bold(parent, text) { const b = document.createElement('b'); b.textContent = text; return b; }
  function sentence(box, parts) { box.replaceChildren(...parts.map((p) => (typeof p === 'string' ? document.createTextNode(p) : bold(box, p.b)))); }

  /* ---------- render ---------- */
  function render() {
    const feat = $('featureFilter').value;
    const rows = feat ? ALL.filter((r) => r.feature === feat) : ALL;
    const empty = !rows.length;
    $('anBody').hidden = false;
    $('anStatus').hidden = !empty;
    if (empty) { $('anStatus').textContent = 'No AI requests for this selection.'; }
    ['anLede'].forEach((id) => { $(id).hidden = empty; });
    document.querySelectorAll('#anBody section, #anBody details').forEach((s) => { s.hidden = empty; });
    if (empty) return;
    const a = compute(rows), k = a.kpis;

    sentence($('anLede'), ['Over ', { b: k.days }, ' days the AI features handled ', { b: fN(k.requests) }, ' requests from ', { b: k.users }, ' users. A typical answer took ', { b: fS(k.p50) }, ', 95% finished within ', { b: fS(k.p95) }, ', and the average request cost ', { b: fU(k.cpr) }, '.']);
    const kv = { requests: fN(k.requests), p50: fS(k.p50), p95: fS(k.p95), err: fP(k.err, 1), cpr: fU(k.cpr), cost: fU(k.cost, 2), per1k: fU(k.per1k, 2) };
    Object.entries(kv).forEach(([key, v]) => { document.querySelectorAll('[data-k="' + key + '"]').forEach((e) => { e.textContent = v; }); });
    const deltas = { req_d: [true, fSg], p95_d: [false, fSg], err_d: [false, (v) => (v >= 0 ? '+' : '−') + Math.abs(v * 100).toFixed(1) + ' pts'], cpr_d: [false, fSg] };
    Object.entries(deltas).forEach(([key, [upGood, fm]]) => {
      const e = document.querySelector('[data-k="' + key + '"]'), v = k[key];
      e.className = 'an-delta';
      if (v == null) { e.textContent = '—'; return; }
      e.textContent = fm(v) + ' vs prior 7 days';
      if (Math.abs(v) >= 0.005) e.classList.add(v > 0 === upGood ? 'good' : 'bad');
    });

    /* 1 · performance */
    const bin = (v) => ({ bin: Math.min(12, Math.floor(v / 1000)), frac: Math.min(1, (v / 1000) % 1) });
    vbars($('latHist'), a.hist, { key: 'count', tick: (d) => d.bin, every: 2, name: (d) => d.label, aria: 'Histogram of successful request latency in one-second buckets',
      refs: [{ ...bin(k.p50), label: 'median ' + fS(k.p50) }, { ...bin(k.p95), label: 'p95 ' + fS(k.p95) }] });
    dailyChart($('latDaily'), a.daily, { lines: [{ key: 'p50', label: 'Median', fmt: fS }, { key: 'p95', label: '95th percentile', fmt: fS }], yFmt: (t) => t / 1000 + ' s', aria: 'Daily median and 95th percentile latency' });
    const lat2 = [{ key: 'p50', label: 'Median' }, { key: 'p95', label: '95th percentile' }];
    hbars($('latFeature'), a.byFeature, { label: (d) => featName(d.feature), series: lat2, fmt: fS, aria: 'Median and p95 latency by feature' });
    hbars($('latPattern'), a.byPattern, { label: (d) => patName(d.pattern), series: lat2, fmt: fS, aria: 'Median and p95 latency by input type' });
    scatter($('latScatter'), a.sc, a.fit);
    const worst = d3.greatest(a.daily, (d) => d.p95), typ = d3.median(a.daily, (d) => d.p95);
    const photo = a.byPattern.find((d) => d.pattern === 'with_photo'), short = a.byPattern.find((d) => d.pattern === 'text_short');
    const perf = [];
    if (a.fit) perf.push('Latency follows how much the model writes: each extra 100 output tokens adds about ', { b: fS(a.fit.slope * 100) }, ' (correlation r = ', { b: a.fit.r.toFixed(2) }, ')');
    if (photo && short) perf.push(perf.length ? ', and photo requests run about ' : 'Photo requests run about ', { b: fS(photo.p50 - short.p50) }, ' slower at the median than short text');
    if (worst) perf.push((perf.length ? '. ' : '') + 'The worst day was ', { b: fD(parse(worst.date)) }, ', when p95 reached ', { b: fS(worst.p95) }, ' against a typical ', { b: fS(typ) });
    sentence($('takePerf'), [...perf, '.']);

    /* 2 · behavior */
    dailyChart($('useDaily'), a.daily, { bars: { key: 'requests', label: 'Requests', fmt: fN }, lines: [{ key: 'ma7', label: '7-day average', fmt: (v) => v.toFixed(0) }], yFmt: fN, aria: 'Requests per day with 7-day average' });
    vbars($('useHour'), a.hourly, { key: 'requests', tick: (d) => fH(d.hour), every: 4, name: (d) => fH(d.hour), aria: 'Requests by hour of day' });
    hbars($('topics'), a.byIntent, { label: (d) => d.intent, series: [{ key: 'share', label: 'Share of requests' }], fmt: (v) => fP(v, 1), aria: 'Share of requests by topic' });
    hbars($('inputMix'), a.byFeature, { label: (d) => featName(d.feature), series: [{ key: 'text_n', label: 'Text only' }, { key: 'photo_n', label: 'Text + photo' }], stacked: true, fmt: fN, aria: 'Requests by feature, split by text only and text with photo' });
    fillTable($('tblQueries'), a.topQueries, [{ f: (d) => d.query }, { f: (d) => d.intent }, { n: 1, f: (d) => fN(d.requests) }, { n: 1, f: (d) => fS(d.p50) }, { n: 1, f: (d) => fU(d.avg_cost) }]);
    const ti = a.byIntent[0], ph = d3.greatest(a.hourly, (d) => d.requests), hourTotal = d3.sum(a.hourly, (d) => d.requests);
    const wk = (d) => new Date(d.date + 'T00:00:00Z').getUTCDay();
    const we = a.daily.filter((d) => wk(d) === 0 || wk(d) === 6), wd = a.daily.filter((d) => wk(d) !== 0 && wk(d) !== 6);
    const beh = ['The most common topic is ', { b: ti.intent }, ' (', { b: fP(ti.share) }, ' of requests). Use peaks at ', { b: fH(ph.hour) }, ' (', { b: fP(ph.requests / hourTotal) }, ' of all requests arrive in that hour)'];
    if (we.length && wd.length) beh.push(', and weekend days run ', { b: fSg(d3.mean(we, (d) => d.requests) / d3.mean(wd, (d) => d.requests) - 1, 0).replace('+', '') }, ' above weekdays');
    if (a.topQueries.length) beh.push('. The single most frequent query is “' + a.topQueries[0].query + '” (', { b: fN(a.topQueries[0].requests) }, ' times)');
    sentence($('takeBeh'), [...beh, '.']);

    /* 3 · cost */
    dailyChart($('costDaily'), a.daily, { bars: { key: 'cost', label: 'Cost', fmt: (v) => fU(v, 2) }, yFmt: (v) => fU(v, 2), left: 50, aria: 'Cost per day' });
    hbars($('costShare'), a.byFeature, { label: (d) => featName(d.feature), series: [{ key: 'share_req', label: 'Share of requests' }, { key: 'share_cost', label: 'Share of spend' }], fmt: (v) => fP(v), aria: 'Share of requests and share of spend by feature' });
    hbars($('costPattern'), a.byPattern, { label: (d) => patName(d.pattern), series: [{ key: 'avg_cost', label: 'Average cost per request' }], fmt: (v) => fU(v), aria: 'Average cost per request by input type' });
    hbars($('costFeature'), a.byFeature, { label: (d) => featName(d.feature), series: [{ key: 'avg_cost', label: 'Average cost per request' }], fmt: (v) => fU(v), aria: 'Average cost per request by feature' });
    fillTable($('tblIntent'), a.byIntent, [{ f: (d) => d.intent }, { n: 1, f: (d) => fN(d.requests) }, { n: 1, f: (d) => fN(Math.round(d.avg_tokens)) }, { n: 1, f: (d) => fU(d.avg_cost) }, { n: 1, f: (d) => fU(d.total_cost, 2) }, { n: 1, f: (d) => fP(d.up_rate) }]);
    fillTable($('tblFeature'), a.byFeature, [{ f: (d) => featName(d.feature) }, { n: 1, f: (d) => fN(d.requests) }, { n: 1, f: (d) => fS(d.p50) }, { n: 1, f: (d) => fS(d.p95) }, { n: 1, f: (d) => d.cv.toFixed(2) }, { n: 1, f: (d) => fN(Math.round(d.avg_out)) }, { n: 1, f: (d) => fU(d.avg_cost) }, { n: 1, f: (d) => fP(d.err_rate, 1) }]);
    const cf = d3.greatest(a.byFeature, (d) => d.total_cost), cache = d3.sum(a.byFeature, (d) => d.cache_rate * d.requests) / k.requests;
    sentence($('takeCost'), [{ b: featName(cf.feature) }, ' is the biggest cost driver: ', { b: fP(cf.share_cost) }, ' of spend from ', { b: fP(cf.share_req) }, ' of requests. Cached answers served ', { b: fP(cache) }, ' of all requests at zero model cost.']);
  }

  function init() {
    fetch(window.ANALYTICS_URL, { headers: { Accept: 'application/json' } })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(({ rows }) => {
        ALL = rows;
        if (!rows.length) { $('anStatus').textContent = 'No AI requests logged yet. Run “python manage.py seed_ai_requests” to load a simulated 30-day sample.'; return; }
        const sel = $('featureFilter');
        [...d3.rollup(rows, (a) => a.length, (r) => r.feature)].sort((a, b) => b[1] - a[1]).forEach(([f]) => sel.append(new Option(featName(f), f)));
        sel.addEventListener('change', render);
        let t; window.addEventListener('resize', () => { clearTimeout(t); t = setTimeout(render, 150); });
        render();
      })
      .catch(() => { $('anStatus').textContent = 'Could not load AI request data.'; });
  }
  init();
})();
