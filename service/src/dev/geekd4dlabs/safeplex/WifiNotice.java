package dev.geekd4dlabs.safeplex;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;

/**
 * Shows one "SAFE PLEX needs Wi-Fi" message over Plex, then exits.
 *
 * <p>Runs in its own short-lived process, started by the guard script, so that
 * nothing here can stop or delay the Park Guard. It takes Plex's pid and hides
 * the message as soon as that process is gone, for example when the guard stops
 * Plex. A toast has no buttons and takes neither touches nor focus.
 */
public final class WifiNotice {
    static final String TAG = "SafePlexWifiNotice";
    static final String MESSAGE = "SAFE PLEX needs Wi-Fi.\n"
            + "Open NEMESIS Manager, tap WiFi\n"
            + "and join a network.";
    private static final float TEXT_SP = 28f;
    private static final long SHOW_MS = 4500L;
    private static final long CHECK_MS = 200L;
    private static final long GIVE_UP_MS = 15000L;

    private WifiNotice() {
    }

    public static void main(String[] args) {
        try {
            exitAfter(GIVE_UP_MS);
            show(new File("/proc/" + Integer.parseInt(args[0])));
        } catch (Throwable error) {
            Log.e(TAG, "cannot show the Wi-Fi message", error);
            Runtime.getRuntime().halt(1);
        }
    }

    private static void show(final File plex) throws Exception {
        Looper.prepareMainLooper();
        // The system context: a bare app_process has no application of its own.
        Class<?> activityThread = Class.forName("android.app.ActivityThread");
        Object thread = activityThread.getMethod("systemMain").invoke(null);
        Context context = (Context) activityThread.getMethod("getSystemContext").invoke(thread);

        if (!plex.exists()) {
            return;
        }
        final Toast toast = Toast.makeText(context, MESSAGE, Toast.LENGTH_LONG);
        toast.setGravity(Gravity.CENTER, 0, 0);
        // The default text is phone-sized, too small for a car screen.
        View text = toast.getView().findViewById(android.R.id.message);
        if (text instanceof TextView) {
            ((TextView) text).setTextSize(TEXT_SP);
        }
        toast.show();
        Log.i(TAG, "Wi-Fi message requested");

        final Handler handler = new Handler();
        handler.postDelayed(new Runnable() {
            private long shownMs;

            @Override
            public void run() {
                shownMs += CHECK_MS;
                if (shownMs >= SHOW_MS || !plex.exists()) {
                    toast.cancel();
                    // Android does not let a main looper quit; end the process.
                    Runtime.getRuntime().halt(0);
                }
                handler.postDelayed(this, CHECK_MS);
            }
        }, CHECK_MS);
        Looper.loop();
    }

    /** Ends this process even if a system service never answers. */
    private static void exitAfter(final long timeoutMs) {
        Thread watchdog = new Thread(new Runnable() {
            @Override
            public void run() {
                SafePlexGuard.sleep(timeoutMs);
                Runtime.getRuntime().halt(1);
            }
        }, "safe-plex-notice-watchdog");
        watchdog.setDaemon(true);
        watchdog.start();
    }
}
