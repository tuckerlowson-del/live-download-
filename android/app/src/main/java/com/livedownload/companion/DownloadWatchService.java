package com.livedownload.companion;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.Build;
import android.os.IBinder;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Set;

public final class DownloadWatchService extends Service {
    private static final String PREFS = "live_download";
    private static final String WATCH_CHANNEL = "live_download_watch";
    private static final int WATCH_ID = 7101;
    private volatile boolean running;
    private volatile String serverUrl = "";
    private volatile String accessToken = "";
    private Thread worker;

    @Override
    public void onCreate() {
        super.onCreate();
        createWatchChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        if (intent != null) {
            String host = intent.getStringExtra("server");
            String token = intent.getStringExtra("token");
            if (host != null) serverUrl = host;
            if (token != null) accessToken = token;
        }
        if (serverUrl.isEmpty()) serverUrl = prefs.getString("server", "");
        if (accessToken.isEmpty()) accessToken = prefs.getString("token", "");
        startForeground(WATCH_ID, watchNotification("Waiting for the PC dashboard"));
        if (worker == null || !worker.isAlive()) {
            running = true;
            worker = new Thread(this::watchLoop, "live-download-notifications");
            worker.setDaemon(true);
            worker.start();
        }
        return START_STICKY;
    }

    private void watchLoop() {
        while (running) {
            try {
                JSONObject status = fetchStatus();
                JSONArray items = status.optJSONArray("items");
                if (items != null) {
                    checkCompletions(items, status.optBoolean("controlAvailable", false));
                    int active = 0;
                    for (int i = 0; i < items.length(); i++) {
                        JSONObject item = items.optJSONObject(i);
                        if (item != null && !"Complete".equalsIgnoreCase(item.optString("phase"))) active++;
                    }
                    String detail = active == 0 ? "Connected · no active downloads" : "Connected · " + active + " active download" + (active == 1 ? "" : "s");
                    getSystemService(NotificationManager.class).notify(WATCH_ID, watchNotification(detail));
                }
            } catch (Exception ignored) {
                getSystemService(NotificationManager.class).notify(WATCH_ID, watchNotification("Waiting for the PC dashboard"));
            }
            try { Thread.sleep(12000); }
            catch (InterruptedException ignored) { if (!running) return; }
        }
    }

    private JSONObject fetchStatus() throws Exception {
        if (serverUrl.isEmpty() || accessToken.isEmpty()) throw new IllegalStateException("Pair this phone first");
        HttpURLConnection connection = (HttpURLConnection) new URL(serverUrl + "/api/status").openConnection();
        connection.setRequestMethod("GET");
        connection.setConnectTimeout(5000);
        connection.setReadTimeout(7000);
        connection.setRequestProperty("Authorization", "Bearer " + accessToken);
        connection.setRequestProperty("Cache-Control", "no-cache");
        try (InputStream input = connection.getInputStream(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192];
            int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            return new JSONObject(output.toString(StandardCharsets.UTF_8.name()));
        } finally {
            connection.disconnect();
        }
    }

    private void checkCompletions(JSONArray items, boolean steamConnected) {
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String saved = prefs.getString("last_items", "{}");
        JSONObject previous;
        try { previous = new JSONObject(saved); }
        catch (Exception ignored) { previous = new JSONObject(); }
        boolean initialized = prefs.getBoolean("snapshot_initialized", false);
        JSONObject current = new JSONObject();
        Set<String> seen = new HashSet<>();

        for (int i = 0; i < items.length(); i++) {
            JSONObject item = items.optJSONObject(i);
            if (item == null) continue;
            String id = item.optString("id", "");
            if (id.isEmpty()) continue;
            String phase = item.optString("phase", "Downloading");
            String source = item.optString("source", "");
            String name = item.optString("name", "Download");
            seen.add(id);
            JSONObject record = new JSONObject();
            try { record.put("phase", phase); record.put("source", source); record.put("name", name); current.put(id, record); }
            catch (Exception ignored) { }
            if (initialized && "Complete".equalsIgnoreCase(phase)) {
                JSONObject old = previous.optJSONObject(id);
                if (old == null || !"Complete".equalsIgnoreCase(old.optString("phase"))) notifyComplete(name, id.hashCode());
            }
        }

        if (initialized && steamConnected) {
            for (String id : previousKeys(previous)) {
                if (seen.contains(id)) continue;
                JSONObject old = previous.optJSONObject(id);
                if (old != null && !"http-download".equals(old.optString("source"))
                        && !"Complete".equalsIgnoreCase(old.optString("phase"))) {
                    notifyComplete(old.optString("name", "Steam download"), id.hashCode());
                }
            }
        }
        prefs.edit().putString("last_items", current.toString()).putBoolean("snapshot_initialized", true).apply();
    }

    private Set<String> previousKeys(JSONObject object) {
        Set<String> keys = new HashSet<>();
        java.util.Iterator<String> iterator = object.keys();
        while (iterator.hasNext()) keys.add(iterator.next());
        return keys;
    }

    private void notifyComplete(String name, int identifier) {
        Uri sound = null;
        String savedSound = getSharedPreferences(PREFS, MODE_PRIVATE).getString("sound", "");
        if (!savedSound.isEmpty()) sound = Uri.parse(savedSound);
        if (sound == null) sound = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION);
        String channelId = "live_download_complete_" + Math.abs((sound == null ? "default" : sound.toString()).hashCode());
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 26 && manager.getNotificationChannel(channelId) == null) {
            NotificationChannel channel = new NotificationChannel(channelId, "Download complete", NotificationManager.IMPORTANCE_DEFAULT);
            channel.setDescription("Alerts when a download finishes on your PC");
            channel.enableVibration(true);
            if (sound != null) channel.setSound(sound, new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build());
            manager.createNotificationChannel(channel);
        }
        Intent open = new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pending = PendingIntent.getActivity(this, 7200 + Math.abs(identifier % 10000), open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, channelId) : new Notification.Builder(this);
        builder.setSmallIcon(android.R.drawable.stat_sys_download_done)
                .setContentTitle(name)
                .setContentText("Download finished on your PC")
                .setAutoCancel(true)
                .setContentIntent(pending)
                .setColor(Color.rgb(75, 174, 225));
        manager.notify(8000 + Math.abs(identifier % 50000), builder.build());
    }

    private void createWatchChannel() {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationChannel channel = new NotificationChannel(WATCH_CHANNEL, "PC download monitor", NotificationManager.IMPORTANCE_LOW);
        channel.setDescription("Keeps the paired PC download status up to date");
        channel.setSound(null, null);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
    }

    private Notification watchNotification(String text) {
        Intent open = new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pending = PendingIntent.getActivity(this, 7102, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, WATCH_CHANNEL) : new Notification.Builder(this);
        return builder.setSmallIcon(android.R.drawable.stat_sys_download)
                .setContentTitle("Live Download")
                .setContentText(text)
                .setOngoing(true)
                .setContentIntent(pending)
                .setColor(Color.rgb(75, 174, 225))
                .build();
    }

    @Override
    public void onDestroy() {
        running = false;
        if (worker != null) worker.interrupt();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
