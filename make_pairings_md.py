"""สร้าง data/coffee/{menus,beans,pairings}.md จาก data/pairings_*.json

    python make_pairings_md.py

แก้ข้อมูลที่ json แล้วรันไฟล์นี้ — ตอบทันที (pairings.py) กับฐานความรู้ (RAG) จะตรงกันเสมอ
(tests/test_pairings.py ตรวจว่า .md ไม่ล้าหลัง json)
"""
import json
from pathlib import Path

import pairings
from make_flavors_md import wheel

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def wheel_cats(ui_dir: Path = ROOT / "ui") -> dict:
    out = {}
    for cat in wheel(ui_dir):
        for node in [cat, *cat.get("children", [])]:
            for leaf in [node, *node.get("children", [])]:
                out.setdefault(leaf["name"], cat["name"])
    return out


def build() -> dict:
    pairings.load(DATA)
    flavors = json.loads((DATA / "flavors.json").read_text(encoding="utf-8"))
    return pairings.build_md(flavors, wheel_cats())


if __name__ == "__main__":
    for name, text in build().items():
        (DATA / "coffee" / name).write_text(text, encoding="utf-8")
        print(f"เขียน data/coffee/{name} แล้ว")
