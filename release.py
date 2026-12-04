"""เก็บเวอร์ชันของโปรแกรม → ../coffee_expert_agent_versions/<vN>_<วันที่>/

    python release.py "สรุปว่าเปลี่ยนอะไร"          เก็บเวอร์ชันปัจจุบัน (เลขจาก config.VERSION) — ต้อง build .app ก่อน
    python release.py --list                         ดูเวอร์ชันที่เก็บไว้

ในแต่ละโฟลเดอร์มี
    source.zip   ซอร์สโค้ดทั้งหมด (ไม่มี .env / .venv / build / log / โควตา / cache ของผู้ใช้)
    app.zip      Coffee Expert Agent.app (แตก zip แล้วดับเบิลคลิกได้เลย)
และสรุปทุกเวอร์ชันอยู่ใน VERSIONS.md ของโฟลเดอร์นั้น

เก็บไว้นอกโปรเจกต์ ไม่ให้ zip ส่งงานใหญ่ขึ้น · ไม่ทับเวอร์ชันเดิม (ต้องเปลี่ยนเลขใน config.py ก่อน หรือใช้ --force)
ตัวเลือกเก็บย้อนหลังจากของที่มีอยู่แล้ว: --version v1 --date 2026-09-18 --src <โฟลเดอร์> --app <ไฟล์ .app>
"""
import argparse
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STORE = ROOT.parent / "coffee_expert_agent_versions"
APP = ROOT / "build" / "dist" / "Coffee Expert Agent.app"

# ห้ามติดไปกับ source.zip — ความลับ/ของเฉพาะเครื่อง/ไฟล์ชั่วคราว
SKIP_DIRS = {".venv", "venv", "__pycache__", "logs", ".pytest_cache", ".ruff_cache", "นำเสนอ"}   # นำเสนอ/ = สไลด์+ภาพ ไม่ใช่ซอร์ส (PDF 55 MB)
SKIP_PATHS = {"build/dist", "build/work", "build/.buildenv"}
SKIP_FILES = {".env", "bundled.env", "quota.json", "answer_cache.json", "long_term_memory.json", ".DS_Store",
              "verdict_log.jsonl", "feedback.jsonl"}


def _skip(rel: Path) -> bool:
    parts = rel.parts
    if any(p in SKIP_DIRS for p in parts):
        return True
    if any(str(rel).startswith(s) for s in SKIP_PATHS):
        return True
    return rel.name in SKIP_FILES or (rel.name.startswith("embeddings_") and rel.suffix == ".json")


def zip_source(src: Path, dest: Path) -> int:
    n = 0
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(src.rglob("*")):
            rel = path.relative_to(src)
            if path.is_file() and not _skip(rel):
                z.write(path, Path("coffee_expert_agent") / rel)
                n += 1
    return n


def zip_app(app: Path, dest: Path) -> None:
    # ditto เก็บ bundle ของ macOS ครบ (สิทธิ์รันไฟล์ ลิงก์ภายใน) — zip ธรรมดาทำให้แอปเปิดไม่ขึ้น
    # ข้างใน zip ใช้ชื่อมาตรฐานเสมอ แม้ไฟล์ต้นทางจะชื่ออื่น (เช่น สำเนาสำรองที่ตั้งชื่อเป็นวันที่)
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        named = Path(tmp) / "Coffee Expert Agent.app"
        subprocess.run(["ditto", str(app), str(named)], check=True)
        subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(named), str(dest)], check=True)


# สคริปต์สำหรับพัฒนา ไม่ได้อยู่ในตัวแอป — แก้แล้วไม่ต้อง build ใหม่
DEV_TOOLS = {"release.py", "package_submission.py", "check.py", "bench.py", "prefetch.py"}


def stale_sources(app: Path) -> list[str]:
    """ไฟล์ที่แก้หลัง build .app ครั้งล่าสุด — ถ้ามี แปลว่าแอปไม่ตรงกับซอร์สที่จะเก็บ"""
    built = (app / "Contents" / "MacOS" / "Coffee Expert Agent").stat().st_mtime
    files = [*ROOT.glob("*.py"), *ROOT.glob("providers/*.py"), *(ROOT / "ui").rglob("*"), *(ROOT / "data").rglob("*")]
    return [str(p.relative_to(ROOT)) for p in files
            if p.is_file() and not _skip(p.relative_to(ROOT)) and p.name not in DEV_TOOLS and p.stat().st_mtime > built]


def size(p: Path) -> str:
    return f"{p.stat().st_size / 1e6:.1f} MB"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("note", nargs="?", default="", help="สรุปว่าเวอร์ชันนี้เปลี่ยนอะไร")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--version"), ap.add_argument("--date")
    ap.add_argument("--src", type=Path), ap.add_argument("--app", type=Path)
    ap.add_argument("--force", action="store_true", help="ทับโฟลเดอร์เวอร์ชันเดิม")
    args = ap.parse_args()

    if args.list:
        for d in sorted(STORE.glob("v*_*")):
            print(f"  {d.name}: " + ", ".join(f"{f.name} {size(f)}" for f in sorted(d.glob("*.zip"))))
        return 0

    import config
    version = args.version or config.VERSION
    date = args.date or time.strftime("%Y-%m-%d")
    backfill = args.src is not None or args.app is not None     # เก็บย้อนหลัง: ใช้เฉพาะของที่ให้มา ไม่เติมของปัจจุบันเอง
    src, app = (args.src, args.app) if backfill else (ROOT, APP)
    if args.src is None and args.app is None and APP.exists():
        stale = stale_sources(APP)
        if stale:
            print("!! แก้ไฟล์หลัง build .app ล่าสุด — build ใหม่ก่อน (CLOSE_APP=1 bash build/build_macos.sh):")
            print("   " + ", ".join(stale[:10]))
            return 1
    out = STORE / f"{version}_{date}"
    if out.exists() and not args.force:
        print(f"!! มี {out.name} แล้ว — เปลี่ยน VERSION ใน config.py ก่อน หรือใช้ --force")
        return 1
    out.mkdir(parents=True, exist_ok=True)
    lines = [f"\n## {version} — {date}", ""]
    if args.note:
        lines.append(args.note)
    if src and src.exists():
        n = zip_source(src, out / "source.zip")
        lines.append(f"- `source.zip` — ซอร์ส {n} ไฟล์ · {size(out / 'source.zip')}")
    else:
        lines.append("- ไม่มีซอร์สของเวอร์ชันนี้ (ไม่ได้เก็บไว้ตอนนั้น)")
    if app and app.exists():
        zip_app(app, out / "app.zip")
        lines.append(f"- `app.zip` — Coffee Expert Agent.app · {size(out / 'app.zip')}")
    log = STORE / "VERSIONS.md"
    if not log.exists():
        log.write_text("# เวอร์ชันของ coffee_expert_agent\n\n> สร้าง/เพิ่มด้วย `python release.py` · ใหม่สุดอยู่ล่าง\n"
                       "> ใช้: แตก `app.zip` แล้วดับเบิลคลิก (ครั้งแรกคลิกขวา > Open) · `source.zip` ต้องใส่ `.env` เอง\n",
                       encoding="utf-8")
    with log.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"เก็บ {out}")
    for z in sorted(out.glob("*.zip")):
        print(f"  {z.name} {size(z)}")
    return 0


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.exit(main())
