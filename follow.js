/* Follow: email alerts for an address, a neighborhood or all of Mount Pleasant.
 * One email when the Town posts an agenda item near what you follow, and a short brief on Fridays
 * (what's coming up, what was decided). Signup goes to alerts/lambda_function.py, which sends a
 * confirmation email; nothing else is sent until it is confirmed.
 *
 *   <form class="follow-inline" data-follow='{"type":"all"}' data-source="home">  inline form (home, property pages)
 *   MPFollow.open({type: 'addr', label, lat, lng}, 'address')                         dialog (map, neighborhood pages)
 */
(function () {
  'use strict';
  const URL = 'https://f5lvprd64h7z6xbbsh42743zoe0hxagd.lambda-url.us-east-1.on.aws/';
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const track = (path, title) => { try { if (window.goatcounter && window.goatcounter.count) window.goatcounter.count({ path, title: title || path, event: true }); } catch (e) { /* optional */ } };
  const EMAIL = /^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i;
  const BELL = '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9Zm4.3 13a1.94 1.94 0 0 0 3.4 0" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  const what = (f) => (f.type === 'addr' ? `${f.label} and a quarter mile around it` : f.type === 'hood' ? f.name : 'all of Mount Pleasant');

  async function post(email, follow, source, website) {
    if (!EMAIL.test(email)) return 'Please enter a valid email address.';
    try {
      const r = await fetch(URL, { method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ email, follows: [follow], source, website: website || '' }) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) return d.error || 'Something went wrong. Please try again in a minute.';
      track('follow/subscribe-' + source, 'Followed (' + source + ', ' + follow.type + ')');
      return '';
    } catch (e) {
      return 'Could not reach the alerts service. Please try again in a minute.';
    }
  }

  // ---------- Inline form ----------
  function wire(form) {
    if (form.dataset.wired) return;
    form.dataset.wired = '1';
    const follow = JSON.parse(form.dataset.follow || '{"type":"all"}');
    const source = form.dataset.source || 'unknown';
    const msg = form.querySelector('.follow-msg');
    form.querySelector('input[type=email]').addEventListener('focus', () => track('follow/focus-' + source, 'Follow field (' + source + ')'), { once: true });
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = form.querySelector('button');
      btn.disabled = true;
      const err = await post(form.querySelector('input[type=email]').value.trim(), follow, source, (form.querySelector('[name=website]') || {}).value);
      btn.disabled = false;
      if (err) { msg.textContent = err; msg.classList.add('err'); return; }
      form.classList.add('done');
      msg.classList.remove('err');
      msg.textContent = 'Check your email: we sent a link to confirm. If it isn\'t there within a day, check spam.';
    });
  }

  // ---------- Dialog ----------
  let dlg, cur;
  function dialog() {
    if (dlg) return dlg;
    dlg = document.createElement('dialog');
    dlg.className = 'dialog card follow-dlg';
    dlg.setAttribute('aria-labelledby', 'followTitle');
    dlg.innerHTML = `
      <form method="dialog" class="dialog-close"><button class="btn btn-ghost btn-sm" aria-label="Close">✕</button></form>
      <div class="f-ask">
        <div class="dialog-icon">${BELL}</div>
        <h2 id="followTitle">Follow</h2>
        <p class="f-what"></p>
        <p class="muted small">An email when the Town posts an agenda item there, before the hearing, and a short brief on Fridays: what's coming up and what was decided.</p>
        <form class="dialog-form f-form" novalidate>
          <label for="followEmail" class="label">Your email</label>
          <input class="input" id="followEmail" type="email" placeholder="you@example.com" autocomplete="email" required>
          <input type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px;width:1px;height:1px">
          <p class="hint f-err" role="alert" hidden></p>
          <button class="btn btn-primary" type="submit">Follow</button>
          <p class="hint">We'll send one email to confirm. Your address is used only for these emails and deleted when you unsubscribe.</p>
        </form>
      </div>
      <div class="f-done" hidden>
        <div class="dialog-icon">✓</div>
        <h2>Check your email</h2>
        <p>We sent a link to confirm. If it isn't there within a day, check your spam folder.</p>
        <form method="dialog"><button class="btn btn-primary" style="width:100%">Done</button></form>
      </div>`;
    document.body.appendChild(dlg);
    dlg.addEventListener('click', (e) => {
      if (e.target === dlg) dlg.close();
      if (e.target.closest('[data-f-all]')) { cur.follow = { type: 'all' }; render(); }
    });
    dlg.querySelector('.f-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = e.target.querySelector('button');
      btn.disabled = true;
      const err = await post(dlg.querySelector('#followEmail').value.trim(), cur.follow, cur.source, e.target.querySelector('[name=website]').value);
      btn.disabled = false;
      const box = dlg.querySelector('.f-err');
      if (err) { box.textContent = err; box.hidden = false; return; }
      dlg.querySelector('.f-ask').hidden = true;
      dlg.querySelector('.f-done').hidden = false;
    });
    return dlg;
  }
  function render() {
    const f = cur.follow;
    dlg.querySelector('#followTitle').textContent = f.type === 'all' ? 'Follow Mount Pleasant' : f.type === 'hood' ? `Follow ${f.name}` : 'Follow this address';
    dlg.querySelector('.f-what').innerHTML = `Following <b>${esc(what(f))}</b>${f.type === 'all' ? '' : ' · <button type="button" class="linklike" data-f-all>all of Mount Pleasant instead</button>'}`;
  }
  function open(follow, source) {
    dialog();
    cur = { follow: { ...follow }, source };
    render();
    dlg.querySelector('.f-ask').hidden = false;
    dlg.querySelector('.f-done').hidden = true;
    dlg.querySelector('.f-err').hidden = true;
    track('follow/open-' + source, 'Opened follow (' + source + ')');
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
    setTimeout(() => dlg.querySelector('#followEmail').focus(), 30);
  }

  // Buttons anywhere: <button data-follow='{"type":"hood",...}' data-source="hood">
  document.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-follow]');
    if (b && !b.closest('form.follow-inline')) open(JSON.parse(b.dataset.follow), b.dataset.source || 'unknown');
  });
  const init = () => document.querySelectorAll('form.follow-inline').forEach(wire);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();

  window.MPFollow = { open, post, wire, BELL, what };
})();
