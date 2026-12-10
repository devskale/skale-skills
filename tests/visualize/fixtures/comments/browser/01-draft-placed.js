(function () {
  var pop = document.getElementById("cmt-pop"), pin = document.querySelector(".cmt-pin.draft");
  var p = pop.getBoundingClientRect(), q = pin ? pin.getBoundingClientRect() : { left: -999, bottom: -999 };
  return JSON.stringify({
    draft: !!pin,
    pop: pop.className,
    dock: document.getElementById("cmt-dock").className,
    near: Math.abs(p.left - q.left) < 80 && Math.abs(p.top - q.bottom) < 80,
    nameField: document.querySelectorAll("#cmt-pop input").length,
    focused: document.activeElement.className
  });
})()
