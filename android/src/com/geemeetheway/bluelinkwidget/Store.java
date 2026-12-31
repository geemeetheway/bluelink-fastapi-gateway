package com.geemeetheway.bluelinkwidget;

import android.content.Context;
import android.content.SharedPreferences;

/** Adresse, clé et dernière réponse, dans l'espace privé de l'application. */
final class Store {
    private final SharedPreferences values;

    Store(Context context) {
        values = context.getSharedPreferences("widget", Context.MODE_PRIVATE);
    }

    String url() {
        return values.getString("url", null);
    }

    String key() {
        return values.getString("key", null);
    }

    /** Dernière bonne réponse, gardée même si le serveur ne répond plus. */
    String json() {
        return values.getString("json", null);
    }

    String problem() {
        return values.getString("problem", null);
    }

    void saveAccess(String url, String key) {
        values.edit().putString("url", url).putString("key", key).apply();
    }

    void saveReading(String json) {
        values.edit().putString("json", json).remove("problem").apply();
    }

    void saveProblem(String message) {
        values.edit().putString("problem", message).apply();
    }
}
