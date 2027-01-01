/* Cache the runtime and wheels. The page itself is always checked on the network. */
const CACHE = "charter-cinders-5800e63024b1";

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

function networkFirst(request) {
  const path = new URL(request.url).pathname;
  return (
    wantsHtml(request) ||
    path.endsWith("/boot.js") ||
    path.endsWith("/sw.js") ||
    path.endsWith("/web.tar.gz") ||
    path.endsWith("/web.apk")
  );
}

async function fromNetwork(request, cache) {
  const response = await fetch(request, { credentials: "same-origin" });
  if (response && response.ok && !(isHtml(response) && !wantsHtml(request))) {
    cache.put(request, response.clone());
  }
  return response;
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  event.respondWith(
    caches.open(CACHE).then(async (cache) => {
      if (networkFirst(request)) {
        try {
          return await fromNetwork(request, cache);
        } catch (error) {
          const cached = await cache.match(request);
          if (cached) return cached;
          throw error;
        }
      }
      const cached = await cache.match(request);
      // A login page saved under a wheel or wasm URL must not be reused.
      if (cached && !(isHtml(cached) && !wantsHtml(request))) return cached;
      return fromNetwork(request, cache);
    })
  );
});
