// Schedule one soft pulse per star. Each subsequent pulse gets fresh timing.
(() => {
  'use strict';
  const sky = document.querySelector('.scene .light-field');
  if (!sky || !sky.animate) return;
  const scene = sky.closest('.scene');
  const motion = matchMedia('(prefers-reduced-motion: no-preference)');
  const stars = sky.querySelectorAll('.twinkles circle, .spark');
  const active = new Map();
  const between = (low, high) => low + Math.random() * (high - low);
  let visible = true;

  function blink(star, initial) {
    const bright = star.classList.contains('spark');
    const duration = bright ? between(1450, 2150) : between(900, 1750);
    const delay = between(500, 2250);
    const dim = bright ? {opacity: .08, transform: 'scale(.36)'} :
      {opacity: Number(star.getAttribute('opacity'))};
    const peak = {opacity: between(.78, 1), offset: between(.32, .54)};
    if (bright) peak.transform = 'scale(' + between(.76, 1.16) + ')';
    const pulse = star.animate([dim, peak, dim], {
      duration, delay: initial ? between(-duration * .65, 1650) : delay,
      easing: 'ease-in-out'
    });
    active.set(star, pulse);
    pulse.onfinish = () => {
      if (active.get(star) === pulse) blink(star, false);
    };
  }

  function update() {
    scene.classList.toggle('twinkling', motion.matches);
    if (!motion.matches || document.hidden || !visible) {
      for (const pulse of active.values()) pulse.cancel();
      active.clear();
    } else if (!active.size) {
      for (const star of stars) blink(star, true);
    }
  }

  if ('IntersectionObserver' in window) {
    new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      update();
    }).observe(sky);
  }
  motion.addEventListener('change', update);
  document.addEventListener('visibilitychange', update);
  update();
})();
