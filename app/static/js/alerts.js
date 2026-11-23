// "Turn on phone alerts": asks permission once, then registers this phone.
(function () {
  var box = document.getElementById("alerts-card");
  if (!box) return;
  var csrf = box.dataset.csrf;
  var standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  var isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  var msg = box.querySelector("[data-msg]"), btn = box.querySelector("button");

  function show(text, withButton) {
    msg.textContent = text; btn.classList.toggle("hidden", !withButton); box.classList.remove("hidden");
  }
  function b64ToBytes(s) {
    var pad = "=".repeat((4 - s.length % 4) % 4), raw = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
    var out = new Uint8Array(raw.length); for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i); return out;
  }
  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf }, body: JSON.stringify(body || {}) });
  }

  if (!("serviceWorker" in navigator)) {
    show("This browser can't show alerts from Luxor Ops. You'll still get emails.", false);
    return;
  }
  if (!("PushManager" in window) || !("Notification" in window)) {
    if (isIOS && !standalone) show("Want alerts for new schedules and shift swaps? Add Luxor Ops to your Home Screen first (Share, then Add to Home Screen), then open it from there.", false);
    else show("This phone can't show alerts from Luxor Ops (iPhone needs iOS 16.4 or newer). You'll still get emails.", false);
    return;
  }
  if (Notification.permission === "denied") {
    show("Alerts are blocked for Luxor Ops. You can allow them in your phone's Settings, under Notifications.", false);
    return;
  }
  // Get the helper's registration directly (and give up after a few seconds)
  // rather than waiting on serviceWorker.ready, which can wait forever.
  var timeout = new Promise(function (_, fail) { setTimeout(function () { fail(new Error("timeout")); }, 5000); });
  Promise.race([navigator.serviceWorker.register("/sw.js"), timeout]).catch(function () {
    show("Alerts couldn't start on this phone just now. Close and reopen the app to try again. You'll still get emails.", false);
    throw new Error("stop");
  }).then(function (reg) {
    return reg.pushManager.getSubscription().then(function (sub) {
      if (sub && Notification.permission === "granted") {
        post("/push/subscribe", sub.toJSON());          // keep the server's copy fresh
        return;                                           // already on: nothing to show
      }
      show("Get a message on this phone when the schedule is out, a shift swap needs you, or availability is due.", true);
      btn.addEventListener("click", function () {
        btn.disabled = true; btn.textContent = "Turning on…";
        Notification.requestPermission().then(function (perm) {
          if (perm !== "granted") { show("No problem. You'll still get emails. You can turn alerts on later from here.", false); return; }
          return fetch("/push/key", { credentials: "same-origin" }).then(function (r) { return r.json(); })
            .then(function (k) { return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(k.key) }); })
            .then(function (s) { return post("/push/subscribe", s.toJSON()); })
            .then(function (r) { if (!r.ok) throw new Error(); return post("/push/test"); })
            .then(function () { show("Alerts are on for this phone. We just sent a test one.", false); });
        }).catch(function () {
          btn.disabled = false; btn.textContent = "Turn on alerts";
          show("Couldn't turn alerts on just now. Try again in a moment.", true);
        });
      });
    });
  }).catch(function () {});
})();
