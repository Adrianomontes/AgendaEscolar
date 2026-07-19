/* Service worker — estáticos em cache; páginas do painel sempre na rede */
const CACHE = "agenda-escolar-v2";
const PRECACHE = [
  "/static/css/style.css?v=4",
  "/static/manifest.webmanifest",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(PRECACHE)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Painel / APIs dinâmicas: nunca cachear (Gmail, visitas, etc.)
  if (
    url.pathname.startsWith("/painel/") ||
    url.pathname.startsWith("/login") ||
    url.pathname.includes("reservas")
  ) {
    event.respondWith(
      fetch(req, { cache: "no-store" }).catch(() =>
        new Response("Sem conexão.", { status: 503, statusText: "Offline" })
      )
    );
    return;
  }

  // HTML genérico: network first, sem gravar páginas autenticadas no cache
  if (req.headers.get("accept") && req.headers.get("accept").includes("text/html")) {
    event.respondWith(
      fetch(req, { cache: "no-store" }).catch(() => caches.match("/"))
    );
    return;
  }

  // Static: cache first
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(req).then(
        (cached) =>
          cached ||
          fetch(req).then((res) => {
            const copy = res.clone();
            caches.open(CACHE).then((c) => c.put(req, copy));
            return res;
          })
      )
    );
  }
});
