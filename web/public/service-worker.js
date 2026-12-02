const CACHE_NAME = 'personal-finance-shell-v2'
const APP_ROOT = new URL('./', self.registration.scope)
const INDEX_URL = new URL('index.html', APP_ROOT).href
const SHELL_URLS = [
  INDEX_URL,
  new URL('manifest.webmanifest', APP_ROOT).href,
  new URL('app-icon.svg', APP_ROOT).href,
  new URL('favicon.svg', APP_ROOT).href,
]

self.addEventListener('install', (event) => {
  event.waitUntil(
    fetch(INDEX_URL)
      .then(async (response) => {
        if (!response.ok) throw new Error('Unable to fetch the app shell for offline caching.')
        const html = await response.text()
        const assets = Array.from(
          html.matchAll(/(?:src|href)="([^"]+\.(?:js|css))"/g),
          (match) => new URL(match[1], APP_ROOT).href,
        )
        const cache = await caches.open(CACHE_NAME)
        await cache.addAll([...SHELL_URLS, ...assets])
        await cache.put(INDEX_URL, new Response(html, {
          headers: { 'Content-Type': 'text/html; charset=utf-8' },
        }))
      })
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys
        .filter((key) => key.startsWith('personal-finance-shell-') && key !== CACHE_NAME)
        .map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  const requestUrl = new URL(request.url)
  if (request.method !== 'GET' || requestUrl.origin !== self.location.origin) return

  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone()
            void caches.open(CACHE_NAME).then((cache) => cache.put(INDEX_URL, copy))
          }
          return response
        })
        .catch(async () => (await caches.match(INDEX_URL)) || Response.error()),
    )
    return
  }

  event.respondWith(
    caches.match(request).then((cached) => {
      const update = fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone()
          void caches.open(CACHE_NAME).then((cache) => cache.put(request, copy))
        }
        return response
      })
      return cached || update
    }),
  )
})
