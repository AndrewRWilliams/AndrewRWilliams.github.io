(() => {
  const root = document.documentElement;
  const button = document.getElementById('theme-toggle');
  const preference = window.matchMedia('(prefers-color-scheme: dark)');
  const update = () => {
    const dark = root.dataset.theme === 'dark';
    button.setAttribute('aria-checked', String(dark));
    button.title = dark ? 'Use light theme' : 'Use dark theme';
  };
  if (!root.dataset.theme) root.dataset.theme = preference.matches ? 'dark' : 'light';
  update();
  button.addEventListener('click', () => {
    root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
    try { localStorage.setItem('theme', root.dataset.theme); } catch (_) {}
    update();
  });
  preference.addEventListener('change', event => {
    try {
      if (localStorage.getItem('theme')) return;
    } catch (_) {}
    root.dataset.theme = event.matches ? 'dark' : 'light';
    update();
  });
  const imageButton = document.querySelector('.headshot-image');
  const fullscreen = document.getElementById('headshot-fullscreen');
  if (imageButton && fullscreen) {
    imageButton.addEventListener('click', () => {
      fullscreen.showModal();
      root.classList.add('headshot-open');
    });
    fullscreen.querySelector('.headshot-close').addEventListener('click', () => fullscreen.close());
    fullscreen.addEventListener('click', event => {
      if (event.target === fullscreen) fullscreen.close();
    });
    fullscreen.addEventListener('close', () => root.classList.remove('headshot-open'));
  }
})();
