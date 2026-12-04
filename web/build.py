"""ประกอบเว็บเวอร์ชัน (PWA) → web/dist/  — ทุกไฟล์เป็นไฟล์นิ่ง เอาขึ้นโฮสต์ไหนก็ได้ (GitHub Pages)

    .venv/bin/python web/build.py              ประกอบ + เทสต์ (JS ต้องให้ผลตรงกับ Python ทุกข้อ)
    .venv/bin/python web/build.py --proxy http://127.0.0.1:8787   ใช้ตัวกลางอื่น (เช่นทดสอบในเครื่อง)

ขั้นตอน
  1. export_data.py → data.json (ฐานความรู้ หัวข้อ regex ข้อความ คำตอบเตรียมไว้ — จาก Python ตัวจริง)
  2. node test_engine.mjs + test_backend.mjs ต้องผ่าน
  3. ก๊อป ui/ (index.html ตัวเดียวกับแอปคอม + ใส่สคริปต์เว็บ) · engine.js · backend.js · ไอคอน · manifest · sw.js
  4. ไม่มีคีย์ในเว็บ — cfg.js มีแค่ลิงก์ตัวกลาง (CEA_PROXY_URL ใน .env) · ถ้าเจอข้อความหน้าตาเหมือนคีย์ Google build จะหยุด
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
DIST = WEB / "dist"

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect width="512" height="512" rx="112" fill="#2a1d15"/>
  <g transform="translate(256 256) rotate(-32) translate(-256 -256)">
    <ellipse cx="256" cy="256" rx="128" ry="178" fill="#8a5631"/>
    <ellipse cx="214" cy="184" rx="42" ry="64" fill="#a8703f" opacity=".6"/>
    <path d="M256 84 C192 170 320 248 256 334 C222 384 250 412 256 428" fill="none" stroke="#efd9b4"
          stroke-width="26" stroke-linecap="round"/>
  </g>
</svg>
"""


def env_key(name: str) -> str:
    env = ROOT / ".env"
    if not env.exists():
        return ""
    for ln in env.read_text(encoding="utf-8").splitlines():
        if ln.startswith(name + "="):
            return ln.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def render_png(svg: Path, size: int, out: Path) -> None:
    tmp = out.parent / "_ql"
    tmp.mkdir(exist_ok=True)
    subprocess.run(["qlmanage", "-t", "-s", str(size), "-o", str(tmp), str(svg)], check=True, capture_output=True)
    shutil.move(str(tmp / (svg.name + ".png")), out)
    shutil.rmtree(tmp, ignore_errors=True)
    subprocess.run(["sips", "-z", str(size), str(size), str(out)], check=True, capture_output=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--proxy", default=None, help="ลิงก์ตัวกลาง (ค่าเริ่มต้น CEA_PROXY_URL ใน .env)")
    ap.add_argument("--out", type=Path, default=DIST)
    args = ap.parse_args()
    py = sys.executable

    print("1/4 ส่งออกข้อมูลจาก Python", flush=True)
    subprocess.run([py, str(WEB / "export_data.py")], check=True)
    print("2/4 เทสต์ JS เทียบกับ Python", flush=True)
    for t in ("test_engine.mjs", "test_backend.mjs"):
        r = subprocess.run(["node", str(WEB / t)], capture_output=True, text=True)
        print("    " + (r.stdout.strip().splitlines() or ["?"])[-1])
        if r.returncode:
            print(r.stdout[-2000:])
            return 1

    print("3/4 ประกอบไฟล์", flush=True)
    out = args.out
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    sys.path.insert(0, str(ROOT))
    import static_files                       # รายการเดียวกับ server.py
    for f in static_files.WEB_COPY:
        (out / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "ui" / f, out / f)
    for f in ("engine.js", "backend.js"):
        shutil.copy2(WEB / f, out / f)
    shutil.copy2(WEB / "build" / "data.json", out / "data.json")
    how = ROOT / "build" / "release-texts" / "HOW-IT-WORKS-web.txt"          # BOM = เบราว์เซอร์อ่านภาษาไทยถูกแน่
    how_txt = how.read_text(encoding="utf-8")
    (out / "how-it-works.txt").write_bytes(how_txt.encode("utf-8-sig"))
    (out / "icon.svg").write_text(ICON_SVG, encoding="utf-8")
    for size, name in ((512, "icon-512.png"), (192, "icon-192.png"), (180, "apple-touch-icon.png")):
        render_png(out / "icon.svg", size, out / name)

    # ไม่ฝังคีย์ในเว็บเด็ดขาด — คีย์ที่ฝังในเว็บสาธารณะถูก Google ลบอัตโนมัติใน 7 นาที (3 ต.ค. 2569)
    # เว็บรู้แค่ลิงก์ของตัวกลาง (Cloudflare Worker ใน web/worker) ซึ่งถือคีย์ไว้ฝั่งเซิร์ฟเวอร์
    proxy = (args.proxy if args.proxy is not None else env_key("CEA_PROXY_URL")).rstrip("/")
    (out / "cfg.js").write_text("// ลิงก์ตัวกลางที่ถือคีย์ Gemini (web/worker) — ไม่มีคีย์ในเว็บ\n"
                                f"window.CEA_PROXY = {json.dumps(proxy)};\n", encoding="utf-8")

    data = json.loads((out / "data.json").read_text(encoding="utf-8"))
    manifest = {
        "name": "Coffee Expert Agent", "short_name": "Coffee Agent", "lang": "th",
        "description": "ผู้ช่วยตอบคำถามเรื่องกาแฟ",
        "start_url": "./", "scope": "./", "display": "standalone",
        "background_color": "#17120e", "theme_color": "#2a1d15",
        "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
                  {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
                  {"src": "icon.svg", "sizes": "any", "type": "image/svg+xml"}],
    }
    (out / "manifest.webmanifest").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
    head = ('<link rel="manifest" href="manifest.webmanifest">\n'
            '<link rel="apple-touch-icon" href="apple-touch-icon.png">\n'
            '<meta name="theme-color" content="#2a1d15">\n'
            '<meta name="apple-mobile-web-app-capable" content="yes">\n'
            '<meta name="mobile-web-app-capable" content="yes">\n'
            '<meta name="apple-mobile-web-app-title" content="Coffee Agent">\n')
    html = html.replace('<link rel="icon" type="image/svg+xml" href="favicon.svg">',
                        '<link rel="icon" type="image/svg+xml" href="favicon.svg">\n' + head, 1)
    marker = '<script src="panels.js"></script>'
    if marker not in html:
        print("!! หา <script src=\"panels.js\"> ใน index.html ไม่เจอ")
        return 1
    html = html.replace(marker, marker + '\n<script src="cfg.js"></script>\n<script src="engine.js"></script>\n'
                        '<script src="backend.js"></script>', 1)
    (out / "index.html").write_text(html, encoding="utf-8")

    files = sorted(p.name for p in out.iterdir() if p.is_file())
    stamp = hashlib.sha1("".join(hashlib.sha1((out / f).read_bytes()).hexdigest() for f in files).encode()).hexdigest()[:10]
    # network-first: ต่อเน็ตอยู่ = ได้ไฟล์ล่าสุดเสมอ · ออฟไลน์ = ใช้ cache
    # (เดิม cache-first → คนที่เคยเปิดรุ่นเก่าได้หน้าเก่าที่ยังไม่มีตัวกลาง ขึ้น "ยังไม่ได้ตั้งค่า API key" · แก้ 4 ต.ค. 2569)
    # install ใช้ cache:"reload" ไม่ให้หยิบไฟล์เก่าจาก HTTP cache ของเบราว์เซอร์ (GitHub Pages ตั้ง max-age 10 นาที)
    sw = f"""// ใช้งานออฟไลน์ได้: เก็บไฟล์ของเว็บไว้ในเครื่อง (ส่วน AI ยังต้องต่อเน็ต) · สร้างโดย web/build.py
const CACHE = "cea-{stamp}";
const FILES = {json.dumps(["./"] + files)};
self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE)
  .then((c) => c.addAll(FILES.map((f) => new Request(f, {{ cache: "reload" }})))).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {{
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;     // Gemini/ตัวกลาง/รูป ไม่ผ่าน cache นี้
  e.respondWith(fetch(e.request, {{ cache: "no-cache" }}).then((res) => {{
    if (res.ok) {{ const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }}
    return res;
  }}).catch(() => caches.match(e.request, {{ ignoreSearch: true }}).then((hit) => hit || caches.match("./"))));
}});
"""
    (out / "sw.js").write_text(sw, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    # open source (4 ธ.ค. 2569): repo เว็บมี license เดียวกับ source (github.com/Vanler01/CoffeeExpertAgent)
    for f in ("LICENSE", "LICENSE-DATA", "THIRD_PARTY_NOTICES"):
        shutil.copy2(ROOT / f, out / f)

    print("4/4 ตรวจ", flush=True)
    bad = [p.name for p in out.rglob("*") if p.suffix.lower() == ".md"]
    if bad:
        print("!! มีไฟล์ .md:", bad)
        return 1
    import re as _re
    blob = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in out.rglob("*") if p.is_file())
    secrets = [env_key(n) for n in ("GEMINI_API_KEY", "GEMINI_WEB_API_KEY") if env_key(n)]
    if _re.search(r"AIza[0-9A-Za-z_\-]{20,}", blob) or any(k in blob for k in secrets):
        print("!! พบสิ่งที่หน้าตาเหมือนคีย์ Google ในไฟล์เว็บ — หยุด ไม่ deploy")
        return 1
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"✅ {out} · {len(files)} ไฟล์ · {size / 1e3:.0f} KB · {data['version']} · ฐานความรู้ {len(data['chunks'])} ก้อน · "
          + (f"ตัวกลาง {proxy}" if proxy else "ไม่มีตัวกลาง (CEA_PROXY_URL ไม่มีใน .env → ส่วน AI ผู้ใช้ต้องใส่คีย์เอง)") + " · ไม่มีคีย์ในเว็บ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
