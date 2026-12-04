"""ตรวจว่าลิงก์แหล่งอ้างอิงของข้อมูล v10 เปิดได้จริง (HTTP 200) — ใช้เน็ต จึงไม่อยู่ใน check.py

    python check_sources.py            ตรวจ tea.md · serving.md · tea_menus.json · tea_history.json · tea_quotes.json
    python check_sources.py FILE...    ตรวจเฉพาะไฟล์ที่ระบุ

exit 1 ถ้ามีลิงก์ที่เปิดไม่ได้ · HEAD ไม่ได้ 200 จะลอง GET ซ้ำ (บางเว็บตอบ HEAD ผิด)
"""
import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT = ["data/coffee/tea.md", "data/coffee/serving.md", "data/tea_menus.json",
           "data/tea_history.json", "data/tea_quotes.json"]
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Safari/605.1.15"
URL_RE = re.compile(r"https?://(?:[^\s()<>\"',\]]|\([^\s()]*\))+")  # วงเล็บคู่ใน URL ได้ เช่น London_fog_(drink)


def urls_in(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        json.loads(text)  # ไฟล์พัง = รู้ทันที
    return {u.rstrip(".;") for u in URL_RE.findall(text)}


def status(url: str) -> int:
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status == 200 or method == "GET":
                    return r.status
        except urllib.error.HTTPError as e:
            if method == "HEAD":       # บางเว็บตอบ HEAD ผิด (301→404) แต่ GET ได้ 200 → ลอง GET เสมอ
                continue
            return e.code
        except Exception:
            if method == "HEAD":
                continue
            return 0
    return 0


def main(argv: list[str]) -> int:
    files = [ROOT / f for f in (argv or DEFAULT)]
    where: dict[str, list[str]] = {}
    for f in files:
        if not f.exists():
            print(f"– ไม่มีไฟล์ {f.relative_to(ROOT)}")
            continue
        for u in urls_in(f):
            where.setdefault(u, []).append(f.name)
    with ThreadPoolExecutor(8) as ex:
        codes = dict(zip(where, ex.map(status, where)))
    bad = {u: c for u, c in codes.items() if c != 200}
    print(f"ลิงก์ทั้งหมด {len(codes)} · เปิดได้ (200) {len(codes) - len(bad)} · เปิดไม่ได้ {len(bad)}")
    for u, c in sorted(bad.items()):
        print(f"✗ {c} {u}  ({', '.join(sorted(set(where[u])))})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
