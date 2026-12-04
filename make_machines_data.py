"""สร้าง ui/machines_data.js จาก data/machines.json (v11 Machine Capable · plan §4.10.1)

    python3 make_machines_data.py           ตรวจ schema/ช่วงค่า แล้วเขียน ui/machines_data.js
    python3 make_machines_data.py --check   exit 1 ถ้าข้อมูลผิด หรือไฟล์บนดิสก์ไม่ตรงกับต้นทาง (ใช้ใน check.py)

ตรวจ: ครบ 5 เครื่องตามลำดับ · lo ≤ hi · default อยู่ใน min–max · ทุก step มี th/en ·
lesson ที่ step อ้างมีจริง · ทุกเครื่องมี ≥ 1 แหล่ง (url หรือไฟล์ในโปรเจกต์ที่มีจริง) · fixes ครบ 4 อาการ
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "data" / "machines.json"
OUT = ROOT / "ui" / "machines_data.js"

IDS = ["moka", "espresso", "drip", "frenchpress", "aeropress"]
LESSONS = {"gauge", "timing", "tamp", "grind", "bean"}
ROASTS = {"light", "medium", "medium-dark", "dark"}
SYMPTOMS = ["sour", "bitter", "weak", "strong"]
PARAMS = {"grind", "temp", "time", "dose", "ratio"}
STEP_KEYS = ["title_th", "title_en", "body_th", "body_en"]


def _num(x):
    # NaN/Infinity ผ่าน json.load ได้ แต่จะเขียน NaN ลง machines_data.js → ไม่นับเป็นตัวเลข (bug hunter T24)
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _pair(v, name, where, bad, allow_null=False):
    if v is None and allow_null:
        return
    if not (isinstance(v, list) and len(v) == 2 and all(_num(x) for x in v)):
        bad.append(f"{where}: {name} must be [lo, hi] numbers")
    elif v[0] > v[1]:
        bad.append(f"{where}: {name} lo > hi ({v})")
    elif v[0] < 0:
        bad.append(f"{where}: {name} must be ≥ 0 ({v})")


def _sources(src, where, bad):
    if not isinstance(src, list) or not src:
        bad.append(f"{where}: needs at least 1 source")
        return
    for s in src:
        if not s.get("title"):
            bad.append(f"{where}: source without title")
        url, f = s.get("url"), s.get("file")
        if url:
            if not str(url).startswith("https://"):
                bad.append(f"{where}: source url must be https ({url})")
        elif f:
            fp = (ROOT / str(f)).resolve()
            if ROOT not in fp.parents:
                bad.append(f"{where}: source file must be inside the project ({f})")
            elif not fp.is_file():
                bad.append(f"{where}: source file not found ({f})")
        else:
            bad.append(f"{where}: source needs url or file")


REFS = {"pressure_bar", "time_s", "temp_c", "dose_g", "ratio", "yield_g", "water_ml"}
UNITS = {"bar", "s", "°C", "g", "ml", ""}
REF_UNIT = {"pressure_bar": "bar", "time_s": "s", "temp_c": "°C", "dose_g": "g", "yield_g": "g", "water_ml": "ml", "ratio": ""}
CALLOUT_MAX = 40          # ตัวอักษร ไม่นับ {v}


def _callouts(m, i, s, bad):
    """v11.1 (plan §4.11.1): เส้นชี้ต่อขั้น — ตัวเลขต้องมาทาง {v} เท่านั้น"""
    w, parts = m["id"], m.get("parts") or {}
    cs = s.get("callouts")
    if not isinstance(cs, list) or not 1 <= len(cs) <= 4:
        bad.append(f"{w} step {i}: needs 1–4 callouts")
        return
    for c in cs:
        where = f"{w} step {i} callout {c.get('part')}"
        if c.get("part") not in parts:
            bad.append(f"{where}: part not in {w}.parts")
        v = c.get("value")
        for lang in ("th", "en"):
            t = c.get(lang)
            if not isinstance(t, str) or not t.strip():
                bad.append(f"{where}: missing {lang}"); continue
            if any(ch.isdigit() for ch in t):
                bad.append(f"{where}: digit in {lang} text — numbers must come through {{v}}")
            if len(t.replace("{v}", "")) > CALLOUT_MAX:
                bad.append(f"{where}: {lang} longer than {CALLOUT_MAX} chars")
            if ("{v}" in t) != (v is not None):
                bad.append(f"{where}: {lang} must contain {{v}} exactly when value is set")
        if v is None:
            continue
        ref, unit = v.get("ref"), v.get("unit")
        if ref not in REFS or unit not in UNITS:
            bad.append(f"{where}: bad value {v}")
            continue
        if REF_UNIT[ref] != unit:
            bad.append(f"{where}: unit '{unit}' does not match {ref} (needs '{REF_UNIT[ref]}')")
        if ref == "yield_g" and w != "espresso":
            bad.append(f"{where}: yield_g is espresso-only")
        if ref == "water_ml" and w == "espresso":
            bad.append(f"{where}: water_ml not allowed for espresso (ratio = yield)")
        base = m.get(ref) if ref in ("pressure_bar", "time_s", "temp_c") else 1
        if base is None or base == [0, 0]:
            bad.append(f"{where}: {w}.{ref} is {base} — nothing to show")


def validate(d):
    """คืนรายการข้อผิด · ชนิดข้อมูลผิดโครง (เช่น step เป็นสตริง) → ข้อความเดียว ไม่ใช่ traceback"""
    try:
        return _validate(d)
    except (AttributeError, TypeError, KeyError, IndexError) as e:
        return [f"wrong structure in machines.json (a field has the wrong type): {type(e).__name__}: {e}"]


def _validate(d):
    bad = []
    if not isinstance(d, dict):
        return ["machines.json must be an object"]
    ms = d.get("machines")
    if not isinstance(ms, list) or [m.get("id") for m in ms] != IDS:
        bad.append(f"machines must be exactly {IDS} in that order")
        return bad
    lesson_ids = [l.get("id") for l in d.get("lessons", [])]
    if sorted(lesson_ids) != sorted(LESSONS):
        bad.append(f"lessons must be exactly {sorted(LESSONS)} (got {lesson_ids})")
    for m in ms:
        w = m["id"]
        for k in ("th", "en", "emoji", "grind_th", "grind_en"):
            if not isinstance(m.get(k), str) or not m[k].strip():
                bad.append(f"{w}: missing {k}")
        _pair(m.get("pressure_bar"), "pressure_bar", w, bad)
        _pair(m.get("ratio"), "ratio", w, bad)
        _pair(m.get("temp_c"), "temp_c", w, bad, allow_null=True)
        _pair(m.get("time_s"), "time_s", w, bad, allow_null=True)
        if isinstance(m.get("ratio"), list) and m["ratio"] and m["ratio"][0] <= 0:
            bad.append(f"{w}: ratio must be > 0")
        gr = m.get("grind_rank")
        if not (isinstance(gr, int) and not isinstance(gr, bool) and 1 <= gr <= 8):
            bad.append(f"{w}: grind_rank must be int 1–8")
        dg = m.get("dose_g") or {}
        if not all(_num(dg.get(k)) for k in ("default", "min", "max")):
            bad.append(f"{w}: dose_g needs default/min/max numbers")
        elif not (0 < dg["min"] <= dg["default"] <= dg["max"]):
            bad.append(f"{w}: dose_g default must sit in min–max ({dg})")
        if not set(m.get("roasts", [])) <= ROASTS:
            bad.append(f"{w}: unknown roast in {m.get('roasts')}")
        if w == "moka" and not (_num(m.get("cup_ml")) and m["cup_ml"] > 0):
            bad.append("moka: cup_ml (ml per cup) required")
        for n in m.get("notes", []):
            if not (n.get("th") and n.get("en")):
                bad.append(f"{w}: note without th/en")
        parts = m.get("parts")
        if not isinstance(parts, dict) or not parts:
            bad.append(f"{w}: parts {{name: {{th, en}}}} required (plan §4.11.3)")
        else:
            for n, lab in parts.items():
                if not (isinstance(lab, dict) and lab.get("th") and lab.get("en")):
                    bad.append(f"{w}: part {n} needs th/en")
        steps = m.get("steps", [])
        if not 5 <= len(steps) <= 10:
            bad.append(f"{w}: needs 5–10 steps (got {len(steps)})")
        for i, s in enumerate(steps):
            for k in STEP_KEYS:
                if not isinstance(s.get(k), str) or not s[k].strip():
                    bad.append(f"{w} step {i}: missing {k}")
            ct, ce = s.get("chips_th", []), s.get("chips_en", [])
            if len(ct) != len(ce):
                bad.append(f"{w} step {i}: chips_th/chips_en length differ")
            if s.get("lesson") is not None and s["lesson"] not in lesson_ids:
                bad.append(f"{w} step {i}: lesson '{s['lesson']}' does not exist")
            _callouts(m, i, s, bad)
        _sources(m.get("sources"), w, bad)
    for l in d.get("lessons", []):
        w = f"lesson {l.get('id')}"
        for k in STEP_KEYS:
            if not isinstance(l.get(k), str) or not l[k].strip():
                bad.append(f"{w}: missing {k}")
        if not set(l.get("machines", [])) <= set(IDS) or not l.get("machines"):
            bad.append(f"{w}: machines must be a non-empty subset of {IDS}")
        _sources(l.get("sources"), w, bad)
    fx = d.get("fixes", [])
    if [f.get("symptom") for f in fx] != SYMPTOMS:
        bad.append(f"fixes must be {SYMPTOMS} in that order")
    for f in fx:
        if not (f.get("th") and f.get("en")):
            bad.append(f"fix {f.get('symptom')}: missing th/en")
        for a in f.get("actions", []):
            if a.get("param") not in PARAMS or a.get("dir") not in (-1, 1) or not (a.get("th") and a.get("en")):
                bad.append(f"fix {f.get('symptom')}: bad action {a}")
    tips = d.get("moka_tips", {})
    if sorted(tips) != sorted(SYMPTOMS):
        bad.append(f"moka_tips must have keys {SYMPTOMS}")
    return bad


def render(d):
    data = {k: v for k, v in d.items() if not k.startswith("_")}
    body = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True)
    return ("// สร้างอัตโนมัติจาก make_machines_data.py (ต้นทาง data/machines.json) — ห้ามแก้ด้วยมือ\n"
            "(function (root) {\n"
            "  var MACHINES = " + body.replace("\n", "\n  ") + ";\n"
            "  if (typeof module !== \"undefined\" && module.exports) module.exports = MACHINES;\n"
            "  else root.MACHINES = MACHINES;\n"
            "})(typeof window !== \"undefined\" ? window : globalThis);\n")


def main(argv):
    try:
        d = json.loads(SRC.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"✗ cannot read {SRC.relative_to(ROOT)}: {e}")
        return 1
    bad = validate(d)
    text = render(d)
    if "--check" in argv:
        cur = OUT.read_text(encoding="utf-8") if OUT.exists() else None
        if cur != text:
            bad.append(f"{OUT.relative_to(ROOT)} is out of date — run: python3 make_machines_data.py")
        for p in bad:
            print("✗", p)
        if not bad:
            n = sum(len(m["steps"]) for m in d["machines"])
            nc = sum(len(s["callouts"]) for m in d["machines"] for s in m["steps"])
            print(f"✓ machines_data.js ok ({len(d['machines'])} machines · {n} steps · {nc} callouts · {len(d['lessons'])} lessons · {len(d['fixes'])} fixes)")
        return 1 if bad else 0
    for p in bad:
        print("✗", p)
    if bad:
        return 1
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
