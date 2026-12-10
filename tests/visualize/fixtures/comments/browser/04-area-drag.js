(function () {
  document.querySelector("#limits").scrollIntoView({ block: "center" });
  var T = window.__t, a = T.r('[data-cmt="limit-cooldown"]'), b = T.r('[data-cmt="limit-size"]');
  var x1 = a.left + 4, y1 = a.top + 4, x2 = b.right - 6, y2 = b.bottom - 6;
  T.pev("pointerdown", x1, y1, 1); T.pev("pointermove", x1 + 30, y1 + 12, 1); T.pev("pointermove", x2, y2, 1); T.pev("pointerup", x2, y2, 0);
  T.clickAt(x2, y2);
  var f = document.querySelector(".cmt-area.draft");
  return JSON.stringify({
    draftFrame: !!f, anchor: f ? f.parentElement.getAttribute("data-cmt") : null,
    pointDraftsLeft: T.q(".cmt-pin.draft"), leftovers: T.q(".cmt-draw")
  });
})()
