// stats.html: draws the history that .github/workflows/collect-stats.yml saves each day.
(() => {
  const DATA = 'https://raw.githubusercontent.com/seethroughlab/familiar/stats/stats.json';
  const MEASURES = [
    ['mac_versioned', 'Mac server, numbered file', 'Mostly servers updating themselves. Before 2027 it also counts new installs from the website.'],
    ['model', 'Audio model', 'Fetched when a server outside Docker first starts, so a hint of new ones. May include tests.'],
    ['mac_direct', 'Mac server, plain file', 'The website’s download link, so mostly new installs. The updater never uses this one.'],
    ['docker', 'Docker image', 'Includes bots, automated tests and repeat downloads, so watch the change and not the total.'],
    ['stars', 'GitHub stars', 'Interest, not use.'],
    ['forks', 'GitHub forks', 'Interest, not use.'],
  ];
  const W = 300, H = 96, TOP = 8, BOTTOM = 74;
  const num = (n) => (n == null ? '–' : n.toLocaleString('en-US'));
  const date = (iso) => new Date(`${iso}T00:00:00Z`)
    .toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  };
  const svg = (tag, attrs, text) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text != null) node.textContent = text;
    return node;
  };

  function change(points) {
    const last = points[points.length - 1];
    const cutoff = Date.parse(last.date) - 30 * 864e5;
    const from = points.filter((p) => Date.parse(p.date) <= cutoff).pop() || points[0];
    if (from === last) return `First saved ${date(last.date)}`;
    const by = last.value - from.value;
    return `${by < 0 ? '−' : '+'}${num(Math.abs(by))} since ${date(from.date)}`;
  }

  function chart(name, points, delta) {
    const t = points.map((p) => Date.parse(p.date));
    const values = points.map((p) => p.value);
    const lo = Math.min(...values), hi = Math.max(...values);
    const x = (i) => 6 + ((t[i] - t[0]) / (t[t.length - 1] - t[0])) * (W - 12);
    const y = (v) => (hi === lo ? (TOP + BOTTOM) / 2 : BOTTOM - ((v - lo) / (hi - lo)) * (BOTTOM - TOP));
    const last = points.length - 1;
    const root = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', tabindex: '0',
      'aria-label': `${name}: ${num(values[0])} on ${date(points[0].date)}, ${num(values[last])} on ${date(points[last].date)}. Every day is in the table below.` });
    const cross = svg('line', { class: 'stat-axis', y1: 0, y2: BOTTOM + 4, visibility: 'hidden' });
    const dot = svg('circle', { class: 'stat-dot', r: 5 });
    root.append(
      svg('line', { class: 'stat-axis', x1: 0, x2: W, y1: BOTTOM + 4, y2: BOTTOM + 4 }), cross,
      svg('path', { class: 'stat-line', d: points.map((p, i) => `${i ? 'L' : 'M'}${x(i)} ${y(p.value)}`).join('') }), dot,
      svg('text', { class: 'stat-tick', x: 0, y: H - 2 }, date(points[0].date)),
      svg('text', { class: 'stat-tick', x: W, y: H - 2, 'text-anchor': 'end' }, date(points[last].date)),
    );
    const resting = delta.textContent;
    let at = last;
    const show = (i, active) => {
      at = i;
      dot.setAttribute('cx', x(i)); dot.setAttribute('cy', y(values[i]));
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i));
      cross.setAttribute('visibility', active ? 'visible' : 'hidden');
      delta.textContent = active ? `${num(values[i])} on ${date(points[i].date)}` : resting;
    };
    show(last, false);
    root.addEventListener('pointermove', (e) => {
      const box = root.getBoundingClientRect();
      const px = ((e.clientX - box.left) / box.width) * W;
      show(points.reduce((best, _, i) => (Math.abs(x(i) - px) < Math.abs(x(best) - px) ? i : best), 0), true);
    });
    for (const end of ['pointerleave', 'pointercancel', 'blur']) root.addEventListener(end, () => show(last, false));
    root.addEventListener('focus', () => show(last, true));
    root.addEventListener('keydown', (e) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!step) return;
      e.preventDefault();
      show(Math.max(0, Math.min(last, at + step)), true);
    });
    return root;
  }

  function table(id, heads, rows) {
    const head = el('thead'), body = el('tbody'), tr = el('tr');
    heads.forEach((h) => { const th = el('th', '', h); th.scope = 'col'; tr.append(th); });
    head.append(tr);
    rows.forEach((row) => { const r = el('tr'); row.forEach((c) => r.append(el('td', '', c))); body.append(r); });
    document.getElementById(id).append(head, body);
  }

  const status = document.getElementById('stats-status');
  fetch(DATA).then((r) => {
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  }).then(({ days, releases }) => {
    for (const [key, name, note] of MEASURES) {
      // A day without this number is left out, never drawn as zero.
      const points = days.filter((d) => d[key] != null).map((d) => ({ date: d.date, value: d[key] }));
      const card = el('div', 'stat-card');
      card.append(el('h3', '', name));
      if (points.length) {
        const delta = el('p', 'stat-delta', change(points));
        card.append(el('div', 'stat-value', num(points[points.length - 1].value)), delta);
        if (points.length > 1) card.append(chart(name, points, delta));
      } else card.append(el('div', 'stat-value', '–'));
      card.append(el('p', 'stat-note', note));
      document.getElementById('stat-grid').append(card);
    }
    table('by-release', ['Release', 'Published', 'Numbered file', 'Plain file', 'Audio model'],
      releases.map((r) => [r.tag, date(r.published), num(r.mac_versioned), num(r.mac_direct), num(r.model)]));
    table('by-day', ['Day', ...MEASURES.map((m) => m[1])],
      [...days].reverse().map((d) => [date(d.date), ...MEASURES.map(([key]) => num(d[key]))]));
    status.textContent = `Last saved ${date(days[days.length - 1].date)}`;
  }).catch((e) => { status.textContent = `The numbers could not be loaded (${e.message}).`; });
})();
