// "Turn on phone alerts": asks permission once, then registers this phone.
// Every browser call here has a time limit: on some iPhones a push call can
// stay unanswered forever, and the card must never be left blank because of it.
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
  function hide() { box.classList.add("hidden"); }
  function within(ms, promise) {
    return Promise.race([promise, new Promise(function (_, fail) {
      setTimeout(function () { fail(new Error("timeout")); }, ms);
    })]);
  }
  function b64ToBytes(s) {
    var pad = "=".repeat((4 - s.length % 4) % 4), raw = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
    var out = new Uint8Array(raw.length); for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i); return out;
  }
  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf }, body: JSON.stringify(body || {}) });
  }

  var OFFER = "Get a message on this phone when the schedule is out, a shift swap needs you, or availability is due.";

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

  function registration() {
    return within(8000, navigator.serviceWorker.register("/sw.js"));
  }

  function turnOn() {
    btn.disabled = true; btn.textContent = "Turning on…";
    var reg;
    Notification.requestPermission().then(function (perm) {
      if (perm !== "granted") { show("No problem. You'll still get emails. You can turn alerts on later from here.", false); throw null; }
      return registration();
    }).then(function (r) {
      reg = r;
      return fetch("/push/key", { credentials: "same-origin" }).then(function (res) { return res.json(); });
    }).then(function (k) {
      return within(15000, reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(k.key) }));
    }).then(function (s) {
      return post("/push/subscribe", s.toJSON());
    }).then(function (res) {
      if (!res.ok) throw new Error("save");
      return post("/push/test");
    }).then(function () {
      show("Alerts are on for this phone. We just sent a test one.", false);
    }).catch(function (e) {
      if (e === null) return;                       // they said no; message already shown
      btn.disabled = false; btn.textContent = "Turn on alerts";
      show("Couldn't turn alerts on just now (this phone didn't answer). Try again in a moment; you'll still get emails.", true);
    });
  }
  btn.addEventListener("click", turnOn);

  // Never asked yet: there can't be a subscription, so offer straight away.
  if (Notification.permission !== "granted") { show(OFFER, true); return; }

  // Allowed before: check this phone is still registered, and refresh the server's copy.
  registration().then(function (reg) {
    return within(5000, reg.pushManager.getSubscription());
  }).then(function (sub) {
    if (sub) { post("/push/subscribe", sub.toJSON()); hide(); }
    else show(OFFER, true);                         // allowed, but the subscription was lost
  }).catch(function () {
    show(OFFER, true);                              // couldn't tell: let them turn it on again
  });
})();
