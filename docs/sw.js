const CACHE_NAME = 'cet6-vocab-pwa-v31';
const CORE_ASSETS = [
  './',
  './index.html',
  './styles.css',
  './manifest.json',
  './icon.svg',
  './icon-192.png',
  './icon-512.png',
  './js/anchor.js',
  './js/diff.js',
  './js/grammar.js',
  './js/morphology.js',
  './js/sm2.js',
  './js/tts.js',
  './js/store.js',
  './js/app.js',
  './data/cet6_full.json',
  './data/morphology_curated.json',
  './data/grammar_cet6.json',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(CORE_ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  // Only cache same-origin static assets; always hit network for Supabase REST calls
  if (url.origin !== self.location.origin) return;

  // Heavy static datasets & icons: cache-first for instant offline load
  const isHeavyStatic = /\/(data\/|icon)/.test(url.pathname);
  if (isHeavyStatic) {
    event.respondWith(
      caches.match(req, { ignoreSearch: false }).then((cached) => {
        if (cached) return cached;
        return fetch(req, { cache: 'no-cache' }).then((res) => {
          if (res && res.status === 200) {
            const clone = res.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(req, clone));
          }
          return res;
        });
      }).catch(() => caches.match(req, { ignoreSearch: true }))
    );
    return;
  }

  // App shell (HTML / CSS / JS): network-first with ETag revalidation & offline fallback
  event.respondWith(
    fetch(req, { cache: 'no-cache' })
      .then((res) => {
        if (res && res.status === 200) {
          const clone = res.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, clone));
        }
        return res;
      })
      .catch(() => caches.match(req, { ignoreSearch: true }))
  );
});
