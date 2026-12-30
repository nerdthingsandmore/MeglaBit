// Small progressive enhancements. Navigation and commands work without this file.
(() => {
  'use strict';
  const menu = document.querySelector('.mobile-menu');
  if (menu) {
    const summary = menu.querySelector('summary');
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && menu.open) {
        menu.open = false;
        summary.focus();
      }
    });
    document.addEventListener('click', event => {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    });
    menu.querySelectorAll('a').forEach(link => link.addEventListener('click', () => {
      menu.open = false;
    }));
  }

  for (const button of document.querySelectorAll('[data-copy-command]')) {
    if (!navigator.clipboard?.writeText) continue;
    const block = document.getElementById(button.dataset.copyCommand);
    const status = button.closest('.command').querySelector('[role="status"]');
    if (!block || !status) continue;
    button.hidden = false;
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        await navigator.clipboard.writeText(block.textContent.trim());
        status.textContent = 'Command copied.';
      } catch {
        status.textContent = 'Copy unavailable. Select the command and copy it manually.';
      } finally {
        button.disabled = false;
      }
    });
  }

  const scene = document.querySelector('.scene');
  if (scene) {
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    let visible = true;
    const update = () => {
      scene.dataset.motion = document.hidden || !visible || motion.matches ? 'paused' : 'running';
    };
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; update(); }).observe(scene);
    }
    document.addEventListener('visibilitychange', update);
    motion.addEventListener('change', update);
    update();
  }
})();
