import type { PlannedPreheat, VehicleConfig } from "./types";

/** Selon les réglages affichés : la réponse du serveur peut dater d'avant le bouton. */
export function isCancelled(item: PlannedPreheat, rule: VehicleConfig["agenda"]): boolean {
  return rule.cancelled.some((at) => Date.parse(at) === Date.parse(item.appointment_at));
}
