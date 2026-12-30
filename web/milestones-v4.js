// Show only counts and the publication date from the same public page as the links.
(() => {
  'use strict';
  const panel = document.querySelector('#roadmap');
  const slots = [...panel.querySelectorAll('a[data-phase]')];
  const summary = panel.querySelector('.summary');
  const strip = panel.querySelector('.strip');
  const fallback = summary.textContent;
  let loading = false;

  function extract(page) {
    const expected = Number(page.match(/data-filter="all"[^>]*>All steps <b>(\d+)<\/b>/)?.[1]);
    const stamp = page.match(/<small>Project tracker · (\d\d [A-Z][a-z]{2} \d{4})<\/small>/)?.[1];
    const totals = new Map(slots.map(link => [link.dataset.phase, 0]));
    const ids = new Set();
    for (const [, id, phase] of page.matchAll(/<li id="step-([a-z][a-z0-9-]*)" data-state="([a-z]+)">/g)) {
      if (ids.has(id) || !totals.has(phase)) throw Error();
      ids.add(id);
      totals.set(phase, totals.get(phase) + 1);
    }
    if (!stamp || !ids.size || ids.size !== expected || !page.endsWith('</html>')) throw Error();
    return {expected, stamp, totals};
  }

  async function refresh() {
    if (loading || document.hidden) return;
    loading = true;
    const control = new AbortController();
    const timeout = setTimeout(() => control.abort(), 8000);
    try {
      const response = await fetch('/roadmap', {mode:'same-origin', credentials:'omit',
        redirect:'error', cache:'no-store', signal:control.signal});
      if (!response.ok || !response.headers.get('content-type')?.startsWith('text/html')) throw Error();
      const raw = await response.text();
      if (raw.length > 2000000) throw Error();
      const {expected, stamp, totals} = extract(raw.trim());
      const marks = document.createDocumentFragment();
      for (const [phase, n] of totals) {
        for (let i = 0; i < n; i++) {
          const mark = document.createElement('span');
          mark.dataset.phase = phase;
          marks.append(mark);
        }
      }
      strip.replaceChildren(marks);
      slots.forEach(a => a.querySelector('b').textContent = totals.get(a.dataset.phase));
      summary.textContent = totals.get('done')+' of '+expected+' steps done';
      panel.querySelector('.stamp').textContent = stamp;
      panel.classList.add('loaded');
    } catch {
      // Keep each filter and the full checklist usable without a stale summary.
      panel.classList.remove('loaded');
      strip.replaceChildren();
      slots.forEach(a => a.querySelector('b').textContent = '');
      summary.textContent = fallback;
      panel.querySelector('.stamp').textContent = '';
    } finally {
      clearTimeout(timeout);
      loading = false;
    }
  }
  refresh();
  setInterval(refresh, 300000);
  document.addEventListener('visibilitychange', refresh);
  window.addEventListener('pageshow', event => { if (event.persisted) refresh(); });
})();
