/* The Zoning Record: map app (map/index.html).
 * Data: data/properties.json  one entry per parcel; each has cases (Zoning Appeals,
 *                              planning or design review), each a timeline of hearings
 *       data/minutes/<id>.json  minutes text for one property, fetched on demand
 * Styles: style.css (paper, ink and marsh tokens shared with landing.css).
 */
(function () {
  'use strict';

  const CENTER = [32.8323, -79.8284];
  const GROUPS = [
    { key: 'approved', label: 'Approved / adopted', test: (s) => /^(Approved|Adopted by Council|Approved by staff|Reversed)$/.test(s) },
    { key: 'conditions', label: 'Approved with conditions', test: (s) => s === 'Approved with conditions' },
    { key: 'denied', label: 'Denied', test: (s) => /^(Denied|Denied by Council|Upheld)$/.test(s) },
    { key: 'pending', label: 'Pending / recommendation only', test: (s) => /^(Recommended approval|Recommended denial|Passed first reading|Deferred|No recommendation|Comments only)$/.test(s) },
    { key: 'withdrawn', label: 'Withdrawn', test: (s) => s === 'Withdrawn' },
    { key: 'other', label: 'Other / see minutes', test: () => true },
  ];
  const groupOf = (status) => GROUPS.find((g) => g.test(status));
  const tone = (key) => `--c:var(--${key});--cb:var(--${key}-bg)`;
  const statusTone = (s) => tone(groupOf(s).key);
  // Timeline events carry free-text decisions ("First reading: denied").
  const eventTone = (d) => tone(/denied/i.test(d) ? 'denied' : /conditions/i.test(d) ? 'conditions'
    : /approv|adopt/i.test(d) && !/recommend/i.test(d) ? 'approved'
    : /withdr/i.test(d) ? 'withdrawn' : /defer|recommend|pending|comments only/i.test(d) ? 'pending' : 'other');
  const BOARD = { boza: 'Zoning Appeals', planning: 'Planning', design: 'Design review' };
  const SHORT = { 'Annexation and zoning': 'Annexation', 'PD / development agreement amendment': 'PD amendment', 'Subdivision plat': 'Plat', 'Special exception': 'Special exc.' };
  const RELIEF = {
    front_setback: 'Front setback', side_setback: 'Side setback', rear_setback: 'Rear setback', multiple_setbacks: 'Several setbacks',
    height: 'Height', lot_coverage_or_bar: 'Lot coverage / building area', tree_removal_or_protection: 'Tree removal / protection',
    buffer: 'Buffer', parking: 'Parking', lot_size_density_subdivision: 'Lot size / density', accessory_structure: 'Accessory structure',
    signage: 'Signage', use: 'Use', porch_or_design_standard: 'Porch / design standard', dock_or_marsh: 'Dock / marsh',
  };
  // Same rule as prop_slug() in tools/static_pages.py: address plus parcel digits, stable as cases are added.
  const slugify = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  const propSlug = (p) => (p.id.startsWith('tms-') ? `${slugify(p.address)}-${p.id.replace(/[^0-9]/g, '')}` : slugify(p.id.startsWith('addr-') ? p.id.slice(5) : p.id));
  const STATUS_HELP = {
    'Reversed': 'Appeal granted: staff decision overturned.',
    'Upheld': 'Appeal denied: staff decision upheld.',
    'Comments only': 'Preliminary review: comments, no vote.',
    'Approved by staff': 'Minor change approved by staff.',
    'Recommended approval': 'Commission recommended approval. No Council decision found yet.',
    'Recommended denial': 'Commission recommended denial. No Council decision found yet.',
    'Passed first reading': 'Council passed first reading. Final reading not found yet.',
  };
  const GEO_LABEL = {
    'parcel': 'Pin and outline from the county parcel record',
    'address point': 'Pin from the county address point',
    'address point (TMS in minutes did not match)': 'Pin from the county address point (the TMS in the minutes points elsewhere)',
    'street estimate': 'Approximate pin, estimated along the street',
    'street estimate (TMS in minutes did not match)': 'Approximate pin, estimated along the street',
    'manual': 'Pin placed by hand',
  };
  const ICON = {
    ext: '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M7 17 17 7M8 7h9v9" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    doc: '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Zm0 0v5h5M9 13h6M9 17h6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    text: '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h10" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    play: '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M8 5v14l11-7Z" fill="currentColor"/></svg>',
  };

  const $ = (id) => document.getElementById(id);
  const { esc, track } = window.MPShared;  // shared.js loads first
  const fmtDate = (iso) => new Date(iso + 'T12:00:00').toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });

  // ---------- Usage analytics (GoatCounter events; no cookies, no search text) ----------
  const tester = new URLSearchParams(location.search).get('t');
  if (tester && /^[\w-]{1,30}$/.test(tester)) track('tester/' + tester.toLowerCase(), 'Tester link: ' + tester);

  let props = [];
  let propsMeta = {};
  const byId = new Map();
  const markers = new Map();
  const texts = {};  // minutes text per property, data/minutes/<id>.json (tools/split_data.py)
  let activeId = null;
  let shown = [];
  let board = '';

  // ---------- Lot thumbnails: satellite tiles + parcel outline, in one SVG ----------
  const TILE = 256;
  function project(lat, lng, z) {
    const n = TILE * 2 ** z;
    const s = Math.sin(lat * Math.PI / 180);
    return [(lng + 180) / 360 * n, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n];
  }
  function lotSvg(p, W, H) {
    if (!p.lat) return '';
    let z = 18;
    let cx, cy;
    if (p.rings) {
      const pts = p.rings.flat();
      const xs19 = pts.map((q) => project(q[0], q[1], 19));
      const bw = Math.max(...xs19.map((q) => q[0])) - Math.min(...xs19.map((q) => q[0]));
      const bh = Math.max(...xs19.map((q) => q[1])) - Math.min(...xs19.map((q) => q[1]));
      const scale = Math.max(bw / (W * 0.62), bh / (H * 0.62), 1);
      z = Math.max(13, Math.min(18, 19 - Math.ceil(Math.log2(scale))));  // Esri imagery is complete to z18
      const px = pts.map((q) => project(q[0], q[1], z));
      cx = (Math.max(...px.map((q) => q[0])) + Math.min(...px.map((q) => q[0]))) / 2;
      cy = (Math.max(...px.map((q) => q[1])) + Math.min(...px.map((q) => q[1]))) / 2;
    } else {
      [cx, cy] = project(p.lat, p.lng, z);
    }
    const x0 = cx - W / 2, y0 = cy - H / 2;
    let imgs = '';
    for (let tx = Math.floor(x0 / TILE); tx <= Math.floor((x0 + W) / TILE); tx++) {
      for (let ty = Math.floor(y0 / TILE); ty <= Math.floor((y0 + H) / TILE); ty++) {
        imgs += `<image href="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${ty}/${tx}" x="${tx * TILE}" y="${ty * TILE}" width="${TILE}" height="${TILE}"/>`;
      }
    }
    const shape = p.rings
      ? p.rings.map((r) => `<polygon points="${r.map((q) => project(q[0], q[1], z).map((v) => v.toFixed(1)).join(',')).join(' ')}" fill="rgba(255,255,255,.16)" stroke="#fff" stroke-width="2.5" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>`).join('')
      : `<circle cx="${cx}" cy="${cy}" r="7" fill="#191b18" stroke="#f5f2ea" stroke-width="2.5"/>`;
    return `<svg viewBox="${x0.toFixed(1)} ${y0.toFixed(1)} ${W} ${H}" preserveAspectRatio="xMidYMid slice" role="img" aria-label="Satellite view of ${esc(p.address)}">${imgs}${shape}</svg>`;
  }
  const thumbObserver = 'IntersectionObserver' in window ? new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting) continue;
      const el = en.target;
      thumbObserver.unobserve(el);
      const p = byId.get(el.dataset.thumb);
      if (p) el.insertAdjacentHTML('afterbegin', lotSvg(p, 330, 220));
    }
  }, { rootMargin: '400px 0px' }) : null;
  function thumbHtml(p, extra = '') {
    const ph = p.lat ? '' : '<div class="ph">No map location<br>in the record</div>';
    return `<div class="thumb" data-thumb="${esc(p.id)}">${ph}${extra}</div>`;
  }

  // ---------- Map ----------
  const map = L.map('map', { zoomControl: false }).setView(CENTER, 12);
  L.control.zoom({ position: 'topright' }).addTo(map);
  // OpenStreetMap, quieted to near-grayscale (CSS on this layer only) so cases, not streets, carry colour.
  const streets = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19, className: 'base-quiet',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);
  const satellite = L.layerGroup([
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 20, maxNativeZoom: 19, attribution: 'Imagery &copy; Esri, Maxar, Earthstar Geographics',
    }),
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 20, maxNativeZoom: 19, opacity: 0.7,
    }),
  ]);
  /* Town GIS layers drawn by the Town's map server for the current view (MapServer export),
     with the server's own legend shown while a layer is on. */
  const TOWN_GIS = 'https://maps.tompsc.com/arcgis/rest/services/Parcel_Search_New';
  const legendBox = L.DomUtil.create('div', 'gis-legend');
  legendBox.hidden = true;
  map.getContainer().appendChild(legendBox);
  const activeLegends = new Map();
  const minZooms = new Map(); // layers the Town's server only draws when zoomed in
  function renderLegends() {
    legendBox.hidden = !activeLegends.size;
    legendBox.innerHTML = [...activeLegends.entries()].map(([name, items]) => {
      const mz = minZooms.get(name);
      return `<div class="gis-legend-group"><b>${esc(name)}</b>${mz && map.getZoom() < mz ? '<span class="gis-zoom">Zoom in to see this layer</span>' : items}</div>`;
    }).join('');
  }
  map.on('zoomend', () => { if (activeLegends.size) renderLegends(); });
  function townLayer(name, service, layerId, minZoom) {
    if (minZoom) minZooms.set(name, minZoom);
    const group = L.layerGroup();
    let shown = null;
    const refresh = () => {
      if (!map.hasLayer(group)) return;
      const b = map.getBounds(), size = map.getSize();
      const sw = L.CRS.EPSG3857.project(b.getSouthWest()), ne = L.CRS.EPSG3857.project(b.getNorthEast());
      const url = `${TOWN_GIS}/${service}/MapServer/export?bbox=${sw.x},${sw.y},${ne.x},${ne.y}&bboxSR=3857&imageSR=3857`
        + `&size=${size.x},${size.y}&format=png32&transparent=true&layers=show:${layerId}&f=image`;
      const next = L.imageOverlay(url, b, { opacity: 0.55, interactive: false });
      next.once('load', () => { if (shown) group.removeLayer(shown); shown = next; });
      group.addLayer(next);
    };
    group.on('add', () => {
      map.on('moveend', refresh);
      refresh();
      track('layer/' + service, 'Map layer: ' + name);
      fetch(`${TOWN_GIS}/${service}/MapServer/legend?f=json`).then((r) => r.json()).then((d) => {
        const l = (d.layers || []).find((x) => x.layerId === layerId);
        if (!l || !map.hasLayer(group)) return;
        activeLegends.set(name, l.legend.map((i) => `<span><img alt="" src="data:${i.contentType};base64,${i.imageData}">${esc(i.label || l.layerName)}</span>`).join(''));
        renderLegends();
      }).catch(() => {});
    });
    group.on('remove', () => { map.off('moveend', refresh); group.clearLayers(); shown = null; activeLegends.delete(name); renderLegends(); });
    return group;
  }
  L.control.layers({ 'Map': streets, 'Satellite': satellite }, {
    'Zoning districts': townLayer('Zoning districts', 'MPSC_Zoning_New', 2, 16), // drawn at 1:12,000 and closer
    'Flood zones (FEMA 2021)': townLayer('Flood zones', 'MPSC_FloodZones', 3),
    'Future land use': townLayer('Future land use', 'MPSC_Land_Use_New', 3),
  }, { position: 'topright' }).addTo(map);
  const cluster = L.markerClusterGroup({
    // Group widely at city scale, tighter near street level, none from zoom 18.
    showCoverageOnHover: false, spiderfyOnMaxZoom: true, disableClusteringAtZoom: 18,
    maxClusterRadius: (z) => (z < 14 ? 70 : z < 16 ? 50 : z < 17 ? 35 : 22),
    iconCreateFunction: (c) => {
      const n = c.getChildCount();
      const s = n < 10 ? 30 : n < 50 ? 36 : 44;
      return L.divIcon({ html: `<div>${n}</div>`, className: 'cluster', iconSize: [s, s] });
    },
  });
  map.addLayer(cluster);
  const outline = L.layerGroup().addTo(map);

  // ---------- Draw a boundary (Redfin-style freehand) ----------
  let area = null;         // [[lat, lng], ...] or null
  let areaLayer = null;
  let drawing = false;
  const areaCtl = L.control({ position: 'topleft' });
  areaCtl.onAdd = () => {
    const el = L.DomUtil.create('div', 'area-ctl');
    L.DomEvent.disableClickPropagation(el);
    L.DomEvent.disableScrollPropagation(el);
    return el;
  };
  areaCtl.addTo(map);
  const PENCIL = '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  function renderAreaCtl() {
    const el = areaCtl.getContainer();
    if (drawing) {
      el.innerHTML = `<div class="draw-hint card">Drag to draw around an area</div>
        <button class="btn btn-outline btn-sm" type="button" data-area="cancel">Cancel</button>`;
    } else if (area) {
      el.innerHTML = `<button class="btn btn-primary btn-sm" type="button" data-area="remove">✕&nbsp;Remove boundary</button>
        <button class="btn btn-outline btn-sm" type="button" data-area="draw">${PENCIL}Redraw</button>`;
    } else {
      el.innerHTML = ''; // the entry point is "Draw an area on the map" in Filters
    }
  }
  function insideArea(lat, lng, poly) {
    let hit = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [yi, xi] = poly[i], [yj, xj] = poly[j];
      if ((yi > lat) !== (yj > lat) && lng < (xj - xi) * (lat - yi) / (yj - yi) + xi) hit = !hit;
    }
    return hit;
  }
  function areaUrl() {
    const u = new URL(location.href);
    if (area) u.searchParams.set('area', area.map(([a, b]) => `${a.toFixed(5)},${b.toFixed(5)}`).join(';'));
    else u.searchParams.delete('area');
    history.replaceState(null, '', u.pathname + u.search + u.hash);
  }
  function setArea(pts, { fit = true } = {}) {
    if (areaLayer) map.removeLayer(areaLayer);
    area = pts;
    areaLayer = pts ? L.polygon(pts, { color: '#2e5b3f', weight: 2.5, fillColor: '#2e5b3f', fillOpacity: 0.08, dashArray: null, interactive: false }).addTo(map) : null;
    if (pts && fit) map.fitBounds(areaLayer.getBounds(), { padding: [40, 40] });
    renderAreaCtl();
    areaUrl();
    if (props.length) apply();
  }
  function startDrawing() {
    if (!$('detailView').hidden) closeDetail();
    map.closePopup();
    drawing = true;
    map.dragging.disable();
    map.doubleClickZoom.disable();
    map.boxZoom.disable();
    map.getContainer().classList.add('drawing');
    renderAreaCtl();
  }
  function stopDrawing() {
    drawing = false;
    map.dragging.enable();
    map.doubleClickZoom.enable();
    map.boxZoom.enable();
    map.getContainer().classList.remove('drawing');
    renderAreaCtl();
  }
  // Freehand stroke with pointer events (mouse, pen and touch).
  (function () {
    const box = map.getContainer();
    let pts = null, line = null, lastPx = null;
    box.addEventListener('pointerdown', (e) => {
      if (!drawing || e.target.closest('.leaflet-control')) return;
      e.preventDefault();
      box.setPointerCapture(e.pointerId);
      const ll = map.mouseEventToLatLng(e);
      pts = [ll];
      lastPx = [e.clientX, e.clientY];
      line = L.polyline(pts, { color: '#2e5b3f', weight: 3, interactive: false }).addTo(map);
    });
    box.addEventListener('pointermove', (e) => {
      if (!drawing || !pts) return;
      if (Math.hypot(e.clientX - lastPx[0], e.clientY - lastPx[1]) < 4) return;
      lastPx = [e.clientX, e.clientY];
      pts.push(map.mouseEventToLatLng(e));
      line.setLatLngs(pts);
    });
    const finish = () => {
      if (!drawing || !pts) return;
      map.removeLayer(line);
      const raw = pts;
      pts = null; line = null;
      stopDrawing();
      if (raw.length < 3) return;
      // Thin the stroke to at most ~80 vertices so the shareable URL stays short.
      const step = Math.max(1, Math.ceil(raw.length / 80));
      const thin = raw.filter((_, i) => i % step === 0).map((ll) => [ll.lat, ll.lng]);
      if (thin.length >= 3) { setArea(thin, { fit: false }); track('draw-boundary', 'Drew a boundary'); }
    };
    box.addEventListener('pointerup', finish);
    box.addEventListener('pointercancel', finish);
  })();
  areaCtl.getContainer().addEventListener('click', (e) => {
    const b = e.target.closest('button[data-area]');
    if (!b) return;
    const a = b.dataset.area;
    if (a === 'draw') startDrawing();
    else if (a === 'cancel') stopDrawing();
    else if (a === 'remove') setArea(null);
  });
  renderAreaCtl();

  $('legend').innerHTML = '<summary>Legend</summary><div class="legend-body">' + GROUPS.map((g) =>
    `<div><span class="dot" style="${tone(g.key)}"></span>${esc(g.label)}</div>`).join('') +
    '<div class="legend-note">● zoning appeal &nbsp;◆ rezoning &amp; planning &nbsp;■ design review</div>' +
    '<div class="legend-note"><span class="soon-key">Nov 9</span> on an upcoming agenda (date of the meeting)</div></div>';

  function pinIcon(p, cases, state) {
    const c = (cases || p.cases)[0];
    // Cases without a number (design review) are labelled by short address, e.g. "102 Pitt".
    const short = (p.address.match(/^(\d+[A-Z]?(?:\s*&\s*\d+)?\s+\S+)/) || [])[1];
    const label = c.case || short || SHORT[c.kind] || c.kind;
    const extra = p.cases.length > 1 ? ` +${p.cases.length - 1}` : '';
    return L.divIcon({
      className: `pill-marker ${c.board}${state ? ' ' + state : ''}`,
      html: `<span><span class="dot" style="${statusTone(c.status)}"></span><span class="lbl">${esc(label)}${extra}</span></span>`,
      iconSize: [0, 0],
    });
  }
  function markState(id, cls, on) {
    const m = markers.get(id);
    if (!m) return;
    const el = m.getElement();
    if (el) {
      el.classList.toggle(cls, on);
    }
  }

  // ---------- Filtering ----------
  function filters() {
    return {
      q: $('q').value.trim().toLowerCase(), board,
      group: $('fDecision').value, kind: $('fKind').value, year: $('fYear').value, inView: $('fInView').checked,
    };
  }
  function caseMatches(c, f) {
    if (f.board && c.board !== f.board) return false;
    if (f.group && groupOf(c.status).key !== f.group) return false;
    if (f.kind && c.kind !== f.kind) return false;
    if (f.year && !c.events.some((e) => e.date.startsWith(f.year))) return false;
    return true;
  }
  function apply() {
    const f = filters();
    const terms = f.q.split(/\s+/).filter(Boolean);
    const bounds = map.getBounds();
    shown = [];
    // Minor staff approvals (a new roof, a fence) are hidden unless asked for by Type or search.
    const hideMinor = f.kind !== 'Staff approval' && !terms.length;
    let minorHidden = 0;
    for (const p of props) {
      const all = p.cases.filter((c) => caseMatches(c, f));
      if (!all.length) continue;
      if (terms.length && !terms.every((t) => p._search.includes(t))) continue;
      if (f.inView && !(p.lat && bounds.contains([p.lat, p.lng]))) continue;
      if (area && !(p.lat && insideArea(p.lat, p.lng, area))) continue;
      const cs = hideMinor ? all.filter((c) => c.kind !== 'Staff approval') : all;
      if (!cs.length) { minorHidden++; continue; }
      shown.push({ p, cases: cs });
    }
    cluster.clearLayers();
    cluster.addLayers(shown.filter((s) => s.p.lat).map((s) => {
      const m = markers.get(s.p.id);
      m.setIcon(pinIcon(s.p, s.cases, s.p.id === activeId ? 'active' : ''));
      return m;
    }));
    for (const id of ['fDecision', 'fKind', 'fYear']) $(id).classList.toggle('on', !!$(id).value);
    $('reset').hidden = !(f.group || f.kind || f.year || f.inView || f.board || f.q || area);
    const nf = [f.group, f.kind, f.year, f.inView, area].filter(Boolean).length;
    $('filtersN').hidden = !nf;
    $('filtersN').textContent = nf;
    renderList();
    const nc = shown.reduce((a, s) => a + s.cases.length, 0);
    $('paneShowTxt').textContent = `Show list (${nc.toLocaleString()} ${nc === 1 ? 'case' : 'cases'})`;
    $('count').textContent = `${shown.length.toLocaleString()} ${shown.length === 1 ? 'property' : 'properties'} · ${nc.toLocaleString()} ${nc === 1 ? 'case' : 'cases'}${area ? ' inside your boundary' : ''}${minorHidden ? ` · ${minorHidden} minor approvals hidden` : ''}`;
  }

  const LIMIT = 300;
  function renderList() {
    const el = $('results');
    if (!shown.length) {
      el.innerHTML = window.MPSuggest && MPSuggest.isAddress($('q').value)
        ? '<li class="empty">No cases at this address. Pick it from the suggestions under the search box to see its zoning and the nearest cases.</li>'
        : '<li class="empty">No cases match. Try clearing the search or a filter.</li>';
      return;
    }
    el.innerHTML = shown.slice(0, LIMIT).map(({ p, cases }) => {
      const c = cases[0];
      const n = p.cases.length;
      return `<li><button type="button" class="prop" data-id="${esc(p.id)}">
        ${thumbHtml(p, n > 1 ? `<span class="count">${n} cases</span>` : '')}
        <span class="prop-body">
          <span class="eyebrow"><span>${esc(c.kind)}</span><span>·</span><span>${esc(BOARD[c.board])}</span></span>
          <span class="prop-title">${esc(p.address)}</span>
          ${c.request ? `<span class="prop-req">${esc(c.request)}</span>` : ''}
          <span class="prop-foot">
            <span class="badge" style="${statusTone(c.status)}"><span class="dot"></span>${esc(c.status)}</span>
            <span class="prop-date">${c.case ? `<span class="muted">${esc(c.case)} · </span>` : ''}${fmtDate(c.date)}</span>
          </span>
        </span>
      </button></li>`;
    }).join('') + (shown.length > LIMIT ? `<li class="empty">Showing the ${LIMIT} most recent. Search, filter or zoom the map to narrow.</li>` : '');
    if (thumbObserver) el.querySelectorAll('[data-thumb]').forEach((t) => { if (byId.get(t.dataset.thumb)?.lat) thumbObserver.observe(t); });
  }

  // ---------- Detail ----------
  function setActive(id) {
    if (activeId) markState(activeId, 'active', false);
    activeId = id;
    if (id) markState(id, 'active', true);
    outline.clearLayers();
    const p = id && byId.get(id);
    if (p && p.rings) {
      const ink = getComputedStyle(document.documentElement).getPropertyValue('--foreground').trim() || '#191b18';
      L.polygon(p.rings, { color: ink, weight: 2.5, fillColor: ink, fillOpacity: 0.1, interactive: false }).addTo(outline);
    }
  }

  function docLinks(e) {
    if (!e.docs) return '';
    const n = {};
    return e.docs.map((d) => {
      const name = d.all ? `${d.t} (whole meeting)` : d.t;
      n[name] = (n[name] || 0) + 1;
      const label = n[name] > 1 ? `${name} ${n[name]}` : name;
      return `<a class="btn btn-outline btn-sm" href="${esc(d.u)}" target="_blank" rel="noopener" title="${esc(d.l)}">${ICON.doc}${esc(label)}</a>`;
    }).join('');
  }
  /* Meeting recordings (data/videos.json) and, where a transcript exists, the moment the case
     comes up (data/video-moments.json; located from Open Publica's transcripts, so approximate). */
  let videos = {}, moments = {};
  fetch('data/videos.json').then((r) => (r.ok ? r.json() : {})).then((d) => { videos = d; }).catch(() => {});
  fetch('data/video-moments.json').then((r) => (r.ok ? r.json() : {})).then((d) => { moments = d; }).catch(() => {});
  const hms = (t) => (t >= 3600 ? `${Math.floor(t / 3600)}:${String(Math.floor(t % 3600 / 60)).padStart(2, '0')}` : `${Math.floor(t / 60)}`) + `:${String(t % 60).padStart(2, '0')}`;
  function videoLink(e) {
    const m = moments[e.id];
    if (m) return `<a class="btn btn-ghost btn-sm" href="https://www.youtube.com/watch?v=${esc(m[0])}&t=${m[1]}s" target="_blank" rel="noopener" data-track="video/moment" title="Approximate: located from an automatic transcript">${ICON.play}Watch from ${hms(m[1])}</a>`;
    const id = videos[e.date] && videos[e.date][e.body];
    if (id) return `<a class="btn btn-ghost btn-sm" href="https://www.youtube.com/watch?v=${esc(id)}" target="_blank" rel="noopener" data-track="video/watch">${ICON.play}Watch meeting</a>`;
    return '';
  }
  function eventLinks(e) {
    const pdf = e.town ? `${e.town}#page=${e.page}` : null;
    return `${videoLink(e)}${docLinks(e)}
      <button class="btn btn-secondary btn-sm" type="button" data-excerpt="${esc(e.id)}" aria-expanded="false">${ICON.text}<span>Minutes</span></button>
      ${pdf ? `<a class="btn btn-ghost btn-sm" href="${esc(pdf)}" target="_blank" rel="noopener">${ICON.ext}PDF p.${e.page}</a>` : ''}
`;
  }
  function factsHtml(c) {
    const f = c.facts;
    if (!f) return '';
    const bits = [];
    if (f.relief && RELIEF[f.relief]) bits.push(`<span class="badge badge-outline">${esc(RELIEF[f.relief])}</span>`);
    if (f.magnitude) bits.push(`<span class="badge badge-outline">${esc(f.magnitude)}</span>`);
    if (f.vote) bits.push(`<span class="badge badge-outline">Vote ${esc(f.vote)}</span>`);
    return `${bits.length ? `<div class="facts">${bits.join('')}</div>` : ''}
      ${f.key_factor ? `<p class="summary"><span class="ai-tag" title="Summarised from the minutes by AI and checked against them; the minutes are authoritative.">AI summary</span>${esc(f.key_factor)}</p>` : ''}
      ${f.evidence && f.evidence.length ? `<details class="evidence"><summary>From the minutes</summary>${f.evidence.map((q) => `<blockquote>“${esc(q)}”</blockquote>`).join('')}</details>` : ''}`;
  }

  /* Last recorded transfer and county appraisal (tools/sales.py). Nominal transfers
     (trust, family, correction deeds under $1,000) are never shown as a price. */
  function money(v) {
    if (v >= 1e6) return '$' + (Math.round(v / 1e4) / 100) + 'M';
    return '$' + Math.round(v).toLocaleString('en-US');
  }
  function saleHtml(p) {
    const s = p.sale;
    if (!s || !s.date) return '';
    const when = new Date(s.date + 'T12:00:00').toLocaleDateString('en-US', { year: 'numeric', month: 'short' });
    const sold = s.nominal || !s.price
      ? `Last transfer ${when}, no market price recorded`
      : `Last sold <b>${money(s.price)}</b> in ${when}`;
    const appr = s.appraisal ? ` · County appraisal ${money(s.appraisal)}${s.building ? ` (land ${money(s.land)})` : ''}` : '';
    // A market sale within 3 years after an approval on this lot: state the timing, nothing more.
    let timing = '';
    if (!s.nominal && s.price) {
      const ok = /^(Approved|Approved with conditions|Adopted by Council|Reversed)$/;
      const prior = p.cases.filter((c) => ok.test(c.status) && c.kind !== 'Staff approval' && c.date < s.date)
        .sort((a, b) => (a.date < b.date ? 1 : -1))[0];
      if (prior) {
        const m = (+s.date.slice(0, 4) - +prior.date.slice(0, 4)) * 12 + (+s.date.slice(5, 7) - +prior.date.slice(5, 7));
        const verb = prior.status === 'Adopted by Council' ? 'adopted' : 'approved';
        const mon = new Date(prior.date + 'T12:00:00').toLocaleDateString('en-US', { year: 'numeric', month: 'short' });
        if (m <= 36) timing = `<br><span class="muted">Sold ${m <= 0 ? 'the same month' : `${m} month${m === 1 ? '' : 's'}`} after the ${esc(prior.kind.toLowerCase())}${prior.case ? ' (' + esc(prior.case) + ')' : ''} was ${verb} in ${mon}.</span>`;
      }
    }
    const earlier = (s.earlier || []).filter((h) => h[1] >= 1000)
      .map((h) => `${new Date(h[0] + 'T12:00:00').toLocaleDateString('en-US', { year: 'numeric', month: 'short' })} ${money(h[1])}`);
    return `<p class="sale-line">${sold}${s.deed ? ` <span class="muted">· deed ${esc(s.deed)}</span>` : ''}${appr}
      <span class="muted small sale-info" title="Charleston County records. The appraisal is the county's value for property tax, not a market estimate. Earlier sales appear as they are recorded, from November 2026.">ⓘ</span>${timing}${earlier.length ? `<br><span class="muted">Earlier sales recorded: ${earlier.join(' · ')}</span>` : ''}</p>`;
  }

  function zoningHtml(p) {
    const z = p.zoning;
    if (!z) return '';
    const parts = [];
    // A badge is a link only when the Town publishes a page for the district (planned developments often have none).
    const badge = (href, title, text) => (href
      ? `<a class="badge badge-outline" href="${esc(href)}" target="_blank" rel="noopener" title="${esc(title)}">${text}</a>`
      : `<span class="badge badge-outline" title="${esc(title)}">${text}</span>`);
    if (z.zoning) parts.push(badge(z.zoning_link, 'Zoning district (Town of Mount Pleasant)', `Zoning ${esc(z.zoning.join(' / '))}${z.split ? ' (split)' : ''}`));
    for (const o of z.overlays || []) parts.push(badge(o.link, o.label || 'Overlay district', `${esc(o.name)}${o.label ? ' · ' + esc(o.label) : ''}`));
    if (z.height) parts.push(`<span class="badge badge-outline" title="${esc(z.height_note || '')}">Height ${esc(z.height)}</span>`);
    if (z.flu) parts.push(`<span class="badge badge-outline" title="Comprehensive Plan future land use">Plan: ${esc(z.flu)}</span>`);
    return `<details class="zoning"><summary><span class="zoning-label">Zoning on this lot</span>${z.zoning ? ` <span class="muted small">${esc(z.zoning.join(' / '))}${(z.overlays || []).length ? ' + ' + z.overlays.length + ' overlay' + (z.overlays.length > 1 ? 's' : '') : ''}</span>` : ''}</summary><div class="facts">${parts.join('')}</div></details>`;
  }

  function caseCard(c, term) {
    const help = STATUS_HELP[c.status];
    return `
      <article class="card case-card">
        <div class="case-top">
          <div>
            <div class="case-id">${c.case ? `<span class="mono">${esc(c.case)}</span> · ` : ''}${esc(c.kind)}</div>
            <div class="case-sub">${esc(BOARD[c.board])}</div>
          </div>
          <span class="badge" style="${statusTone(c.status)}"><span class="dot"></span>${esc(c.status)}</span>
        </div>
        ${c.request ? `<p class="request">${highlight(c.request, term)}</p>` : ''}
        ${factsHtml(c)}
        ${help ? `<p class="note">${esc(help)}</p>` : ''}
        ${c.status_evidence ? `<p class="note">Outcome from the minutes of ${esc(fmtDate(c.status_evidence.date))}: “${esc(c.status_evidence.quote)}”</p>` : ''}
        <ol class="timeline">
          ${c.events.map((e) => `
            <li style="${eventTone(e.decision)}">
              <div class="tl-head">
                <span class="tl-body">${esc(e.body)}${e.ord ? ` <span class="muted">· Ord. ${esc(e.ord)}</span>` : ''}</span>
                <span class="tl-date">${fmtDate(e.date)}</span>
              </div>
              <div class="tl-decision">${esc(e.decision)}${e.item ? ` <span class="muted">(${esc(e.item)})</span>` : ''}</div>
              ${e.note ? `<p class="note">${esc(e.note)}</p>` : ''}
              <div class="actions">${eventLinks(e)}</div>
              <div class="excerpt" id="ex-${esc(e.id)}" hidden></div>
            </li>`).join('')}
        </ol>
      </article>`;
  }

  function openProperty(id, { fly = true } = {}) {
    const p = byId.get(id);
    if (!p) return;
    addrLayer.clearLayers();
    track('open-property', p.address);
    map.closePopup();
    setActive(id);
    paneOpenIfClosed();
    $('listView').hidden = true;
    $('detailView').hidden = false;
    document.body.classList.remove('show-map');
    syncMapToggle();
    const term = filters().q;
    const tms = [p.tms, ...(p.other_tms || [])].filter(Boolean);
    $('detail').innerHTML = `
      ${p.lat ? `<div class="detail-hero">${lotSvg(p, 660, 290)}</div>` : ''}
      <h2>${esc(p.address)}</h2>
      ${p.name ? `<p class="aka">${esc(p.name)}</p>` : ''}
      <div class="facts">
        ${tms.map((t) => `<span class="badge badge-outline">TMS ${esc(t)}</span>`).join('')}
        ${p.acres ? `<span class="badge badge-outline">${p.acres} acres</span>` : ''}
        <span class="badge badge-outline">${p.cases.length} ${p.cases.length === 1 ? 'case' : 'cases'}</span>
        ${p.lat ? `<a class="btn btn-ghost btn-sm" href="https://www.google.com/maps/search/?api=1&query=${p.lat},${p.lng}" target="_blank" rel="noopener">${ICON.ext}Google Maps</a>` : ''}
      </div>
      ${saleHtml(p)}
      ${agendaBanner(p)}
      ${p.lat ? '' : '<p class="unmapped">This location could not be placed on the map: the minutes give no street number, or the parcel number has since been retired.</p>'}
      ${p.cases.map((c) => caseCard(c, term)).join('')}
      ${zoningHtml(p)}
      <div class="detail-actions">
        ${hoodLink(p)}
        <div class="detail-btns">
          <a class="btn btn-primary btn-sm" href="plan.html?address=${encodeURIComponent(p.address)}">Plan a request here</a>
          <button class="btn btn-outline btn-sm" type="button" data-alerts="property" data-pid="${esc(p.id)}">Get alerts nearby</button>
          <a class="btn btn-ghost btn-sm" href="p/${propSlug(p)}/" data-track="property/permalink">Permanent page</a>
        </div>
        ${p.geo ? `<p class="geo-note">${esc(GEO_LABEL[p.geo] || p.geo)}</p>` : ''}
        <p class="report-row"><button type="button" class="linklike" data-report="${esc(p.id)}" data-report-label="${esc(p.address)}">Report an error</button></p>
      </div>`;
    $('pane').scrollTop = 0;
    if (fly && p.lat) {
      const bounds = p.rings ? L.latLngBounds(p.rings.flat()) : L.latLng(p.lat, p.lng).toBounds(120);
      map.flyToBounds(bounds, { maxZoom: 18, padding: [60, 60], duration: 0.6 });
    }
    history.replaceState(null, '', location.pathname + location.search + '#' + encodeURIComponent(id)); // absolute: the page has <base href="../">
  }
  function closeDetail() {
    addrLayer.clearLayers();
    setActive(null);
    $('detailView').hidden = true;
    $('listView').hidden = false;
    history.replaceState(null, '', location.pathname + location.search);
  }
  function highlight(text, term) {
    let out = esc(text);
    for (const t of (term || '').split(/\s+/).filter((x) => x.length > 2)) {
      out = out.replace(new RegExp(`(${t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi'), '<mark>$1</mark>');
    }
    return out;
  }
  async function toggleExcerpt(btn) {
    const id = btn.dataset.excerpt;
    const box = document.getElementById('ex-' + id);
    const label = btn.querySelector('span');
    if (!box.hidden) {
      box.hidden = true; btn.setAttribute('aria-expanded', 'false'); label.textContent = 'Minutes';
      return;
    }
    const pid = id.split('~')[0];
    if (!texts[pid]) {
      label.textContent = 'Loading…';
      try {
        const r = await fetch(`data/minutes/${encodeURIComponent(pid)}.json`);
        texts[pid] = r.ok ? await r.json() : {};  // 404: no minutes text for this property
      } catch (e) {
        label.textContent = 'Could not load';
        return;
      }
    }
    const t = texts[pid][id];
    box.innerHTML = t ? highlight(t, filters().q) : 'No discussion was recorded for this item. See the PDF.';
    box.hidden = false; btn.setAttribute('aria-expanded', 'true'); label.textContent = 'Hide minutes';
    track('minutes', 'Read minutes text');
  }

  // ---------- Map preview card ----------
  function preview(p, latlng) {
    const s = shown.find((x) => x.p.id === p.id);
    const c = (s ? s.cases : p.cases)[0];
    const html = `
      <div class="thumb">${lotSvg(p, 280, 140)}${p.cases.length > 1 ? `<span class="count">${p.cases.length} cases</span>` : ''}</div>
      <div class="preview-body">
        <span class="eyebrow">${esc(c.kind)} · ${esc(BOARD[c.board])}</span>
        <span class="preview-title">${esc(p.address)}</span>
        <span><span class="badge" style="${statusTone(c.status)}"><span class="dot"></span>${esc(c.status)}</span>
          <span class="muted small">&nbsp;${c.case ? esc(c.case) + ' · ' : ''}${fmtDate(c.date)}</span></span>
        <button class="btn btn-primary btn-sm" type="button" data-open="${esc(p.id)}">Open</button>
      </div>`;
    L.popup({ className: 'preview', offset: [0, -10], maxWidth: 300, autoPanPadding: [40, 40] })
      .setLatLng(latlng).setContent(html).openOn(map);
  }
  map.getContainer().addEventListener('click', (e) => {
    const b = e.target.closest('button[data-open]');
    if (b) openProperty(b.dataset.open, { fly: false });
  });

  // ---------- An address with no cases: where it is, its zoning, and the nearest cases ----------
  const addrLayer = L.layerGroup().addTo(map);
  const TOWN_Q = 'https://maps.tompsc.com/arcgis/rest/services/Parcel_Search_New';
  const byPid = new Map(); // county parcel number (10 digits) → property with cases
  let hoodShapes = null;
  function metersBetween(a, b, c, d) {
    const k = Math.PI / 180, x = (d - b) * k * Math.cos(((a + c) / 2) * k), y = (c - a) * k;
    return Math.sqrt(x * x + y * y) * 6371000;
  }
  const farText = (m) => (m < 300 ? `${Math.round(m * 3.281 / 10) * 10} ft` : `${(m / 1609.34).toFixed(m < 1609 ? 2 : 1)} mi`);
  function inRings(lat, lng, rings) {
    let hit = false;
    for (const ring of rings) for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if ((yi > lat) !== (yj > lat) && lng < (xj - xi) * (lat - yi) / (yj - yi) + xi) hit = !hit;
    }
    return hit;
  }
  function openAddress(a) {
    track('open-address', 'Opened an address with no cases');
    map.closePopup();
    setActive(null);
    paneOpenIfClosed();
    $('listView').hidden = true;
    $('detailView').hidden = false;
    document.body.classList.remove('show-map');
    syncMapToggle();
    const near = props.filter((p) => p.lat).map((p) => ({ p, m: metersBetween(a.lat, a.lng, p.lat, p.lng) }))
      .filter((x) => x.m < 805).sort((x, y) => x.m - y.m);
    const latest = (p) => p.cases.slice().sort((x, y) => (y.date || '').localeCompare(x.date || ''))[0];
    const tms = a.pids.slice(0, 3).map(MPSuggest.tmsOf);
    $('detail').innerHTML = `
      <h2>${esc(a.label)}</h2>
      <div class="facts">
        ${tms.map((t) => `<span class="badge badge-outline">TMS ${esc(t)}</span>`).join('')}${a.pids.length > 3 ? `<span class="badge badge-outline">+${a.pids.length - 3} unit parcels</span>` : ''}
        ${a.out ? '<span class="badge badge-outline" title="Charleston County, not the Town. Town boards hear a case here only after annexation.">Outside town limits</span>' : ''}
        <a class="btn btn-ghost btn-sm" href="https://www.google.com/maps/search/?api=1&query=${a.lat},${a.lng}" target="_blank" rel="noopener">${ICON.ext}Google Maps</a>
      </div>
      <p class="addr-none">No zoning cases on this lot in the record: no variances, rezonings, or design or historic reviews since ${esc(String(propsMeta.first || '2017').slice(0, 4))}.</p>
      <div class="addr-zoning"></div>
      <p class="hood-link addr-hood" hidden></p>
      <h3 class="section-h">${near.length ? `Nearest cases <span class="muted small">within half a mile · ${near.length}</span>` : 'No cases within half a mile'}</h3>
      ${near.length ? `<ul class="near-list">${near.slice(0, 6).map(({ p, m }) => { const c = latest(p); return `<li><button type="button" data-open-prop="${esc(p.id)}">
        <span class="near-a">${esc(p.address)}</span><span class="near-d">${farText(m)}</span>
        <span class="near-c">${esc(c.kind)} · ${esc(c.status)}${c.date ? ' · ' + esc(c.date.slice(0, 4)) : ''}${p.cases.length > 1 ? ` · ${p.cases.length} cases` : ''}</span></button></li>`; }).join('')}</ul>` : ''}
      <div class="detail-actions">
        <div class="detail-btns">
          <a class="btn btn-primary btn-sm" href="plan.html?address=${encodeURIComponent(a.label)}">Plan a request here</a>
          <button class="btn btn-outline btn-sm" type="button" data-alerts="address">Get alerts nearby</button>
        </div>
        <p class="geo-note">Address and location from the Town of Mount Pleasant address list. Zoning from the Town's zoning map.</p>
      </div>`;
    $('pane').scrollTop = 0;
    addrLayer.clearLayers();
    L.circleMarker([a.lat, a.lng], { radius: 8, color: '#fff', weight: 3, fillColor: '#191b18', fillOpacity: 1 }).addTo(addrLayer);
    map.flyTo([a.lat, a.lng], Math.max(map.getZoom(), 17), { duration: 0.6 });
    history.replaceState(null, '', location.pathname + location.search + '#addr=' + encodeURIComponent(a.label));
    const box = $('detail');
    const still = () => box.querySelector('h2') && box.querySelector('h2').textContent === a.label;
    // Lot outline and zoning, live from the Town's map server (no owner fields are requested).
    if (a.pids.length) {
      const where = encodeURIComponent(`PID IN (${a.pids.slice(0, 8).map((x) => `'${x}'`).join(',')})`);
      fetch(`${TOWN_Q}/MPSC_Base_New/MapServer/2/query?where=${where}&outFields=PID,ACRES_CAL&outSR=4326&f=json`).then((r) => r.json()).then((d) => {
        if (!still()) return;
        for (const f of d.features || []) L.polygon(f.geometry.rings.map((r) => r.map(([x, y]) => [y, x])), { color: '#191b18', weight: 2, fill: true, fillOpacity: 0.08, interactive: false }).addTo(addrLayer);
        const acres = (d.features || []).reduce((t, f) => t + (f.attributes.ACRES_CAL || 0), 0);
        if (acres && a.pids.length === 1) box.querySelector('.facts').insertAdjacentHTML('beforeend', `<span class="badge badge-outline">${acres.toFixed(2)} acres</span>`);
      }).catch(() => {});
      fetch(`${TOWN_Q}/MPSC_Zoning_New/MapServer/2/query?where=${encodeURIComponent(`PARCEL_ID='${a.pids[0]}'`)}&outFields=ZONINGVALU,SPLITZONED,LINK&returnGeometry=false&f=json`).then((r) => r.json()).then((d) => {
        const z = (d.features || [])[0];
        if (!still() || !z) return;
        const v = z.attributes.ZONINGVALU, link = z.attributes.LINK;
        box.querySelector('.addr-zoning').innerHTML = `<div class="facts"><span class="zoning-label">Zoning</span> ${link
          ? `<a class="badge badge-outline" href="${esc(link)}" target="_blank" rel="noopener" title="Zoning district (Town of Mount Pleasant)">${esc(v)}</a>`
          : `<span class="badge badge-outline">${esc(v)}</span>`}${z.attributes.SPLITZONED === 'Y' ? ' <span class="muted small">split zoned</span>' : ''}</div>`;
      }).catch(() => {});
    }
    (hoodShapes ? Promise.resolve(hoodShapes) : fetch('data/neighborhood-shapes.json').then((r) => r.json()).then((d) => (hoodShapes = d)))
      .then((shapes) => {
        const slug = Object.keys(shapes).find((k) => inRings(a.lat, a.lng, shapes[k]));
        const h = slug && hoods && hoods.bySlug[slug];
        if (!still() || !h) return;
        const el = box.querySelector('.addr-hood');
        el.innerHTML = `Neighborhood: ${h.page ? `<a href="n/${esc(h.slug)}/" data-track="hood/from-address">${esc(h.name)}</a> <span class="muted">· ${h.cases} cases</span>` : esc(h.name)}`;
        el.hidden = false;
        box.querySelector('[data-alerts="address"]').dataset.hood = h.page ? h.slug : '';
      }).catch(() => {});
  }
  $('detail').addEventListener('click', (e) => {
    const b = e.target.closest('[data-open-prop]');
    if (b) openProperty(b.dataset.openProp);
  });
  // A picked suggestion: an address with cases opens the property, any other address gets the card above.
  function pickAddress(it) {
    if (it.kind === 'prop') return openProperty(it.id);
    if (it.kind === 'street') {
      $('q').value = MPSuggest.streetQuery(it.label);
      track('suggest/street', 'Picked a street');
      if (!$('detailView').hidden) closeDetail();
      setTab('cases');
      apply();
      return;
    }
    track('suggest/address', 'Picked an address');
    $('q').value = it.label;
    const p = it.pids.map((x) => byPid.get(x)).find(Boolean);
    if (p) openProperty(p.id); else openAddress(it);
  }
  function attachSuggest() {
    if (!window.MPSuggest) return;
    for (const p of props) for (const t of [p.tms, ...(p.other_tms || [])]) if (t) byPid.set(MPSuggest.pidOf(t), p);
    const casesAt = (it) => { const p = it.pids && it.pids.map((x) => byPid.get(x)).find(Boolean); return p ? p.cases.length : 0; };
    MPSuggest.attach($('q'), {
      pick: pickAddress,
      // Properties with cases whose address matches, listed first (the minutes' spelling, e.g. "1437 & 1439 Venning Road").
      extra: (q) => {
        const toks = MPSuggest.norm(q).split(' ').filter(Boolean);
        if (!MPSuggest.isAddress(q)) return [];
        return props.filter((p) => { const w = MPSuggest.norm(p.address).split(' '); return toks.every((t, i) => (i === 0 ? w[0] === t || w.includes(t) : w.some((x) => MPSuggest.hit(t, x)))); })
          .slice(0, 3).map((p) => ({ kind: 'prop', label: p.address, id: p.id, n: p.cases.length,
            dedupe: (it) => it.pids && it.pids.some((x) => byPid.get(x) === p) }));
      },
      sub: (it) => {
        const n = it.kind === 'prop' ? it.n : it.kind === 'addr' ? casesAt(it) : 0;
        return n ? `${n} ${n === 1 ? 'case' : 'cases'}` : '';
      },
    });
  }

  // ---------- Desktop: collapse the list so the map goes full screen ----------
  // List and map start side by side; if the visitor collapses the list, that choice is remembered (per browser).
  const PANE_KEY = 'boza.pane';
  const store = { get() { try { return localStorage.getItem(PANE_KEY); } catch (e) { return null; } },
                  set(v) { try { localStorage.setItem(PANE_KEY, v); } catch (e) { /* storage optional */ } } };
  function setPane(open, { remember = true } = {}) {
    document.body.classList.toggle('pane-closed', !open);
    $('paneHide').hidden = !open;
    $('paneShow').hidden = open;
    if (remember) store.set(open ? 'open' : 'closed');
    // Keep the cases that were on screen in view when the map changes width.
    const seen = map.getBounds(), z = map.getZoom();
    const pts = [...byId.values()].filter((p) => p.lat && seen.contains([p.lat, p.lng])).map((p) => [p.lat, p.lng]);
    setTimeout(() => {
      map.invalidateSize({ pan: false });
      if (remember && pts.length) map.fitBounds(L.latLngBounds(pts), { padding: [30, 30], maxZoom: open ? z : z + 1, animate: false });
    }, 60);
  }
  const savedPane = store.get();
  setPane(savedPane !== 'closed', { remember: false });
  $('paneHide').addEventListener('click', () => { setPane(false); track('pane/hide', 'Hid list (full map)'); });
  $('paneShow').addEventListener('click', () => { setPane(true); track('pane/show', 'Showed list'); });
  const paneOpenIfClosed = () => { if (document.body.classList.contains('pane-closed')) setPane(true); };

  // ---------- Mobile list / map toggle ----------
  function syncMapToggle() {
    const on = document.body.classList.contains('show-map');
    $('mapToggle').setAttribute('aria-pressed', String(on));
    $('mapToggle').querySelector('span').textContent = on ? 'List' : 'Map';
  }
  $('mapToggle').addEventListener('click', () => {
    document.body.classList.toggle('show-map');
    if (document.body.classList.contains('show-map')) track('mobile-map', 'Opened map on phone');
    syncMapToggle();
    setTimeout(() => map.invalidateSize(), 50);
  });

  // ---------- Tabs: Coming up | Cases | Neighborhoods ----------
  let curTab = 'cases', userPickedTab = false;
  function setTab(name) {
    curTab = name;
    for (const [t, panel] of [['soon', 'panelSoon'], ['cases', 'panelCases'], ['hoods', 'panelHoods']]) {
      const b = document.querySelector(`.tabs [data-tab="${t}"]`);
      b.setAttribute('aria-selected', String(t === name));
      $(panel).hidden = t !== name;
    }
  }
  document.querySelector('.tabs').addEventListener('click', (e) => {
    const b = e.target.closest('[data-tab]');
    if (!b) return;
    userPickedTab = true;
    setTab(b.dataset.tab);
    track('tab/' + b.dataset.tab, 'Tab: ' + b.textContent.trim());
  });
  $('filtersBtn').addEventListener('click', () => {
    const open = $('filterPanel').hidden;
    $('filterPanel').hidden = !open;
    $('filtersBtn').setAttribute('aria-expanded', String(open));
  });
  $('drawBtn').addEventListener('click', () => {
    if (window.matchMedia('(max-width: 760px)').matches) { document.body.classList.add('show-map'); syncMapToggle(); setTimeout(() => map.invalidateSize(), 50); }
    startDrawing();
  });

  // ---------- Events ----------
  let t;
  $('q').addEventListener('input', () => { paneOpenIfClosed(); if (curTab !== 'cases') setTab('cases'); clearTimeout(t); t = setTimeout(() => { if (!$('detailView').hidden) closeDetail(); apply(); }, 150); });
  ['fDecision', 'fKind', 'fYear', 'fInView'].forEach((id) => $(id).addEventListener('change', () => {
    apply();
    track('filter/' + id.replace(/^f/, '').toLowerCase(), 'Used filter: ' + id.replace(/^f/, ''));
  }));
  let searched = false;
  $('q').addEventListener('change', () => { if (!searched && $('q').value.trim()) { searched = true; track('search', 'Searched'); } });
  $('fBoard').addEventListener('click', (e) => {
    const b = e.target.closest('button[data-v]');
    if (!b) return;
    board = b.dataset.v;
    track('filter/board', 'Used filter: board');
    for (const x of $('fBoard').querySelectorAll('button')) x.setAttribute('aria-checked', String(x === b));
    fillKinds();
    apply();
  });
  $('reset').addEventListener('click', () => {
    $('q').value = ''; $('fDecision').value = ''; $('fKind').value = ''; $('fYear').value = ''; $('fInView').checked = false;
    board = '';
    for (const x of $('fBoard').querySelectorAll('button')) x.setAttribute('aria-checked', String(x.dataset.v === ''));
    fillKinds();
    if (area) setArea(null);
    apply();
  });
  map.on('moveend', () => { if ($('fInView').checked) apply(); });
  // Dots when zoomed out; case-number / address labels from zoom 18 (a block or two on screen).
  const syncLabels = () => map.getContainer().classList.toggle('show-labels', map.getZoom() >= 18);
  map.on('zoomend', syncLabels);
  syncLabels();
  const results = $('results');
  results.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-id]');
    if (b) openProperty(b.dataset.id);
  });
  results.addEventListener('mouseover', (e) => {
    const b = e.target.closest('button[data-id]');
    if (b && b.dataset.id !== results._hl) {
      if (results._hl) markState(results._hl, 'hl', false);
      results._hl = b.dataset.id;
      markState(b.dataset.id, 'hl', true);
    }
  });
  results.addEventListener('mouseleave', () => { if (results._hl) markState(results._hl, 'hl', false); results._hl = null; });
  $('detail').addEventListener('click', (e) => {
    const b = e.target.closest('button[data-excerpt]');
    if (b) toggleExcerpt(b);
    const a = e.target.closest('a[href]');
    if (a) {
      if (/DocumentCenter/.test(a.href)) track('doc/' + (a.textContent.trim().split(' (')[0].toLowerCase().replace(/\s+\d+$/, '').replace(/\s+/g, '-') || 'document'), 'Opened ' + a.textContent.trim());
      else if (/#page=/.test(a.href)) track('pdf', 'Opened minutes PDF');
    }
  });
  $('back').addEventListener('click', closeDetail);

  // ---------- Alerts: signup (alerts/lambda_function.py stores it and sends a confirmation email) ----------
  const ALERTS_URL = 'https://f5lvprd64h7z6xbbsh42743zoe0hxagd.lambda-url.us-east-1.on.aws/';
  const dlg = $('alertsDlg');
  function fillHoods() {
    const sel = $('alertsHood');
    if (!hoods || sel.options.length > 1) return;
    Object.values(hoods.bySlug).filter((h) => h.page).sort((a, b) => a.name.localeCompare(b.name))
      .forEach((h) => sel.add(new Option(h.name, h.slug)));
  }
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-alerts]');
    if (!b) return;
    fillHoods();
    $('alertsAsk').hidden = false;
    $('alertsThanks').hidden = true;
    $('alertsErr').hidden = true;
    const slug = b.dataset.hood || (b.dataset.pid && hoods ? hoods.assign[b.dataset.pid] : null);
    $('alertsHood').value = slug && hoods.bySlug[slug] && hoods.bySlug[slug].page ? slug : 'all';
    track('alerts/open-' + b.dataset.alerts, 'Opened alerts (' + b.dataset.alerts + ')');
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
    setTimeout(() => $('alertsEmail').focus(), 30);
  });
  $('alertsForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const email = $('alertsEmail').value.trim();
    const err = (msg) => { $('alertsErr').textContent = msg; $('alertsErr').hidden = false; };
    if (!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(email)) return err('Please enter a valid email address.');
    $('alertsGo').disabled = true;
    try {
      const r = await fetch(ALERTS_URL, { method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ email, hoods: [$('alertsHood').value], website: $('alertsWebsite').value }) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) return err(d.error || 'Something went wrong. Please try again in a minute.');
      track('alerts/subscribe', 'Subscribed to alerts (' + $('alertsHood').value + ')');
      $('alertsEmail').value = '';
      $('alertsAsk').hidden = true;
      $('alertsThanks').hidden = false;
    } catch (x) {
      err('Could not reach the alerts service. Please try again in a minute.');
    } finally {
      $('alertsGo').disabled = false;
    }
  });
  dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });  // click on backdrop
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (document.querySelector('dialog[open]')) return;  // the browser closes the dialog; keep the property open
    if (drawing) stopDrawing();
    else if (!$('detailView').hidden) closeDetail();
  });

  function fillKinds() {
    const cur = $('fKind').value;
    const counts = new Map();
    for (const p of props) for (const c of p.cases) if (!board || c.board === board) counts.set(c.kind, (counts.get(c.kind) || 0) + 1);
    const kinds = [...counts.keys()].sort((a, b) => counts.get(b) - counts.get(a));
    $('fKind').innerHTML = '<option value="">Type of case</option>' + kinds.map((k) => `<option${k === cur ? ' selected' : ''}>${esc(k)}</option>`).join('');
  }

  // ---------- Coming up: agendas posted for meetings that haven't happened yet ----------
  // data/upcoming.json is refreshed daily by tools/upcoming.py from the Town's Agenda Center.
  const soonLayer = L.layerGroup().addTo(map);
  let upcoming = [];
  const soonByProp = new Map();
  const dayIso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const fmtDay = (iso) => new Date(iso + 'T12:00:00').toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
  function relDay(iso) {
    const t = new Date(); const today = dayIso(t);
    const tm = new Date(t); tm.setDate(t.getDate() + 1);
    if (iso === today) return 'today';
    if (iso === dayIso(tm)) return 'tomorrow';
    const n = Math.round((new Date(iso + 'T12:00:00') - new Date(today + 'T12:00:00')) / 864e5);
    return n > 1 && n < 8 ? `in ${n} days` : '';
  }
  const SHORT_BOARD = { boza: 'Zoning Appeals', pc: 'Planning Commission', pcom: 'Planning Committee', council: 'Town Council', hdpc: 'Historic District', drb: 'Design Review' };
  function soonPopup(m, it) {
    return `<div class="preview-body">
      <span class="eyebrow">${esc(it.kind || '')} · ${esc(m.label)}</span>
      <span class="preview-title">${esc(it.title)}</span>
      ${it.address ? `<span class="muted small">${esc(it.address)}</span>` : ''}
      ${it.request ? `<span class="small">${esc(it.request)}</span>` : ''}
      <span class="small"><b>${esc(fmtDay(m.date))}${m.time ? ', ' + esc(m.time) : ''}</b>${m.deadline ? ` · comments by ${esc(m.deadline)}` : ''}</span>
      ${it.property && byId.has(it.property) ? `<button class="btn btn-primary btn-sm" type="button" data-open="${esc(it.property)}">See past cases here</button>` : ''}
      <a class="btn btn-outline btn-sm" href="${esc(m.agenda)}" target="_blank" rel="noopener" data-track="upcoming/agenda">Agenda (PDF)</a>
    </div>`;
  }
  function showSoon(m, it) {
    track('upcoming/item', `${SHORT_BOARD[m.body]}: ${it.title}`.slice(0, 120));
    if (it.lat) {
      map.flyTo([it.lat, it.lng], Math.max(map.getZoom(), 17), { duration: 0.6 });
      L.popup({ className: 'preview', offset: [0, -12], maxWidth: 320, autoPanPadding: [40, 40] })
        .setLatLng([it.lat, it.lng]).setContent(soonPopup(m, it)).openOn(map);
      if (window.matchMedia('(max-width: 760px)').matches) { document.body.classList.add('show-map'); syncMapToggle(); setTimeout(() => map.invalidateSize(), 50); }
    } else if (it.property && byId.has(it.property)) {
      openProperty(it.property);
    } else {
      window.open(m.agenda, '_blank', 'noopener');
    }
  }
  function renderUpcoming() {
    const el = $('upcoming');
    const today = dayIso(new Date());
    const meets = upcoming.filter((m) => m.date >= today);
    soonLayer.clearLayers();
    soonByProp.clear();
    if (!meets.length) { el.hidden = true; $('tabSoon').hidden = true; if (curTab === 'soon') setTab('cases'); return; }
    const nItems = meets.reduce((a, m) => a + m.items.length, 0);
    const itemHtml = (m, mi, it, ii) => `<li><button type="button" class="up-item" data-m="${mi}" data-i="${ii}">
        <span class="up-kind">${esc(it.kind || 'Item')}</span>
        <span class="up-title">${esc(it.title)}${it.status ? ` <span class="up-flag">(${esc(it.status)})</span>` : ''}</span>
      </button></li>`;
    $('soonN').textContent = nItems;
    $('tabSoon').hidden = false;
    el.innerHTML = `
      ${meets.map((m, mi) => {
        const rel = relDay(m.date);
        const first = m.items.slice(0, 3), rest = m.items.slice(3);
        return `<div class="up-meet">
          <div class="up-when">${rel ? `<span class="up-rel">${esc(rel[0].toUpperCase() + rel.slice(1))}</span>·` : ''}<b>${esc(fmtDay(m.date))}${m.time ? ', ' + esc(m.time) : ''}</b><span class="muted">${esc(m.label)}</span></div>
          <ul class="up-items">${first.map((it, ii) => itemHtml(m, mi, it, ii)).join('')}</ul>
          ${rest.length ? `<details class="up-more"><summary>${rest.length} more</summary><ul class="up-items">${rest.map((it, k) => itemHtml(m, mi, it, k + 3)).join('')}</ul></details>` : ''}
          ${m.deadline ? `<p class="up-foot">Comments due ${esc(m.deadline.replace(/, \d{4}$/, ''))}</p>` : ''}
          ${window.MPShared.meetingActions(m)}
        </div>`;
      }).join('')}`;
    // Feeds live at the site root (the map page sits one level down, under <base href="../">).
    const base = new URL('feeds/', document.baseURI).href.replace(/^https?:\/\//, '');
    el.insertAdjacentHTML('beforeend', `<p class="up-subscribe">Follow every meeting:
      <a href="https://calendar.google.com/calendar/r?cid=${encodeURIComponent('webcal://' + base + 'meetings.ics')}" target="_blank" rel="noopener" data-track="feed/google">Google Calendar</a>
      <a href="webcal://${base}meetings.ics" data-track="feed/webcal">Apple / Outlook</a>
      <a href="feeds/agenda.xml" data-track="feed/rss">RSS</a></p>`);
    el.hidden = false;
    if (!userPickedTab && !location.hash && !$('q').value) setTab('soon');
    meets.forEach((m, mi) => m.items.forEach((it) => {
      if (it.property && !soonByProp.has(it.property)) soonByProp.set(it.property, { m, it });
      if (!it.lat) return;
      const mk = L.marker([it.lat, it.lng], {
        icon: L.divIcon({ className: 'soon-marker', html: `<span>${esc(fmtDay(m.date).replace(/^\w+, /, ''))}</span>`, iconSize: [0, 0] }),
        title: `${it.title} (${m.label}, ${fmtDay(m.date)})`, keyboard: true, zIndexOffset: 9000,
      });
      mk.on('click', () => showSoon(m, it));
      soonLayer.addLayer(mk);
    }));
    upcomingMeets = meets;
  }
  let upcomingMeets = [];
  $('upcoming').addEventListener('click', (e) => {
    const b = e.target.closest('.up-item');
    if (b) { const m = upcomingMeets[+b.dataset.m]; showSoon(m, m.items[+b.dataset.i]); }
  });
  function agendaBanner(p) {
    const s = soonByProp.get(p.id);
    if (!s) return '';
    const { m, it } = s;
    return `<div class="on-agenda"><b>On the agenda:</b> ${esc(m.label)}, ${esc(fmtDay(m.date))}${m.time ? ' at ' + esc(m.time) : ''}.
      ${it.request ? esc(it.request) : esc(it.title)}
      ${m.deadline ? `Written comments by ${esc(m.deadline)}${m.email ? ` to <a href="mailto:${esc(m.email)}">${esc(m.email)}</a>` : ''}.` : ''}
      <a href="${esc(m.agenda)}" target="_blank" rel="noopener" data-track="upcoming/agenda">Agenda (PDF)</a></div>`;
  }
  // ---------- Neighborhoods ----------
  let hoods = null; // {assign: {propId: slug}, bySlug: {slug: hood}}
  fetch('data/neighborhoods.json').then((r) => r.json()).then((d) => {
    hoods = { assign: d.assign, bySlug: Object.fromEntries(d.hoods.map((h) => [h.slug, h])) };
    renderHoodsTab(d.hoods);
    const cur = activeId && byId.get(activeId);
    const slot = document.querySelector('#detail .hood-slot');
    if (cur && slot) slot.outerHTML = hoodLink(cur);
  }).catch(() => { /* optional */ });
  function renderHoodsTab(list) {
    const pages = list.filter((h) => h.page);
    $('hoodsPanel').innerHTML = `<p class="muted small">Cases, outcomes and what's coming up, for ${pages.length} neighborhoods. Each page has its own link to share.</p>
      <input class="input" id="hoodQ" type="search" placeholder="Find a neighborhood" autocomplete="off">
      <ul class="hood-list">${pages.map((h) => `<li data-name="${esc(h.name.toLowerCase())}"><a href="n/${esc(h.slug)}/" data-track="hood/from-tab"><b>${esc(h.name)}</b><span class="muted small">${h.cases} cases</span></a></li>`).join('')}</ul>
      <p class="small"><a href="n/">All neighborhoods, with charts →</a></p>`;
    $('hoodQ').addEventListener('input', (e) => {
      const q = e.target.value.trim().toLowerCase();
      $('hoodsPanel').querySelectorAll('.hood-list li').forEach((li) => { li.hidden = q && !li.dataset.name.includes(q); });
    });
  }
  function hoodLink(p) {
    if (!hoods) return '<span class="hood-slot"></span>';
    const h = hoods.bySlug[hoods.assign[p.id]];
    if (!h) return '';
    return `<p class="hood-link">Neighborhood: ${h.page ? `<a href="n/${esc(h.slug)}/" data-track="hood/from-property">${esc(h.name)}</a> <span class="muted">· ${h.cases} cases</span>` : esc(h.name)}</p>`;
  }

  function loadUpcoming() {
    fetch('data/upcoming.json').then((r) => (r.ok ? r.json() : { meetings: [] }))
      .then((d) => { upcoming = d.meetings || []; renderUpcoming(); })
      .catch(() => { /* optional feature */ });
  }

  // ---------- Load ----------
  fetch('data/properties.json').then((r) => r.json()).then(({ meta, properties }) => {
    props = properties;
    propsMeta = meta;
    for (const p of props) {
      byId.set(p.id, p);
      p._search = [p.address, p.name, p.tms, ...(p.other_tms || []),
        ...p.cases.flatMap((c) => [c.case, c.request, c.kind, c.status, ...c.events.map((e) => e.ord)])]
        .filter(Boolean).join(' ').toLowerCase();
      if (p.lat) {
        const m = L.marker([p.lat, p.lng], { icon: pinIcon(p), keyboard: true, title: p.address, riseOnHover: true });
        m.on('click', (e) => { setActive(p.id); preview(p, e.latlng); });
        m.on('mouseover', () => {
          markState(p.id, 'hl', true);
          const card = results.querySelector(`button[data-id="${CSS.escape(p.id)}"]`);
          if (card) card.classList.add('hl');
        });
        m.on('mouseout', () => markState(p.id, 'hl', false));
        m.on('mouseout', () => results.querySelectorAll('.prop.hl').forEach((x) => x.classList.remove('hl')));
        markers.set(p.id, m);
      }
    }
    $('fDecision').insertAdjacentHTML('beforeend', GROUPS.map((g) => `<option value="${g.key}">${esc(g.label)}</option>`).join(''));
    fillKinds();
    const years = [...new Set(props.flatMap((p) => p.cases.flatMap((c) => c.events.map((e) => e.date.slice(0, 4)))))].sort().reverse();
    $('fYear').insertAdjacentHTML('beforeend', years.map((y) => `<option>${y}</option>`).join(''));
    const nCases = meta.cases.boza + meta.cases.planning + (meta.cases.design || 0);
    $('stats').textContent = `${nCases.toLocaleString()} cases · ${meta.properties.toLocaleString()} properties · ${meta.first.slice(0, 4)}–${meta.last.slice(0, 4)}`;
    // A boundary shared in the URL: ?area=lat,lng;lat,lng;...
    const shared = (new URLSearchParams(location.search).get('area') || '').split(';')
      .map((s) => s.split(',').map(Number)).filter((q) => q.length === 2 && q.every(Number.isFinite));
    const mapped = props.filter((p) => p.lat);
    if (shared.length >= 3) {
      setArea(shared);
    } else {
      apply();
      if (mapped.length) {
        // Fit to where cases cluster: drop the outer 2% on each axis so a few far-out parcels don't zoom the town out.
        const q = (a, f) => a[Math.min(a.length - 1, Math.floor(f * a.length))];
        const la = mapped.map((p) => p.lat).sort((a, b) => a - b), ln = mapped.map((p) => p.lng).sort((a, b) => a - b);
        map.fitBounds([[q(la, 0.02), q(ln, 0.02)], [q(la, 0.98), q(ln, 0.98)]], { padding: [30, 30], maxZoom: 14 });
      }
    }
    loadUpcoming();
    const hash = decodeURIComponent(location.hash.slice(1));
    const fromLanding = new URLSearchParams(location.search).get('q');
    attachSuggest();
    if (hash && byId.has(hash)) openProperty(hash);
    else if (hash.startsWith('addr=') && window.MPSuggest) {
      // From the landing page or a shared link: #addr=100 Ann Edwards Lane
      const label = hash.slice(5);
      $('q').value = label;
      MPSuggest.load().then(() => {
        const it = MPSuggest.byLabel(label);
        if (it) pickAddress(it);
        else { setTab('cases'); apply(); }
      }).catch(() => { setTab('cases'); apply(); });
    }
    else if (fromLanding) {
      $('q').value = fromLanding;
      setTab('cases');
      apply();
      if (shown.length === 1) openProperty(shown[0].p.id);
    }
  }).catch((e) => {
    $('stats').textContent = 'Could not load case data: ' + e.message;
  });
})();
