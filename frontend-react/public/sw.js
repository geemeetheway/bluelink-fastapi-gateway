// Reçoit les alertes même quand la page est fermée.
self.addEventListener("push", (event) => {
  const { title, body } = event.data.json();
  event.waitUntil(
    self.registration.showNotification(title, { body, icon: "/icon-192.png", lang: "fr-CA" }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: "window" }).then((pages) => {
      const page = pages[0];
      return page ? page.focus() : self.clients.openWindow("/");
    }),
  );
});
