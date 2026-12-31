package com.geemeetheway.bluelinkwidget;

import android.app.Activity;
import android.appwidget.AppWidgetManager;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;

/** Demande l'adresse et la clé, et les vérifie avant de les garder. */
public class SetupActivity extends Activity {
    private EditText url;
    private EditText key;
    private Button save;
    private TextView message;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        // Sans réponse de notre part, Android annule l'ajout du widget.
        setResult(RESULT_CANCELED, result());
        setContentView(R.layout.setup);
        url = (EditText) findViewById(R.id.url);
        key = (EditText) findViewById(R.id.key);
        save = (Button) findViewById(R.id.save);
        message = (TextView) findViewById(R.id.message);

        Store store = new Store(this);
        if (state == null) {
            url.setText(store.url());
            key.setText(store.key());
        }
        save.setOnClickListener(
                new View.OnClickListener() {
                    @Override
                    public void onClick(View view) {
                        check();
                    }
                });
    }

    private Intent result() {
        int id =
                getIntent()
                        .getIntExtra(
                                AppWidgetManager.EXTRA_APPWIDGET_ID,
                                AppWidgetManager.INVALID_APPWIDGET_ID);
        return new Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id);
    }

    private void check() {
        final String address;
        try {
            address = Server.cleanUrl(url.getText().toString());
        } catch (Server.Problem problem) {
            message.setText(problem.getMessage());
            return;
        }
        final String secret = key.getText().toString().trim();
        save.setEnabled(false);
        message.setText(R.string.setup_checking);
        new Thread(
                        new Runnable() {
                            @Override
                            public void run() {
                                try {
                                    finishWith(address, secret, Server.fetch(address, secret));
                                } catch (Server.Problem problem) {
                                    show(problem.getMessage());
                                }
                            }
                        })
                .start();
    }

    private void finishWith(String address, String secret, String json) {
        Store store = new Store(getApplicationContext());
        store.saveAccess(address, secret);
        store.saveReading(json);
        CarWidget.drawAll(getApplicationContext());
        RefreshJob.schedule(getApplicationContext());
        runOnUiThread(
                new Runnable() {
                    @Override
                    public void run() {
                        setResult(RESULT_OK, result());
                        finish();
                    }
                });
    }

    private void show(final String text) {
        runOnUiThread(
                new Runnable() {
                    @Override
                    public void run() {
                        save.setEnabled(true);
                        message.setText(text);
                    }
                });
    }
}
