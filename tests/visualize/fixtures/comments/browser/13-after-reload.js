(function () {
  var ons = [].slice.call(document.querySelectorAll(".cmt-item .cmt-on")).map(function (e) { return e.textContent; });
  return JSON.stringify({ ready: !!document.getElementById("cmt-toggle"), items: document.querySelectorAll(".cmt-item").length,
    pins: document.querySelectorAll(".cmt-pin").length, missing: document.querySelectorAll(".cmt-on.missing").length,
    auto: document.querySelectorAll("[data-cmt-auto]").length, ons: ons.join(" | ") });
})()
