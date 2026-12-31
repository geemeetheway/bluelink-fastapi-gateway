import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { addPushSubscription, getPushKey, removePushSubscription } from "../api/insights";

type PushState = "loading" | "unsupported" | "blocked" | "off" | "on";

const supported =
  window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window;

function toBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const base64 = base64url.replaceAll("-", "+").replaceAll("_", "/");
  return Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
}

async function currentSubscription() {
  const registration = await navigator.serviceWorker.getRegistration();
  return (await registration?.pushManager.getSubscription()) ?? null;
}

/** Abonnement de cet appareil aux alertes. */
export function usePush() {
  const [state, setState] = useState<PushState>(supported ? "loading" : "unsupported");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!supported) return;
    currentSubscription().then(
      (subscription) => setState(subscription ? "on" : "off"),
      () => setState("off"),
    );
  }, []);

  async function run(action: () => Promise<PushState>) {
    setError(null);
    try {
      setState(await action());
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }

  const enable = () =>
    run(async () => {
      if ((await Notification.requestPermission()) !== "granted") return "blocked";
      const key = await getPushKey();
      await navigator.serviceWorker.register("/sw.js");
      const registration = await navigator.serviceWorker.ready;
      // Un ancien abonnement peut dater d'un autre serveur : on repart à neuf.
      await (await registration.pushManager.getSubscription())?.unsubscribe();
      const subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: toBytes(key),
      });
      await addPushSubscription(subscription.toJSON());
      return "on";
    });

  const disable = () =>
    run(async () => {
      const subscription = await currentSubscription();
      if (subscription) {
        await removePushSubscription(subscription.endpoint);
        await subscription.unsubscribe();
      }
      return "off";
    });

  return { state, error, enable, disable };
}
