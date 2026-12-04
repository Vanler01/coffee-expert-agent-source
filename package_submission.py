"""สร้างชุดส่งงาน — มีแค่ตัวแอป ไม่มีไฟล์ .md / โน้ตการพัฒนา / ซอร์สโค้ด

    python package_submission.py
    → ../coffee_expert_agent_ส่งงาน/Coffee Expert Agent - macOS.zip

ขั้นตอน (หยุดทันทีถ้าข้อไหนไม่ผ่าน)
  1. check.py ต้องผ่านหมด และ .app ต้อง build หลังแก้ซอร์สครั้งล่าสุด
  2. ก๊อป .app ไปโฟลเดอร์ชั่วคราว แล้ว
       - ฐานความรู้ data/**/*.md → .txt (เนื้อหาเหมือนเดิม แอปอ่านได้ทั้งสองแบบ ชื่ออ้างอิงไม่เปลี่ยน)
       - LICENSE.md ของไลบรารี → LICENSE.txt (สัญญาอนุญาตบังคับให้แนบไปด้วย จึงเปลี่ยนแค่นามสกุล)
       - .md อื่นของไลบรารี (README, api.md ฯลฯ) → ลบ
  3. เซ็นแอปใหม่ (ad-hoc) เพราะแก้ไฟล์ในแอปแล้วลายเซ็นเดิมใช้ไม่ได้ → ตรวจลายเซ็น
  4. zip ด้วย ditto → ตรวจว่าใน zip ไม่มี .md สักไฟล์ → แตกออกมาเปิดจริงในโฟลเดอร์ชั่วคราว ถามคำถามทดสอบ
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = ROOT / "build" / "dist" / "Coffee Expert Agent.app"
OUT_DIR = ROOT.parent / "coffee_expert_agent_ส่งงาน"
OUT = OUT_DIR / "Coffee Expert Agent - macOS.zip"
NAME = "Coffee Expert Agent.app"


def fill_version(text: str) -> str:
    """ใส่เลขเวอร์ชันจาก config.py แทน {VERSION} ใน README — กันลืมแก้มือ (เคยค้างเป็น v4 ถึง v8)"""
    import config
    out = text.replace("{VERSION}", config.VERSION)
    if "{VERSION}" in out or config.VERSION not in out:
        die("README ไม่มีเลขเวอร์ชัน")
    return out


def die(msg: str) -> None:
    print("❌ " + msg)
    sys.exit(1)


def strip_md(app: Path) -> dict:
    res = app / "Contents" / "Resources"
    counts = {"txt": 0, "license": 0, "removed": 0}
    for md in sorted(app.rglob("*")):
        if md.suffix.lower() != ".md" or not md.is_file() or md.is_symlink():
            continue
        if res / "data" in md.parents:
            md.rename(md.with_suffix(".txt"))
            counts["txt"] += 1
        elif md.stem.upper().startswith(("LICENSE", "LICENCE", "NOTICE", "COPYING")):
            md.rename(md.with_suffix(".txt"))
            counts["license"] += 1
        else:
            md.unlink()
            counts["removed"] += 1
    return counts


def smoke_test(zip_path: Path) -> dict:
    """แตก zip แล้วเปิดแอปจริง (โฟลเดอร์ผู้ใช้ชั่วคราว ไม่เปิดเบราว์เซอร์) แล้วถามคำถามที่ตอบในเครื่อง"""
    tmp = Path(tempfile.mkdtemp())
    subprocess.run(["ditto", "-x", "-k", str(zip_path), str(tmp)], check=True)
    v = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(tmp / NAME)], capture_output=True, text=True)
    if v.returncode:
        die("ลายเซ็นเสียหลังแตก zip: " + v.stderr.strip())
    exe = tmp / NAME / "Contents" / "MacOS" / "Coffee Expert Agent"
    env = {**os.environ, "BROWSER": "true", "COFFEE_AGENT_HOME": str(tmp / "home")}
    proc = subprocess.Popen([str(exe)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        port = None
        for _ in range(40):
            time.sleep(1)
            out = subprocess.run(["lsof", "-nP", "-a", "-p", str(proc.pid), "-iTCP", "-sTCP:LISTEN"],
                                 capture_output=True, text=True).stdout.splitlines()[1:]
            if out:
                port = out[0].split()[8].rsplit(":", 1)[-1]
                break
        if not port:
            die("แอปในชุดส่งงานเปิดไม่ขึ้น")
        base = f"http://127.0.0.1:{port}"
        status = json.load(urllib.request.urlopen(base + "/api/status"))
        req = urllib.request.Request(base + "/api/chat", method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"message": "อยากชงโคลด์บรูว์ ใช้อัตราส่วนเท่าไหร่"}).encode())
        chat = json.load(urllib.request.urlopen(req))
        src = urllib.request.urlopen(base + "/api/source?label=" + urllib.parse.quote("coffee/brewing.md § Cold Brew"))
        return {"version": status.get("version"), "chunks": status.get("chunks"),
                "quick": status.get("quick_topics"), "seed": status.get("seeded_answers"),
                "answer": (chat.get("card") or {}).get("title"), "source_ok": bool(json.load(src).get("text"))}
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    import urllib.parse  # noqa: F401  (ใช้ใน smoke_test)
    if not APP.exists():
        die("ยังไม่มี .app — รัน CLOSE_APP=1 bash build/build_macos.sh ก่อน")
    sys.path.insert(0, str(ROOT))
    from release import stale_sources
    if stale := stale_sources(APP):
        die("แก้ซอร์สหลัง build .app ล่าสุด — build ใหม่ก่อน: " + ", ".join(stale[:8]))
    print("1/4 ตรวจ check.py …", flush=True)
    if subprocess.run([sys.executable, "check.py"], cwd=ROOT, capture_output=True).returncode:
        die("check.py ไม่ผ่าน — รัน python check.py ดูรายละเอียด")

    print("2/4 ก๊อปแอปแล้วเอา .md ออก …", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / NAME
        subprocess.run(["ditto", str(APP), str(app)], check=True)
        counts = strip_md(app)
        print(f"    ฐานความรู้ → .txt {counts['txt']} ไฟล์ · LICENSE → .txt {counts['license']} · ลบเอกสารไลบรารี {counts['removed']}")

        print("3/4 เซ็นแอปใหม่ + ตรวจลายเซ็น …", flush=True)
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True, capture_output=True)
        v = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], capture_output=True, text=True)
        if v.returncode:
            die("ลายเซ็นไม่ผ่าน: " + v.stderr.strip())

        OUT_DIR.mkdir(parents=True, exist_ok=True)
        if OUT.exists():
            OUT.unlink()
        # --norsrc: ไม่ใส่ __MACOSX (ข้อมูลเสริมของ macOS ~3,800 ไฟล์ที่โปรแกรมแตกไฟล์อื่น/Windows จะเห็นเป็นขยะ)
        # ลายเซ็นของแอปอยู่ในไฟล์ปกติ (_CodeSignature + ตัวโปรแกรม) จึงไม่หาย — ตรวจซ้ำหลังแตก zip ในขั้น 4
        subprocess.run(["ditto", "-c", "-k", "--norsrc", "--keepParent", str(app), str(OUT)], check=True)
    # DATA-MAP.html: แผนที่ข้อมูล + แผนภาพ (เปิดออฟไลน์ได้) — สร้างใหม่จากข้อมูลปัจจุบันทุกครั้ง
    if subprocess.run([sys.executable, str(ROOT / "build" / "release-texts" / "make_data_map.py")], cwd=ROOT).returncode:
        die("make_data_map.py รันไม่ผ่าน")
    # README.txt ข้างแอป: บอกว่าคืออะไร ทำงานอย่างไร ทำไม macOS เตือน (ไม่ใช่ไวรัส)
    with zipfile.ZipFile(OUT, "a", zipfile.ZIP_DEFLATED) as z:
        z.write(ROOT / "build" / "release-texts" / "DATA-MAP.html", "DATA-MAP.html")
        z.writestr("README.txt", fill_version((ROOT / "build" / "release-texts" / "README-macos.txt").read_text(encoding="utf-8")))
        z.write(ROOT / "build" / "release-texts" / "HOW-IT-WORKS-macos.txt", "HOW-IT-WORKS.txt")

    names = zipfile.ZipFile(OUT).namelist()
    mds = [n for n in names if n.lower().endswith(".md")]
    if mds:
        die(f"ยังมี .md ใน zip {len(mds)} ไฟล์: {mds[:5]}")
    tops = sorted({n.split("/")[0] for n in names})
    if tops != sorted([NAME, "README.txt", "HOW-IT-WORKS.txt", "DATA-MAP.html"]):
        die(f"ใน zip ควรมีแค่ {NAME} + README.txt + HOW-IT-WORKS.txt + DATA-MAP.html แต่เจอ {tops}")

    print("4/4 แตก zip แล้วเปิดแอปทดสอบจริง …", flush=True)
    r = smoke_test(OUT)
    if not (r["chunks"] and r["answer"] and r["source_ok"]):
        die(f"แอปในชุดส่งงานทำงานไม่ครบ: {r}")
    print(f"✅ {OUT}  ({OUT.stat().st_size / 1e6:.1f} MB)")
    print(f"   ใน zip มีแค่ {NAME} · ไม่มี .md · {r['version']} · ฐานความรู้ {r['chunks']} ก้อน · "
          f"ตอบทันที {r['quick']} หัวข้อ · คำตอบเตรียมไว้ {r['seed']} · ทดสอบถาม: {r['answer']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
