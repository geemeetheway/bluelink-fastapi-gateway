/** Affiché quand Hyundai n'a pas fourni la valeur. */
export const UNKNOWN = "—";

const number = new Intl.NumberFormat("fr-CA", { maximumFractionDigits: 0 });
const dateTime = new Intl.DateTimeFormat("fr-CA", { dateStyle: "long", timeStyle: "short" });
const relative = new Intl.RelativeTimeFormat("fr-CA", { numeric: "always" });

export function withUnit(value: number | null, unit: string): string {
  return value == null ? UNKNOWN : `${number.format(value)}\u00a0${unit}`;
}

export function duration(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} h ${String(minutes % 60).padStart(2, "0")}` : `${minutes} min`;
}

export function fullDate(iso: string): string {
  return dateTime.format(new Date(iso));
}

export function timeAgo(iso: string, now: number): string {
  const minutes = Math.floor((now - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "à l'instant";
  if (minutes < 60) return relative.format(-minutes, "minute");
  if (minutes < 48 * 60) return relative.format(-Math.floor(minutes / 60), "hour");
  return relative.format(-Math.floor(minutes / 1440), "day");
}
