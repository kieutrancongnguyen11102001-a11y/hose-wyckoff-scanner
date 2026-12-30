/* Lightweight PWA Service Worker for HOSE Wyckoff Quant Terminal */
const CACHE_NAME = "hose-wyckoff-v7-cache";

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Cache-first for immutable versioned static assets (?v=...) and fonts
  const isImmutableAsset =
    (url.pathname.includes("/static/") && url.searchParams.has("v")) ||
    url.pathname.endsWith(".woff2");

  if (isImmutableAsset) {
    event.respondWith(
      caches.open(CACHE_NAME).then(async (cache) => {
        const hit = await cache.match(req);
        if (hit) return hit;
        const resp = await fetch(req);
        if (resp && resp.ok) cache.put(req, resp.clone());
        return resp;
      })
    );
    return;
  }

  // Network-first with offline cache fallback for HTML and static JSON payloads
  if (url.pathname.endsWith(".json") || url.pathname.endsWith("/") || url.pathname.endsWith("index.html")) {
    event.respondWith(
      fetch(req)
        .then((resp) => {
          if (resp && resp.ok && !url.pathname.startsWith("/api/live-quotes")) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
          }
          return resp;
        })
        .catch(() => caches.match(req))
    );
  }
});
