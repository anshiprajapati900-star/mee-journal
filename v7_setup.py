# Mee v2 setup: native Android alarm (poori screen), writes Java files, fixes manifest, makes sounds
import os, math, wave, struct

J = 'android/app/src/main/java/com/mee/journal'
os.makedirs(J, exist_ok=True)
FILES = {}
FILES['AlarmStore.java'] = r'''package com.mee.journal;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.Calendar;

public class AlarmStore {
    public static final int TEST_ID = 999999;
    static final String PREFS = "mee_alarms";

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    public static JSONArray loadAll(Context c) {
        try {
            return new JSONArray(prefs(c).getString("list", "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    public static void saveAll(Context c, JSONArray a) {
        prefs(c).edit().putString("list", a.toString()).apply();
    }

    public static void saveTest(Context c, JSONObject o) {
        prefs(c).edit().putString("test", o.toString()).apply();
    }

    public static JSONObject getConfig(Context c, int id) {
        try {
            if (id == TEST_ID) {
                return new JSONObject(prefs(c).getString("test", "{}"));
            }
            JSONArray a = loadAll(c);
            for (int i = 0; i < a.length(); i++) {
                JSONObject o = a.getJSONObject(i);
                if (o.optInt("id") == id) return o;
            }
        } catch (Exception e) {
        }
        return null;
    }

    static PendingIntent opIntent(Context c, int id, boolean snooze) {
        Intent i = new Intent(c, AlarmReceiver.class);
        i.setAction(snooze ? "com.mee.journal.SNOOZE_FIRE" : "com.mee.journal.FIRE");
        i.putExtra("id", id);
        int req = snooze ? 500000 + id : id;
        return PendingIntent.getBroadcast(c, req, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static PendingIntent showIntent(Context c) {
        Intent i = new Intent(c, MainActivity.class);
        return PendingIntent.getActivity(c, 0, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    public static void setAt(Context c, int id, long when, boolean snooze) {
        AlarmManager am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
        am.setAlarmClock(new AlarmManager.AlarmClockInfo(when, showIntent(c)), opIntent(c, id, snooze));
    }

    public static void cancel(Context c, int id, boolean snooze) {
        AlarmManager am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
        am.cancel(opIntent(c, id, snooze));
    }

    static boolean dayAllowed(JSONArray days, int dow) {
        if (days == null || days.length() == 0) return true;
        for (int i = 0; i < days.length(); i++) {
            if (days.optInt(i) == dow) return true;
        }
        return false;
    }

    public static long nextTrigger(int hour, int minute, JSONArray days) {
        for (int add = 0; add < 9; add++) {
            Calendar cal = Calendar.getInstance();
            cal.add(Calendar.DAY_OF_YEAR, add);
            cal.set(Calendar.HOUR_OF_DAY, hour);
            cal.set(Calendar.MINUTE, minute);
            cal.set(Calendar.SECOND, 0);
            cal.set(Calendar.MILLISECOND, 0);
            if (cal.getTimeInMillis() <= System.currentTimeMillis() + 1000) continue;
            if (dayAllowed(days, cal.get(Calendar.DAY_OF_WEEK))) return cal.getTimeInMillis();
        }
        Calendar fb = Calendar.getInstance();
        fb.add(Calendar.DAY_OF_YEAR, 1);
        fb.set(Calendar.HOUR_OF_DAY, hour);
        fb.set(Calendar.MINUTE, minute);
        fb.set(Calendar.SECOND, 0);
        fb.set(Calendar.MILLISECOND, 0);
        return fb.getTimeInMillis();
    }

    public static void scheduleAll(Context c) {
        SharedPreferences p = prefs(c);
        try {
            JSONArray old = new JSONArray(p.getString("scheduled", "[]"));
            for (int i = 0; i < old.length(); i++) {
                cancel(c, old.getInt(i), false);
            }
        } catch (Exception e) {
        }
        JSONArray ids = new JSONArray();
        JSONArray a = loadAll(c);
        for (int i = 0; i < a.length(); i++) {
            JSONObject o = a.optJSONObject(i);
            if (o == null || !o.optBoolean("on", true)) continue;
            int id = o.optInt("id");
            try {
                setAt(c, id, nextTrigger(o.optInt("hour"), o.optInt("minute"), o.optJSONArray("days")), false);
                ids.put(id);
            } catch (SecurityException e) {
            }
        }
        p.edit().putString("scheduled", ids.toString()).apply();
    }
}
'''

FILES['AlarmReceiver.java'] = r'''package com.mee.journal;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

public class AlarmReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        int id = intent.getIntExtra("id", -1);
        if (id < 0) return;
        Intent s = new Intent(context, AlarmService.class);
        s.setAction(AlarmService.ACTION_RING);
        s.putExtra("id", id);
        if (Build.VERSION.SDK_INT >= 26) {
            context.startForegroundService(s);
        } else {
            context.startService(s);
        }
        boolean snoozeFire = "com.mee.journal.SNOOZE_FIRE".equals(intent.getAction());
        if (id != AlarmStore.TEST_ID && !snoozeFire) {
            AlarmStore.scheduleAll(context);
        }
    }
}
'''

FILES['BootReceiver.java'] = r'''package com.mee.journal;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        AlarmStore.scheduleAll(context);
    }
}
'''

FILES['AlarmSound.java'] = r'''package com.mee.journal;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.PowerManager;
import java.io.File;

public class AlarmSound {
    public static MediaPlayer make(Context c, String sound, boolean loop) {
        Uri uri = null;
        if (sound != null && sound.startsWith("file:")) {
            File f = new File(c.getFilesDir(), sound.substring(5));
            if (f.exists()) uri = Uri.fromFile(f);
        }
        if (uri == null) {
            String name = (sound == null || sound.isEmpty() || sound.startsWith("file:")) ? "alarm_bell" : sound;
            int res = c.getResources().getIdentifier(name, "raw", c.getPackageName());
            if (res == 0) res = c.getResources().getIdentifier("alarm_bell", "raw", c.getPackageName());
            if (res != 0) uri = Uri.parse("android.resource://" + c.getPackageName() + "/" + res);
        }
        MediaPlayer p = tryPrepare(c, uri, loop);
        if (p == null) {
            p = tryPrepare(c, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM), loop);
        }
        return p;
    }

    private static MediaPlayer tryPrepare(Context c, Uri uri, boolean loop) {
        if (uri == null) return null;
        try {
            MediaPlayer p = new MediaPlayer();
            p.setAudioAttributes(new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ALARM)
                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                    .build());
            p.setDataSource(c, uri);
            p.setLooping(loop);
            p.setWakeMode(c, PowerManager.PARTIAL_WAKE_LOCK);
            p.prepare();
            return p;
        } catch (Exception e) {
            return null;
        }
    }
}
'''

FILES['AlarmService.java'] = r'''package com.mee.journal;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.MediaPlayer;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import androidx.core.app.NotificationCompat;
import org.json.JSONObject;

public class AlarmService extends Service {
    public static final String ACTION_RING = "com.mee.journal.RING";
    public static final String ACTION_STOP = "com.mee.journal.STOP";
    public static final String ACTION_SNOOZE = "com.mee.journal.SNOOZE";
    static final String CHANNEL = "mee_alarm_ring";
    static final int NOTIF_ID = 4242;

    private MediaPlayer player;
    private Vibrator vibrator;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private Runnable autoStop;
    private Runnable rampRunnable;
    private int currentId = -1;
    private int snoozeMin = 10;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent != null ? intent.getAction() : null;
        int id = intent != null ? intent.getIntExtra("id", -1) : -1;
        if (ACTION_STOP.equals(action)) {
            stopRinging();
            return START_NOT_STICKY;
        }
        if (ACTION_SNOOZE.equals(action)) {
            snooze(id);
            return START_NOT_STICKY;
        }
        if (id < 0) {
            stopSelf();
            return START_NOT_STICKY;
        }
        startRinging(id);
        return START_NOT_STICKY;
    }

    private void startRinging(int id) {
        stopPlayback();
        currentId = id;
        JSONObject cfg = AlarmStore.getConfig(this, id);
        String title = cfg != null ? cfg.optString("title", "Alarm") : "Alarm";
        String body = cfg != null ? cfg.optString("body", "") : "";
        int durSec = cfg != null ? cfg.optInt("durationSec", 300) : 300;
        snoozeMin = cfg != null ? cfg.optInt("snoozeMin", 10) : 10;
        String sound = cfg != null ? cfg.optString("sound", "alarm_bell") : "alarm_bell";
        int vol = cfg != null ? cfg.optInt("volume", 70) : 70;
        int ramp = cfg != null ? cfg.optInt("rampSec", 0) : 0;

        createChannel();
        Notification n = buildNotification(id, title, body);
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
        } else {
            startForeground(NOTIF_ID, n);
        }

        player = AlarmSound.make(this, sound, true);
        if (player != null) {
            float target = Math.max(0.05f, Math.min(1f, vol / 100f));
            if (ramp > 0) {
                startRamp(target, ramp);
            } else {
                player.setVolume(target, target);
            }
            player.start();
        }
        startVibration();
        if (durSec > 0) {
            autoStop = new Runnable() {
                @Override
                public void run() {
                    stopRinging();
                }
            };
            handler.postDelayed(autoStop, durSec * 1000L);
        }
    }

    private void startRamp(final float target, final int rampSec) {
        final long startMs = System.currentTimeMillis();
        if (player != null) {
            player.setVolume(0.02f, 0.02f);
        }
        rampRunnable = new Runnable() {
            @Override
            public void run() {
                if (player == null) return;
                float frac = (System.currentTimeMillis() - startMs) / (rampSec * 1000f);
                try {
                    if (frac >= 1f) {
                        player.setVolume(target, target);
                        rampRunnable = null;
                        return;
                    }
                    float v = Math.max(0.02f, target * frac);
                    player.setVolume(v, v);
                } catch (Exception e) {
                }
                handler.postDelayed(this, 400);
            }
        };
        handler.postDelayed(rampRunnable, 400);
    }

    private Notification buildNotification(int id, String title, String body) {
        Intent full = new Intent(this, AlarmActivity.class);
        full.putExtra("id", id);
        full.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent fullPi = PendingIntent.getActivity(this, 1, full,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        NotificationCompat.Builder b = new NotificationCompat.Builder(this, CHANNEL)
                .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
                .setContentTitle("\u23F0 " + title)
                .setContentText(body.length() == 0 ? "Mee alarm" : body)
                .setPriority(NotificationCompat.PRIORITY_MAX)
                .setCategory(NotificationCompat.CATEGORY_ALARM)
                .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
                .setOngoing(true)
                .setAutoCancel(false)
                .setFullScreenIntent(fullPi, true)
                .setContentIntent(fullPi)
                .addAction(0, "Done", servicePi(2, ACTION_STOP, id));
        if (snoozeMin > 0) {
            b.addAction(0, "Snooze " + snoozeMin + " min", servicePi(3, ACTION_SNOOZE, id));
        }
        return b.build();
    }

    private PendingIntent servicePi(int req, String action, int id) {
        Intent i = new Intent(this, AlarmService.class);
        i.setAction(action);
        i.putExtra("id", id);
        return PendingIntent.getService(this, req, i,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            NotificationChannel ch = new NotificationChannel(CHANNEL, "Mee alarm", NotificationManager.IMPORTANCE_HIGH);
            ch.setSound(null, null);
            ch.enableVibration(false);
            ch.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
            nm.createNotificationChannel(ch);
        }
    }

    private void startVibration() {
        try {
            vibrator = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            if (vibrator != null && vibrator.hasVibrator()) {
                long[] pat = new long[]{0, 700, 500};
                if (Build.VERSION.SDK_INT >= 26) {
                    vibrator.vibrate(VibrationEffect.createWaveform(pat, 0));
                } else {
                    vibrator.vibrate(pat, 0);
                }
            }
        } catch (Exception e) {
        }
    }

    private void stopPlayback() {
        if (rampRunnable != null) {
            handler.removeCallbacks(rampRunnable);
            rampRunnable = null;
        }
        if (autoStop != null) {
            handler.removeCallbacks(autoStop);
            autoStop = null;
        }
        if (player != null) {
            try {
                player.stop();
            } catch (Exception e) {
            }
            try {
                player.release();
            } catch (Exception e) {
            }
            player = null;
        }
        if (vibrator != null) {
            try {
                vibrator.cancel();
            } catch (Exception e) {
            }
            vibrator = null;
        }
    }

    private void stopRinging() {
        stopPlayback();
        AlarmActivity.closeIfOpen();
        stopForeground(true);
        stopSelf();
    }

    private void snooze(int id) {
        int useId = id >= 0 ? id : currentId;
        JSONObject cfg = useId >= 0 ? AlarmStore.getConfig(this, useId) : null;
        int mins = cfg != null ? cfg.optInt("snoozeMin", 10) : snoozeMin;
        if (useId >= 0 && mins > 0) {
            AlarmStore.setAt(this, useId, System.currentTimeMillis() + mins * 60000L, true);
        }
        stopRinging();
    }

    @Override
    public void onDestroy() {
        stopPlayback();
        super.onDestroy();
    }
}
'''

FILES['AlarmActivity.java'] = r'''package com.mee.journal;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONObject;
import java.io.File;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

public class AlarmActivity extends Activity {
    static AlarmActivity current;

    static void closeIfOpen() {
        AlarmActivity a = current;
        current = null;
        if (a != null) {
            a.finish();
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        current = this;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED
                | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
                | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
                | WindowManager.LayoutParams.FLAG_DISMISS_KEYGUARD);

        final int id = getIntent().getIntExtra("id", -1);
        JSONObject cfg = AlarmStore.getConfig(this, id);
        String title = cfg != null ? cfg.optString("title", "Alarm") : "Alarm";
        String body = cfg != null ? cfg.optString("body", "") : "";
        int snoozeMin = cfg != null ? cfg.optInt("snoozeMin", 10) : 10;

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER);
        int pad = dp(24);
        root.setPadding(pad, pad, pad, pad);

        root.addView(text("\u23F0 Alarm", 18, 0xFFF3D6D6, false));
        root.addView(text(new SimpleDateFormat("hh:mm a", Locale.getDefault()).format(new Date()), 72, 0xFFFFF1EE, true));
        root.addView(text("Time to do this:", 16, 0xFFF3D6D6, false));
        root.addView(text(title, 32, 0xFFFFFFFF, true));
        if (body.length() > 0) {
            root.addView(text(body, 18, 0xFFF3D6D6, false));
        }

        File pf = new File(getFilesDir(), "alarm_photo_" + id + ".jpg");
        if (pf.exists()) {
            Bitmap bmp = BitmapFactory.decodeFile(pf.getAbsolutePath());
            if (bmp != null) {
                ImageView iv = new ImageView(this);
                iv.setImageBitmap(bmp);
                iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(220), dp(220));
                lp.topMargin = dp(16);
                root.addView(iv, lp);
            }
        }

        Button done = button("Done", true);
        done.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                sendToService(AlarmService.ACTION_STOP, id);
                finish();
            }
        });
        LinearLayout.LayoutParams bp = new LinearLayout.LayoutParams(dp(260), LinearLayout.LayoutParams.WRAP_CONTENT);
        bp.topMargin = dp(24);
        root.addView(done, bp);

        if (snoozeMin > 0) {
            Button sn = button("Snooze " + snoozeMin + " min", false);
            sn.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    sendToService(AlarmService.ACTION_SNOOZE, id);
                    finish();
                }
            });
            LinearLayout.LayoutParams sp = new LinearLayout.LayoutParams(dp(260), LinearLayout.LayoutParams.WRAP_CONTENT);
            sp.topMargin = dp(12);
            root.addView(sn, sp);
        }

        ScrollView sv = new ScrollView(this);
        sv.setFillViewport(true);
        sv.setBackgroundColor(0xFF5A3A3D);
        sv.addView(root, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        setContentView(sv);
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density + 0.5f);
    }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setGravity(Gravity.CENTER);
        if (bold) {
            t.setTypeface(Typeface.DEFAULT_BOLD);
        }
        t.setPadding(0, dp(6), 0, dp(6));
        return t;
    }

    private Button button(String s, boolean primary) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(18);
        b.setAllCaps(false);
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(28));
        if (primary) {
            g.setColor(0xFFDB8C9A);
            b.setTextColor(0xFF4A2A2E);
        } else {
            g.setColor(0x00000000);
            g.setStroke(dp(2), 0x88FFFFFF);
            b.setTextColor(0xFFFFF1EE);
        }
        b.setBackground(g);
        b.setPadding(dp(16), dp(14), dp(16), dp(14));
        return b;
    }

    private void sendToService(String action, int id) {
        Intent s = new Intent(this, AlarmService.class);
        s.setAction(action);
        s.putExtra("id", id);
        startService(s);
    }

    @Override
    protected void onDestroy() {
        if (current == this) {
            current = null;
        }
        super.onDestroy();
    }
}
'''

FILES['MainActivity.java'] = r'''package com.mee.journal;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(MeeAlarmPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
'''

FILES['MeeAlarmPlugin.java'] = r'''package com.mee.journal;

import android.app.Activity;
import android.app.AlarmManager;
import android.app.AppOpsManager;
import android.app.PendingIntent;
import android.app.NotificationManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.Drawable;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.util.Base64;
import androidx.activity.result.ActivityResult;
import androidx.core.app.NotificationManagerCompat;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;

@CapacitorPlugin(name = "MeeAlarm")
public class MeeAlarmPlugin extends Plugin {

    private MediaPlayer previewPlayer;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable previewStopper = new Runnable() {
        @Override
        public void run() {
            stopPreview();
        }
    };

    private void writePhoto(File f, String data) throws Exception {
        int comma = data.indexOf(',');
        String b64 = comma >= 0 ? data.substring(comma + 1) : data;
        byte[] bytes = Base64.decode(b64, Base64.DEFAULT);
        FileOutputStream fo = new FileOutputStream(f);
        fo.write(bytes);
        fo.close();
    }

    @PluginMethod
    public void sync(PluginCall call) {
        try {
            Context c = getContext();
            JSArray arr = call.getArray("alarms");
            JSONArray clean = new JSONArray();
            if (arr != null) {
                for (int i = 0; i < arr.length(); i++) {
                    JSONObject o = arr.getJSONObject(i);
                    int id = o.optInt("id");
                    File pf = new File(c.getFilesDir(), "alarm_photo_" + id + ".jpg");
                    String photo = o.optString("photo", "");
                    if (photo.length() > 0) {
                        writePhoto(pf, photo);
                    } else if (pf.exists()) {
                        pf.delete();
                    }
                    o.remove("photo");
                    clean.put(o);
                }
            }
            AlarmStore.saveAll(c, clean);
            AlarmStore.scheduleAll(c);
            call.resolve();
        } catch (Exception e) {
            call.reject("sync: " + e.getMessage());
        }
    }

    @PluginMethod
    public void test(PluginCall call) {
        try {
            Context c = getContext();
            Integer secObj = call.getInt("seconds", 10);
            int sec = secObj == null ? 10 : secObj;
            JSObject cfg = call.getObject("alarm");
            if (cfg == null) {
                cfg = new JSObject();
            }
            File pf = new File(c.getFilesDir(), "alarm_photo_" + AlarmStore.TEST_ID + ".jpg");
            String photo = cfg.optString("photo", "");
            if (photo.length() > 0) {
                writePhoto(pf, photo);
            } else if (pf.exists()) {
                pf.delete();
            }
            cfg.remove("photo");
            AlarmStore.saveTest(c, cfg);
            AlarmStore.setAt(c, AlarmStore.TEST_ID, System.currentTimeMillis() + sec * 1000L, false);
            call.resolve();
        } catch (Exception e) {
            call.reject("test: " + e.getMessage());
        }
    }

    @PluginMethod
    public void stop(PluginCall call) {
        Context c = getContext();
        Intent s = new Intent(c, AlarmService.class);
        s.setAction(AlarmService.ACTION_STOP);
        c.startService(s);
        call.resolve();
    }

    @PluginMethod
    public void status(PluginCall call) {
        Context c = getContext();
        JSObject r = new JSObject();
        boolean full = true;
        if (Build.VERSION.SDK_INT >= 34) {
            try {
                NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
                full = (Boolean) NotificationManager.class.getMethod("canUseFullScreenIntent").invoke(nm);
            } catch (Exception e) {
                full = true;
            }
        }
        r.put("fullScreen", full);
        r.put("notifications", NotificationManagerCompat.from(c).areNotificationsEnabled());
        PowerManager pm = (PowerManager) c.getSystemService(Context.POWER_SERVICE);
        r.put("battery", pm != null && pm.isIgnoringBatteryOptimizations(c.getPackageName()));
        boolean exact = true;
        if (Build.VERSION.SDK_INT >= 31) {
            AlarmManager am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
            exact = am.canScheduleExactAlarms();
        }
        r.put("exact", exact);
        AudioManager am2 = (AudioManager) c.getSystemService(Context.AUDIO_SERVICE);
        int mx = am2.getStreamMaxVolume(AudioManager.STREAM_ALARM);
        r.put("alarmVolume", mx > 0 ? Math.round(100f * am2.getStreamVolume(AudioManager.STREAM_ALARM) / mx) : 0);
        call.resolve(r);
    }

    private void openSettingsIntent(Intent i, Intent fallback) {
        Context c = getContext();
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            c.startActivity(i);
        } catch (Exception e) {
            fallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            try {
                c.startActivity(fallback);
            } catch (Exception e2) {
            }
        }
    }

    private Intent appDetails() {
        return new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.parse("package:" + getContext().getPackageName()));
    }

    @PluginMethod
    public void openFullScreenSettings(PluginCall call) {
        Intent i;
        if (Build.VERSION.SDK_INT >= 34) {
            i = new Intent("android.settings.MANAGE_APP_USE_FULL_SCREEN_INTENT",
                    Uri.parse("package:" + getContext().getPackageName()));
        } else {
            i = appDetails();
        }
        openSettingsIntent(i, appDetails());
        call.resolve();
    }

    @PluginMethod
    public void openExactSettings(PluginCall call) {
        Intent i;
        if (Build.VERSION.SDK_INT >= 31) {
            i = new Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,
                    Uri.parse("package:" + getContext().getPackageName()));
        } else {
            i = appDetails();
        }
        openSettingsIntent(i, appDetails());
        call.resolve();
    }

    @PluginMethod
    public void setAlarmVolume(PluginCall call) {
        try {
            Integer pct = call.getInt("percent", 70);
            int p = pct == null ? 70 : pct;
            AudioManager am = (AudioManager) getContext().getSystemService(Context.AUDIO_SERVICE);
            int max = am.getStreamMaxVolume(AudioManager.STREAM_ALARM);
            int idx = Math.round(max * p / 100f);
            if (idx < 1) idx = 1;
            am.setStreamVolume(AudioManager.STREAM_ALARM, idx, 0);
            call.resolve();
        } catch (Exception e) {
            call.reject("volume: " + e.getMessage());
        }
    }

    @PluginMethod
    public void openSoundSettings(PluginCall call) {
        openSettingsIntent(new Intent(Settings.ACTION_SOUND_SETTINGS), appDetails());
        call.resolve();
    }

    private boolean hasUsageAccess(Context c) {
        AppOpsManager ops = (AppOpsManager) c.getSystemService(Context.APP_OPS_SERVICE);
        int mode = ops.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, android.os.Process.myUid(), c.getPackageName());
        return mode == AppOpsManager.MODE_ALLOWED;
    }

    private boolean hasOverlay(Context c) {
        return Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(c);
    }

    private PendingIntent meEndIntent(Context c) {
        Intent i = new Intent(c, MeTimeReceiver.class);
        i.setAction("com.mee.journal.ME_END");
        return PendingIntent.getBroadcast(c, 77, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    @PluginMethod
    public void focusState(PluginCall call) {
        Context c = getContext();
        DndHelper.refresh(c);
        SharedPreferences p = AlarmStore.prefs(c);
        JSObject r = new JSObject();
        r.put("dndAccess", DndHelper.hasAccess(c));
        r.put("usageAccess", hasUsageAccess(c));
        r.put("overlayAccess", hasOverlay(c));
        r.put("meActive", p.getBoolean("me_active", false));
        r.put("meEndsAt", p.getLong("me_ends", 0));
        r.put("focusActive", p.getBoolean("focus_active", false));
        r.put("focusEndsAt", p.getLong("focus_ends", 0));
        call.resolve(r);
    }

    @PluginMethod
    public void startMeTime(PluginCall call) {
        Context c = getContext();
        if (!DndHelper.hasAccess(c)) {
            call.reject("need_dnd_access");
            return;
        }
        Integer mObj = call.getInt("minutes", 30);
        int minutes = mObj == null ? 30 : mObj;
        long ends = minutes > 0 ? System.currentTimeMillis() + minutes * 60000L : 0;
        AlarmStore.prefs(c).edit().putBoolean("me_active", true).putLong("me_ends", ends).apply();
        AlarmManager am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
        PendingIntent pi = meEndIntent(c);
        am.cancel(pi);
        if (ends > 0) {
            try {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, ends, pi);
            } catch (SecurityException e) {
                am.set(AlarmManager.RTC_WAKEUP, ends, pi);
            }
        }
        DndHelper.refresh(c);
        call.resolve();
    }

    @PluginMethod
    public void stopMeTime(PluginCall call) {
        Context c = getContext();
        AlarmManager am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
        am.cancel(meEndIntent(c));
        AlarmStore.prefs(c).edit().putBoolean("me_active", false).apply();
        DndHelper.refresh(c);
        call.resolve();
    }

    @PluginMethod
    public void startFocus(PluginCall call) {
        Context c = getContext();
        if (!hasUsageAccess(c) || !hasOverlay(c)) {
            call.reject("need_focus_access");
            return;
        }
        Integer mObj = call.getInt("minutes", 60);
        int minutes = mObj == null ? 60 : mObj;
        JSArray apps = call.getArray("apps");
        Boolean silenceObj = call.getBoolean("silence", true);
        boolean silence = silenceObj == null || silenceObj.booleanValue();
        long ends = minutes > 0 ? System.currentTimeMillis() + minutes * 60000L : 0;
        AlarmStore.prefs(c).edit()
                .putBoolean("focus_active", true)
                .putLong("focus_ends", ends)
                .putString("focus_apps", apps == null ? "[]" : apps.toString())
                .putBoolean("focus_dnd", silence && DndHelper.hasAccess(c))
                .apply();
        DndHelper.refresh(c);
        Intent s = new Intent(c, FocusService.class);
        if (Build.VERSION.SDK_INT >= 26) {
            c.startForegroundService(s);
        } else {
            c.startService(s);
        }
        call.resolve();
    }

    @PluginMethod
    public void stopFocus(PluginCall call) {
        Context c = getContext();
        AlarmStore.prefs(c).edit().putBoolean("focus_active", false).apply();
        DndHelper.refresh(c);
        Intent s = new Intent(c, FocusService.class);
        s.setAction(FocusService.ACTION_STOP);
        c.startService(s);
        call.resolve();
    }

    private String iconB64(Drawable d) {
        try {
            int sz = 64;
            Bitmap b = Bitmap.createBitmap(sz, sz, Bitmap.Config.ARGB_8888);
            Canvas cv = new Canvas(b);
            d.setBounds(0, 0, sz, sz);
            d.draw(cv);
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            b.compress(Bitmap.CompressFormat.PNG, 90, bo);
            return "data:image/png;base64," + Base64.encodeToString(bo.toByteArray(), Base64.NO_WRAP);
        } catch (Exception e) {
            return "";
        }
    }

    @PluginMethod
    public void getApps(PluginCall call) {
        try {
            Context c = getContext();
            PackageManager pm = c.getPackageManager();
            Intent main = new Intent(Intent.ACTION_MAIN, null);
            main.addCategory(Intent.CATEGORY_LAUNCHER);
            List<ResolveInfo> list = pm.queryIntentActivities(main, 0);
            HashSet<String> seen = new HashSet<String>();
            List<JSObject> out = new ArrayList<JSObject>();
            for (ResolveInfo ri : list) {
                String pkg = ri.activityInfo.packageName;
                if (pkg.equals(c.getPackageName()) || seen.contains(pkg)) continue;
                seen.add(pkg);
                JSObject o = new JSObject();
                o.put("pkg", pkg);
                o.put("label", String.valueOf(ri.loadLabel(pm)));
                o.put("icon", iconB64(ri.loadIcon(pm)));
                out.add(o);
            }
            Collections.sort(out, new Comparator<JSObject>() {
                @Override
                public int compare(JSObject a, JSObject b) {
                    return a.optString("label").compareToIgnoreCase(b.optString("label"));
                }
            });
            JSArray arr = new JSArray();
            for (JSObject o : out) {
                arr.put(o);
            }
            JSObject r = new JSObject();
            r.put("apps", arr);
            call.resolve(r);
        } catch (Exception e) {
            call.reject("apps: " + e.getMessage());
        }
    }

    @PluginMethod
    public void openDndAccess(PluginCall call) {
        openSettingsIntent(new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS), appDetails());
        call.resolve();
    }

    @PluginMethod
    public void openUsageAccess(PluginCall call) {
        openSettingsIntent(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS), appDetails());
        call.resolve();
    }

    @PluginMethod
    public void openOverlayAccess(PluginCall call) {
        openSettingsIntent(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:" + getContext().getPackageName())), appDetails());
        call.resolve();
    }

    @PluginMethod
    public void openBatterySettings(PluginCall call) {
        openSettingsIntent(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS), appDetails());
        call.resolve();
    }

    @PluginMethod
    public void openAppSettings(PluginCall call) {
        openSettingsIntent(appDetails(), appDetails());
        call.resolve();
    }

    private void stopPreview() {
        handler.removeCallbacks(previewStopper);
        if (previewPlayer != null) {
            try {
                previewPlayer.stop();
            } catch (Exception e) {
            }
            try {
                previewPlayer.release();
            } catch (Exception e) {
            }
            previewPlayer = null;
        }
    }

    @PluginMethod
    public void preview(PluginCall call) {
        if (previewPlayer != null) {
            stopPreview();
            call.resolve();
            return;
        }
        String sound = call.getString("sound", "alarm_bell");
        previewPlayer = AlarmSound.make(getContext(), sound, true);
        if (previewPlayer != null) {
            Integer pv = call.getInt("volume", 100);
            float pf = Math.max(0.05f, Math.min(1f, (pv == null ? 100 : pv) / 100f));
            previewPlayer.setVolume(pf, pf);
            previewPlayer.start();
            handler.postDelayed(previewStopper, 6000);
        }
        call.resolve();
    }

    @PluginMethod
    public void pickSound(PluginCall call) {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("audio/*");
        startActivityForResult(call, i, "pickSoundResult");
    }

    @ActivityCallback
    private void pickSoundResult(PluginCall call, ActivityResult result) {
        if (call == null) {
            return;
        }
        if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null || result.getData().getData() == null) {
            call.reject("cancel");
            return;
        }
        try {
            Uri u = result.getData().getData();
            Context c = getContext();
            String label = "Meri ringtone";
            Cursor cur = c.getContentResolver().query(u, null, null, null, null);
            if (cur != null) {
                try {
                    if (cur.moveToFirst()) {
                        int ix = cur.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                        if (ix >= 0) {
                            label = cur.getString(ix);
                        }
                    }
                } finally {
                    cur.close();
                }
            }
            String ext = "mp3";
            int dot = label.lastIndexOf('.');
            if (dot >= 0 && dot < label.length() - 1) {
                ext = label.substring(dot + 1).replaceAll("[^A-Za-z0-9]", "");
                if (ext.length() == 0) {
                    ext = "mp3";
                }
            }
            String name = "custom_" + System.currentTimeMillis() + "." + ext;
            InputStream in = c.getContentResolver().openInputStream(u);
            FileOutputStream out = new FileOutputStream(new File(c.getFilesDir(), name));
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
            }
            in.close();
            out.close();
            JSObject r = new JSObject();
            r.put("file", name);
            r.put("label", label);
            call.resolve(r);
        } catch (Exception e) {
            call.reject("pick: " + e.getMessage());
        }
    }
}
'''


FILES['DndHelper.java'] = r'''package com.mee.journal;

import android.app.NotificationManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;

public class DndHelper {
    public static boolean hasAccess(Context c) {
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        return Build.VERSION.SDK_INT >= 23 && nm.isNotificationPolicyAccessGranted();
    }

    static void enable(Context c) {
        try {
            NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
            if (!nm.isNotificationPolicyAccessGranted()) return;
            SharedPreferences p = AlarmStore.prefs(c);
            if (!p.getBoolean("dnd_on", false)) {
                p.edit().putInt("dnd_prev", nm.getCurrentInterruptionFilter()).putBoolean("dnd_on", true).apply();
            }
            nm.setInterruptionFilter(NotificationManager.INTERRUPTION_FILTER_ALARMS);
        } catch (Exception e) {
        }
    }

    static void disable(Context c) {
        try {
            NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
            SharedPreferences p = AlarmStore.prefs(c);
            if (p.getBoolean("dnd_on", false)) {
                int prev = p.getInt("dnd_prev", NotificationManager.INTERRUPTION_FILTER_ALL);
                if (prev == NotificationManager.INTERRUPTION_FILTER_UNKNOWN
                        || prev == NotificationManager.INTERRUPTION_FILTER_ALARMS) {
                    prev = NotificationManager.INTERRUPTION_FILTER_ALL;
                }
                if (nm.isNotificationPolicyAccessGranted()) {
                    nm.setInterruptionFilter(prev);
                }
                p.edit().putBoolean("dnd_on", false).apply();
            }
        } catch (Exception e) {
        }
    }

    public static void refresh(Context c) {
        SharedPreferences p = AlarmStore.prefs(c);
        long now = System.currentTimeMillis();
        boolean me = p.getBoolean("me_active", false);
        long meEnds = p.getLong("me_ends", 0);
        if (me && meEnds > 0 && now >= meEnds) {
            me = false;
            p.edit().putBoolean("me_active", false).apply();
        }
        boolean focus = p.getBoolean("focus_active", false);
        long fEnds = p.getLong("focus_ends", 0);
        if (focus && fEnds > 0 && now >= fEnds) {
            focus = false;
            p.edit().putBoolean("focus_active", false).apply();
        }
        boolean need = me || (focus && p.getBoolean("focus_dnd", false));
        if (need) {
            enable(c);
        } else {
            disable(c);
        }
    }
}
'''

FILES['MeTimeReceiver.java'] = r'''package com.mee.journal;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class MeTimeReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        AlarmStore.prefs(context).edit().putBoolean("me_active", false).apply();
        DndHelper.refresh(context);
    }
}
'''

FILES['FocusService.java'] = r'''package com.mee.journal;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.app.usage.UsageEvents;
import android.app.usage.UsageStats;
import android.app.usage.UsageStatsManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import androidx.core.app.NotificationCompat;
import org.json.JSONArray;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

public class FocusService extends Service {
    public static final String ACTION_STOP = "com.mee.journal.FOCUS_STOP";
    static final String CHANNEL = "mee_focus";
    static final int NOTIF_ID = 4343;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Set<String> blocked = new HashSet<String>();
    private long endsAt = 0;
    private String currentFg = "";
    private long lastQuery = 0;
    private long lastBlockAt = 0;
    private long lastNotifAt = 0;
    private boolean running = false;

    private final Runnable poller = new Runnable() {
        @Override
        public void run() {
            poll();
        }
    };

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent != null ? intent.getAction() : null;
        SharedPreferences p = AlarmStore.prefs(this);
        if (ACTION_STOP.equals(action)) {
            finishFocus(false);
            return START_NOT_STICKY;
        }
        if (!p.getBoolean("focus_active", false)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        endsAt = p.getLong("focus_ends", 0);
        blocked.clear();
        try {
            JSONArray a = new JSONArray(p.getString("focus_apps", "[]"));
            for (int i = 0; i < a.length(); i++) {
                blocked.add(a.optString(i));
            }
        } catch (Exception e) {
        }
        createChannel();
        Notification n = buildNotification();
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTIF_ID, n);
        }
        currentFg = "";
        lastQuery = 0;
        running = true;
        handler.removeCallbacks(poller);
        handler.post(poller);
        return START_NOT_STICKY;
    }

    private void poll() {
        if (!running) return;
        long now = System.currentTimeMillis();
        if (endsAt > 0 && now >= endsAt) {
            finishFocus(true);
            return;
        }
        updateForeground(now);
        if (currentFg.length() > 0 && blocked.contains(currentFg) && now - lastBlockAt > 1200) {
            lastBlockAt = now;
            showBlockScreen();
        }
        if (now - lastNotifAt > 30000) {
            lastNotifAt = now;
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            nm.notify(NOTIF_ID, buildNotification());
        }
        handler.postDelayed(poller, 800);
    }

    private void updateForeground(long now) {
        try {
            UsageStatsManager usm = (UsageStatsManager) getSystemService(Context.USAGE_STATS_SERVICE);
            long from = lastQuery == 0 ? now - 120000L : lastQuery - 1000L;
            UsageEvents events = usm.queryEvents(from, now);
            UsageEvents.Event e = new UsageEvents.Event();
            boolean any = false;
            while (events != null && events.hasNextEvent()) {
                events.getNextEvent(e);
                if (e.getEventType() == 1) {
                    currentFg = e.getPackageName();
                    any = true;
                }
            }
            lastQuery = now;
            if (!any && currentFg.length() == 0) {
                List<UsageStats> st = usm.queryUsageStats(UsageStatsManager.INTERVAL_DAILY, now - 3600000L, now);
                long best = 0;
                if (st != null) {
                    for (UsageStats u : st) {
                        if (u.getLastTimeUsed() > best) {
                            best = u.getLastTimeUsed();
                            currentFg = u.getPackageName();
                        }
                    }
                }
            }
        } catch (Exception ex) {
        }
    }

    private void showBlockScreen() {
        try {
            Intent i = new Intent(this, BlockActivity.class);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            i.putExtra("ends", endsAt);
            startActivity(i);
        } catch (Exception e) {
        }
    }

    private void finishFocus(boolean natural) {
        running = false;
        handler.removeCallbacks(poller);
        AlarmStore.prefs(this).edit().putBoolean("focus_active", false).apply();
        DndHelper.refresh(this);
        BlockActivity.closeIfOpen();
        stopForeground(true);
        if (natural) {
            notifyDone();
        }
        stopSelf();
    }

    private void notifyDone() {
        try {
            createChannel();
            Notification n = new NotificationCompat.Builder(this, CHANNEL)
                    .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
                    .setContentTitle("Focus session finished")
                    .setContentText("Well done! You can take a break now.")
                    .setAutoCancel(true)
                    .build();
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            nm.notify(NOTIF_ID + 1, n);
        } catch (Exception e) {
        }
    }

    private Notification buildNotification() {
        long left = endsAt > 0 ? Math.max(0, endsAt - System.currentTimeMillis()) : 0;
        String text = endsAt > 0 ? ((left / 60000) + 1) + " min left" : "On until you stop it";
        Intent st = new Intent(this, FocusService.class);
        st.setAction(ACTION_STOP);
        PendingIntent stopPi = PendingIntent.getService(this, 9, st,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        return new NotificationCompat.Builder(this, CHANNEL)
                .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
                .setContentTitle("Focus mode is on")
                .setContentText(text)
                .setOngoing(true)
                .addAction(0, "End focus", stopPi)
                .build();
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            NotificationChannel ch = new NotificationChannel(CHANNEL, "Mee focus", NotificationManager.IMPORTANCE_LOW);
            nm.createNotificationChannel(ch);
        }
    }

    @Override
    public void onDestroy() {
        running = false;
        handler.removeCallbacks(poller);
        super.onDestroy();
    }
}
'''

FILES['BlockActivity.java'] = r'''package com.mee.journal;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.Locale;

public class BlockActivity extends Activity {
    static BlockActivity current;

    private long ends = 0;
    private TextView left;
    private Button endBtn;
    private boolean confirm = false;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable ticker = new Runnable() {
        @Override
        public void run() {
            update();
            handler.postDelayed(this, 1000);
        }
    };

    static void closeIfOpen() {
        BlockActivity a = current;
        current = null;
        if (a != null) {
            a.finish();
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        current = this;
        ends = getIntent().getLongExtra("ends", 0);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER);
        root.setBackgroundColor(0xFFFDEEE6);
        int pad = dp(28);
        root.setPadding(pad, pad, pad, pad);

        root.addView(text("\uD83D\uDCDA", 56, 0xFF5A3A3D, false));
        root.addView(text("Focus mode is on", 30, 0xFF5A3A3D, true));
        root.addView(text("This app is blocked while you study.", 17, 0xFF8B696C, false));
        left = text("", 44, 0xFFB8566B, true);
        root.addView(left);
        root.addView(text("You've got this!", 18, 0xFF8B696C, false));

        Button home = button("Go home", true);
        home.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                goHome();
            }
        });
        LinearLayout.LayoutParams hp = new LinearLayout.LayoutParams(dp(260), ViewGroup.LayoutParams.WRAP_CONTENT);
        hp.topMargin = dp(28);
        root.addView(home, hp);

        endBtn = button("End focus", false);
        endBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                if (!confirm) {
                    confirm = true;
                    endBtn.setText("Tap again to end focus");
                    handler.postDelayed(new Runnable() {
                        @Override
                        public void run() {
                            confirm = false;
                            endBtn.setText("End focus");
                        }
                    }, 4000);
                } else {
                    Intent s = new Intent(BlockActivity.this, FocusService.class);
                    s.setAction(FocusService.ACTION_STOP);
                    startService(s);
                    finish();
                }
            }
        });
        LinearLayout.LayoutParams ep = new LinearLayout.LayoutParams(dp(260), ViewGroup.LayoutParams.WRAP_CONTENT);
        ep.topMargin = dp(12);
        root.addView(endBtn, ep);

        setContentView(root);
        update();
        handler.postDelayed(ticker, 1000);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        ends = intent.getLongExtra("ends", 0);
    }

    private void update() {
        if (ends > 0) {
            long ms = ends - System.currentTimeMillis();
            if (ms <= 0) {
                finish();
                return;
            }
            int m = (int) (ms / 60000);
            int s = (int) ((ms / 1000) % 60);
            left.setText(String.format(Locale.US, "%d:%02d left", m, s));
        } else {
            left.setText("Until you stop it");
        }
    }

    private void goHome() {
        Intent h = new Intent(Intent.ACTION_MAIN);
        h.addCategory(Intent.CATEGORY_HOME);
        h.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(h);
        finish();
    }

    @Override
    public void onBackPressed() {
        goHome();
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density + 0.5f);
    }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setGravity(Gravity.CENTER);
        if (bold) {
            t.setTypeface(Typeface.DEFAULT_BOLD);
        }
        t.setPadding(0, dp(6), 0, dp(6));
        return t;
    }

    private Button button(String s, boolean primary) {
        Button b = new Button(this);
        b.setText(s);
        b.setTextSize(18);
        b.setAllCaps(false);
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(28));
        if (primary) {
            g.setColor(0xFFDB8C9A);
            b.setTextColor(0xFF4A2A2E);
        } else {
            g.setColor(0x00000000);
            g.setStroke(dp(2), 0x885A3A3D);
            b.setTextColor(0xFF5A3A3D);
        }
        b.setBackground(g);
        b.setPadding(dp(16), dp(14), dp(16), dp(14));
        return b;
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacks(ticker);
        if (current == this) {
            current = null;
        }
        super.onDestroy();
    }
}
'''

for name, code in FILES.items():
    with open(J + '/' + name, 'w', encoding='utf-8') as f:
        f.write(code)
print('java files written:', len(FILES))

# ---- manifest ----
M = 'android/app/src/main/AndroidManifest.xml'
s = open(M, encoding='utf-8').read()
perms = ''.join('    <uses-permission android:name="android.permission.%s" />\n' % p for p in [
    'POST_NOTIFICATIONS', 'WAKE_LOCK', 'VIBRATE', 'FOREGROUND_SERVICE',
    'FOREGROUND_SERVICE_MEDIA_PLAYBACK', 'USE_FULL_SCREEN_INTENT', 'RECEIVE_BOOT_COMPLETED', 'USE_EXACT_ALARM'])
perms += '    <uses-permission android:name="android.permission.SCHEDULE_EXACT_ALARM" android:maxSdkVersion="32" />\n'
comps = """
        <receiver android:name=".AlarmReceiver" android:exported="false" />
        <receiver android:name=".BootReceiver" android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.BOOT_COMPLETED" />
                <action android:name="android.intent.action.QUICKBOOT_POWERON" />
            </intent-filter>
        </receiver>
        <service android:name=".AlarmService" android:exported="false" android:foregroundServiceType="mediaPlayback" />
        <activity android:name=".AlarmActivity" android:exported="false" android:launchMode="singleTask" android:taskAffinity="" android:excludeFromRecents="true" android:showWhenLocked="true" android:turnScreenOn="true" android:theme="@android:style/Theme.Material.Light.NoActionBar" />
    """
assert '<application' in s and '</application>' in s
perms += '    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_SPECIAL_USE" />\n'
perms += '    <uses-permission android:name="android.permission.PACKAGE_USAGE_STATS" />\n'
perms += '    <uses-permission android:name="android.permission.SYSTEM_ALERT_WINDOW" />\n'
perms += '    <uses-permission android:name="android.permission.ACCESS_NOTIFICATION_POLICY" />\n'
perms += '    <queries>\n        <intent>\n            <action android:name="android.intent.action.MAIN" />\n            <category android:name="android.intent.category.LAUNCHER" />\n        </intent>\n    </queries>\n'
comps += """        <receiver android:name=".MeTimeReceiver" android:exported="false" />
        <service android:name=".FocusService" android:exported="false" android:foregroundServiceType="specialUse">
            <property android:name="android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE" android:value="focus_mode_app_blocker" />
        </service>
        <activity android:name=".BlockActivity" android:exported="false" android:launchMode="singleTask" android:taskAffinity="" android:excludeFromRecents="true" android:theme="@android:style/Theme.Material.Light.NoActionBar" />
    """
s = s.replace('<application', perms + '    <application', 1)
s = s.replace('</application>', comps + '</application>', 1)
open(M, 'w', encoding='utf-8').write(s)
print('manifest patched')

# ---- extra alarm sounds (10 sec each, loop) ----
RAW = 'android/app/src/main/res/raw'
os.makedirs(RAW, exist_ok=True)
SR = 22050
def mk(d): return [0.0] * int(SR * d)
def add(buf, start, freq, dur, amp=0.5, decay=3.0, harm=((1, 1.0),), attack=0.004):
    n = int(SR * dur); s0 = int(SR * start)
    for i in range(n):
        j = s0 + i
        if j >= len(buf): break
        t = i / SR
        env = min(1.0, t / attack) * math.exp(-decay * t)
        v = 0.0
        for h, a in harm: v += a * math.sin(2 * math.pi * freq * h * t)
        buf[j] += amp * env * v
def save(path, buf):
    m = max(1e-9, max(abs(x) for x in buf))
    k = 0.85 / m if m > 0.85 else 1.0
    n = len(buf); fade = int(SR * 0.01)
    out = bytearray()
    for i, x in enumerate(buf):
        g = 1.0
        if i < fade: g = i / fade
        elif i > n - fade: g = (n - i) / fade
        out += struct.pack('<h', int(max(-1.0, min(1.0, x * k * g)) * 32767))
    w = wave.open(path, 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes(bytes(out)); w.close()

D = 10.0
# digital: fast square-ish beeps
b = mk(D); t0 = 0.0
while t0 < D - 0.8:
    for k in range(4):
        add(b, t0 + k * 0.16, 1200, 0.1, 0.5, 6, ((1, 1.0), (3, 0.33), (5, 0.2)), 0.002)
    t0 += 1.25
save(RAW + '/alarm_digital.wav', b)
# melody: happy ascending tune
b = mk(D); t0 = 0.0
tune = [523.25, 587.33, 659.25, 783.99, 659.25, 587.33, 523.25, 392.0]
while t0 < D - 2.4:
    for k, f in enumerate(tune):
        add(b, t0 + k * 0.3, f, 0.5, 0.5, 4.0, ((1, 1.0), (2, 0.25), (3, 0.1)))
    t0 += 3.0
save(RAW + '/alarm_melody.wav', b)
# morning: soft rising chords
b = mk(D); t0 = 0.0
while t0 < D - 3.0:
    for k, f in enumerate([523.25, 659.25, 783.99, 1046.5, 1318.5]):
        add(b, t0 + k * 0.5, f, 1.6, 0.35, 1.6, ((1, 1.0), (2, 0.2)), 0.05)
    t0 += 4.0
save(RAW + '/alarm_morning.wav', b)
# siren: sweeping tone
b = mk(D); ph = 0.0
for i in range(len(b)):
    t = i / SR
    f = 700 + 500 * (0.5 + 0.5 * math.sin(2 * math.pi * t / 1.2))
    ph += 2 * math.pi * f / SR
    b[i] = 0.5 * math.sin(ph)
save(RAW + '/alarm_siren.wav', b)
# marimba: pentatonic pattern
b = mk(D); t0 = 0.0
pat = [392.0, 440.0, 523.25, 587.33, 659.25, 587.33, 523.25, 440.0]
while t0 < D - 2.2:
    for k, f in enumerate(pat):
        add(b, t0 + k * 0.25, f, 0.4, 0.55, 7.0, ((1, 1.0), (4, 0.3), (10, 0.08)), 0.002)
    t0 += 2.4
save(RAW + '/alarm_marimba.wav', b)
print('sounds written')
