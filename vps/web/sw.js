'use strict'
// Service worker de Anyone: solo avisos (Web Push). No guarda nada en caché: sin conexión no hay juego.

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()))

self.addEventListener('push', (e) => {
  let d = {}
  try { d = e.data.json() } catch { d = { titulo: 'Anyone?', texto: e.data ? e.data.text() : '' } }
  const opciones = {
    body: d.n > 1 ? `${d.texto}  (+${d.n - 1})` : d.texto,
    icon: 'static/icono-192.png',
    badge: 'static/aviso.png',
    tag: 'partida-' + (d.partida ?? 0),
    renotify: true,
    data: { url: d.url || '#/' },
  }
  e.waitUntil(self.registration.showNotification(d.titulo || 'Anyone?', opciones))
})

self.addEventListener('notificationclick', (e) => {
  e.notification.close()
  const destino = new URL(e.notification.data?.url || '#/', self.registration.scope).href
  e.waitUntil((async () => {
    const ventanas = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    for (const v of ventanas) {
      if (v.url.startsWith(self.registration.scope)) {
        await v.focus()
        return v.navigate(destino).catch(() => v.postMessage({ ir: destino }))
      }
    }
    return self.clients.openWindow(destino)
  })())
})
