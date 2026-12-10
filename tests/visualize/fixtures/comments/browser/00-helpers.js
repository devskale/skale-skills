(function () {
  window.__t = {
    pev: function (type, x, y, buttons, target) {
      var t = target || document.elementFromPoint(x, y) || document.body;
      t.dispatchEvent(new PointerEvent(type, { clientX: x, clientY: y, bubbles: true, cancelable: true, pointerType: "mouse", pointerId: 7, isPrimary: true, button: 0, buttons: buttons }));
    },
    clickAt: function (x, y) { (document.elementFromPoint(x, y) || document.body).dispatchEvent(new MouseEvent("click", { clientX: x, clientY: y, bubbles: true, cancelable: true })); },
    r: function (sel) { return document.querySelector(sel).getBoundingClientRect(); },
    q: function (sel) { return document.querySelectorAll(sel).length; },
    text: function (sel) { return (document.querySelector(sel) || {}).textContent || ""; }
  };
  window.confirm = function () { return true; };
  return JSON.stringify({ ready: !!document.getElementById("cmt-toggle") });
})()
