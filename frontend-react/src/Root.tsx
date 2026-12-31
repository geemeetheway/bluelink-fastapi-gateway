import { lazy, Suspense, useSyncExternalStore } from "react";
import App from "./App";

const AdminApp = lazy(() => import("./admin/AdminApp"));

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

/** L'administration est une page à part : ni le même code, ni la même clé. */
export function Root() {
  const isAdmin = useSyncExternalStore(subscribe, () =>
    /^#admin\b/.test(window.location.hash),
  );
  if (!isAdmin) return <App />;
  return (
    <Suspense fallback={null}>
      <AdminApp />
    </Suspense>
  );
}
