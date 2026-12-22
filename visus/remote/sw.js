// Only cache the public UI. Never intercept API traffic or replay offline actions.
const cacheName = 'visus-remote-11';
const assets = ['/', '/app.js', '/photo.js', '/screen.js', '/style.css', '/manifest.webmanifest', '/icon.svg',
                '/icon-192.png', '/icon-512.png'];
self.addEventListener('install', event => {
  event.waitUntil(caches.open(cacheName).then(cache => cache.addAll(assets)));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith('visus-remote-') && key !== cacheName)
    .map(key => caches.delete(key)))));
});
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin ||
      url.search || !assets.includes(url.pathname)) return;
  event.respondWith(fetch(request).catch(async () => {
    const cache = await caches.open(cacheName);
    return await cache.match(url.pathname) || Response.error();
  }));
});
