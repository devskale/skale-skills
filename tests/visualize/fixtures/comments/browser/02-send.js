(function () {
  var b = document.querySelector(".cmt-send");
  if (b.disabled) { return JSON.stringify({ sent: false, why: "send is disabled" }); }
  b.click();
  return JSON.stringify({ sent: true });
})()
