// 밝게/어둡게 보기. 고른 값은 이 브라우저에만 저장한다. 처음 그릴 때 깜빡이지 않도록 <head>에서 바로 읽는다.
(function () {
  var root = document.documentElement;
  try { var saved = localStorage.getItem('sn-theme'); if (saved) root.dataset.theme = saved; } catch (e) {}
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('.theme');
    if (!b) return;
    var next = root.dataset.theme === 'dark' ? 'light' : 'dark';
    root.dataset.theme = next;
    try { localStorage.setItem('sn-theme', next); } catch (e) {}
  });
})();
