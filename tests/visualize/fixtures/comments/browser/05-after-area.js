(function () {
  var ons = [].slice.call(document.querySelectorAll(".cmt-item .cmt-on")).map(function (e) { return e.textContent; });
  return JSON.stringify({ pins: window.__t.q(".cmt-pin"), frames: window.__t.q(".cmt-area"), badge: window.__t.text(".cmt-badge"), areaOn: ons.filter(function (t) { return t.indexOf("area") >= 0; })[0] || "" });
})()
