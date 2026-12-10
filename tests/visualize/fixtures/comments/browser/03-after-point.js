(function () {
  return JSON.stringify({
    pins: window.__t.q(".cmt-pin"), badge: window.__t.text(".cmt-badge"),
    draft: window.__t.q(".cmt-pin.draft"), on: window.__t.text(".cmt-item .cmt-on")
  });
})()
