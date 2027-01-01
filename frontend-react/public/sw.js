// Reçoit les alertes même quand la page est fermée.
self.addEventListener("push", (event) => {
  const { title, body, url = "/" } = event.data.json();
  event.waitUntil(
    self.registration.showNotification(title, {
      body,
      icon: "/icon-192.png",
      lang: "fr-CA",
      data: { url },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = event.notification.data?.url ?? "/";
  event.waitUntil(
    self.clients.matchAll({ type: "window" }).then(async ([page]) => {
      if (!page) return self.clients.openWindow(url);
      // Sans écran précis, la page reste où elle était.
      if (url !== "/") await page.navigate(url).catch(() => undefined);
      return page.focus();
    }),
  );
});
