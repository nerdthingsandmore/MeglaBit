// Only animate visible staging maps. Motion conveys a region marker, not live traffic.
(() => {
  'use strict';
  const maps = [...document.querySelectorAll('.regional-map-plane')];
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const visible = new Map(maps.map(map => [map, false]));
  const update = () => maps.forEach(map => map.classList.toggle('map-pulsing',
    visible.get(map) && !document.hidden && !motion.matches));
  if (!('IntersectionObserver' in window)) return;
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) visible.set(entry.target, entry.isIntersecting);
    update();
  });
  maps.forEach(map => observer.observe(map));
  document.addEventListener('visibilitychange', update);
  motion.addEventListener('change', update);
})();
