/* Read-only coverage report. Everything comes from data/latest.json, which the
   admin app on the office PC publishes after each check. No writes happen here. */
(function () {
  const $app = document.getElementById('app');

  document.getElementById('themeBtn').addEventListener('click', () => {
    const d = document.documentElement, next = d.dataset.theme === 'dark' ? 'light' : 'dark';
    d.dataset.theme = next;
    try { localStorage.setItem('theme', next); } catch (e) {}
  });

  const P = {
    check: '<path d="M5 12.5 10 17.5 19.5 7"/>',
    x: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5"/><path d="M12 16.5h.01"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.3a2.5 2.5 0 1 1 3.4 2.6c-.6.3-1 .8-1 1.4v.3"/><path d="M12 17h.01"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    download: '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
    external: '<path d="M14 4h6v6"/><path d="M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  };
  const icon = (n, s = 16) => `<svg class="ico" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[n]}</svg>`;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const LABEL = { DELIVERABLE: 'Deliverable', NOT_DELIVERABLE: 'Not deliverable', OUT_OF_STOCK: 'Out of stock', UNKNOWN: 'Unclear', ERROR: 'Check failed' };

  function when(s) {
    if (!s) return '—';
    const [d, t] = s.split(' ');
    const [y, m, day] = d.split('-').map(Number);
    const dt = new Date(y, m - 1, day), today = new Date(); today.setHours(0, 0, 0, 0);
    const diff = Math.round((today - dt) / 864e5);
    const label = diff === 0 ? 'Today' : diff === 1 ? 'Yesterday'
      : dt.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
    return `${label}, ${t.slice(0, 5)}`;
  }
  function shortDelivery(t) {
    if (!t) return '';
    const parts = t.split(','), head = parts[0].trim();
    if (/^(today|tomorrow)$/i.test(head)) return head;
    if (parts.length > 1 && /^[A-Za-z]+day$/.test(head)) return `${head.slice(0, 3)} ${parts[1].trim()}`;
    return t.slice(0, 18);
  }
  function statusCell(c) {
    const [st, text, cod] = c;
    if (st === 'DELIVERABLE')
      return `<span class="st ok">${icon('check', 13)}<span>${esc(shortDelivery(text))}</span></span>` +
        (cod === 0 ? '<span class="tag-mini" title="No cash on delivery">No COD</span>' : '');
    if (st === 'NOT_DELIVERABLE') return `<span class="st no">${icon('x', 13)}<span>No</span></span>`;
    if (st === 'OUT_OF_STOCK') return `<span class="st warn">${icon('alert', 13)}<span>Stock</span></span>`;
    return `<span class="st err">${icon('help', 13)}<span>Error</span></span>`;
  }

  function renderCoverage(d, $view) {
    const k = d.kpi, n = d.products.length, pins = d.pins;
    document.title = 'Delivery Coverage';
    const stamp = (d.generated_at || '').slice(0, 10);
    const byProduct = [...d.products].sort((a, b) => b.pct - a.pct || a.name.localeCompare(b.name));
    const cMetro = pins.filter(p => p.metro).length, cCap = pins.filter(p => p.capital).length;
    const cDist = pins.filter(p => p.district).length;
    const cOther = pins.filter(p => !p.metro && !p.capital && !p.district).length;

    const num = n => Number(n || 0).toLocaleString('en-IN');
    const star = '<span class="rt-star" aria-hidden="true">★</span>';
    const ratingHtml = r => {
      if (!r) return `<span class="th-rating rt-none">${star}Rating pending</span>`;
      const when = esc((r.at || '').slice(0, 16));
      if (r.stars == null) return `<span class="th-rating rt-none" title="Flipkart shows no ratings for this listing yet · read ${when}">${star}No ratings yet</span>`;
      const s = Number(r.stars).toFixed(1);
      return `<span class="th-rating" title="${s} out of 5 from ${num(r.ratings)} ratings and ${num(r.reviews)} reviews on Flipkart · read ${when}">${star}<b>${s}</b>`
        + `<span class="sr"> out of 5 from</span><span>(${num(r.ratings)})</span><span class="sr"> ratings,</span>`
        + `<span class="rt-sep" aria-hidden="true">·</span><span>${num(r.reviews)} reviews</span></span>`;
    };

    const head = d.products.map(p => `
      <th scope="col"><div class="th-wrap"><span>
        <a class="th-name" href="${esc(p.url)}" target="_blank" rel="noopener noreferrer" title="Open on Flipkart" style="text-decoration:none">${esc(p.name)}</a>
        ${ratingHtml(p.rating)}
        <span class="th-sub">${p.ok}/${pins.length} pincodes</span></span></div></th>`).join('');

    const body = pins.map(p => {
      const row = d.cells[p.pin] || {};
      const kind = (p.metro ? 'metro ' : '') + (p.capital ? 'capital ' : '') + (p.district ? 'district ' : '')
        + (!p.metro && !p.capital && !p.district ? 'custom' : '');
      const cells = d.products.map(prod => {
        const c = row[String(prod.id)];
        if (!c) return '<td class="cell pending" title="Not checked yet"><span class="dots" aria-label="Not checked yet"></span></td>';
        const tip = `${prod.name} → ${p.city || p.pin}: ${LABEL[c[0]] || c[0]}${c[1] ? ` (${c[1]})` : ''}${c[3] ? ` · ${c[3]}` : ''} · checked ${when(c[4])}`;
        return `<td class="cell" title="${esc(tip)}">${statusCell(c)}</td>`;
      }).join('');
      return `<tr data-gap="${p.ok < n ? 1 : 0}" data-kind="${kind}" data-key="${esc(`${p.pin} ${p.city} ${p.state}`.toLowerCase())}">
        <th class="sticky-col" scope="row"><div class="th-wrap"><span>
          <span class="loc-city">${esc(p.city || p.pin)}</span>
          <span class="loc-sub"><span class="mono">${p.pin}</span>${p.state ? ` · ${esc(p.state)}` : ''}</span></span></div></th>
        ${cells}
        <td class="num cov"><span class="cov-txt ${p.ok === n ? 'full' : p.ok === 0 ? 'none' : ''}">${p.ok}/${n}</span>
          <span class="cov-bar"><span style="width:${n ? 100 * p.ok / n : 0}%"></span></span></td></tr>`;
    }).join('');

    $view.innerHTML = `
      <header class="page-head">
        <div>
          <p class="eyebrow">Latest results</p>
          <h1>Delivery coverage</h1>
          <p class="sub">${k.fresh_pins ?? ''}${k.fresh_pins != null ? `/${k.n_pins} pincodes checked in the last 7 days · ` : ''}Updated ${when(k.newest)}${k.oldest && k.newest && k.oldest.slice(0, 10) !== k.newest.slice(0, 10) ? ` · oldest result ${when(k.oldest)}` : ''}
            · ${n} products × ${pins.length} pincodes</p>
        </div>
        <div class="head-actions">
          <a class="btn primary" href="data/coverage.xlsx" download="parxen_flipkart_coverage_${stamp}.xlsx">${icon('download', 16)} Download Excel</a>
        </div>
      </header>

      <section class="kpis">
        <article class="card kpi"><p class="kpi-label">Overall coverage</p>
          <p class="kpi-value">${k.coverage}<small>%</small></p>
          <div class="meter" role="img" aria-label="${k.coverage} percent"><span style="width:${k.coverage}%"></span></div>
          <p class="kpi-foot">${k.ok} of ${k.checked} product–pincode checks deliverable</p></article>
        <article class="card kpi"><p class="kpi-label">Fully covered pincodes</p>
          <p class="kpi-value">${k.full_pins}<small> / ${k.n_pins}</small></p><p class="kpi-foot">Every product deliverable</p></article>
        <article class="card kpi"><p class="kpi-label">Pincodes with no coverage</p>
          <p class="kpi-value ${k.zero_pins ? 'danger-text' : ''}">${k.zero_pins}<small> / ${k.n_pins}</small></p><p class="kpi-foot">No product deliverable</p></article>
        <article class="card kpi"><p class="kpi-label">Out of stock</p>
          <p class="kpi-value ${k.oos ? 'warn-text' : ''}">${k.oos}<small> cells</small></p>
          <p class="kpi-foot">${k.issues ? `${k.issues} check${k.issues === 1 ? '' : 's'} failed · ` : ''}${k.missing > 0 ? `${k.missing} not checked yet` : 'all cells checked'}</p></article>
      </section>

      <section class="card panel">
        <div class="panel-head"><div><h2>Coverage by product</h2><p class="sub">Share of checked pincodes where Flipkart offers delivery</p></div></div>
        <ul class="hbars">${byProduct.map(p => `
          <li title="${esc(p.name)}: deliverable to ${p.ok} of ${p.n} pincodes (${p.pct}%)">
            <span class="hb-name">${esc(p.name)}</span>
            <span class="hb-track"><span class="hb-fill" style="width:${p.pct}%"></span></span>
            <span class="hb-val"><b>${p.pct}%</b> <span>${p.ok}/${p.n}</span></span></li>`).join('')}
        </ul>
      </section>

      <section class="card panel grid-panel">
        <div class="panel-head">
          <div><h2>Pincode × product</h2><p class="sub">What Flipkart showed for each listing at each delivery location</p></div>
          <ul class="legend" aria-label="Legend">
            <li><span class="st ok">${icon('check', 13)}</span>Deliverable (by date)</li>
            <li><span class="st no">${icon('x', 13)}</span>Not deliverable</li>
            <li><span class="st warn">${icon('alert', 13)}</span>Out of stock</li>
            <li><span class="st err">${icon('help', 13)}</span>Check failed</li>
          </ul>
        </div>
        <div class="toolbar">
          <div class="seg" role="tablist" aria-label="Filter pincodes">
            <button class="on" data-f="all">All <span>${pins.length}</span></button>
            <button data-f="metro">Metros <span>${cMetro}</span></button>
            <button data-f="capital">State capitals <span>${cCap}</span></button>
            ${cDist ? `<button data-f="district">Districts <span>${cDist}</span></button>` : ''}
            ${cOther ? `<button data-f="custom">Other <span>${cOther}</span></button>` : ''}
          </div>
          <div class="toolbar-right">
            <label class="switch"><input type="checkbox" id="gapsOnly"><span class="sw"></span>Gaps only</label>
            <label class="search">${icon('search', 15)}<input type="search" id="pinFilter" placeholder="City, state or pincode" aria-label="Filter pincodes"></label>
          </div>
        </div>
        <div class="matrix-wrap">
          <table class="matrix">
            <thead><tr><th class="sticky-col" scope="col">Location</th>${head}<th scope="col" class="num">Coverage</th></tr></thead>
            <tbody>${body}</tbody>
          </table>
          <p class="no-rows" hidden>No pincodes match this filter.</p>
        </div>
        <p class="hint">Hover a cell for the exact text, the address Flipkart resolved the pincode to, and when it was checked.</p>
      </section>`;
    wireFilters();
  }

  function wireFilters() {
    const rows = [...document.querySelectorAll('.matrix tbody tr')];
    const gaps = document.getElementById('gapsOnly'), q = document.getElementById('pinFilter');
    const segs = [...document.querySelectorAll('.seg button')], none = document.querySelector('.no-rows');
    let kind = 'all';
    try { kind = sessionStorage.getItem('pinKind') || 'all'; gaps.checked = sessionStorage.getItem('gapsOnly') === '1'; } catch (e) {}
    if (!segs.some(b => b.dataset.f === kind)) kind = 'all';
    function apply() {
      const term = q.value.trim().toLowerCase();
      let shown = 0;
      rows.forEach(tr => {
        const hide = (kind !== 'all' && !tr.dataset.kind.includes(kind)) || (gaps.checked && tr.dataset.gap !== '1')
          || (term && !tr.dataset.key.includes(term));
        tr.hidden = hide; if (!hide) shown++;
      });
      segs.forEach(b => { b.classList.toggle('on', b.dataset.f === kind); b.setAttribute('aria-selected', b.dataset.f === kind); });
      none.hidden = shown > 0;
      try { sessionStorage.setItem('pinKind', kind); sessionStorage.setItem('gapsOnly', gaps.checked ? '1' : '0'); } catch (e) {}
    }
    segs.forEach(b => b.addEventListener('click', () => { kind = b.dataset.f; apply(); }));
    gaps.addEventListener('change', apply);
    q.addEventListener('input', apply);
    apply();
  }

  // ---------------------------------------------------------------- tabs
  const TABS = [['coverage', 'Delivery coverage'], ['ratings', 'Ratings'], ['reviews', 'Reviews']];
  let DATA = null;

  function render(d) {
    DATA = d;
    $app.innerHTML = `
      <nav class="tabs" role="tablist" aria-label="Report">${TABS.map(([id, label]) =>
        `<a href="#${id}" role="tab" id="tab-${id}" aria-controls="view">${label}</a>`).join('')}</nav>
      <div id="view" role="tabpanel"></div>`;
    window.addEventListener('hashchange', show);
    show();
  }

  function show() {
    const tab = TABS.some(([id]) => '#' + id === location.hash) ? location.hash.slice(1) : 'coverage';
    TABS.forEach(([id]) => document.getElementById('tab-' + id).setAttribute('aria-selected', id === tab));
    const $view = document.getElementById('view');
    $view.setAttribute('aria-labelledby', 'tab-' + tab);
    if (tab === 'ratings') renderRatings(DATA, $view); else if (tab === 'reviews') renderReviews(DATA, $view); else renderCoverage(DATA, $view);
  }

  // ---------------------------------------------------------------- ratings & reviews
  // The office PC reads every listing's rating several times a day and keeps all of
  // it; latest.json carries one point per product per day (the last reading of the day).
  const RANGES = [['7', '7 days'], ['30', '30 days'], ['90', '90 days'], ['all', 'All']];
  const DAY = 864e5;
  const dayT = s => { const [y, m, dd] = s.split('-').map(Number); return Date.UTC(y, m - 1, dd); };
  const fmtDay = (t, year) => new Date(t).toLocaleDateString('en-IN',
    { day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}), timeZone: 'UTC' });
  const shortName = s => String(s).replace(/^Parxen\s+/i, '');
  const fmtNum = v => Number(v || 0).toLocaleString('en-IN');
  const store = (k, v) => { try { if (v === undefined) return sessionStorage.getItem(k); sessionStorage.setItem(k, v); } catch (e) {} return null; };

  // "20000 mAh 22.5W (A)" + "20000 mAh 22.5W (C)" -> "20000 mAh 22.5W (A) + (C)"
  function groupName(names) {
    if (names.length < 2) return names[0];
    const words = names.map(n => n.split(' '));
    let k = 0;
    while (k < words[0].length - 1 && words.every(w => w.length > k + 1 && w[k] === words[0][k])) k++;
    return words[0].slice(0, k).join(' ') + (k ? ' ' : '') + words.map(w => w.slice(k).join(' ')).join(' + ');
  }

  function ratingData(d) {
    const hist = d.rating_history || {};
    const rows = d.products.map(p => {
      let pts = (hist[p.id] || []).map(([day, stars, ratings, reviews, at]) => ({ day, t: dayT(day), stars, ratings, reviews, at }));
      if (!pts.length && p.rating && p.rating.at) {  // snapshot from before rating history existed
        const r = p.rating, day = r.at.slice(0, 10);
        pts = [{ day, t: dayT(day), stars: r.stars, ratings: r.ratings, reviews: r.reviews, at: r.at }];
      }
      return { p, pts, rated: pts.some(x => x.stars != null) };
    });
    // Flipkart shows one set of ratings for all variants of a listing: draw identical
    // histories once and say which products share them.
    const groups = new Map();
    rows.filter(r => r.rated).forEach(r => {
      const key = JSON.stringify(r.pts.map(x => [x.day, x.stars, x.ratings, x.reviews]));
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(r);
    });
    const series = [...groups.values()].map((members, i) => ({
      members, pts: members[0].pts, color: `var(--s${(i % 8) + 1})`,
      name: groupName(members.map(m => shortName(m.p.name))),
    }));
    // rated listings first (in product order), the ones with no ratings yet after them
    rows.sort((a, b) => (b.rated - a.rated) || (d.products.indexOf(a.p) - d.products.indexOf(b.p)));
    rows.forEach(r => { r.series = series.find(s => s.members.includes(r)); });
    const allT = rows.flatMap(r => r.pts.map(x => x.t));
    return { rows, series, lastT: allT.length ? Math.max(...allT) : null, firstT: allT.length ? Math.min(...allT) : null,
      lastAt: rows.flatMap(r => r.pts.map(x => x.at || '')).sort().pop() || null };
  }

  // the reading `range` days before the product's latest one (or its first, if history is shorter)
  function baseline(pts, range) {
    const last = pts[pts.length - 1];
    if (range === 'all') return pts[0];
    const cut = last.t - Number(range) * DAY;
    let base = pts[0];
    for (const x of pts) if (x.t <= cut) base = x;
    return base;
  }

  function delta(now, then, key, range, base) {
    if (!base || then == null || now == null) return '';
    const per = range === 'all' || base.t > base.lastT - Number(range) * DAY ? `since ${fmtDay(base.t)}` : `in ${range} days`;
    const dv = key === 'stars' ? Math.round((now - then) * 10) / 10 : now - then;
    if (!dv) return `<span class="dl">No change ${per}</span>`;
    const up = dv > 0, txt = key === 'stars' ? `${up ? '▲' : '▼'} ${Math.abs(dv).toFixed(1)}` : `${up ? '+' : '−'}${fmtNum(Math.abs(dv))}`;
    return `<span class="dl ${up ? 'up' : 'down'}"><b>${txt}</b> ${per}</span>`;
  }

  function renderRatings(d, $view) {
    document.title = 'Ratings';
    const R = ratingData(d);
    let range = store('rtRange') || '30';
    if (!RANGES.some(([k]) => k === range)) range = '30';
    const stamp = (d.generated_at || '').slice(0, 10);
    const days = R.firstT != null ? Math.round((R.lastT - R.firstT) / DAY) + 1 : 0;

    $view.innerHTML = `
      <header class="page-head">
        <div>
          <p class="eyebrow">Flipkart listings</p>
          <h1>Ratings</h1>
          <p class="sub">${R.lastAt ? `Updated ${when(R.lastAt)} · ` : ''}one reading per day, the last of that day${R.firstT != null ? ` · tracked since ${fmtDay(R.firstT, true)}` : ''}</p>
        </div>
        <div class="head-actions">
          <a class="btn primary" href="data/coverage.xlsx" download="parxen_flipkart_coverage_${stamp}.xlsx">${icon('download', 16)} Download Excel</a>
        </div>
      </header>
      <div class="rt-toolbar">
        <div class="seg" role="group" aria-label="Period">${RANGES.map(([k, label]) =>
          `<button type="button" data-r="${k}" aria-pressed="${k === range}" class="${k === range ? 'on' : ''}">${label}</button>`).join('')}</div>
        ${days < 2 ? '<span class="hint">Trend lines fill in as a new reading is added each day.</span>' : ''}
      </div>
      <section class="card table-card" id="rtTable"></section>
      <section class="card panel" style="padding-bottom:6px">
        <div class="panel-head" style="margin-bottom:0"><div><h2>Trends</h2><p class="sub">Hover or tap a chart to see each day's values</p></div>
          <ul class="series-legend" aria-label="Legend">${R.series.map(s =>
            `<li><span class="key" style="background:${s.color}"></span>${esc(s.name)}</li>`).join('')}</ul></div>
      </section>
      <div class="trend-grid">
        <section class="card panel"><h2>Star rating</h2><p class="sub">Average out of 5 on Flipkart</p><div class="chart" id="chStars"></div></section>
        <section class="card panel">
          <div class="panel-head" style="margin-bottom:0"><div><h2>Total ratings and reviews</h2><p class="sub">Count shown on Flipkart, cumulative</p></div>
            <div class="seg" role="group" aria-label="Count">
              <button type="button" data-m="ratings">Ratings</button><button type="button" data-m="reviews">Reviews</button></div></div>
          <div class="chart" id="chCounts"></div></section>
      </div>`;

    const metricBtns = [...$view.querySelectorAll('[data-m]')];
    let metric = store('rtMetric') === 'reviews' ? 'reviews' : 'ratings';

    function draw() {
      const from = range === 'all' || R.lastT == null ? -Infinity : R.lastT - Number(range) * DAY;
      // table
      const body = R.rows.map(r => {
        const last = r.pts[r.pts.length - 1];
        const shared = r.series && r.series.members.length > 1
          ? `<span class="rt-same">Same ratings as ${r.series.members.filter(m => m !== r).map(m => esc(shortName(m.p.name))).join(', ')}</span>` : '';
        const name = `<td class="rt-prod"><a href="${esc(r.p.url)}" target="_blank" rel="noopener noreferrer" title="Open on Flipkart">${esc(r.p.name)}</a>${shared}</td>`;
        if (!last) return `<tr>${name}<td colspan="3" class="muted">Not read yet</td></tr>`;
        if (!r.rated) return `<tr>${name}<td colspan="3" class="muted">No ratings on Flipkart yet<span class="dl">read ${esc(when(last.at))}</span></td></tr>`;
        const base = { ...baseline(r.pts, range), lastT: last.t }, same = base.t === last.t;
        const dl = k => same ? (k === 'stars' ? `<span class="dl">First reading ${fmtDay(last.t)}</span>` : '') : delta(last[k], base[k], k, range, base);
        return `<tr>${name}
          <td><span class="rt-val"><span class="rt-star" aria-hidden="true">★</span>${Number(last.stars).toFixed(1)}</span>${dl('stars')}</td>
          <td><span class="rt-val">${fmtNum(last.ratings)}</span>${dl('ratings')}</td>
          <td><span class="rt-val">${fmtNum(last.reviews)}</span>${dl('reviews')}</td></tr>`;
      }).join('');
      document.getElementById('rtTable').innerHTML = `<table class="tbl rt-tbl">
        <thead><tr><th scope="col">Product</th><th scope="col">Rating</th><th scope="col">Ratings</th><th scope="col">Reviews</th></tr></thead>
        <tbody>${body}</tbody></table>`;
      // charts
      const cut = s => s.pts.filter(x => x.t >= from && x.stars != null);
      lineChart(document.getElementById('chStars'), R.series.map(s => ({ ...s, pts: cut(s).map(x => ({ t: x.t, v: x.stars })) })),
        { fmt: v => v.toFixed(1), stars: true, what: 'Star rating' });
      lineChart(document.getElementById('chCounts'), R.series.map(s => ({ ...s, pts: cut(s).map(x => ({ t: x.t, v: x[metric] })) })),
        { fmt: fmtNum, change: true, what: metric === 'ratings' ? 'Total ratings' : 'Total reviews' });
      metricBtns.forEach(b => { b.classList.toggle('on', b.dataset.m === metric); b.setAttribute('aria-pressed', b.dataset.m === metric); });
    }
    $view.querySelectorAll('[data-r]').forEach(b => b.addEventListener('click', () => {
      range = b.dataset.r; store('rtRange', range);
      $view.querySelectorAll('[data-r]').forEach(x => { x.classList.toggle('on', x === b); x.setAttribute('aria-pressed', x === b); });
      draw();
    }));
    metricBtns.forEach(b => b.addEventListener('click', () => { metric = b.dataset.m; store('rtMetric', metric); draw(); }));
    draw();
  }

  // ---------------------------------------------------------------- reviews
  // Fetched by hand ("Fetch new reviews" in the office app): the first fetch keeps each
  // listing's newest 10, later fetches add the new ones. Reviewer names are never published.
  const REV_STARS = [['all', 'All'], ['5', '5★'], ['4', '4★'], ['3', '3★'], ['low', '1–2★']];
  const PAGE = 30;

  function renderReviews(d, $view) {
    document.title = 'Reviews';
    const revs = d.reviews || [], byId = new Map(d.products.map(p => [p.id, p]));
    const stamp = (d.generated_at || '').slice(0, 10);
    // one group per set of products sharing reviews (variants of one listing)
    const groups = new Map();
    revs.forEach(r => {
      const key = r.products.join(',');
      if (!groups.has(key)) {
        const ps = r.products.map(q => byId.get(q)).filter(Boolean);
        groups.set(key, { key, ps, name: groupName(ps.map(p => shortName(p.name))), first: r.seen });
      }
      const g = groups.get(key); if (r.seen < g.first) g.first = r.seen;
    });
    const G = [...groups.values()].sort((a, b) => a.ps[0].id - b.ps[0].id);
    const latest = revs.reduce((m, r) => r.seen > m ? r.seen : m, '');
    // "New": added by a later fetch than the listing's first one, in the last 7 days
    const isNew = r => r.seen > groups.get(r.products.join(',')).first
      && latest && (dayT(latest.slice(0, 10)) - dayT(r.seen.slice(0, 10))) <= 7 * DAY;

    let listing = store('rvListing') || 'all', stars = store('rvStars') || 'all', q = '', shown = PAGE;
    if (listing !== 'all' && !groups.has(listing)) listing = 'all';
    if (!REV_STARS.some(([k]) => k === stars)) stars = 'all';

    const dists = G.map(g => {
      const r = g.ps[0].rating || {};
      if (!r.dist) return '';
      const tot = r.dist.reduce((a, b) => a + b, 0);
      return `<article class="card dist-card"><h3>${esc(g.name)}</h3>
        <p class="dist-head"><span class="rt-val"><span class="rt-star" aria-hidden="true">★</span>${r.stars != null ? Number(r.stars).toFixed(1) : '–'}</span>
          <span class="muted">${fmtNum(tot)} ratings</span></p>
        <ul class="dist">${[5, 4, 3, 2, 1].map(s => {
          const c = r.dist[s - 1], pc = tot ? Math.round(100 * c / tot) : 0;
          return `<li title="${s} star: ${fmtNum(c)} ratings (${pc}%)"><span>${s}★</span><span class="hb-track"><span class="hb-fill" style="width:${pc}%"></span></span><span class="num">${fmtNum(c)}</span></li>`;
        }).join('')}</ul></article>`;
    }).join('');

    $view.innerHTML = `
      <header class="page-head">
        <div>
          <p class="eyebrow">Flipkart listings</p>
          <h1>Reviews</h1>
          <p class="sub">${d.reviews_fetched_at ? `Fetched ${when(d.reviews_fetched_at)} · ` : ''}newest first · reviewer names are not shown</p>
        </div>
        <div class="head-actions">
          <a class="btn primary" href="data/coverage.xlsx" download="parxen_flipkart_coverage_${stamp}.xlsx">${icon('download', 16)} Download Excel</a>
        </div>
      </header>
      ${!revs.length ? `<section class="empty card"><div class="empty-ico">${icon('search', 28)}</div><h2>No reviews fetched yet</h2>
        <p>Press <b>Fetch new reviews</b> on the Products page of the office app. The first fetch keeps each listing's newest 10 reviews; later fetches add the new ones.</p></section>` : `
      ${dists ? `<section class="dist-grid">${dists}</section>` : ''}
      <section class="card panel">
        <div class="toolbar">
          <div class="toolbar-left">
            <label class="select-wrap"><span class="sr">Listing</span>
              <select id="rvListing"><option value="all">All listings</option>${G.map(g => `<option value="${g.key}">${esc(g.name)}</option>`).join('')}</select></label>
            <div class="seg" role="group" aria-label="Stars">${REV_STARS.map(([k, l]) => `<button type="button" data-s="${k}">${l}</button>`).join('')}</div>
          </div>
          <label class="search">${icon('search', 15)}<input type="search" id="rvSearch" placeholder="Search reviews" aria-label="Search reviews"></label>
        </div>
        <p class="sub rv-count" id="rvCount"></p>
        <ol class="rv-list" id="rvList"></ol>
        <div class="rv-more"><button type="button" class="btn" id="rvMore" hidden>Show more</button></div>
      </section>`}`;
    if (!revs.length) return;

    const $list = document.getElementById('rvList'), $count = document.getElementById('rvCount'), $more = document.getElementById('rvMore');
    const $sel = document.getElementById('rvListing'), segs = [...$view.querySelectorAll('[data-s]')];
    $sel.value = listing;
    const posted = r => r.posted ? (r.approx ? `about ${new Date(dayT(r.posted)).toLocaleDateString('en-IN', { month: 'short', year: 'numeric', timeZone: 'UTC' })}` : fmtDay(dayT(r.posted), true)) : esc(r.age || '');
    function draw() {
      const term = q.trim().toLowerCase();
      const list = revs.filter(r => (listing === 'all' || r.products.join(',') === listing)
        && (stars === 'all' || (stars === 'low' ? r.stars <= 2 : r.stars === Number(stars)))
        && (!term || `${r.title} ${r.body} ${r.variant || ''} ${r.place || ''}`.toLowerCase().includes(term)));
      segs.forEach(b => { b.classList.toggle('on', b.dataset.s === stars); b.setAttribute('aria-pressed', b.dataset.s === stars); });
      $count.textContent = `${fmtNum(list.length)} review${list.length === 1 ? '' : 's'}${list.length !== revs.length ? ` of ${fmtNum(revs.length)}` : ''}`;
      $list.innerHTML = list.slice(0, shown).map(r => `
        <li class="rv">
          <div class="rv-top"><span class="rv-stars s${r.stars}" aria-label="${r.stars} out of 5 stars"><span aria-hidden="true">★</span>${r.stars}</span>
            <b class="rv-title">${esc(r.title)}</b>${isNew(r) ? '<span class="rv-new">New</span>' : ''}</div>
          ${r.body ? `<p class="rv-body">${esc(r.body)}</p>` : ''}
          <p class="rv-meta">${[listing === 'all' && G.length > 1 ? esc(groups.get(r.products.join(',')).name) : '', esc(r.variant || ''),
            esc(r.place || ''), posted(r), r.helpful ? `${r.helpful} found this helpful` : ''].filter(Boolean).join(' · ')}</p>
        </li>`).join('') || '<li class="no-rows">No reviews match this filter.</li>';
      $more.hidden = list.length <= shown;
    }
    $sel.addEventListener('change', () => { listing = $sel.value; store('rvListing', listing); shown = PAGE; draw(); });
    segs.forEach(b => b.addEventListener('click', () => { stars = b.dataset.s; store('rvStars', stars); shown = PAGE; draw(); }));
    document.getElementById('rvSearch').addEventListener('input', e => { q = e.target.value; shown = PAGE; draw(); });
    $more.addEventListener('click', () => { shown += PAGE; draw(); });
    draw();
  }

  // A small SVG line chart: one line per series on a shared day axis, a crosshair
  // and tooltip on hover/tap, and the latest value labelled at the end of each line.
  function niceStep(span, n) {
    const raw = span / n, p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p;
  }

  function lineChart(el, series, opt) {
    series = series.filter(s => s.pts.length);
    if (!series.length) { el.innerHTML = '<p class="chart-note">No ratings to chart for this period yet.</p>'; return; }
    const days = [...new Set(series.flatMap(s => s.pts.map(p => p.t)))].sort((a, b) => a - b);
    const vals = series.flatMap(s => s.pts.map(p => p.v));
    let lo = Math.min(...vals), hi = Math.max(...vals), step;
    if (opt.stars) {
      lo = Math.max(0, Math.floor((lo - 0.15) * 10) / 10); hi = Math.min(5, Math.ceil((hi + 0.15) * 10) / 10);
      while (hi - lo < 0.6) { if (lo > 0) lo = Math.round((lo - 0.1) * 10) / 10; if (hi < 5) hi = Math.round((hi + 0.1) * 10) / 10; if (lo <= 0 && hi >= 5) break; }
      step = hi - lo <= 0.8 ? 0.1 : hi - lo <= 1.6 ? 0.2 : 0.5;
    } else {
      const pad = Math.max((hi - lo) * 0.12, Math.max(hi * 0.02, 5));
      step = niceStep(hi - lo + 2 * pad, 4);
      lo = Math.max(0, Math.floor((lo - pad) / step) * step); hi = Math.ceil((hi + pad) / step) * step;
    }
    const ticks = []; for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.round(v * 100) / 100);

    function paint() {
      const W = Math.max(280, Math.round(el.clientWidth)), H = W < 480 ? 210 : 240;
      if (el._w === W && el._sig === JSON.stringify([series.map(s => s.pts), opt.what])) return;
      el._w = W; el._sig = JSON.stringify([series.map(s => s.pts), opt.what]);
      const yw = Math.max(...ticks.map(t => opt.fmt(t).length)) * 6.6 + 10;
      const m = { t: 10, r: 46, b: 26, l: yw }, iw = W - m.l - m.r, ih = H - m.t - m.b;
      const t0 = days[0], t1 = days[days.length - 1];
      const x = t => t0 === t1 ? m.l + iw / 2 : m.l + (t - t0) / (t1 - t0) * iw;
      const y = v => m.t + (hi - v) / (hi - lo) * ih;
      const nX = Math.max(2, Math.floor(iw / 78)), every = Math.max(1, Math.ceil(days.length / nX));
      const xTicks = days.filter((_, i) => i % every === 0);
      const showDots = days.length <= 14;
      let svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(opt.what)} by day, ${esc(series.map(s => `${s.name}: ${opt.fmt(s.pts[s.pts.length - 1].v)}`).join('; '))}">`;
      ticks.forEach(v => {
        svg += `<line class="${v === lo ? 'base' : 'grid'}" x1="${m.l}" x2="${m.l + iw}" y1="${y(v)}" y2="${y(v)}"/>`;
        svg += `<text class="ax" x="${m.l - 8}" y="${y(v) + 4}" text-anchor="end">${opt.fmt(v)}</text>`;
      });
      xTicks.forEach(t => { svg += `<text class="ax" x="${x(t)}" y="${H - 6}" text-anchor="middle">${fmtDay(t)}</text>`; });
      series.forEach(s => {
        const d = s.pts.map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join('');
        if (s.pts.length > 1) svg += `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
        (showDots ? s.pts : s.pts.slice(-1)).forEach(p =>
          svg += `<circle cx="${x(p.t)}" cy="${y(p.v)}" r="4" fill="${s.color}" stroke="var(--surface)" stroke-width="2"/>`);
      });
      // latest value at the end of each line, nudged apart so labels never overlap
      const ends = series.map(s => { const p = s.pts[s.pts.length - 1]; return { x: x(p.t), y: y(p.v), txt: opt.fmt(p.v) }; })
        .sort((a, b) => a.y - b.y);
      const seen = new Set();
      ends.forEach((e, i) => { if (i && e.y - ends[i - 1].y < 14 && Math.abs(e.x - ends[i - 1].x) < 40) e.y = ends[i - 1].y + 14; });
      ends.forEach(e => { const k = `${Math.round(e.x)}|${e.txt}|${Math.round(e.y)}`; if (seen.has(k)) return; seen.add(k);
        svg += `<text class="end" x="${e.x + 9}" y="${e.y + 4}">${e.txt}</text>`; });
      svg += `<line class="cross" x1="0" x2="0" y1="${m.t}" y2="${m.t + ih}" visibility="hidden"/><g class="hl"></g>`;
      svg += `<rect x="${m.l - 6}" y="0" width="${iw + 12}" height="${H}" fill="transparent"/></svg>`;
      el.innerHTML = svg + '<div class="chart-tip" hidden></div>';

      const $svg = el.querySelector('svg'), cross = $svg.querySelector('.cross'), hl = $svg.querySelector('.hl'), tip = el.querySelector('.chart-tip');
      const move = ev => {
        const r = $svg.getBoundingClientRect(), px = (ev.clientX - r.left) * W / r.width;
        let t = days[0]; days.forEach(dd => { if (Math.abs(x(dd) - px) < Math.abs(x(t) - px)) t = dd; });
        cross.setAttribute('x1', x(t)); cross.setAttribute('x2', x(t)); cross.setAttribute('visibility', 'visible');
        let dots = '', rows = '';
        series.forEach(s => {
          const i = s.pts.findIndex(p => p.t === t); if (i < 0) return;
          const p = s.pts[i], prev = s.pts[i - 1];
          dots += `<circle cx="${x(t)}" cy="${y(p.v)}" r="5" fill="${s.color}" stroke="var(--surface)" stroke-width="2"/>`;
          const ch = opt.change && prev && p.v !== prev.v ? ` <small>${p.v > prev.v ? '+' : '−'}${fmtNum(Math.abs(p.v - prev.v))}</small>` : '';
          rows += `<div class="tip-row"><span class="key" style="background:${s.color}"></span><span>${esc(s.name)}</span><b>${opt.fmt(p.v)}</b>${ch}</div>`;
        });
        hl.innerHTML = dots;
        tip.innerHTML = `<div class="tip-day">${fmtDay(t, true)}</div>${rows}`;
        tip.hidden = false;
        const scale = r.width / W, tw = tip.offsetWidth, cx = x(t) * scale;
        tip.style.left = `${Math.max(0, Math.min(r.width - tw, cx > r.width / 2 ? cx - tw - 12 : cx + 12))}px`;
        tip.style.top = '4px';
      };
      const hide = () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); hl.innerHTML = ''; };
      $svg.addEventListener('pointermove', move);
      $svg.addEventListener('pointerdown', move);
      $svg.addEventListener('pointerleave', ev => { if (ev.pointerType === 'mouse') hide(); });
    }
    el._paint = paint; el._w = null;
    paint();
    if (!el._ro && window.ResizeObserver) { el._ro = new ResizeObserver(() => el._paint && el._paint()); el._ro.observe(el); }
  }

  fetch('data/latest.json', { cache: 'no-store' })
    .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(render)
    .catch(() => {
      $app.innerHTML = `<section class="empty card load-error"><div class="empty-ico">${icon('alert', 28)}</div>
        <h2>No results published yet</h2><p>The report appears here after the first check is published from the office computer.</p></section>`;
    });
})();
