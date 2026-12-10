(function () {
  return JSON.stringify({ drafts: window.__t.q(".cmt-pin.draft, .cmt-area.draft"), dock: document.getElementById("cmt-dock").className,
    pop: document.getElementById("cmt-pop").className, text: document.querySelector(".cmt-text").value });
})()
