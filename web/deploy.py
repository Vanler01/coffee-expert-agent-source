"""เอาเว็บเวอร์ชันขึ้น GitHub Pages → https://vanler01.github.io/coffee-expert-agent/

    python3 web/deploy.py          → push ขึ้น branch dev (พัฒนา/ลองก่อน · เว็บจริงไม่เปลี่ยน)
    python3 web/deploy.py --main   → push ขึ้น main = เว็บจริง (ทำเมื่อ Vanler สั่งเท่านั้น)

ทำทีละขั้น: build.py (มีเทสต์) → clone repo ลงโฟลเดอร์ชั่วคราว → แทนไฟล์ทั้งหมดด้วย web/dist → commit → push
→ เปิด GitHub Pages (ครั้งแรก) → รอจนเว็บอัปเดต → ตรวจว่าเปิดได้และ data.json เป็นรุ่นใหม่
ไม่สร้าง git ในโฟลเดอร์ Study (repo อยู่ในโฟลเดอร์ชั่วคราว ลบทิ้งหลัง push)
"""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

WEB = Path(__file__).resolve().parent
REPO = "Vanler01/coffee-expert-agent"
URL = "https://vanler01.github.io/coffee-expert-agent/"
TRAILER = ("Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
           "Claude-Session: https://claude.ai/code/session_01DnaCf7ovycKmxvA4Xx2P6y")


def sh(cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        print(f"!! {' '.join(cmd[:3])}: {r.stderr.strip()[-400:]}")
        sys.exit(1)
    return r


def main() -> int:
    branch = "main" if "--main" in sys.argv[1:] else "dev"
    print(f"เป้าหมาย: branch {branch}" + (" (เว็บจริง)" if branch == "main" else " (ยังไม่ขึ้นเว็บจริง)"))
    if subprocess.run([sys.executable, str(WEB / "build.py")]).returncode:
        print("!! build.py ไม่ผ่าน — ไม่ deploy")
        return 1
    dist = WEB / "dist"
    kb = json.loads((dist / "data.json").read_text(encoding="utf-8"))["kb_hash"]
    # sw.js มีลายนิ้วมือของทุกไฟล์ (รวม k.js) — ใช้ตรวจว่าเว็บอัปเดตครบ (data.json ไม่เปลี่ยนตอนเปลี่ยนแค่คีย์)
    stamp = next(ln for ln in (dist / "sw.js").read_text(encoding="utf-8").splitlines() if ln.startswith("const CACHE"))
    exists = sh(["gh", "repo", "view", REPO, "--json", "name"], check=False).returncode == 0
    if not exists:
        print(f"สร้าง repo สาธารณะ {REPO} (GitHub Pages ฟรีต้องเป็น public)")
        sh(["gh", "repo", "create", REPO, "--public",
            "--description", "Coffee Expert Agent — เว็บเวอร์ชัน (PWA) · source: github.com/Vanler01/CoffeeExpertAgent"])
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "site"
        r = sh(["gh", "repo", "clone", REPO, str(work), "--", "--branch", branch], check=False)
        if r.returncode:
            work.mkdir()
            sh(["git", "init", "-b", "main"], cwd=work)
            sh(["git", "remote", "add", "origin", f"https://github.com/{REPO}.git"], cwd=work)
        for p in work.iterdir():
            if p.name != ".git":
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in dist.iterdir():                             # กติกา Vanler: ห้าม push ไฟล์ .md
            if p.is_dir():
                shutil.copytree(p, work / p.name, ignore=shutil.ignore_patterns("*.md"))
            elif p.suffix.lower() != ".md":
                shutil.copy2(p, work / p.name)
        sh(["git", "add", "-A"], cwd=work)
        md = [ln for ln in sh(["git", "diff", "--cached", "--name-only"], cwd=work).stdout.splitlines() if ln.lower().endswith(".md")]
        if md:
            print("!! มีไฟล์ .md จะถูก push — หยุด:", md)
            return 1
        if not sh(["git", "status", "--porcelain"], cwd=work).stdout.strip():
            print("ไม่มีอะไรเปลี่ยน — ไม่ต้อง push")
        else:
            msg = f"Deploy web version ({kb})\n\nBuilt by web/build.py from coffee_expert_agent.\n\n{TRAILER}"
            sh(["git", "commit", "-m", msg], cwd=work)
            sh(["git", "branch", "-M", branch], cwd=work)
            sh(["git", "push", "-u", "origin", branch], cwd=work)
            print(f"push แล้ว → {branch}")
    if branch != "main":
        print(f"ลองดูโค้ดบน dev: https://github.com/{REPO}/tree/dev · ขึ้นเว็บจริง: python3 web/deploy.py --main")
        return 0
    if sh(["gh", "api", f"repos/{REPO}/pages"], check=False).returncode:
        print("เปิด GitHub Pages (main /)")
        sh(["gh", "api", "-X", "POST", f"repos/{REPO}/pages", "-f", "source[branch]=main", "-f", "source[path]=/"])
    print("รอ GitHub Pages อัปเดต …", flush=True)
    for _ in range(60):
        time.sleep(10)
        try:
            live = urllib.request.urlopen(URL + "sw.js?x=" + str(time.time()), timeout=15).read().decode("utf-8")
            if stamp in live:
                html = urllib.request.urlopen(URL, timeout=15).read().decode("utf-8")
                ok = "backend.js" in html and "manifest.webmanifest" in html
                print(("✅ " if ok else "!! ") + URL)
                return 0 if ok else 1
        except Exception:                                    # noqa: BLE001 — ยังไม่ขึ้น รอต่อ
            pass
    print(f"!! รอ 10 นาทีแล้วเว็บยังไม่อัปเดต — ดูสถานะที่ https://github.com/{REPO}/actions")
    return 1


if __name__ == "__main__":
    sys.exit(main())
