(() => {
  const root = document.querySelector('.tracker');
  const search = root.querySelector('input');
  const area = root.querySelector('select');
  const filters = [...root.querySelectorAll('[data-filter]')];
  const groups = [...root.querySelectorAll('[data-group]')];
  const rows = [...root.querySelectorAll('li')];
  const url = new URL(location.href);
  let state = filters.find(el => el.dataset.filter === url.searchParams.get('status'))?.dataset.filter || 'all';
  area.value = url.searchParams.get('area') || '';
  if (area.selectedIndex === -1) area.value = '';
  function update() {
    const q = search.value.trim().toLowerCase();
    filters.forEach(el => el.setAttribute('aria-pressed', String(el.dataset.filter === state)));
    let count = 0;
    for (const group of groups) {
      let visible = 0;
      const title = group.querySelector('h2').textContent.toLowerCase();
      for (const row of group.querySelectorAll('li')) {
        row.hidden = Boolean((area.value && area.value !== group.dataset.group) ||
          (state !== 'all' && row.dataset.state !== state) ||
          (!title.includes(q) && !row.textContent.toLowerCase().includes(q)));
        if (!row.hidden) visible++;
      }
      group.hidden = visible === 0;
      count += visible;
    }
    root.querySelector('output').textContent = count ? 'Showing '+count+' of '+rows.length+' steps' : 'No matching steps. Try another search or clear the filters.';
    const next = new URL(location.href);
    next.hash = '';
    if (state === 'all') next.searchParams.delete('status'); else next.searchParams.set('status',state);
    if (area.value) next.searchParams.set('area',area.value); else next.searchParams.delete('area');
    history.replaceState(null,'',next);
  }
  function reset() { state='all'; search.value=''; area.value=''; update(); }
  filters.forEach(el => el.onclick = () => {state=el.dataset.filter; update();});
  search.oninput = area.onchange = update;
  root.querySelector('#reset').onclick = reset;
  root.querySelector('.controls').hidden = false;
  const target = document.getElementById(location.hash.slice(1));
  if (target && target.matches('[data-state]')) {
    reset();
    history.replaceState(null,'',location.pathname+'#'+target.id);
    target.scrollIntoView();
  } else update();
})();
