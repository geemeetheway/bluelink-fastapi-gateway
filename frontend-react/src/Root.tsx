import { lazy, Suspense, useSyncExternalStore } from "react";
import { loadApiKey } from "./api/client";
import App from "./App";
import { loadFamilyKey } from "./family/api";

const AdminApp = lazy(() => import("./admin/AdminApp"));
const FamilyApp = lazy(() => import("./family/FamilyApp"));

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

function currentPage(): "admin" | "family" | "car" {
  const { hash } = window.location;
  if (/^#admin\b/.test(hash)) return "admin";
  if (/^#famille\b/.test(hash)) return "family";
  return "car";
}

// Sur l'appareil d'un proche, l'adresse seule suffit : il n'a pas l'autre clé.
if (!window.location.hash && !loadApiKey() && loadFamilyKey()) {
  window.history.replaceState(null, "", "#famille");
}

/** Trois pages à part : chacune son code et sa clé. */
export function Root() {
  const page = useSyncExternalStore(subscribe, currentPage);
  if (page === "car") return <App />;
  return (
    <Suspense fallback={null}>{page === "admin" ? <AdminApp /> : <FamilyApp />}</Suspense>
  );
}
