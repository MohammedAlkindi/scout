// Scout Service Worker for Offline Field Planning
const CACHE_NAME = 'scout-v4';
const PRECACHE_ASSETS = [
  '/',
  '/index.html',
  '/styles.css',
  '/logo.svg',
  '/manifest.json',
  '/fonts/dm-sans-latin.woff2',
  '/fonts/dm-mono-400-latin.woff2',
  '/assets/main.js',
  '/assets/activities.js',
  '/assets/api.js',
  '/assets/destinations.js',
  '/assets/format.js',
  '/assets/settings.js',
  '/assets/share.js',
  '/assets/storage.js',
  '/assets/time.js',
  '/assets/types.js',
  '/assets/units.js',
  '/assets/views/combobox.js',
  '/assets/views/fieldPlan.js',
  '/assets/views/place.js',
  '/assets/views/results.js',
  '/assets/views/search.js'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(PRECACHE_ASSETS).catch((err) => {
        console.warn('Pre-cache skipped some assets during install:', err);
      });
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))
      );
    }).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);

  // Ignore non-GET requests
  if (event.request.method !== 'GET') {
    return;
  }

  // API responses are live data: never serve them from the cache.
  if (url.origin === self.location.origin && url.pathname.startsWith('/api/')) {
    return;
  }

  // Handle navigation requests (SPA support in the field)
  if (event.request.mode === 'navigate') {
    event.respondWith(
      fetch(event.request).catch(() => {
        return caches.match('/index.html') || caches.match('/');
      })
    );
    return;
  }

  // Handle static assets & same-origin requests
  if (url.origin === self.location.origin) {
    event.respondWith(
      caches.match(event.request).then((cached) => {
        if (cached) {
          // Return cached asset and update cache in background (stale-while-revalidate)
          fetch(event.request).then((response) => {
            if (response && response.status === 200) {
              const clone = response.clone();
              caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
            }
          }).catch(() => {/* ignore background fetch failure */});
          return cached;
        }

        return fetch(event.request).then((response) => {
          if (!response || response.status !== 200 || response.type !== 'basic') {
            return response;
          }
          const responseToCache = response.clone();
          caches.open(CACHE_NAME).then((cache) => {
            cache.put(event.request, responseToCache);
          });
          return response;
        });
      })
    );
    return;
  }

  // External requests (Open-Meteo, OSM, etc.): Network-first with cache fallback
  event.respondWith(
    fetch(event.request).then((response) => {
      if (response && response.status === 200) {
        const clone = response.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
      }
      return response;
    }).catch(() => caches.match(event.request))
  );
});
