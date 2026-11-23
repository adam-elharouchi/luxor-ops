// Luxor Ops service worker.
// - Keeps the app shell (styles, logo, icons, scripts) on the phone so it opens fast.
// - Keeps the stock-count page available with no signal; counts made offline are
//   queued by the page itself and sent when the phone is back online.
// - Every other signed-in page always comes from the server and is never stored.
const VERSION = "luxor-ops-v4";
const SHELL = [
  "/offline",
  "/static/img/luxor-logo.png",
  "/static/icons/icon-192.png",
  "/static/icons/apple-touch-icon.png",
  "/static/js/count.js",
];
const OFFLINE_PAGES = ["/inventory/count"];          // usable with no signal
const CDN_HOSTS = ["cdn.tailwindcss.com", "unpkg.com", "cdn.jsdelivr.net", "fastly.jsdelivr.net",
                   "fonts.googleapis.com", "fonts.gstatic.com"];       // jsdelivr: the barcode reader and its wasm

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function cacheFirst(req) {
  return caches.match(req).then((hit) => {
    const fresh = fetch(req).then((res) => {
      if (res.ok || res.type === "opaque") {
        const copy = res.clone();
        caches.open(VERSION).then((c) => c.put(req, copy));
      }
      return res;
    });
    return hit || fresh;
  });
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);

  if (url.origin !== self.location.origin) {
    if (CDN_HOSTS.includes(url.hostname)) event.respondWith(cacheFirst(req));
    return;
  }

  if (req.mode === "navigate") {
    if (OFFLINE_PAGES.includes(url.pathname)) {
      // Fresh when online (and remember it); the saved copy when offline.
      event.respondWith(
        fetch(req).then((res) => {
          if (res.ok && !res.redirected) {
            const copy = res.clone();
            caches.open(VERSION).then((c) => c.put(url.pathname, copy));
          }
          return res;
        }).catch(() => caches.match(url.pathname).then((hit) => hit || caches.match("/offline")))
      );
      return;
    }
    event.respondWith(fetch(req).catch(() => caches.match("/offline")));
    return;
  }

  if (url.pathname.startsWith("/static/")) event.respondWith(cacheFirst(req));
});

// ---- phone alerts ----------------------------------------------------------
self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = { body: event.data && event.data.text() }; }
  event.waitUntil(self.registration.showNotification(data.title || "Luxor Ops", {
    body: data.body || "",
    icon: "/static/icons/icon-192.png",
    badge: "/static/icons/icon-192.png",
    data: { url: data.url || "/" },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin).href;
  event.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
    for (const w of wins) {
      if ("focus" in w) { w.navigate(url); return w.focus(); }
    }
    return clients.openWindow(url);
  }));
});
