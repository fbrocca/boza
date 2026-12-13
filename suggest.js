/* Address suggestions for the search boxes (landing page and map).
 * Data: data/addresses.json, every street address in Mount Pleasant from the Town's
 * address points (tools/addresses.py). Downloaded once, when a search box gets focus.
 */
(function () {
  'use strict';
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // What people type for a street type or direction, and what the address list says.
  const ABBR = {
    ln: 'lane', st: 'street', str: 'street', dr: 'drive', rd: 'road', av: 'avenue', ave: 'avenue', blvd: 'boulevard',
    ct: 'court', cir: 'circle', hwy: 'highway', pkwy: 'parkway', pl: 'place', ter: 'terrace', trl: 'trail', tr: 'trail',
    pt: 'point', cv: 'cove', ext: 'extension', aly: 'alley', xing: 'crossing', crsg: 'crossing',
    north: 'n', south: 's', east: 'e', west: 'w', mt: 'mount', saint: 'st',
  };
  const norm = (s) => String(s || '').toLowerCase().replace(/&/g, ' ').replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim();
  // "bl", "blv" and "blvd" all match "boulevard": a typed word matches the start of a street word or of its abbreviation.
  const SHORT = {};
  for (const [k, v] of Object.entries(ABBR)) (SHORT[v] = SHORT[v] || []).push(k);
  const hit = (tok, word) => word.startsWith(tok) || (SHORT[word] || []).some((k) => k.startsWith(tok));
  const isNum = (t) => /^\d+[a-z]?$/.test(t);

  let data = null, loading = null;
  function load() {
    if (loading) return loading;
    loading = fetch('data/addresses.json').then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }).then((d) => {
      const [bl, bg] = d.base;
      const words = d.streets.map((s) => norm(s).split(' '));
      const ranges = d.streets.map(() => [0, 0]);
      d.a.forEach((r, i) => { const g = ranges[r[0]]; if (!g[1]) g[0] = i; g[1] = i + 1; });
      data = { streets: d.streets, words, ranges, rows: d.a, bl, bg };
      return data;
    }).catch((e) => { loading = null; throw e; });
    return loading;
  }
  function item(i) {
    const r = data.rows[i];
    return { kind: 'addr', label: `${r[1]} ${data.streets[r[0]]}`, num: r[1], street: data.streets[r[0]],
      pids: r[2] ? r[2].split(' ') : [], lat: data.bl + r[3] / 1e5, lng: data.bg + r[4] / 1e5, out: r[5] === 1 };
  }
  // Streets whose words all start with (or expand from) the typed words, best first.
  function streetsFor(toks) {
    const out = [];
    data.words.forEach((w, i) => {
      if (!toks.every((t) => w.some((x) => hit(t, x)))) return;
      const first = w.findIndex((x) => hit(toks[0], x));
      out.push([i, first, w.length]);
    });
    return out.sort((a, b) => a[1] - b[1] || a[2] - b[2] || data.streets[a[0]].localeCompare(data.streets[b[0]]));
  }
  /* Suggestions for what has been typed. With a house number first ("100 ann"), addresses;
     with words only ("ann edwards"), streets. Exact house numbers rank first. */
  function search(q, n = 7) {
    if (!data) return [];
    const toks = norm(q).split(' ').filter(Boolean);
    if (!toks.length) return [];
    const num = isNum(toks[0]) ? toks[0] : null;
    const st = num ? toks.slice(1) : toks;
    if (!num) {
      if (st.join('').length < 2) return [];
      return streetsFor(st).slice(0, n).map(([i]) => {
        const [a, b] = data.ranges[i];
        return { kind: 'street', label: data.streets[i], count: b - a, i };
      });
    }
    const streets = st.length ? streetsFor(st).slice(0, 60) : data.streets.map((_, i) => [i, 0, 0]);
    const exact = [], prefix = [];
    for (const [i] of streets) {
      const [a, b] = data.ranges[i];
      for (let k = a; k < b; k++) {
        const v = data.rows[k][1].toLowerCase();
        if (v === num) exact.push(k);
        else if (st.length && v.startsWith(num) && prefix.length < n) prefix.push(k);
      }
      if (exact.length >= n) break;
    }
    return [...exact, ...prefix].slice(0, n).map(item);
  }
  // The address whose label matches what was typed, allowing "Ln" for "Lane" and the like.
  function exact(q) {
    const toks = norm(q).split(' ');
    const res = search(q, 50).filter((it) => it.kind === 'addr' && it.num.toLowerCase() === toks[0]);
    const full = res.filter((it) => { const w = norm(it.street).split(' '); return toks.length - 1 === w.length && toks.slice(1).every((t, j) => t === w[j] || ABBR[t] === w[j]); });
    return full.length === 1 ? full[0] : res.length === 1 ? res[0] : null;
  }
  function byLabel(label) {
    if (!data) return null;
    const it = exact(label);
    return it && norm(it.label) === norm(label) ? it : null;
  }
  const tmsOf = (pid) => (/^\d{10}$/.test(pid) ? `${pid.slice(0, 3)}-${pid.slice(3, 5)}-${pid.slice(5, 7)}-${pid.slice(7)}` : pid);
  const pidOf = (tms) => String(tms || '').replace(/\D/g, '');
  // Bold the part of each word that matches what was typed.
  function marked(label, q) {
    const toks = norm(q).split(' ').filter(Boolean);
    return label.split(' ').map((w) => {
      const lw = w.toLowerCase();
      const t = toks.filter((x) => lw.startsWith(x)).sort((a, b) => b.length - a.length)[0];
      return t ? `<b>${esc(w.slice(0, t.length))}</b>${esc(w.slice(t.length))}` : esc(w);
    }).join(' ');
  }

  /* Attach a suggestion list to an input (an ARIA combobox).
     opts.anchor: positioned element the list hangs from; opts.pick(item); opts.extra(q) → items listed first;
     opts.sub(item) → small text after an item. */
  let uid = 0;
  function attach(input, opts) {
    const id = 'sg' + (++uid);
    const list = document.createElement('ul');
    list.className = 'suggest';
    list.id = id;
    list.setAttribute('role', 'listbox');
    list.hidden = true;
    (opts.anchor || input.parentNode).appendChild(list);
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-controls', id);
    input.setAttribute('aria-expanded', 'false');
    let items = [], active = -1, t;
    const close = () => { list.hidden = true; active = -1; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); };
    const setActive = (i) => {
      active = i;
      [...list.children].forEach((li, k) => li.setAttribute('aria-selected', String(k === i)));
      if (i >= 0) { input.setAttribute('aria-activedescendant', `${id}-${i}`); list.children[i].scrollIntoView({ block: 'nearest' }); } else input.removeAttribute('aria-activedescendant');
    };
    function render(note) {
      const q = input.value;
      if (!items.length && !note) return close();
      list.innerHTML = items.map((it, k) => {
        const icon = it.kind === 'street' ? '<span class="sg-ico" aria-hidden="true">≡</span>' : it.kind === 'prop' ? '<span class="sg-ico sg-case" aria-hidden="true">●</span>' : '<span class="sg-ico" aria-hidden="true">⌂</span>';
        const sub = (opts.sub && opts.sub(it)) || (it.kind === 'street' ? `${it.count.toLocaleString('en-US')} addresses` : it.out ? 'Outside town limits' : '');
        return `<li id="${id}-${k}" role="option" aria-selected="false" data-k="${k}">${icon}<span class="sg-label">${marked(it.label, q)}</span>${sub ? `<span class="sg-sub">${esc(sub)}</span>` : ''}</li>`;
      }).join('') + (note ? `<li class="sg-note" role="presentation">${note}</li>` : '');
      list.hidden = false;
      input.setAttribute('aria-expanded', 'true');
      active = -1;
    }
    function update(note) {
      const q = input.value.trim();
      const extra = (opts.extra && q.length > 1) ? opts.extra(q) : [];
      const own = data ? search(q).filter((it) => !extra.some((e) => e.dedupe && e.dedupe(it))) : [];
      items = [...extra, ...own].slice(0, 8);
      render(note);
    }
    function pick(k) {
      const it = items[k];
      if (!it) return;
      close();
      opts.pick(it);
    }
    input.addEventListener('focus', () => { load().then(() => { if (document.activeElement === input && input.value.trim()) update(); }).catch(() => {}); });
    input.addEventListener('input', () => {
      clearTimeout(t);
      // No address list for this city: still show the case suggestions (opts.extra)
      t = setTimeout(() => { if (data) update(); else load().then(() => update()).catch(() => update()); }, 50);
    });
    input.addEventListener('keydown', (e) => {
      if (list.hidden) { if (e.key === 'ArrowDown' && input.value.trim()) { update(); setActive(0); e.preventDefault(); } return; }
      const n = items.length;
      if (e.key === 'ArrowDown') { e.preventDefault(); if (n) setActive((active + 1) % n); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); if (n) setActive(active <= 0 ? n - 1 : active - 1); }
      else if (e.key === 'Enter' && active >= 0) { e.preventDefault(); e.stopPropagation(); pick(active); }
      else if (e.key === 'Enter') { clearTimeout(t); close(); } // the form's own submit takes it from here
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === 'Tab') close();
    });
    list.addEventListener('mousedown', (e) => {
      e.preventDefault(); // keep focus in the input
      const li = e.target.closest('li[data-k]');
      if (li) pick(Number(li.dataset.k));
    });
    input.addEventListener('blur', () => setTimeout(close, 120));
    return { close, update, show: (note) => update(note), get open() { return !list.hidden; } };
  }

  // A street as a case-list search: its name without the type word ("Ann Edwards Lane" → "Ann Edwards"),
  // since the minutes write "Ln", "Lane" or nothing.
  const TYPES = new Set(Object.values(ABBR).concat(['bend', 'bluff', 'crescent', 'crest', 'landing', 'loop', 'park', 'pass', 'path', 'rest', 'row', 'run', 'trace', 'view', 'walk', 'way']));
  const streetQuery = (label) => { const w = label.split(' '); return w.length > 1 && TYPES.has(w[w.length - 1].toLowerCase()) ? w.slice(0, -1).join(' ') : label; };

  window.MPSuggest = { streetQuery, load, search, exact, byLabel, attach, norm, hit, tmsOf, pidOf, marked, isAddress: (q) => /^\s*\d+[a-z]?\s+[a-z]/i.test(q) };
})();
