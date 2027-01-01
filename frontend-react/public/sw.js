// Reçoit les alertes même quand la page est fermée.
self.addEventListener("push", (event) => {
  event.waitUntil(show(event.data.json()));
});

function show({ title, body, url = "/", tag = "", actions = [], token = null }) {
  return self.registration.showNotification(title, {
    body,
    icon: "/icon-192.png",
    lang: "fr-CA",
    // Une alerte de même étiquette remplace la précédente, en sonnant de nouveau.
    tag,
    renotify: tag !== "",
    actions,
    data: { url, tag, token },
  });
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const { url = "/", tag = "", token } = event.notification.data ?? {};
  event.waitUntil(
    event.action && token ? answer(event.action, token, url, tag) : openPage(url),
  );
});

async function openPage(url) {
  const [page] = await self.clients.matchAll({ type: "window" });
  if (!page) return self.clients.openWindow(url);
  // Sans écran précis, la page reste où elle était.
  if (url !== "/") await page.navigate(url).catch(() => undefined);
  return page.focus();
}

/**
 * Bouton du rappel de stationnement. La clé d'accès n'est pas connue ici : le jeton
 * reçu avec l'alerte ne sert qu'à ce rappel, une seule fois.
 */
async function answer(action, token, url, tag) {
  try {
    const response = await fetch("/api/v1/parking/alert", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Parking-Token": token },
      body: JSON.stringify({ action }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail);
    await show({ ...result, url, tag });
  } catch {
    await show({
      title: "Le rappel n'a pas changé",
      body: "Touche ici pour le prolonger ou l'annuler dans l'application.",
      url,
      tag,
    });
  }
}
