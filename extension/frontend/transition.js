(() => {
  const $ = id => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const roleNames = { resident: '居民', teacher: '教师' };
  const role = params.get('role');
  const pages = [...document.querySelectorAll('[data-page]')];
  const dots = [...document.querySelectorAll('.dots i')];
  let current = 0;

  const query = params.toString();
  $('enter').href = '/branch/' + (query ? '?' + query : '');

  if (roleNames[role]) {
    $('role-name').textContent = roleNames[role];
    $('role-line').hidden = false;
  }

  function show(index) {
    current = Math.min(Math.max(index, 0), pages.length - 1);
    pages.forEach((page, i) => { page.hidden = i !== current; });
    dots.forEach((dot, i) => { dot.dataset.on = String(i === current); });
    $('progress-text').textContent = `${current + 1} / ${pages.length}`;
    $('prev').hidden = current === 0;
    const last = current === pages.length - 1;
    $('next').hidden = last;
    $('enter').hidden = !last;
    const heading = pages[current].querySelector('h1');
    if (heading) heading.focus({ preventScroll: true });
    if (last) $('enter').focus({ preventScroll: true });
  }

  $('next').addEventListener('click', () => show(current + 1));
  $('prev').addEventListener('click', () => show(current - 1));

  document.addEventListener('keydown', event => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const interactive = event.target.closest?.('button, a');
    if (event.key === 'ArrowRight') {
      if (current < pages.length - 1) { event.preventDefault(); show(current + 1); }
    } else if (event.key === 'ArrowLeft') {
      if (current > 0) { event.preventDefault(); show(current - 1); }
    } else if (event.key === 'Enter' && !interactive) {
      if (current < pages.length - 1) { event.preventDefault(); show(current + 1); }
    }
  });

  show(0);
})();
