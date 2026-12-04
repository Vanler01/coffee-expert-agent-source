#!/usr/bin/env python3
"""สร้าง ui/barista_data.js (window.BARISTA_DATA) + ui/tea_data.js (window.TEA_DATA) + ui/coffee_data.js (window.COFFEE_DATA)
จาก data/*.json — ห้ามแก้ไฟล์ที่ได้มือ · ลูกโลก 3D (plan §4.9): ประวัติ + แหล่งปลูก (sites) + คำแปล (tr)
ใช้:  python3 make_barista_data.py          # เขียนไฟล์
      python3 make_barista_data.py --check  # exit 1 ถ้าไฟล์บนดิสก์ไม่ตรง หรือเมนูไหนไม่มี prep_s
เฉพาะ stdlib · ผลลัพธ์คงที่ (รันซ้ำได้ไบต์เดิม)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "ui" / "barista_data.js"
TEA_OUT = ROOT / "ui" / "tea_data.js"
TEA_MENUS = ROOT / "data" / "tea_menus.json"
TEA_HISTORY = ROOT / "data" / "tea_history.json"
COFFEE_OUT = ROOT / "ui" / "coffee_data.js"
VERSION = 1
PREP_MIN, PREP_MAX = 10, 1800


def _load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def _image_base():
    import config
    return config.IMAGE_BASE


def collisions(menus):
    """id ซ้ำ หรือ alias/th/en (lowercase) ซ้ำข้ามเมนู = ปัญหา"""
    out = []
    seen_id = set()
    names = {}
    for m in menus:
        if m["id"] in seen_id:
            out.append(f"duplicate menu id {m['id']}")
        seen_id.add(m["id"])
        mine = set()
        for n in list(m.get("aliases", [])) + [m.get("th", ""), m.get("en", "")]:
            k = str(n).strip().lower()
            if k:
                mine.add(k)
        for k in mine:
            if k in names and names[k] != m["id"]:
                out.append(f"name collision {k!r}: {names[k]} vs {m['id']}")
            names.setdefault(k, m["id"])
    return out


def build():
    """-> (data dict, problems list)"""
    menus_src = _load("data/pairings_menus.json")["menus"]
    images = _load("data/images_menus.json")["items"]
    bar = _load("data/barista_menus.json")
    img = {i["id"]: i for i in images if i.get("kind") == "menu" and i.get("file")}   # ไม่มีไฟล์ = ยังไม่มีรูป → image: null
    prep = bar.get("prep_s", {})
    batch = set(bar.get("batch", []))
    extra = bar.get("extra_aliases", {})            # คำเรียกเฉพาะบาริสต้า (ไม่แตะ pairings_menus.json)
    problems = []
    menus = []
    for m in menus_src:
        mid = m["id"]
        if not isinstance(prep.get(mid), (int, float)) or prep[mid] <= 0:
            problems.append(f"menu {mid}: no valid prep_s in data/barista_menus.json")
        im = img.get(mid)
        menus.append({
            "id": mid,
            "th": m["th"],
            "en": m["en"],
            "group": m["group"],
            "temp": m["temp"],
            "mix": list(m.get("mix", [])),
            "aliases": list(m.get("aliases", [])) + [a for a in extra.get(mid, []) if a not in m.get("aliases", [])],
            "recipe_th": m.get("recipe_th", ""),
            "recipe_en": m.get("recipe_en", ""),
            "prep_s": prep.get(mid),
            "batch": mid in batch,
            "image": ({"file": im["file"], "credit": im.get("credit", ""), "license": im.get("license", "")}
                      if im else None),
        })
    n_coffee = len(menus)
    tea_n = 0
    if TEA_MENUS.exists():
        tea = json.loads(TEA_MENUS.read_text(encoding="utf-8")).get("menus", [])
        for m in tea:
            menus.append({
                "id": m["id"], "th": m["th"], "en": m["en"], "group": "tea", "temp": m["temp"],
                "mix": list(m.get("mix", [])), "aliases": list(m.get("aliases", [])),
                "recipe_th": m.get("recipe_th", ""), "recipe_en": m.get("recipe_en", ""),
                "prep_s": m.get("prep_s"), "batch": False, "image": None,
            })
        tea_n = len(tea)
    else:
        problems.append(f"missing {TEA_MENUS.relative_to(ROOT)} (tea menus)")
    for m in menus:
        if not isinstance(m["prep_s"], (int, float)) or isinstance(m["prep_s"], bool) or not PREP_MIN <= m["prep_s"] <= PREP_MAX:
            if isinstance(m["prep_s"], (int, float)) or m["group"] == "tea":     # กาแฟที่ไม่มี prep_s รายงานแล้วด้านบน
                problems.append(f"menu {m['id']}: prep_s must be {PREP_MIN}-{PREP_MAX}")
    problems += collisions(menus)
    menus.sort(key=lambda x: x["id"])
    ids = {m["id"] for m in menus}
    for k in extra:
        if k not in ids:
            problems.append(f"extra_aliases has unknown menu id {k}")
    for k in prep:
        if k not in ids:
            problems.append(f"prep_s has unknown menu id {k}")
    variants = bar.get("variants", {})              # temp -> menu id ที่ใช้แทน (เช่น latte + iced → iced-latte)
    for src, tv in variants.items():
        if src not in ids:
            problems.append(f"variants has unknown menu id {src}")
        for temp, dst in (tv or {}).items():
            if temp not in ("hot", "iced"):
                problems.append(f"variants {src}: bad temp {temp}")
            if dst not in ids:
                problems.append(f"variants {src}.{temp}: unknown menu id {dst}")
    data = {
        "version": VERSION,
        "variants": variants,
        "default_sla_s": bar.get("default_sla_s", 300),
        "image_base": _image_base(),
        "menus": menus,
    }
    data["_counts"] = {"coffee": n_coffee, "tea": tea_n}
    return data, problems


def build_globe(domain):
    """-> data dict สำหรับลูกโลก (ชั้นประวัติ + แหล่งปลูก + คำแปล) | None ถ้าไม่มีทั้งประวัติและแหล่งปลูก"""
    d = ROOT / "data"
    hist, sites, tr = d / f"{domain}_history.json", d / f"{domain}_sites.json", d / f"{domain}_history_tr.json"
    if not hist.exists() and not sites.exists():
        return None
    data = json.loads(hist.read_text(encoding="utf-8")) if hist.exists() else {"nodes": [], "edges": [], "regions": []}
    if sites.exists():
        s = json.loads(sites.read_text(encoding="utf-8"))
        data["sites"], data["site_regions"] = s.get("sites", []), s.get("regions", [])
        if s.get("belt"):
            data["belt"] = s["belt"]
    if tr.exists():
        data["tr"] = {k: v for k, v in json.loads(tr.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    return data


def build_tea():
    """-> data dict | None (ไม่มี tea_history.json)"""
    return build_globe("tea") if TEA_HISTORY.exists() else None


def render_tea(data, var="TEA_DATA", src="tea"):
    body = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True)
    return (f"// สร้างอัตโนมัติจาก make_barista_data.py (data/{src}_history.json + {src}_sites.json + {src}_history_tr.json) — ห้ามแก้ด้วยมือ\n"
            f"window.{var} = " + body + ";\n")


def render(data):
    data = {k: v for k, v in data.items() if not k.startswith("_")}
    body = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True)
    return ("// สร้างอัตโนมัติจาก make_barista_data.py — ห้ามแก้ด้วยมือ\n"
            "window.BARISTA_DATA = " + body + ";\n")


def main(argv):
    data, problems = build()
    text = render(data)
    cnt = data["_counts"]
    tea = build_tea()
    if tea is None:
        print(f"! warning: {TEA_HISTORY.relative_to(ROOT)} not found — skipping {TEA_OUT.relative_to(ROOT)}")
    tea_text = render_tea(tea) if tea is not None else None
    coffee = build_globe("coffee")
    coffee_text = render_tea(coffee, "COFFEE_DATA", "coffee") if coffee is not None else None
    if "--check" in argv:
        bad = list(problems)
        cur = OUT.read_text(encoding="utf-8") if OUT.exists() else None
        if cur != text:
            bad.append(f"{OUT.relative_to(ROOT)} is out of date — run: python3 make_barista_data.py")
        if tea_text is not None:
            tcur = TEA_OUT.read_text(encoding="utf-8") if TEA_OUT.exists() else None
            if tcur != tea_text:
                bad.append(f"{TEA_OUT.relative_to(ROOT)} is out of date — run: python3 make_barista_data.py")
        if coffee_text is not None:
            ccur = COFFEE_OUT.read_text(encoding="utf-8") if COFFEE_OUT.exists() else None
            if ccur != coffee_text:
                bad.append(f"{COFFEE_OUT.relative_to(ROOT)} is out of date — run: python3 make_barista_data.py")
        for p in bad:
            print("✗", p)
        if not bad:
            print(f"✓ barista_data.js ok ({len(data['menus'])} menus: {cnt['coffee']}/{cnt['coffee']} coffee + {cnt['tea']}/{cnt['tea']} tea, no collisions)"
                  + (" · tea_data.js ok" if tea_text is not None else "") + (" · coffee_data.js ok" if coffee_text is not None else ""))
        return 1 if bad else 0
    for p in problems:
        print("✗", p)
    if problems:
        return 1
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(data['menus'])} menus: {cnt['coffee']} coffee + {cnt['tea']} tea)")
    if tea_text is not None:
        TEA_OUT.write_text(tea_text, encoding="utf-8")
        print(f"wrote {TEA_OUT.relative_to(ROOT)}")
    if coffee_text is not None:
        COFFEE_OUT.write_text(coffee_text, encoding="utf-8")
        print(f"wrote {COFFEE_OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
