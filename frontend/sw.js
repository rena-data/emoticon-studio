// 이모티콘 스튜디오 서비스워커 — 앱 셸 오프라인 캐싱 (API·비GET은 항상 네트워크)
const CACHE = "es-v3";
const ASSETS = ["/", "/static/css/style.css", "/static/js/app.js",
  "/static/img/icon-192.png", "/static/manifest.webmanifest"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(ASSETS)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/")) return;  // API·비GET 패스
  if (e.request.mode === "navigate") {  // 페이지: 네트워크 우선, 실패 시 캐시된 앱 셸
    e.respondWith(fetch(e.request).catch(() => caches.match("/")));
    return;
  }
  // 정적: stale-while-revalidate (캐시 즉시 응답 + 백그라운드로 최신본 받아 캐시 갱신)
  e.respondWith(caches.open(CACHE).then((cache) =>
    cache.match(e.request).then((cached) => {
      const fresh = fetch(e.request).then((res) => {
        if (res && res.ok) cache.put(e.request, res.clone());
        return res;
      }).catch(() => cached);
      return cached || fresh;
    })
  ));
});
