// Light / dark theme. Loaded as a plain (non-module) script in <head> so the saved
// choice is applied before the page paints and there is no flash on reload.
// Default is dark; a saved Light or Dark choice is remembered in localStorage.
(function () {
  var KEY = 'ande-theme';
  function saved() {
    try { return localStorage.getItem(KEY) === 'light' ? 'light' : 'dark'; } catch (e) { return 'dark'; }
  }
  function apply(theme) {
    var root = document.documentElement;
    if (theme === 'dark') root.setAttribute('data-theme', 'dark');
    else root.removeAttribute('data-theme');
    root.style.colorScheme = theme;
    var btn = document.getElementById('btn-theme');
    if (btn) {
      var dark = theme === 'dark';
      btn.setAttribute('aria-pressed', dark ? 'true' : 'false');
      btn.innerHTML = dark ? '&#9728; Light' : '&#9790; Dark';
      btn.title = dark ? 'Switch to light theme' : 'Switch to dark theme';
    }
  }
  apply(saved());
  document.addEventListener('DOMContentLoaded', function () {
    apply(saved());
    var btn = document.getElementById('btn-theme');
    if (!btn) return;
    btn.addEventListener('click', function () {
      var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem(KEY, next); } catch (e) {}
      apply(next);
    });
  });
  window.addEventListener('storage', function (e) { if (e.key === KEY) apply(saved()); });
})();
