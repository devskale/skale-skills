(function () {
  var b = [].slice.call(document.querySelectorAll(".cmt-item .cmt-act button")).filter(function (x) { return x.textContent === "Done"; })[0];
  if (!b) { return JSON.stringify({ clicked: false }); }
  b.click();
  return JSON.stringify({ clicked: true });
})()
