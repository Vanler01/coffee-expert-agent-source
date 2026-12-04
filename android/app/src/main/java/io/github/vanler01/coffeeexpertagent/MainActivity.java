package io.github.vanler01.coffeeexpertagent;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

/**
 * Coffee Expert Agent สำหรับ Android — เปิดเว็บเวอร์ชันจริงใน WebView
 * - ตรรกะ/ข้อมูล/AI เหมือนเว็บทุกอย่าง (deploy เว็บเมื่อไหร่ แอปได้ของใหม่ทันที)
 * - Origin = vanler01.github.io จึงใช้ตัวกลาง AI (Cloudflare Worker) ตัวเดิมได้โดยไม่ต้องแก้
 * - เปิดครั้งแรกต้องมีเน็ต · หลังจากนั้น service worker ของเว็บเก็บไฟล์ไว้ ใช้ออฟไลน์ได้ (ยกเว้นคำถามที่ต้องใช้ AI)
 * - ลิงก์ออกนอกเว็บ (แหล่งอ้างอิง, Wikipedia) เปิดในเบราว์เซอร์ของเครื่อง
 */
public class MainActivity extends Activity {
    static final String HOME = "https://vanler01.github.io/coffee-expert-agent/";
    static final String HOST = "vanler01.github.io";
    static final String PATH = "/coffee-expert-agent";
    static final int PICK_FILE = 1;

    WebView web;
    FrameLayout root;
    ValueCallback<Uri[]> pending;
    boolean capturing;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        boolean night = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
                == Configuration.UI_MODE_NIGHT_YES;
        int bg = night ? Color.parseColor("#17120e") : Color.parseColor("#f6f3ef");

        root = new FrameLayout(this);
        root.setBackgroundColor(bg);
        web = new WebView(this);
        web.setBackgroundColor(bg);
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        setContentView(root);
        fitBars(root, night);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);          // localStorage: ตั้งค่า ภาษา โควตา คิวบาริสต้า
        s.setDatabaseEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);         // รูปที่เลือกจากเครื่อง (📷)
        s.setUserAgentString(s.getUserAgentString() + " CoffeeExpertAgentAndroid/11.0");

        web.addJavascriptInterface(new Bar(), "CEABar");   // ใช้แค่บอกสีพื้นหน้าเว็บ ไม่มีข้อมูลผู้ใช้
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView v, String url) {
                // สีแถบสถานะ/แถบนำทาง = สีพื้นของหน้าเว็บ (เปลี่ยนตามโหมดมืด/สว่างที่เลือกในเว็บ)
                v.evaluateJavascript("(function(){if(!window.CEABar)return;var t=0;function s(){clearTimeout(t);t=setTimeout(function(){"
                        + "CEABar.set(getComputedStyle(document.body).backgroundColor)},50)}s();"
                        + "var o=new MutationObserver(s);o.observe(document.documentElement,{attributes:true});"
                        + "o.observe(document.body,{attributes:true})})()", null);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                boolean inside = "https".equals(u.getScheme()) && HOST.equals(u.getHost())
                        && u.getPath() != null && u.getPath().startsWith(PATH);
                if (inside) return false;
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                } catch (ActivityNotFoundException ignored) { }
                return true;
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) v.loadDataWithBaseURL(null, offlinePage(), "text/html", "utf-8", null);
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (pending != null) pending.onReceiveValue(null);
                pending = cb;
                capturing = p.isCaptureEnabled();
                try {
                    if (capturing) {               // <input capture> = "ถ่ายรูป" → เปิดกล้องตรง ๆ
                        CaptureProvider.file(MainActivity.this).delete();
                        Intent cam = new Intent(android.provider.MediaStore.ACTION_IMAGE_CAPTURE);
                        cam.putExtra(android.provider.MediaStore.EXTRA_OUTPUT, CaptureProvider.uri(MainActivity.this));
                        cam.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        startActivityForResult(cam, PICK_FILE);
                    } else startActivityForResult(p.createIntent(), PICK_FILE);
                } catch (ActivityNotFoundException e) {
                    pending = null;
                    return false;
                }
                return true;
            }
        });

        if (Build.VERSION.SDK_INT >= 33) {        // Android 16 + targetSdk 36 ไม่เรียก onBackPressed แล้ว
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::handleBack);
        }
        if (saved == null) CaptureProvider.file(this).delete();   // ไม่เก็บรูปค้างข้ามการเปิดแอป
        if (saved != null) web.restoreState(saved);
        else web.loadUrl(HOME);
    }

    /** targetSdk 35+ บังคับวาดเต็มจอ — เว้นที่ให้แถบสถานะ/แถบนำทาง/คีย์บอร์ด ไม่ให้ทับช่องพิมพ์ */
    void fitBars(View root, boolean night) {
        if (Build.VERSION.SDK_INT < 30) return;
        getWindow().setDecorFitsSystemWindows(false);
        root.setOnApplyWindowInsetsListener((v, in) -> {
            android.graphics.Insets b = in.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime()
                    | WindowInsets.Type.displayCutout());
            v.setPadding(b.left, b.top, b.right, b.bottom);
            return WindowInsets.CONSUMED;
        });
        WindowInsetsController c = getWindow().getInsetsController();
        if (c != null) {
            int light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                    | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            c.setSystemBarsAppearance(night ? 0 : light, light);
        }
    }

    class Bar {
        @JavascriptInterface
        public void set(String css) {
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("(\\d+)\\D+(\\d+)\\D+(\\d+)").matcher(css == null ? "" : css);
            if (!m.find()) return;
            int r = Integer.parseInt(m.group(1)), g = Integer.parseInt(m.group(2)), b = Integer.parseInt(m.group(3));
            boolean dark = (0.299 * r + 0.587 * g + 0.114 * b) < 140;
            runOnUiThread(() -> {
                root.setBackgroundColor(Color.rgb(r, g, b));
                if (Build.VERSION.SDK_INT >= 30 && getWindow().getInsetsController() != null) {
                    int light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                            | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                    getWindow().getInsetsController().setSystemBarsAppearance(dark ? 0 : light, light);
                }
            });
        }
    }

    String offlinePage() {
        return "<html><head><meta name=viewport content='width=device-width,initial-scale=1'></head>"
                + "<body style='font-family:sans-serif;background:#17120e;color:#f3e9df;padding:32px;text-align:center'>"
                + "<h2>☕ Coffee Expert Agent</h2>"
                + "<p>Connect to the internet for the first launch, then most features work offline.</p>"
                + "<p>เปิดครั้งแรกต้องต่ออินเทอร์เน็ต หลังจากนั้นใช้ออฟไลน์ได้เกือบทุกอย่าง</p>"
                + "<p><a style='color:#d9a273;font-size:18px' href='" + HOME + "'>Try again / ลองใหม่</a></p>"
                + "</body></html>";
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == PICK_FILE && pending != null) {
            if (capturing) {
                boolean ok = res == RESULT_OK && CaptureProvider.file(this).length() > 0;
                pending.onReceiveValue(ok ? new Uri[]{CaptureProvider.uri(this)} : null);
            } else pending.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(res, data));
            pending = null;
            return;
        }
        super.onActivityResult(req, res, data);
    }

    /** ปุ่มย้อนกลับ: ปิด pop-up ของเว็บ (<dialog>) ก่อน → ถอยหน้า → ออกจากแอป */
    void handleBack() {
        web.evaluateJavascript(
                "(function(){var d=[...document.querySelectorAll('dialog[open]')].pop();"
                        + "if(d){d.close();return 'closed'}return ''})()",
                r -> {
                    if (r != null && r.contains("closed")) return;
                    if (web.canGoBack()) web.goBack();
                    else finish();
                });
    }

    @Override
    public void onBackPressed() { handleBack(); }   // Android ≤ 12 (13+ ใช้ OnBackInvokedCallback ใน onCreate)

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    protected void onPause() { super.onPause(); web.onPause(); }

    @Override
    protected void onResume() { super.onResume(); web.onResume(); }
}
