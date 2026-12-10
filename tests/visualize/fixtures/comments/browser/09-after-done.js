(function () {
  return JSON.stringify({
    itemsDone: window.__t.q(".cmt-item.done"), pinDone: window.__t.q(".cmt-pin.done"),
    resolved: window.__t.text(".cmt-resolved button"), badge: window.__t.text(".cmt-badge")
  });
})()
