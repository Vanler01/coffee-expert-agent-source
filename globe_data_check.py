"""ตรวจข้อมูลลูกโลก 3D (plan §4.9 + ตัดสิน R6) — ใช้ใน check.py และให้ worker รันเองได้

    python globe_data_check.py            ตรวจทุกไฟล์ที่มี (tea/coffee history, sites, คำแปล)
    python globe_data_check.py --stale    แสดงรายการคำแปลที่ข้อความอังกฤษเปลี่ยนไปแล้ว (src ไม่ตรง)

ตรวจ: schema · พิกัด/ความสูงอยู่ในช่วง · ประเทศเป็น key ใน ui/vendor/world_110m.js · จุดผ่านทางเรืออยู่ในทะเล
(point-in-polygon) · ทุกโหนด/แหล่งอยู่ 1 กลุ่มพอดี · coffee_sites ครบชุด origin ใน pairings_beans.json (สองทาง)
· คำแปล zh/ja/de/fr/it ครบ + src hash ตรงกับข้อความอังกฤษปัจจุบัน
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
D = ROOT / "data"
TR_LANGS = ("zh", "ja", "de", "fr", "it")
CONF = {"documented", "traditional", "disputed"}
MODES = {"sea", "land", "local", "legend", "idea"}
SPECIES = {"coffee": {"arabica", "robusta", "liberica", "excelsa"}, "tea": {"sinensis", "assamica"}}


def tr_src(*texts) -> str:
    """hash ของข้อความอังกฤษต้นทาง (8 ตัวแรกของ sha1) — คำแปลเก็บค่านี้ไว้ ข้อความอังกฤษเปลี่ยน = คำแปลค้าง"""
    return hashlib.sha1(json.dumps([t or "" for t in texts], ensure_ascii=False).encode("utf-8")).hexdigest()[:8]


# ข้อความอังกฤษที่คำแปลแต่ละชนิดต้องตรงกับ (ลำดับสำคัญ)
def src_node(n): return tr_src(n.get("en"), n.get("short_en"), n.get("era_en"), (n.get("geo") or {}).get("place_en"), n.get("summary_en"))
def src_edge(e): return tr_src(e.get("how_en"))
def src_region(r): return tr_src(r.get("en"), r.get("cont_en"))
def src_site(s): return tr_src(s.get("en"), s.get("short_en"), (s.get("geo") or {}).get("place_en"), s.get("harvest_en"), s.get("summary_en"))


_WORLD = None


def world() -> dict:
    global _WORLD
    if _WORLD is None:
        txt = (ROOT / "ui" / "vendor" / "world_110m.js").read_text(encoding="utf-8")
        _WORLD = json.loads(re.search(r"window\.WORLD_110M=(\{.*\});", txt, re.S).group(1))
    return _WORLD


def on_land(lat: float, lon: float) -> str | None:
    """ชื่อประเทศถ้าจุดอยู่บนแผ่นดิน (ray casting บนพิกัด lon/lat ตรง ๆ — พอสำหรับเส้นแบ่ง 110m)"""
    for name, rings in world().items():
        inside = False
        for r in rings:
            xs, ys = r[0::2], r[1::2]
            j = len(xs) - 1
            for i in range(len(xs)):
                if (ys[i] > lat) != (ys[j] > lat) and lon < (xs[j] - xs[i]) * (lat - ys[i]) / ((ys[j] - ys[i]) or 1e-12) + xs[i]:
                    inside = not inside
                j = i
        if inside:
            return name
    return None


def _ll(lat, lon) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon)) and -90 <= lat <= 90 and -180 <= lon <= 180


def _geo(g, where, bad):
    g = g or {}
    if not _ll(g.get("lat"), g.get("lon")):
        bad.append(f"{where}: lat/lon ผิดช่วง")
    for c in g.get("countries", None) if isinstance(g.get("countries"), list) else [None]:
        if c is None:
            bad.append(f"{where}: countries ต้องเป็น list"); break
        if c not in world():
            bad.append(f"{where}: ประเทศ '{c}' ไม่มีใน world_110m")
    if not g.get("place_th") or not g.get("place_en"):
        bad.append(f"{where}: ไม่มี place_th/place_en")
    if re.search(r"110m|world_110|validator|ไม่มีในแผนที่", (g.get("place_th") or "") + (g.get("place_en") or ""), re.I):
        bad.append(f"{where}: ช่องสถานที่มีข้อความเทคนิค (ผู้ใช้เห็น) — เขียนเป็นชื่อสถานที่อย่างเดียว")


def check_history(path: Path, need_words: bool = False) -> tuple[list[str], str]:
    h = json.loads(path.read_text(encoding="utf-8"))
    bad = []
    ids = [n.get("id") for n in h.get("nodes", [])]
    if len(ids) != len(set(ids)):
        bad.append("id โหนดซ้ำ")
    for n in h.get("nodes", []):
        w = f"โหนด {n.get('id')}"
        for k in ("th", "en", "era", "era_en", "summary_th", "summary_en", "emoji", "short_th", "short_en"):
            if not n.get(k):
                bad.append(f"{w}: ไม่มี {k}")
        if n.get("confidence") not in CONF:
            bad.append(f"{w}: confidence ผิด")
        if not n.get("sources"):
            bad.append(f"{w}: ไม่มี sources")
        _geo(n.get("geo"), w, bad)
    keys = [f"{e.get('from')}>{e.get('to')}" for e in h.get("edges", [])]
    if len(keys) != len(set(keys)):
        bad.append("มีเส้นซ้ำ from>to (คำแปลใช้คีย์นี้)")
    for n in h.get("nodes", []):
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(n.get("id"))):
            bad.append(f"โหนด {n.get('id')}: id ต้องเป็น kebab-case")
    for e in h.get("edges", []):
        w = f"เส้น {e.get('from')}→{e.get('to')}"
        if e.get("from") == e.get("to"):
            bad.append(f"{w}: ชี้หาตัวเอง")
        if e.get("from") not in ids or e.get("to") not in ids:
            bad.append(f"{w}: ชี้ไปโหนดที่ไม่มี")
        if e.get("confidence") not in CONF or e.get("mode") not in MODES:
            bad.append(f"{w}: confidence/mode ผิด")
        if not e.get("how_th") or not e.get("how_en"):
            bad.append(f"{w}: ไม่มี how_th/how_en")
        for p in e.get("via", []):
            if not (isinstance(p, list) and len(p) == 2 and _ll(*p)):
                bad.append(f"{w}: via ผิดรูป {p}")
            elif e.get("mode") == "sea" and (land := on_land(*p)):
                bad.append(f"{w}: จุดเรือ {p} อยู่บนแผ่นดิน ({land})")
    grouped = [i for r in h.get("regions", []) for i in r.get("nodes", [])]
    if sorted(grouped) != sorted(ids):
        bad.append("regions ไม่ครอบคลุมโหนดครบพอดี (โหนดละ 1 กลุ่ม)")
    for r in h.get("regions", []):
        if not all(r.get(k) for k in ("id", "th", "en", "cont_th", "cont_en")):
            bad.append(f"กลุ่ม {r.get('id')}: ฟิลด์ไม่ครบ")
    if need_words and not h.get("handwritten_diff_th"):
        bad.append("ไม่มี handwritten_diff_th")
    return bad, f"{len(ids)} โหนด · {len(h.get('edges', []))} เส้น"


def check_sites(path: Path, domain: str) -> tuple[list[str], str]:
    s = json.loads(path.read_text(encoding="utf-8"))
    bad = []
    sites = s.get("sites", [])
    ids = [x.get("id") for x in sites]
    if len(ids) != len(set(ids)):
        bad.append("id แหล่งซ้ำ")
    for x in sites:
        w = f"แหล่ง {x.get('id')}"
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(x.get("id"))):
            bad.append(f"{w}: id ต้องเป็น kebab-case")
        for k in ("th", "en", "short_th", "short_en", "emoji", "harvest_th", "harvest_en", "summary_th", "summary_en"):
            if not x.get(k):
                bad.append(f"{w}: ไม่มี {k}")
        for k, lim in (("short_th", 24), ("short_en", 24), ("harvest_th", 60), ("harvest_en", 60), ("summary_th", 600), ("summary_en", 600)):
            if len(x.get(k) or "") > lim:
                bad.append(f"{w}: {k} ยาวเกิน {lim}")
        a = x.get("alt_m")
        if not (isinstance(a, list) and len(a) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in a) and 0 <= a[0] <= a[1] <= 3000):
            bad.append(f"{w}: alt_m ต้องเป็น [ต่ำ, สูง] 0–3000")
        sp = x.get("species")
        if not sp or not set(sp) <= SPECIES[domain]:
            bad.append(f"{w}: species ต้องอยู่ใน {sorted(SPECIES[domain])}")
        if x.get("confidence") not in CONF or not x.get("sources"):
            bad.append(f"{w}: confidence/sources")
        _geo(x.get("geo"), w, bad)
    grouped = [i for r in s.get("regions", []) for i in r.get("sites", [])]
    if sorted(grouped) != sorted(ids):
        bad.append("regions ไม่ครอบคลุมแหล่งครบพอดี (แหล่งละ 1 กลุ่ม)")
    for r in s.get("regions", []):
        if not all(r.get(k) for k in ("id", "th", "en", "cont_th", "cont_en")):
            bad.append(f"กลุ่ม {r.get('id')}: ฟิลด์ไม่ครบ")
    if domain == "coffee":
        b = s.get("belt") or {}
        if not (isinstance(b.get("north"), (int, float)) and isinstance(b.get("south"), (int, float)) and b.get("source")):
            bad.append("ไม่มี belt{north, south, source}")
        beans = json.loads((D / "pairings_beans.json").read_text(encoding="utf-8"))["beans"]
        origins = {b["id"] for b in beans if b.get("kind") == "origin"}
        if set(ids) != origins:
            miss, extra = sorted(origins - set(ids)), sorted(set(ids) - origins)
            bad.append(f"ไม่ตรงกับ origin ใน pairings_beans: ขาด {miss[:5]} เกิน {extra[:5]}")
    return bad, f"{len(ids)} แหล่ง"


def check_tr(tr_path: Path, hist: Path | None, sites: Path | None) -> tuple[list[str], list[str]]:
    """-> (ขาด/ผิดรูป, ค้าง)"""
    tr = json.loads(tr_path.read_text(encoding="utf-8")) if tr_path.exists() else {}
    want = []   # (ชนิด, id, src, ฟิลด์)
    if hist and hist.exists():
        h = json.loads(hist.read_text(encoding="utf-8"))
        want += [("nodes", n["id"], src_node(n), ("name", "short", "era", "place", "summary")) for n in h.get("nodes", [])]
        want += [("edges", f"{e['from']}>{e['to']}", src_edge(e), ("how",)) for e in h.get("edges", [])]
        want += [("regions", r["id"], src_region(r), ("name", "cont")) for r in h.get("regions", [])]
    if sites and sites.exists():
        s = json.loads(sites.read_text(encoding="utf-8"))
        want += [("sites", x["id"], src_site(x), ("name", "short", "place", "harvest", "summary")) for x in s.get("sites", [])]
        want += [("site_regions", r["id"], src_region(r), ("name", "cont")) for r in s.get("regions", [])]
    bad, stale = [], []
    for lg in TR_LANGS:
        t = tr.get(lg) or {}
        for kind, i, src, fields in want:
            e = (t.get(kind) or {}).get(i)
            if not isinstance(e, dict) or not all(e.get(f) for f in fields):
                bad.append(f"{tr_path.name} {lg}.{kind}.{i}")
            elif e.get("src") != src:
                stale.append(f"{tr_path.name} {lg}.{kind}.{i}")
    return bad, stale


def run() -> tuple[bool, str, list[str]]:
    """-> (ผ่าน, สรุป, รายการปัญหา)"""
    probs, parts = [], []
    files = [("tea_history.json", lambda p: check_history(p, need_words=True)),
             ("coffee_history.json", check_history),
             ("tea_sites.json", lambda p: check_sites(p, "tea")),
             ("coffee_sites.json", lambda p: check_sites(p, "coffee"))]
    for name, fn in files:
        p = D / name
        if not p.exists():          # แอปโหลดทั้ง 4 ไฟล์ (ui/tea_data.js · ui/coffee_data.js) → หายไฟล์ไหน = ไม่ผ่าน
            probs.append(f"ไม่มี data/{name}")
            continue
        try:
            b, info = fn(p)
        except (ValueError, KeyError, TypeError) as e:
            b, info = [f"อ่านไม่ได้: {e}"], "?"
        probs += [f"{name}: {x}" for x in b]
        parts.append(f"{name.split('.')[0]} {info}")
    for tr, hist, sites in (("tea_history_tr.json", "tea_history.json", "tea_sites.json"),
                            ("coffee_history_tr.json", "coffee_history.json", "coffee_sites.json")):
        if not (D / hist).exists() and not (D / sites).exists():
            continue
        b, st = check_tr(D / tr, D / hist, D / sites)
        if b:
            probs.append(f"คำแปลขาด {len(b)} รายการ (เช่น {b[0]})")
        if st:
            probs.append(f"คำแปลค้าง {len(st)} รายการ — ข้อความอังกฤษเปลี่ยนแล้ว (เช่น {st[0]}) · ดู: python globe_data_check.py --stale")
    return not probs, " · ".join(parts), probs


if __name__ == "__main__":
    if "--stale" in sys.argv:
        for tr, hist, sites in (("tea_history_tr.json", "tea_history.json", "tea_sites.json"),
                                ("coffee_history_tr.json", "coffee_history.json", "coffee_sites.json")):
            _, st = check_tr(D / tr, D / hist, D / sites)
            print("\n".join(st))
        sys.exit(0)
    ok, info, probs = run()
    print(("✅ " if ok else "❌ ") + info)
    for p in probs[:60]:
        print("  -", p)
    sys.exit(0 if ok else 1)
