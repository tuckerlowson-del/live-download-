package com.livedownload.companion;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.text.InputFilter;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import android.media.RingtoneManager;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

public final class MainActivity extends Activity {
    private static final int REQUEST_SOUND = 41;
    private static final int REQUEST_NOTIFICATIONS = 42;
    private static final String PREFS = "live_download";
    private LinearLayout root;
    private WebView webView;
    private EditText addressInput;
    private EditText codeInput;
    private String serverUrl;
    private String accessToken;
    private SharedPreferences preferences;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(Color.rgb(17, 24, 32));
        getWindow().setNavigationBarColor(Color.rgb(17, 24, 32));
        preferences = getSharedPreferences(PREFS, MODE_PRIVATE);
        serverUrl = preferences.getString("server", "");
        accessToken = preferences.getString("token", "");
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(17, 24, 32));
        render();
        handleIncomingIntent(getIntent());
        if (!serverUrl.isEmpty() && !accessToken.isEmpty() && preferences.getBoolean("monitoring", true)) {
            startWatcher();
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleIncomingIntent(intent);
    }

    private void handleIncomingIntent(Intent intent) {
        if (intent == null || !Intent.ACTION_SEND.equals(intent.getAction())) return;
        String value = intent.getStringExtra(Intent.EXTRA_TEXT);
        if (value == null || value.trim().isEmpty()) return;
        String[] parts = value.trim().split("\\s+");
        String address = null;
        String code = null;
        for (String part : parts) {
            if (part.startsWith("http://") || part.startsWith("https://")) address = part;
            if (part.matches("\\d{4}")) code = part;
        }
        if (address != null && code != null) pairWithPc(address, code);
        else connect(value.trim());
    }

    private void render() {
        root.removeAllViews();
        setContentView(root);
        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(20), dp(16), dp(20), dp(14));
        TextView mark = text("L", 16, Color.WHITE, true);
        mark.setGravity(Gravity.CENTER);
        mark.setBackground(round(Color.rgb(26, 159, 255), 100));
        bar.addView(mark, new LinearLayout.LayoutParams(dp(34), dp(34)));
        LinearLayout titleBox = new LinearLayout(this);
        titleBox.setOrientation(LinearLayout.VERTICAL);
        titleBox.setPadding(dp(10), 0, 0, 0);
        titleBox.addView(text("LIVE DOWNLOAD", 12, Color.rgb(232, 240, 246), true));
        titleBox.addView(text("LINUX COMPANION", 8, Color.rgb(132, 151, 167), true));
        bar.addView(titleBox, new LinearLayout.LayoutParams(0, -2, 1));
        TextView connection = text(serverUrl.isEmpty() ? "NOT PAIRED" : "PC LINKED", 8,
                serverUrl.isEmpty() ? Color.rgb(212, 158, 86) : Color.rgb(155, 214, 111), true);
        connection.setPadding(dp(9), dp(7), dp(9), dp(7));
        connection.setBackground(round(Color.rgb(29, 42, 49), dp(20)));
        bar.addView(connection);
        root.addView(bar);

        if (serverUrl.isEmpty() || accessToken.isEmpty()) showPairingScreen();
        else showDashboardScreen();
    }

    private void showPairingScreen() {
        ScrollView scroll = new ScrollView(this);
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(dp(22), dp(25), dp(22), dp(24));
        scroll.addView(content);
        TextView eyebrow = text("PRIVATE LOCAL NETWORK", 9, Color.rgb(104, 186, 232), true);
        eyebrow.setLetterSpacing(.14f);
        content.addView(eyebrow);
        TextView heading = text("Connect to your PC.", 29, Color.rgb(242, 247, 250), true);
        heading.setPadding(0, dp(11), 0, dp(6));
        content.addView(heading);
        TextView explanation = text("On Linux, open the Live Download desktop app. Enter a network address and the four-digit code shown under Pair phone. Both devices need to be on the same Wi-Fi network.", 13, Color.rgb(150, 166, 178), false);
        explanation.setLineSpacing(dp(4), 1f);
        content.addView(explanation);
        content.addView(spacer(22));
        label(content, "LINUX PC NETWORK ADDRESS");
        addressInput = new EditText(this);
        addressInput.setSingleLine(true);
        addressInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        addressInput.setHint("http://192.168.1.20:8765");
        stylePairingInput(addressInput);
        content.addView(addressInput, new LinearLayout.LayoutParams(-1, dp(48)));
        label(content, "4-DIGIT ACCESS CODE");
        codeInput = new EditText(this);
        codeInput.setSingleLine(true);
        codeInput.setInputType(InputType.TYPE_CLASS_NUMBER);
        codeInput.setFilters(new InputFilter[]{new InputFilter.LengthFilter(4)});
        codeInput.setHint("0000");
        stylePairingInput(codeInput);
        content.addView(codeInput, new LinearLayout.LayoutParams(-1, dp(48)));
        Button connect = button("Connect to downloads", true);
        LinearLayout.LayoutParams connectParams = new LinearLayout.LayoutParams(-1, dp(46));
        connectParams.topMargin = dp(12);
        content.addView(connect, connectParams);
        connect.setOnClickListener(v -> pairWithPc(addressInput.getText().toString(), codeInput.getText().toString()));

        TextView privacy = text("The code is four digits and changes when Live Download restarts. Your phone saves a private connection after pairing.", 10, Color.rgb(125, 143, 155), false);
        privacy.setLineSpacing(dp(3), 1f);
        LinearLayout.LayoutParams privacyParams = new LinearLayout.LayoutParams(-1, -2);
        privacyParams.topMargin = dp(14);
        content.addView(privacy, privacyParams);
        Button sound = button("Choose completion sound", false);
        LinearLayout.LayoutParams soundParams = new LinearLayout.LayoutParams(-1, dp(42));
        soundParams.topMargin = dp(27);
        content.addView(sound, soundParams);
        sound.setOnClickListener(v -> chooseSound());
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
    }

    private void showDashboardScreen() {
        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(17, 24, 32));
        webView.getSettings().setJavaScriptEnabled(true);
        webView.getSettings().setDomStorageEnabled(true);
        webView.getSettings().setLoadsImagesAutomatically(true);
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if ("http".equals(uri.getScheme()) || "https".equals(uri.getScheme())) return false;
                try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
                catch (Exception ignored) { Toast.makeText(MainActivity.this, "No app can open this link", Toast.LENGTH_SHORT).show(); }
                return true;
            }
        });
        root.addView(webView, new LinearLayout.LayoutParams(-1, 0, 1));
        webView.loadUrl(serverUrl + "/#access=" + Uri.encode(accessToken));

        LinearLayout footer = new LinearLayout(this);
        footer.setGravity(Gravity.CENTER_VERTICAL);
        footer.setPadding(dp(14), dp(8), dp(14), dp(9));
        footer.setBackgroundColor(Color.rgb(19, 28, 36));
        Button alerts = button(preferences.getBoolean("monitoring", true) ? "Alerts on" : "Alerts off", preferences.getBoolean("monitoring", true));
        footer.addView(alerts, new LinearLayout.LayoutParams(0, dp(38), 1));
        LinearLayout.LayoutParams gap = new LinearLayout.LayoutParams(dp(8), 1);
        footer.addView(new View(this), gap);
        Button sound = button("Sound", false);
        footer.addView(sound, new LinearLayout.LayoutParams(dp(78), dp(38)));
        footer.addView(new View(this), gap);
        Button change = button("Change PC", false);
        footer.addView(change, new LinearLayout.LayoutParams(dp(88), dp(38)));
        alerts.setOnClickListener(v -> {
            boolean enabled = !preferences.getBoolean("monitoring", true);
            preferences.edit().putBoolean("monitoring", enabled).apply();
            if (enabled) startWatcher(); else stopService(new Intent(this, DownloadWatchService.class));
            alerts.setText(enabled ? "Alerts on" : "Alerts off");
            alerts.setBackground(round(enabled ? Color.rgb(30, 65, 49) : Color.rgb(32, 43, 52), dp(8)));
        });
        sound.setOnClickListener(v -> chooseSound());
        change.setOnClickListener(v -> {
            stopService(new Intent(this, DownloadWatchService.class));
            preferences.edit().remove("server").remove("token").remove("last_items")
                    .putBoolean("snapshot_initialized", false).putBoolean("monitoring", false).apply();
            serverUrl = "";
            accessToken = "";
            render();
        });
        root.addView(footer);
    }

    private void connect(String value) {
        try {
            Uri uri = Uri.parse(value.trim());
            if (!("http".equals(uri.getScheme()) || "https".equals(uri.getScheme())) || uri.getHost() == null) {
                throw new IllegalArgumentException("Paste the full private pairing link from your Linux dashboard.");
            }
            String token = "";
            String fragment = uri.getFragment();
            if (fragment != null) token = Uri.parse("https://pair.invalid/?" + fragment).getQueryParameter("access");
            if (token == null || token.isEmpty()) {
                String oldServer = preferences.getString("server", "");
                if (oldServer.equals(uri.getScheme() + "://" + uri.getAuthority())) token = preferences.getString("token", "");
            }
            if (token == null || token.isEmpty()) throw new IllegalArgumentException("This link has no private access key. Copy a pairing link from the Linux app.");
            serverUrl = uri.getScheme() + "://" + uri.getAuthority();
            accessToken = token;
            saveConnection();
        } catch (Exception error) {
            Toast.makeText(this, error.getMessage() == null ? "Could not read that pairing link" : error.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private void stylePairingInput(EditText input) {
        input.setHintTextColor(Color.rgb(90, 108, 120));
        input.setTextColor(Color.rgb(232, 240, 246));
        input.setTextSize(14);
        input.setPadding(dp(13), 0, dp(13), 0);
        input.setBackground(round(Color.rgb(18, 27, 34), dp(9), Color.rgb(54, 70, 82)));
    }

    private void pairWithPc(String address, String code) {
        try {
            String value = address.trim();
            if (!value.startsWith("http://") && !value.startsWith("https://")) value = "http://" + value;
            Uri uri = Uri.parse(value);
            if (!("http".equals(uri.getScheme()) || "https".equals(uri.getScheme())) || uri.getHost() == null || uri.getPort() < 1) {
                throw new IllegalArgumentException("Enter the full network address shown in Live Download.");
            }
            String base = uri.getScheme() + "://" + uri.getAuthority();
            String pin = code.trim();
            if (!pin.matches("\\d{4}")) throw new IllegalArgumentException("Enter all four digits from the Linux app.");
            final String target = base;
            new Thread(() -> {
                HttpURLConnection connection = null;
                try {
                    connection = (HttpURLConnection) new URL(target + "/api/pair").openConnection();
                    connection.setRequestMethod("POST");
                    connection.setConnectTimeout(5000);
                    connection.setReadTimeout(5000);
                    connection.setDoOutput(true);
                    connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                    byte[] body = new JSONObject().put("code", pin).toString().getBytes(StandardCharsets.UTF_8);
                    try (OutputStream output = connection.getOutputStream()) { output.write(body); }
                    int status = connection.getResponseCode();
                    InputStream stream = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
                    ByteArrayOutputStream result = new ByteArrayOutputStream();
                    if (stream != null) {
                        try (InputStream input = stream) {
                            byte[] buffer = new byte[2048];
                            int read;
                            while ((read = input.read(buffer)) != -1) result.write(buffer, 0, read);
                        }
                    }
                    JSONObject response = new JSONObject(new String(result.toByteArray(), StandardCharsets.UTF_8));
                    if (status >= 400) throw new IllegalArgumentException(response.optString("error", "Could not pair with the Linux PC."));
                    String token = response.optString("token", "");
                    if (token.isEmpty()) throw new IllegalArgumentException("The Linux PC did not return a connection key.");
                    runOnUiThread(() -> {
                        serverUrl = target;
                        accessToken = token;
                        saveConnection();
                    });
                } catch (Exception error) {
                    String message = error.getMessage() == null ? "Could not reach the Linux PC." : error.getMessage();
                    runOnUiThread(() -> Toast.makeText(this, message, Toast.LENGTH_LONG).show());
                } finally {
                    if (connection != null) connection.disconnect();
                }
            }, "live-download-pair").start();
        } catch (Exception error) {
            Toast.makeText(this, error.getMessage() == null ? "Could not pair with the Linux PC." : error.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private void saveConnection() {
        preferences.edit().putString("server", serverUrl).putString("token", accessToken)
                .putString("last_items", "{}").putBoolean("snapshot_initialized", false)
                .putBoolean("monitoring", true).apply();
        render();
        startWatcher();
    }

    private void startWatcher() {
        if (serverUrl.isEmpty() || accessToken.isEmpty()) return;
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQUEST_NOTIFICATIONS);
        }
        Intent intent = new Intent(this, DownloadWatchService.class)
                .putExtra("server", serverUrl).putExtra("token", accessToken);
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(intent); else startService(intent);
    }

    private void chooseSound() {
        Uri existing = null;
        String saved = preferences.getString("sound", "");
        if (!saved.isEmpty()) existing = Uri.parse(saved);
        if (existing == null) existing = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION);
        Intent intent = new Intent(RingtoneManager.ACTION_RINGTONE_PICKER);
        intent.putExtra(RingtoneManager.EXTRA_RINGTONE_TYPE, RingtoneManager.TYPE_NOTIFICATION);
        intent.putExtra(RingtoneManager.EXTRA_RINGTONE_TITLE, "Download complete sound");
        intent.putExtra(RingtoneManager.EXTRA_RINGTONE_EXISTING_URI, existing);
        intent.putExtra(RingtoneManager.EXTRA_RINGTONE_SHOW_DEFAULT, true);
        startActivityForResult(intent, REQUEST_SOUND);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQUEST_SOUND && resultCode == RESULT_OK && data != null) {
            Uri uri = data.getParcelableExtra(RingtoneManager.EXTRA_RINGTONE_PICKED_URI);
            preferences.edit().putString("sound", uri == null ? "" : uri.toString()).apply();
            Toast.makeText(this, "Completion sound saved", Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack(); else super.onBackPressed();
    }

    private void label(LinearLayout parent, String value) {
        TextView view = text(value, 9, Color.rgb(135, 152, 166), true);
        view.setLetterSpacing(.12f);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.bottomMargin = dp(7);
        parent.addView(view, params);
    }

    private TextView text(String value, float size, int color, boolean bold) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        if (bold) view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return view;
    }

    private Button button(String value, boolean primary) {
        Button button = new Button(this);
        button.setAllCaps(false);
        button.setText(value);
        button.setTextSize(11);
        button.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        button.setTextColor(primary ? Color.rgb(239, 247, 252) : Color.rgb(171, 194, 208));
        button.setPadding(dp(10), 0, dp(10), 0);
        button.setBackground(round(primary ? Color.rgb(37, 103, 142) : Color.rgb(29, 42, 52), dp(8), primary ? Color.rgb(67, 138, 176) : Color.rgb(52, 70, 82)));
        return button;
    }

    private GradientDrawable round(int color, int radius) {
        return round(color, radius, color);
    }

    private GradientDrawable round(int color, int radius, int stroke) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setColor(color);
        drawable.setCornerRadius(radius);
        drawable.setStroke(dp(1), stroke);
        return drawable;
    }

    private View spacer(int height) {
        View view = new View(this);
        view.setLayoutParams(new LinearLayout.LayoutParams(1, dp(height)));
        return view;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
