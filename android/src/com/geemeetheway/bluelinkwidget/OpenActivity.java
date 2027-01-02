package com.geemeetheway.bluelinkwidget;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.Toast;

/**
 * Ouvre l'application d'un réseau de bornes, demandée par le planificateur de voyage :
 * widgetauto://ouvrir/tesla. Absente, sa page du Play Store s'ouvre à la place. Une page Web
 * ne peut ni savoir si une application est installée, ni l'ouvrir elle-même.
 */
public class OpenActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Uri asked = getIntent().getData();
        String wanted = Apps.packageFor(asked == null ? null : asked.getLastPathSegment());
        if (wanted != null) open(wanted);
        // Exigé tout de suite par le thème sans affichage
        finish();
    }

    private void open(String wanted) {
        Intent intent = getPackageManager().getLaunchIntentForPackage(wanted);
        if (intent == null) {
            intent = new Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=" + wanted));
        }
        try {
            startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (ActivityNotFoundException missing) {
            Toast.makeText(this, R.string.app_missing, Toast.LENGTH_LONG).show();
        }
    }
}
