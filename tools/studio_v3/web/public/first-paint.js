// 첫 그림 전에 고른 밝기와 글자 크기를 입힌다. 보안 정책이 문서 안의 script 를 막아서 따로 둔다.
(function () {
  document.documentElement.dataset.glass = 'glass';
  try {
    if (window.localStorage.getItem('jaso_studio_glass') === 'solid') document.documentElement.dataset.glass = 'solid';
    var pref = window.localStorage.getItem('jaso_studio_v3_theme_pref') || 'system';
    var dark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    var resolved = pref === 'paper' ? 'paper' : pref === 'tomoshibi' ? 'tomoshibi' : (dark ? 'tomoshibi' : 'paper');
    document.documentElement.dataset.theme = resolved;
    document.documentElement.style.backgroundColor = resolved === 'tomoshibi' ? '#0B0C0F' : '#F6F7F9';
    var rawFs = Number(window.localStorage.getItem('jaso_studio_v3_font_size'));
    var fs = rawFs === 13 ? 13 : rawFs === 17 ? 17 : 15;
    document.documentElement.dataset.fontSize = String(fs);
    document.documentElement.style.setProperty('--font-base', fs + 'px');
  } catch (e) {}
})();
