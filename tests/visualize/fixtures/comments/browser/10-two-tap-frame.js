(function () {
  document.querySelector("#limits").scrollIntoView({ block: "center" });
  var T = window.__t, a = T.r('[data-cmt="limit-immutable"]'), b = T.r('[data-cmt="limit-rights"]'), armed = document.getElementById("cmt-armed");
  document.querySelector(".cmt-frame").click();
  var shown = armed.className, msg = T.text(".cmt-armed-msg");
  T.pev("pointerdown", a.left + 4, a.top + 4, 1, armed); T.pev("pointerup", a.left + 4, a.top + 4, 0, armed);
  T.pev("pointermove", (a.left + b.right) / 2, (a.top + b.bottom) / 2, 0, armed);
  T.pev("pointerdown", b.right - 4, b.bottom - 4, 1, armed); T.pev("pointerup", b.right - 4, b.bottom - 4, 0, armed);
  var f = document.querySelector(".cmt-area.draft");
  return JSON.stringify({ armedWas: shown, msg: msg, armedAfter: armed.className, draftFrame: !!f, leftovers: T.q(".cmt-draw") });
})()
