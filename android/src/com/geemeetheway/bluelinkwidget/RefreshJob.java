package com.geemeetheway.bluelinkwidget;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;

/** Demande le dernier relevé au serveur, toutes les 30 minutes ou au toucher. */
public class RefreshJob extends JobService {
    private static final int PERIODIC = 1;
    private static final int NOW = 2;
    private static final long PERIOD_MS = 30 * 60 * 1000L;

    static void schedule(Context context) {
        scheduler(context)
                .schedule(builder(context, PERIODIC).setPeriodic(PERIOD_MS).setPersisted(true).build());
    }

    static void runNow(Context context) {
        // Sans attendre le réseau : s'il manque, le widget doit le dire.
        scheduler(context).schedule(builder(context, NOW).setOverrideDeadline(0).build());
    }

    static void cancel(Context context) {
        scheduler(context).cancelAll();
    }

    private static JobInfo.Builder builder(Context context, int id) {
        return new JobInfo.Builder(id, new ComponentName(context, RefreshJob.class));
    }

    private static JobScheduler scheduler(Context context) {
        return (JobScheduler) context.getSystemService(Context.JOB_SCHEDULER_SERVICE);
    }

    @Override
    public boolean onStartJob(final JobParameters params) {
        new Thread(
                        new Runnable() {
                            @Override
                            public void run() {
                                refresh(getApplicationContext());
                                jobFinished(params, false);
                            }
                        })
                .start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return false;
    }

    private static void refresh(Context context) {
        Store store = new Store(context);
        if (store.url() != null && store.key() != null) {
            try {
                store.saveReading(Server.fetch(store.url(), store.key()));
            } catch (Server.Problem problem) {
                store.saveProblem(problem.getMessage());
            }
        }
        CarWidget.drawAll(context);
    }
}
