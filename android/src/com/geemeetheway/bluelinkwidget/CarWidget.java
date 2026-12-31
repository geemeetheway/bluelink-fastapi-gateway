package com.geemeetheway.bluelinkwidget;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.view.View;
import android.widget.RemoteViews;
import java.util.TimeZone;
import org.json.JSONException;

public class CarWidget extends AppWidgetProvider {
    private static final String REFRESH = "com.geemeetheway.bluelinkwidget.REFRESH";

    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        drawAll(context);
        RefreshJob.schedule(context);
        RefreshJob.runNow(context);
    }

    @Override
    public void onDisabled(Context context) {
        RefreshJob.cancel(context);
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        if (REFRESH.equals(intent.getAction())) {
            draw(context, context.getString(R.string.updating));
            RefreshJob.runNow(context);
        } else {
            super.onReceive(context, intent);
        }
    }

    static void drawAll(Context context) {
        draw(context, null);
    }

    /** `note` remplace l'heure du relevé pendant une mise à jour. */
    private static void draw(Context context, String note) {
        Store store = new Store(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.car_widget);
        views.setOnClickPendingIntent(R.id.refresh, refreshIntent(context));
        views.setOnClickPendingIntent(R.id.root, openIntent(context, store.url()));

        Reading reading = lastReading(store);
        if (reading == null) {
            String problem = store.problem();
            views.setTextViewText(R.id.level, "—");
            views.setTextViewText(R.id.range, "");
            views.setViewVisibility(R.id.doors_row, View.GONE);
            if (note == null) note = problem != null ? problem : context.getString(R.string.setup);
            views.setTextViewText(R.id.note, note);
            views.setTextColor(R.id.note, context.getColor(R.color.muted));
        } else {
            boolean open = Boolean.FALSE.equals(reading.locked);
            views.setTextViewText(R.id.level, reading.levelText());
            views.setTextViewText(R.id.range, reading.rangeText());
            views.setViewVisibility(R.id.doors_row, View.VISIBLE);
            views.setTextViewText(R.id.doors, reading.doorsText());
            views.setTextColor(R.id.doors, context.getColor(open ? R.color.warn : R.color.text));
            views.setImageViewResource(
                    R.id.doors_icon, open ? R.drawable.unlocked : R.drawable.locked);
            showNote(context, views, store.problem(), reading, note);
        }
        AppWidgetManager.getInstance(context)
                .updateAppWidget(new ComponentName(context, CarWidget.class), views);
    }

    private static void showNote(
            Context context, RemoteViews views, String problem, Reading reading, String note) {
        String read = reading.readText(System.currentTimeMillis(), TimeZone.getDefault());
        if (note != null) problem = null;
        else note = problem == null ? read : problem + ". " + read;
        views.setTextViewText(R.id.note, note);
        views.setTextColor(
                R.id.note, context.getColor(problem == null ? R.color.muted : R.color.error));
    }

    private static Reading lastReading(Store store) {
        try {
            return store.json() == null ? null : Reading.parse(store.json());
        } catch (JSONException e) {
            return null;
        }
    }

    private static PendingIntent refreshIntent(Context context) {
        Intent intent = new Intent(context, CarWidget.class).setAction(REFRESH);
        return PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_IMMUTABLE);
    }

    private static PendingIntent openIntent(Context context, String url) {
        Intent intent =
                url == null
                        ? new Intent(context, SetupActivity.class)
                        : new Intent(Intent.ACTION_VIEW, Uri.parse(url));
        return PendingIntent.getActivity(
                context,
                0,
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }
}
