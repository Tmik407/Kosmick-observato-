/* CHAT X-5 service worker
 * v12: preserve Supabase auth in browser storage; update app shell safely.
 * Never cache Supabase/API/auth requests or other cross-origin responses.
 */
const CACHE = 'chat-x5-v18';
const APP_SHELL = ['./', './index.html', './manifest.json', './icon.svg?v=18', './icon-maskable.svg?v=18'];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE)
      .then(cache => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(
        keys.filter(key => key.startsWith('chat-x5-') && key !== CACHE)
          .map(key => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  // Supabase Auth, database, storage, CDN and all other external requests
  // always go directly to the network and are never placed in this cache.
  if (url.origin !== self.location.origin) return;

  const isAppShell = request.mode === 'navigate' ||
    url.pathname.endsWith('/index.html') ||
    url.pathname.endsWith('/');

  if (isAppShell) {
    event.respondWith(
      fetch(request).then(response => {
        if (response && response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then(cache => cache.put('./index.html', copy));
        }
        return response;
      }).catch(async () => {
        return (await caches.match('./index.html')) ||
          (await caches.match('./')) ||
          Response.error();
      })
    );
    return;
  }

  // Cache only same-origin static files; never turn a failed request into HTML.
  event.respondWith(
    caches.match(request).then(cached => cached || fetch(request).then(response => {
      if (response && response.ok) {
        const copy = response.clone();
        caches.open(CACHE).then(cache => cache.put(request, copy));
      }
      return response;
    }))
  );
});
