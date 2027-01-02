const CACHE = "ourplanet-v3";
const SHELL = ["/", "/manifest.webmanifest", "/sw.js"];
const DATA_PATHS = new Set([
  "/planet-journal",
  "/legnica/environment",
  "/legnica/weather",
  "/legnica/mushrooms",
  "/legnica/mushrooms/history"
]);

self.addEventListener("install", event => {
  event.waitUntil(
    caches.open(CACHE)
      .then(cache => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(
        keys.filter(key => key !== CACHE).map(key => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

async function networkFirst(request) {
  const cache = await caches.open(CACHE);
  try {
    const response = await fetch(request);
    if (response.ok && response.type === "basic") {
      await cache.put(request, response.clone());
    }
    return response;
  } catch (error) {
    const cached = await cache.match(request);
    if (cached) return cached;
    throw error;
  }
}

self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (DATA_PATHS.has(url.pathname)) {
    event.respondWith(networkFirst(request));
    return;
  }

  if (request.mode === "navigate" || url.pathname === "/") {
    event.respondWith(
      caches.match("/")
        .then(cached => cached || fetch(request))
        .catch(() => caches.match("/"))
    );
  }
});
