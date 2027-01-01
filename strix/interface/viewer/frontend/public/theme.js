// Applies the saved theme before first paint. A cookie, not localStorage: the
// viewer runs on a new port each launch, and cookies are shared across ports.
(function () {
  var saved = document.cookie.match(/(?:^|; )bh_theme=(light|dark)/);
  if (saved) document.documentElement.dataset.theme = saved[1];
})();
