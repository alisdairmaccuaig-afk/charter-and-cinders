/* Cache the runtime, wheels and game bundle so a second visit is fast. */
const CACHE = "charter-cinders-v2";

self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))
    ).then(() => self.clients.claim())
  );
});

function isHtml(response) {
  const type = (response && response.headers.get("content-type")) || "";
  return type.indexOf("text/html") !== -1;
}

function wantsHtml(request) {
  const path = new URL(request.url).pathname;
  return path.endsWith("/") || path.endsWith(".html");
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  event.respondWith(
    caches.open(CACHE).then(async (cache) => {
      const cached = await cache.match(request);
      // A login page saved under a wheel or wasm URL must not be reused.
      if (cached && !(isHtml(cached) && !wantsHtml(request))) return cached;
      const response = await fetch(request, { credentials: "same-origin" });
      if (response && response.ok && !(isHtml(response) && !wantsHtml(request))) {
        cache.put(request, response.clone());
      }
      return response;
    })
  );
});
