(function () {
  window.prompt = function () { return "Agent"; };
  var as = document.querySelector(".cmt-as"), before = as.textContent;
  as.click();
  return JSON.stringify({ before: before, after: as.textContent, draftKept: !!document.querySelector(".cmt-pin.draft") });
})()
