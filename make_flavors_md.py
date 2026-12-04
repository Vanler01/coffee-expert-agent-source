"""สร้าง data/coffee/flavors.md จาก data/flavors.json + โครงวงล้อใน ui/panels.js

    python make_flavors_md.py

แก้คำอธิบายกลิ่นรสที่ data/flavors.json ที่เดียว แล้วรันไฟล์นี้ — ป๊อปอัปวงล้อกับฐานความรู้ (RAG) จะตรงกันเสมอ
(tests/test_quick.py ตรวจว่า flavors.md ไม่ล้าหลัง json)
หนึ่งหมวดใหญ่ = หนึ่งหัวข้อ ## = หนึ่ง chunk ของ RAG (9 ก้อน ไม่ให้ก้อนเล็กเยอะจนแย่งผลค้นเรื่องอื่น)
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
JSON_FILE = ROOT / "data" / "flavors.json"
MD_FILE = ROOT / "data" / "coffee" / "flavors.md"
KIND_TH = {"good": "กลิ่นรสที่ดี", "defect": "มักบอกข้อบกพร่อง", "neutral": "ดีหรือไม่ขึ้นกับปริมาณ"}


def wheel(ui_dir: Path = ROOT / "ui") -> list[dict]:
    """อ่าน FLAVOR_WHEEL จาก ui/panels.js (แปลง object ของ JS เป็น JSON)"""
    js = (ui_dir / "panels.js").read_text(encoding="utf-8")
    body = js[js.index("window.FLAVOR_WHEEL = ") + len("window.FLAVOR_WHEEL = "):]
    body = body[:body.index("];") + 1]
    body = re.sub(r"//[^\n]*", "", body)
    body = re.sub(r"(\w+):", r'"\1":', body)
    body = re.sub(r",(\s*[\]}])", r"\1", body)
    return json.loads(body)


def build() -> str:
    info = json.loads(JSON_FILE.read_text(encoding="utf-8"))

    def line(name: str, depth: int) -> str:
        x = info[name]
        lead = "  " * depth + "- "
        return f"{lead}{name}: {x['th']} ({KIND_TH[x['kind']]}) · พบบ่อยใน {x['from_th']}"

    out = ["# กลิ่นรสใน Coffee Taster's Flavor Wheel (SCAA / World Coffee Research)", "",
           "<!-- สร้างอัตโนมัติจาก data/flavors.json ด้วย python make_flavors_md.py — อย่าแก้ไฟล์นี้ตรง ๆ -->", ""]
    for cat in wheel():
        out.append(f"## กลิ่นรสหมวด {cat['name']} (Flavor Wheel)")
        out.append(line(cat["name"], 0))
        for sub in cat.get("children", []):
            same = sub["name"] == cat["name"]          # หมวดย่อยชื่อซ้ำหมวดใหญ่ (FLORAL › FLORAL) ไม่ต้องเขียนซ้ำ
            if not same:
                out.append(line(sub["name"], 1))
            for leaf in sub.get("children", []):
                out.append(line(leaf["name"], 1 if same else 2))
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    MD_FILE.write_text(build(), encoding="utf-8")
    print(f"เขียน {MD_FILE.relative_to(ROOT)} แล้ว")
