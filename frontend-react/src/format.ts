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

/** Le navigateur écrit « 1 mars »; en français, c'est « 1er mars ». */
const firstDay = (text: string) => text.replace(/^1 /, "1er ");

export function fullDate(iso: string): string {
  return firstDay(dateTime.format(new Date(iso)));
}

const day = new Intl.DateTimeFormat("fr-CA", { dateStyle: "long" });

/** « 18 novembre 2024 », pour une date seule ou une date et heure */
export function longDate(iso: string): string {
  return firstDay(day.format(new Date(iso.length === 10 ? `${iso}T12:00` : iso)));
}

const dayMonth = new Intl.DateTimeFormat("fr-CA", { day: "numeric", month: "long" });

/** « 11-01 » devient « 1er novembre ». */
export function yearlyDate(monthDay: string): string {
  return firstDay(dayMonth.format(new Date(`2026-${monthDay}T12:00`)));
}

/** AAAA-MM-JJ, à l'heure de cet appareil */
export function localToday(): string {
  return new Date().toLocaleDateString("sv-SE");
}

export function timeAgo(iso: string, now: number): string {
  const minutes = Math.floor((now - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "à l'instant";
  if (minutes < 60) return relative.format(-minutes, "minute");
  if (minutes < 48 * 60) return relative.format(-Math.floor(minutes / 60), "hour");
  return relative.format(-Math.floor(minutes / 1440), "day");
}

export const money = new Intl.NumberFormat("fr-CA", { style: "currency", currency: "CAD" });
export const whole = new Intl.NumberFormat("fr-CA", { maximumFractionDigits: 0 });
export const oneDecimal = new Intl.NumberFormat("fr-CA", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
export const shortDay = new Intl.DateTimeFormat("fr-CA", { day: "numeric", month: "short" });

export const hour = new Intl.DateTimeFormat("fr-CA", { hour: "numeric", minute: "2-digit" });

const longDay = new Intl.DateTimeFormat("fr-CA", {
  weekday: "long",
  day: "numeric",
  month: "long",
});

function capitalize(text: string): string {
  return text[0].toUpperCase() + text.slice(1);
}

/** « Mercredi 30 décembre » */
export function dayName(iso: string): string {
  return capitalize(longDay.format(new Date(iso)));
}

const monthYear = new Intl.DateTimeFormat("fr-CA", { month: "long", year: "numeric" });

/** « 2026-12 » devient « Décembre 2026 ». */
export function monthName(month: string): string {
  return capitalize(monthYear.format(new Date(`${month}-15T12:00`)));
}

/** « 17 h 05 », sans coupure en fin de ligne */
const clock = (date: Date) => hour.format(date).replace(/ /g, "\u00a0");

/** Nul si c'est aujourd'hui; sinon « hier », « demain » ou « le 3 janvier » */
function otherDay(date: Date, now: number): string | null {
  const nearby = (days: number) => {
    const other = new Date(now);
    other.setDate(other.getDate() + days);
    return date.toDateString() === other.toDateString();
  };
  if (nearby(0)) return null;
  if (nearby(1)) return "demain";
  if (nearby(-1)) return "hier";
  return `le ${firstDay(dayMonth.format(date))}`;
}

/** « à 15 h 30 », « demain à 1 h 00 », « hier à 22 h 10 » ou « le 3 janvier à 9 h 00 » */
export function when(iso: string, now: number, today = "à "): string {
  const date = new Date(iso);
  const day = otherDay(date, now);
  return day ? `${day} à ${clock(date)}` : today + clock(date);
}

/** « jusqu'à 6 h 00 », « jusqu'à minuit », « jusqu'à demain 6 h 00 » ou « jusqu'au 3 janvier à 6 h 00 » */
export function until(iso: string, now: number): string {
  const date = new Date(iso);
  const day = otherDay(date, now);
  const time = clock(date);
  if (day === "demain" && date.getHours() + date.getMinutes() === 0) return "jusqu'à minuit";
  if (day?.startsWith("le ")) return `jusqu'au ${day.slice(3)} à ${time}`;
  return `jusqu'à ${day ? `${day} ` : ""}${time}`;
}
