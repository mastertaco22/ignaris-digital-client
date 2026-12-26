package com.ignaris.digital;

import android.app.Activity;
import android.content.Intent;
import android.content.res.AssetManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.ConsoleMessage;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/**
 * Ignaris TCG Digital: one full-screen WebView showing the game's screens, served by the game's own match server running in
 * this app (Python, through Chaquopy) on 127.0.0.1. The same server and screens as the PC app: one set of rules everywhere.
 */
public class MainActivity extends Activity {
    private static final String TAG = "Ignaris";
    private WebView web;
    private TextView status;
    private ImageView logo;
    private String home;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        web.setVisibility(View.INVISIBLE);
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        // while the game starts: just the Ignaris logo
        logo = new ImageView(this);
        logo.setImageResource(R.drawable.splash_logo);
        logo.setScaleType(ImageView.ScaleType.FIT_CENTER);
        int side = Math.min(getResources().getDisplayMetrics().widthPixels, getResources().getDisplayMetrics().heightPixels);
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams((int) (side * .62), -2, Gravity.CENTER);
        logo.setAdjustViewBounds(true);
        root.addView(logo, lp);
        logo.setAlpha(0f); logo.animate().alpha(1f).setDuration(500).start();
        status = new TextView(this);                         // shown only if the game cannot start
        status.setTextColor(Color.parseColor("#9FE6FF"));
        status.setTextSize(16);
        status.setGravity(Gravity.CENTER);
        status.setPadding(48, 48, 48, 48);
        status.setBackgroundColor(Color.BLACK);
        status.setVisibility(View.GONE);
        root.addView(status, new FrameLayout.LayoutParams(-1, -1));
        setContentView(root);
        immersive();

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setTextZoom(100);                                   // the phone's font size setting would break the table layout
        s.setUserAgentString(s.getUserAgentString() + " IgnarisAndroid/" + BuildConfig.VERSION_NAME);
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onConsoleMessage(ConsoleMessage m) {
                Log.i(TAG, "screens: " + m.message() + " (" + m.sourceId() + ":" + m.lineNumber() + ")"); return true;
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if (home != null && u.toString().startsWith(home)) return false;
                startActivity(new Intent(Intent.ACTION_VIEW, u));      // links out of the game open in the browser
                return true;
            }
            @Override public void onPageFinished(WebView v, String url) { v.setVisibility(View.VISIBLE); status.setVisibility(View.GONE); logo.setVisibility(View.GONE); }
        });

        new Thread(this::startGame, "ignaris-start").start();
    }

    private void startGame() {
        try {
            File game = unpack();
            if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
            PyObject m = Python.getInstance().getModule("ignaris_android");
            int port = m.callAttr("start", game.getAbsolutePath(), new File(getFilesDir(), "data").getAbsolutePath()).toInt();
            home = "http://127.0.0.1:" + port + "/";
            runOnUiThread(() -> web.loadUrl(home));
        } catch (Throwable t) {
            Log.e(TAG, "could not start", t);
            runOnUiThread(() -> { status.setText("Ignaris TCG Digital could not start.\n\n" + t); status.setVisibility(View.VISIBLE); });
        }
    }

    /** Copies the game files (assets/game, listed in files.txt) to the app's storage when this version's are not there yet. */
    private File unpack() throws IOException {
        AssetManager am = getAssets();
        List<String> files = new ArrayList<>();
        try (BufferedReader r = new BufferedReader(new InputStreamReader(am.open("game/files.txt"), StandardCharsets.UTF_8))) {
            for (String line; (line = r.readLine()) != null; ) if (!line.isEmpty()) files.add(line);
        }
        String stamp = files.remove(0);
        File dir = new File(getFilesDir(), "game"), mark = new File(dir, ".stamp");
        if (mark.exists() && stamp.equals(read(mark))) return dir;
        delete(dir);
        byte[] buf = new byte[1 << 16];
        for (String f : files) {
            File out = new File(dir, f);
            out.getParentFile().mkdirs();
            InputStream in;
            try { in = am.open("game/" + f); }
            catch (java.io.FileNotFoundException e) { Log.w(TAG, "not in the APK, skipped: " + f); continue; }
            try (InputStream i = in; OutputStream o = new FileOutputStream(out)) {
                for (int n; (n = i.read(buf)) > 0; ) o.write(buf, 0, n);
            }
        }
        try (OutputStream o = new FileOutputStream(mark)) { o.write(stamp.getBytes(StandardCharsets.UTF_8)); }
        return dir;
    }

    private static String read(File f) throws IOException {
        try (BufferedReader r = new BufferedReader(new InputStreamReader(new java.io.FileInputStream(f), StandardCharsets.UTF_8))) {
            String l = r.readLine(); return l == null ? "" : l.trim();
        }
    }

    private static void delete(File f) {
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) delete(k);
        f.delete();
    }

    private void immersive() {
        Window w = getWindow();
        if (Build.VERSION.SDK_INT >= 30) {
            w.setDecorFitsSystemWindows(false);
            WindowInsetsController c = w.getInsetsController();
            if (c != null) {
                c.hide(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
                c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            w.getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN);
        }
    }

    @Override public void onWindowFocusChanged(boolean focus) { super.onWindowFocusChanged(focus); if (focus) immersive(); }
    @Override protected void onPause() { super.onPause(); web.onPause(); }
    @Override protected void onResume() { super.onResume(); web.onResume(); }

    /** Back leaves the game running in the background instead of closing it in the middle of a match. */
    @Override public void onBackPressed() { moveTaskToBack(true); }
}
