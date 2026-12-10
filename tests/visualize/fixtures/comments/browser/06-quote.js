(function () {
  document.querySelector("#loop").scrollIntoView({ block: "start" });
  var T = window.__t, s = window.getSelection();
  s.selectAllChildren(document.querySelector('[data-cmt="step-read"] p.small'));
  var t = T.r('[data-cmt="step-rebuild"] p.small'), x = t.left + 5, y = t.top + 5;
  T.pev("pointerdown", x, y, 1); T.pev("pointerup", x, y, 0); T.clickAt(x, y);
  return JSON.stringify({ quoted: document.querySelector(".cmt-text").value.indexOf("> ") === 0, value: document.querySelector(".cmt-text").value.slice(0, 30) });
})()
