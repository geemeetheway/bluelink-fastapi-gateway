package com.geemeetheway.bluelinkwidget;

import java.text.ParseException;
import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Locale;
import java.util.TimeZone;
import org.json.JSONException;
import org.json.JSONObject;

/** Dernier relevé reçu du serveur. Sans code Android : testé sur un ordinateur. */
final class Reading {
    private static final String UNKNOWN = "—";

    /** Nuls quand Hyundai n'a pas fourni la valeur. */
    final Integer level;
    final Integer rangeKm;
    final Boolean locked;
    final boolean charging;
    final long readAt;

    private Reading(JSONObject json) throws JSONException {
        level = json.isNull("battery_level") ? null : json.getInt("battery_level");
        rangeKm = json.isNull("range_km") ? null : (int) Math.round(json.getDouble("range_km"));
        locked = json.isNull("doors_locked") ? null : json.getBoolean("doors_locked");
        charging = json.optBoolean("is_charging", false);
        readAt = parseUtc(json.getString("read_at"));
    }

    static Reading parse(String json) throws JSONException {
        return new Reading(new JSONObject(json));
    }

    /** « 2026-12-31T13:12:00.123456Z » : la fraction de seconde est ignorée. */
    private static long parseUtc(String text) throws JSONException {
        if (text.length() < 20 || !(text.endsWith("Z") || text.endsWith("+00:00"))) {
            throw new JSONException("Heure inattendue");
        }
        SimpleDateFormat format = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.ROOT);
        format.setTimeZone(TimeZone.getTimeZone("UTC"));
        try {
            return format.parse(text.substring(0, 19)).getTime();
        } catch (ParseException e) {
            throw new JSONException("Heure inattendue");
        }
    }

    String levelText() {
        return level == null ? UNKNOWN : level + "\u00a0%";
    }

    String rangeText() {
        String range = rangeKm == null ? "" : rangeKm + "\u00a0km";
        return charging ? (range + " en recharge").trim() : range;
    }

    String doorsText() {
        if (locked == null) return "Portes : inconnu";
        return locked ? "Verrouillées" : "Déverrouillées";
    }

    /**
     * Une heure fixe plutôt que « il y a 5 minutes » : le widget n'est pas redessiné
     * chaque minute, et une durée deviendrait fausse.
     */
    String readText(long now, TimeZone zone) {
        return "Relevé " + when(readAt, now, zone);
    }

    static String when(long at, long now, TimeZone zone) {
        Calendar then = Calendar.getInstance(zone, Locale.CANADA_FRENCH);
        then.setTimeInMillis(at);
        String hour =
                String.format(
                        Locale.ROOT,
                        "à %d\u00a0h\u00a0%02d",
                        then.get(Calendar.HOUR_OF_DAY),
                        then.get(Calendar.MINUTE));
        Calendar day = Calendar.getInstance(zone, Locale.CANADA_FRENCH);
        day.setTimeInMillis(now);
        if (sameDay(then, day)) return hour;
        day.add(Calendar.DAY_OF_MONTH, -1);
        if (sameDay(then, day)) return "hier " + hour;
        SimpleDateFormat date = new SimpleDateFormat("d MMMM", Locale.CANADA_FRENCH);
        date.setTimeZone(zone);
        return "le " + date.format(then.getTime()) + " " + hour;
    }

    private static boolean sameDay(Calendar a, Calendar b) {
        return a.get(Calendar.YEAR) == b.get(Calendar.YEAR)
                && a.get(Calendar.DAY_OF_YEAR) == b.get(Calendar.DAY_OF_YEAR);
    }
}
