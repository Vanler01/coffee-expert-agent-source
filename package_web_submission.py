"""สร้างชุดส่งงานแบบเว็บ — ไม่มีตัวแอป มีแค่ลิงก์เว็บ + คำอธิบาย + QR ให้สแกนเปิดบนมือถือ

    .venv/bin/python package_web_submission.py
    → ../coffee_expert_agent_ส่งงาน/Coffee Expert Agent - Web.zip

ข้างใน zip (แบน ไม่มีโฟลเดอร์ครอบ)
    README.txt        ← build/release-texts/README-web.txt
    HOW-IT-WORKS.txt  ← build/release-texts/HOW-IT-WORKS-web.txt (สร้างใหม่ด้วย make_how_it_works.py ทุกครั้ง)
    QR.png            ← build/release-texts/qr-web.png (สร้างใหม่จากลิงก์ใน README ถ้ามีไลบรารี qrcode)
    DATA-MAP.html     ← build/release-texts/make_data_map.py (แผนที่ข้อมูล + แผนภาพ เปิดออฟไลน์ได้)

ไฟล์ .txt เขียนเป็น UTF-8 มี BOM + CRLF ให้ Notepad ทุกรุ่นเปิดภาษาไทยถูก (เหมือนชุด Windows)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEXTS = ROOT / "build" / "release-texts"
OUT_DIR = ROOT.parent / "coffee_expert_agent_ส่งงาน"
OUT = OUT_DIR / "Coffee Expert Agent - Web.zip"
SOURCES = {"README.txt": TEXTS / "README-web.txt", "HOW-IT-WORKS.txt": TEXTS / "HOW-IT-WORKS-web.txt",
           "QR.png": TEXTS / "qr-web.png", "DATA-MAP.html": TEXTS / "DATA-MAP.html"}
KEY = re.compile(r"AIza[0-9A-Za-z_-]{20,}")
# ถอด QR ด้วย CoreImage ของ macOS (มีในเครื่องอยู่แล้ว ไม่ต้องลงอะไรเพิ่ม)
SWIFT_QR = """import CoreImage
let img = CIImage(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))!
let d = CIDetector(ofType: CIDetectorTypeQRCode, context: nil, options: nil)!
for f in d.features(in: img) { print((f as! CIQRCodeFeature).messageString ?? "") }
"""


def die(msg: str) -> None:
    print("❌ " + msg)
    sys.exit(1)


def make_qr(url: str) -> str:
    try:
        import qrcode
    except ImportError:
        return "ไม่มีไลบรารี qrcode — ใช้ qr-web.png เดิม (ไม่ได้สร้างใหม่)"
    qrcode.make(url, border=2).save(TEXTS / "qr-web.png")
    return "สร้าง qr-web.png ใหม่จากลิงก์แล้ว"


def decode_qr(png: Path) -> str | None:
    """คืนข้อความใน QR หรือ None ถ้าในเครื่องไม่มีตัวถอด QR เลย"""
    if shutil.which("zbarimg"):
        r = subprocess.run(["zbarimg", "-q", "--raw", str(png)], capture_output=True, text=True)
        return r.stdout.strip()
    if shutil.which("swift"):
        with tempfile.NamedTemporaryFile("w", suffix=".swift", delete=False) as f:
            f.write(SWIFT_QR)
        try:
            r = subprocess.run(["swift", f.name, str(png)], capture_output=True, text=True, timeout=120)
            return r.stdout.strip() if r.returncode == 0 else None
        finally:
            Path(f.name).unlink(missing_ok=True)
    return None


def main() -> int:
    print("1/4 สร้าง HOW-IT-WORKS ใหม่ …", flush=True)
    if subprocess.run([sys.executable, str(TEXTS / "make_how_it_works.py")], cwd=ROOT).returncode:
        die("make_how_it_works.py รันไม่ผ่าน")
    if subprocess.run([sys.executable, str(TEXTS / "make_data_map.py")], cwd=ROOT).returncode:
        die("make_data_map.py รันไม่ผ่าน")
    if missing := [str(p) for p in SOURCES.values() if not p.exists()]:
        die("ไม่มีไฟล์ต้นฉบับ: " + ", ".join(missing))
    import config                                    # README ใส่เลขเวอร์ชันจาก config.py แทน {VERSION}
    texts = {n: p.read_text(encoding="utf-8").replace("{VERSION}", config.VERSION) for n, p in SOURCES.items() if n.endswith(".txt")}
    if config.VERSION not in texts["README.txt"]:
        die("README-web.txt ไม่มีเลขเวอร์ชัน ({VERSION})")
    for n, t in texts.items():
        if KEY.search(t):
            die(f"เจอคีย์ Gemini (AIza…) ใน {SOURCES[n].name} — ลบออกก่อนส่ง")
    m = re.search(r"https://\S+", texts["README.txt"])
    if not m:
        die("ไม่เจอลิงก์เว็บใน README-web.txt")
    url = m.group(0)

    print("2/4 QR …", flush=True)
    print("    " + make_qr(url))

    print("3/4 zip …", flush=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "stage"
        stage.mkdir()
        for n, t in texts.items():
            (stage / n).write_bytes(t.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig"))
        shutil.copy2(SOURCES["QR.png"], stage / "QR.png")
        shutil.copy2(SOURCES["DATA-MAP.html"], stage / "DATA-MAP.html")
        part = OUT_DIR / ".Coffee Expert Agent - Web.zip.part"   # โฟลเดอร์เดียวกับปลายทาง → os.replace ย้ายทีเดียวจบ
        part.unlink(missing_ok=True)
        # --norsrc: ไม่มี __MACOSX · ไม่ใส่ --keepParent → ไฟล์อยู่ชั้นบนสุดของ zip (แบน)
        subprocess.run(["ditto", "-c", "-k", "--norsrc", str(stage), str(part)], check=True)
        names = sorted(zipfile.ZipFile(part).namelist())
        if names != sorted(SOURCES):
            part.unlink()
            die(f"ใน zip ควรมีแค่ {sorted(SOURCES)} แต่เจอ {names}")
        os.replace(part, OUT)   # เขียนเสร็จแล้วค่อยย้ายมาทับ — ไม่มี zip ครึ่ง ๆ

    print("4/4 ตรวจ QR ใน zip …", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "QR.png"
        png.write_bytes(zipfile.ZipFile(OUT).read("QR.png"))
        got = decode_qr(png)
    if got is None:
        qr_note = "ไม่มีตัวถอด QR ในเครื่อง (zbarimg/swift) — ยังไม่ได้ตรวจ QR"
    elif got == url:
        qr_note = f"QR ถอดได้ตรงลิงก์ {url}"
    else:
        die(f"QR ไม่ตรงลิงก์: ได้ {got!r} แต่ README คือ {url}")

    with zipfile.ZipFile(OUT) as z:
        sizes = " · ".join(f"{i.filename} {i.file_size:,} B" for i in z.infolist())
    print(f"✅ {OUT}  ({OUT.stat().st_size / 1e3:.1f} KB)")
    print(f"   {sizes} · {qr_note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
