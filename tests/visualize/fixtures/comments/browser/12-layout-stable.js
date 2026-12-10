(function () {
  var dock = document.getElementById("cmt-dock"), g = window.__t.r('[data-cmt="limit-cooldown"]'), w = window.__t.r(".wrap");
  var open = [Math.round(g.left), Math.round(g.top), Math.round(w.left), Math.round(w.width)].join(",");
  dock.classList.remove("show"); document.body.classList.remove("cmt-open");
  var g2 = window.__t.r('[data-cmt="limit-cooldown"]'), w2 = window.__t.r(".wrap");
  var closed = [Math.round(g2.left), Math.round(g2.top), Math.round(w2.left), Math.round(w2.width)].join(",");
  dock.classList.add("show"); document.body.classList.add("cmt-open");
  return JSON.stringify({ layoutStable: open === closed, open: open, closed: closed });
})()
