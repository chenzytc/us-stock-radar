const CACHE_NAME = 'us-screener-pwa-v3';
const SHELL_ASSETS = [
  './',
  './index.html',
  './manifest.json',
  './icons/icon-192.png',
  './icons/icon-512.png'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => cache.addAll(SHELL_ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  // Network-first for daily JSON data & HTML so latest post-market scan always loads fresh
  if (url.pathname.includes('/data/') || event.request.mode === 'navigate') {
    event.respondWith(
      fetch(event.request, { cache: 'no-store' })
        .then(res => {
          const clone = res.clone();
          caches.open(CACHE_NAME).then(cache => cache.put(url.pathname, clone));
          return res;
        })
        .catch(() => caches.match(url.pathname, { ignoreSearch: true }))
    );
    return;
  }

  // Cache-first for static icons & manifest
  event.respondWith(
    caches.match(event.request).then(cached => cached || fetch(event.request))
  );
});
