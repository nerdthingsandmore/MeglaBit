(() => {
  'use strict';
  const sheet = document.getElementById('share-sheet');
  const address = sheet.querySelector('input');
  const copy = sheet.querySelector('.copy-link');
  const device = sheet.querySelector('.device-share');
  const message = sheet.querySelector('[role="status"]');
  const url = document.querySelector('link[rel="canonical"]').href;
  const title = document.title;

  function selectLink() {
    address.focus();
    address.select();
    message.textContent = 'Select Copy to save this link.';
  }
  sheet.addEventListener('toggle', () => {
    message.textContent = '';
    copy.lastElementChild.textContent = 'Copy link';
  });
  address.addEventListener('click', () => address.select());
  copy.hidden = false;
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(url);
      copy.lastElementChild.textContent = 'Copied';
      message.textContent = 'Link copied to clipboard.';
    } catch {
      selectLink();
    }
  });
  if (typeof navigator.share === 'function' && (!navigator.canShare || navigator.canShare({url,title}))) {
    device.hidden = false;
    device.addEventListener('click', async () => {
      try {
        await navigator.share({title,url});
      } catch (error) {
        if (error.name !== 'AbortError') selectLink();
      }
    });
  }
})();
