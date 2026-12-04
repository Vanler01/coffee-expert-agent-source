"""ตรวจรูปเมล็ด/เมนู + คำบรรยายลักษณะ ก่อน build — ไม่เชื่อค่าที่เขียนไว้ใน data/images_*.json ไปถามต้นทางใหม่ทุกข้อ

    .venv/bin/python check_images.py            ตรวจในเครื่อง (ไม่ใช้เน็ต) — check.py เรียกตัวนี้
    .venv/bin/python check_images.py --online   ตรวจกับ Wikimedia Commons + หน้าอ้างอิงจริง (~1 คำขอ/วิ)
                                                + สร้าง build/images-review.html ไว้ดูด้วยตา
    .venv/bin/python check_images.py --online --sha   + โหลดไฟล์ต้นฉบับมาเทียบ SHA1 (ไฟล์ใหญ่ ช้า อาจโดน 429)

ระดับผล:  ❌ ผิด (ห้าม build)   ⚠️ น่าสงสัย ต้องดูด้วยตา   ✅ ผ่าน
ตรวจอะไร
  ในเครื่อง  ครบทุก id · ไฟล์ WebP มีจริง ขนาด/กว้าง/สูงตรงรายการ · ≤150 KB · สัญญาอนุญาตอยู่ในชุดที่ใช้ได้ · มีเครดิต
             · ไม่มีรูปใน data/ ui/ (ไม่ติดไปกับแอป) · คำบรรยายมีทั้งไทย/อังกฤษ ไม่ยาวเกิน
  ออนไลน์   ไฟล์ยังอยู่บน Commons · thumb_url เป็นรูปย่อของไฟล์ต้นฉบับเดียวกัน (path เดียวกันบน upload.wikimedia.org)
             · (--sha) SHA1 ของต้นฉบับ = ที่ Commons บันทึก
             · สัญญาอนุญาต/ผู้ถ่ายอ่านจาก Commons ใหม่ ต้องตรงกับรายการ · ชื่อไฟล์/คำอธิบาย/หมวดมีชื่อเมนูหรือเมล็ด
             · หน้าอ้างอิงคำบรรยายเปิดได้ · ตัวเลขในคำบรรยายต้องเจอในหน้าอ้างอิง
"""
import argparse
import hashlib
import html
import json
import re
import struct
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PUBLIC = ROOT / "web" / "worker" / "public"
FILES = ("images_menus.json", "images_beans.json")
UA = {"User-Agent": "CoffeeExpertAgent-study/1.0 (student project)"}
LICENSE_OK = re.compile(r"^(cc0( 1\.0)?|public domain|pd[- ].*|cc by(-sa)?( \d\.\d)?( [a-z-]+)?)$", re.I)
MAX_BYTES = 150_000
# รูปที่ชื่อไฟล์/หมวดไม่มีชื่อเมล็ด/เมนูตรง ๆ แต่ดูด้วยตาและอ่านหน้าไฟล์แล้ว (id → เหตุผล)
VISUAL_OK = {
    "excelsa": "4 ต.ค. 2569: ไฟล์ Kopi_Ekselsa.jpg = ภาษาอินโดนีเซียของ Excelsa coffee · รูปผลกาแฟบนต้น",
    "heirloom": "4 ต.ค. 2569: เกษตรกรเอธิโอเปียตรวจต้นกาแฟ · subject บอกแล้วว่าไม่ระบุพันธุ์",
}
# แหล่งที่สคริปต์เปิดไม่ได้ แต่ยืนยันเนื้อหาด้วยมือแล้ว (url → วิธียืนยัน) — เพิ่มได้เฉพาะที่อ่านต้นฉบับจริงแล้ว
MANUAL_OK = {
    "https://cienciasagricolas.inifap.gob.mx/index.php/agricolas/article/download/3403/6863/37050":
        "4 ต.ค. 2569: ใบรับรอง SSL ของเว็บหมดอายุ · โหลด PDF ด้วย curl -k แล้วอ่าน: S-shaped branches, over 3 m,"
        " bud bronze or green, oval fruit — ตรงคำบรรยาย Geisha",
}
NUM = re.compile(r"\d+(?:[.,]\d+)?")


# รูปที่ตั้งใจให้ติดไปกับแอป (ต้องใช้ออฟไลน์) — ต้องเป็น public domain เท่านั้น และระบุที่มา
APP_IMAGES_OK = {
    # ภาพผิวโลกของลูกโลก 3D ประวัติชา: NASA "Land_ocean_ice_2048.jpg" (public domain)
    # https://commons.wikimedia.org/wiki/File:Land_ocean_ice_2048.jpg
    "ui/vendor/earth-nasa-2048.jpg",
}

def plain(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def webp_size(path: Path) -> tuple[int, int] | None:
    """อ่านกว้าง×สูงจากหัวไฟล์ WebP (VP8 / VP8L / VP8X) — ไม่ต้องลงไลบรารีรูป"""
    b = path.read_bytes()[:40]
    if len(b) < 30 or b[:4] != b"RIFF" or b[8:12] != b"WEBP":
        return None
    kind = b[12:16]
    if kind == b"VP8 ":
        w, h = struct.unpack("<HH", b[26:30])
        return w & 0x3FFF, h & 0x3FFF
    if kind == b"VP8L":
        v = int.from_bytes(b[21:25], "little")
        return (v & 0x3FFF) + 1, ((v >> 14) & 0x3FFF) + 1
    if kind == b"VP8X":
        return int.from_bytes(b[24:27], "little") + 1, int.from_bytes(b[27:30], "little") + 1
    return None


class Report:
    def __init__(self):
        self.rows: dict[str, list] = {}

    def add(self, key: str, level: str, msg: str):
        self.rows.setdefault(key, []).append((level, msg))

    def count(self, level: str) -> int:
        return sum(1 for v in self.rows.values() for lv, _ in v if lv == level)


def load() -> tuple[list, dict]:
    sys.path.insert(0, str(ROOT))
    import pairings
    pairings.load(DATA)
    names = {}
    for m in pairings.P.get("menus", []):
        names[m["id"]] = ("menu", m)
    for b in pairings.P.get("beans", []):
        names[b["id"]] = ("bean", b)
    items = []
    for f in FILES:
        p = DATA / f
        if p.exists():
            items += json.loads(p.read_text(encoding="utf-8")).get("items", [])
    return items, names


# ---------------------------------------------------------------- ในเครื่อง
def offline(items: list, names: dict, rep: Report):
    for kind in ("menu", "bean"):
        want = {i for i, (k, _) in names.items() if k == kind}
        got = [it["id"] for it in items if it.get("kind") == kind]
        if got:
            dup = {i for i in got if got.count(i) > 1}
            for i in sorted(want - set(got)):
                rep.add(i, "❌", "ไม่มีในรายการรูป")
            for i in sorted(set(got) - want):
                rep.add(i, "❌", "id นี้ไม่มีในข้อมูลจับคู่")
            for i in sorted(dup):
                rep.add(i, "❌", "ซ้ำในรายการ")
    for it in items:
        k = it["id"]
        for lang in ("th", "en"):
            look = it.get(f"look_{lang}", "")
            if not look:
                rep.add(k, "❌", f"ไม่มี look_{lang}")
            elif len(look) > 220:
                rep.add(k, "⚠️", f"look_{lang} ยาว {len(look)} ตัวอักษร")
        if not it.get("look_sources"):
            rep.add(k, "❌", "คำบรรยายลักษณะไม่มีแหล่งอ้างอิง")
        mp = it.get("more_photos")
        if mp and not (mp.get("site") in ("World Coffee Research", "Google Images") and str(mp.get("url", "")).startswith(
                ("https://varieties.worldcoffeeresearch.org/varieties/", "https://www.google.com/search?tbm=isch&q="))):
            rep.add(k, "❌", f"more_photos รูปแบบผิด: {mp}")
        if not it.get("file"):
            if not it.get("reason"):
                rep.add(k, "❌", "ไม่มีรูปแต่ไม่บอกเหตุผล")
            elif not any("\u0e00" <= ch <= "\u0e7f" for ch in it["reason"]):
                rep.add(k, "❌", "เหตุผลที่ไม่มีรูปต้องเป็นภาษาไทย (โชว์ในการ์ดภาษาไทย)")
            if not mp:
                rep.add(k, "❌", "ไม่มีรูปและไม่มีลิงก์ more_photos (การ์ดบอกให้กดลิงก์ดูรูป)")
            continue
        path = PUBLIC / it["file"]
        if not path.exists():
            rep.add(k, "❌", f"ไม่มีไฟล์ {it['file']}")
            continue
        size = webp_size(path)
        if size is None:
            rep.add(k, "❌", "ไฟล์ไม่ใช่ WebP")
        elif (it.get("width"), it.get("height")) != size:
            rep.add(k, "❌", f"กว้าง×สูงในรายการ {it.get('width')}×{it.get('height')} ≠ ไฟล์ {size[0]}×{size[1]}")
        elif max(size) > 800:
            rep.add(k, "❌", f"ใหญ่กว่า 800px ({size[0]}×{size[1]})")
        n = path.stat().st_size
        if it.get("bytes") != n:
            rep.add(k, "⚠️", f"bytes ในรายการ {it.get('bytes')} ≠ ไฟล์ {n}")
        if n > MAX_BYTES:
            rep.add(k, "❌", f"ไฟล์ {n // 1000} KB เกิน {MAX_BYTES // 1000} KB")
        lic = it.get("license") or ""
        if not LICENSE_OK.match(lic.strip()) or re.search(r"\bNC\b|\bND\b", lic):
            rep.add(k, "❌", f"สัญญาอนุญาตใช้ไม่ได้: {lic!r}")
        if not lic.lower().startswith(("cc0", "public domain", "pd")) and not it.get("license_url"):
            rep.add(k, "⚠️", "CC BY ต้องมีลิงก์สัญญาอนุญาต")
        if not it.get("credit"):
            rep.add(k, "❌", "ไม่มีชื่อผู้ถ่าย (CC BY ต้องให้เครดิต)")
        if not str(it.get("source_page", "")).startswith("https://commons.wikimedia.org/wiki/File:"):
            rep.add(k, "❌", "source_page ไม่ใช่หน้าไฟล์บน Commons")
        if not str(it.get("original_url", "")).startswith("https://upload.wikimedia.org/"):
            rep.add(k, "❌", "original_url ไม่ใช่ upload.wikimedia.org")
    leaked = [str(p.relative_to(ROOT)) for d in ("data", "ui") for p in (ROOT / d).rglob("*")
              if p.suffix.lower() in (".webp", ".jpg", ".jpeg", ".png") and p.relative_to(ROOT).as_posix() not in APP_IMAGES_OK]
    for p in leaked:
        rep.add("(แอป)", "❌", f"รูปอยู่ในโฟลเดอร์ที่ติดไปกับแอป: {p}")
    used = {it["file"] for it in items if it.get("file")}
    for p in (PUBLIC / "img").glob("*") if (PUBLIC / "img").exists() else []:
        if f"img/{p.name}" not in used:
            rep.add("(worker)", "⚠️", f"ไฟล์ไม่มีใครใช้: img/{p.name} (จะถูก deploy ขึ้นไปเปล่า ๆ)")


# ---------------------------------------------------------------- ออนไลน์
def get(url: str, raw: bool = False, tries: int = 3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                body = r.read()
                return body if raw else body.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                time.sleep(max(int(e.headers.get("Retry-After") or 0), 20 * (i + 1)))
                continue
            if e.code == 403 and "Mozilla" not in UA["User-Agent"] and i < tries - 1:
                # บางเว็บ (gcrmag.com) ปฏิเสธ UA ของสคริปต์ แต่เปิดได้ในเบราว์เซอร์ปกติ
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) Safari/605"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    body = r.read()
                    return body if raw else body.decode("utf-8", "replace")
            raise
        finally:
            time.sleep(1)                       # สุภาพกับ Wikimedia: ≤ 1 คำขอ/วิ


def commons_info(title: str) -> dict | None:
    q = urllib.parse.urlencode({"action": "query", "format": "json", "titles": title, "prop": "imageinfo|categories",
                                "iiprop": "url|sha1|size|extmetadata", "cllimit": "50"})
    d = json.loads(get("https://commons.wikimedia.org/w/api.php?" + q))
    page = next(iter(d["query"]["pages"].values()))
    if "imageinfo" not in page:
        return None
    ii = page["imageinfo"][0]
    md = ii.get("extmetadata", {})
    val = lambda k: plain(md.get(k, {}).get("value", ""))  # noqa: E731
    return {"url": ii["url"], "sha1": ii["sha1"], "license": val("LicenseShortName"), "license_url": val("LicenseUrl"),
            "artist": val("Artist"), "credit_src": val("Credit"), "desc": val("ImageDescription"), "object": val("ObjectName"),
            "cats": " ".join(c["title"] for c in page.get("categories", []))}


def name_words(kind: str, x: dict) -> list[str]:
    """คำที่ควรเจอในชื่อไฟล์/คำอธิบาย/หมวดของรูป (อังกฤษ + alias ละติน)"""
    words = {x["en"].split(" (")[0].lower()}
    words |= {a.lower() for a in x.get("aliases", []) if re.search(r"[a-z]", a) and len(a) >= 4}
    words |= {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]{3,}", x["en"]) if w.lower() not in ("coffee", "with", "variety")}
    return sorted(words)


def bare(url: str) -> str:
    """ตัด ?utm_source=… ที่ Commons ต่อท้ายลิงก์ (เริ่มราว ต.ค. 2569)"""
    return (url or "").split("?", 1)[0]


def same_file(original: str, thumb: str) -> bool:
    """.../wikipedia/commons/a/ab/X.jpg  ↔  .../wikipedia/commons/thumb/a/ab/X.jpg/1000px-X.jpg
    (โฮสต์รูปย่อเป็นได้ทั้ง upload.wikimedia.org และ thumb.wikimedia.org)"""
    key = bare(original).split("/wikipedia/commons/", 1)[-1]
    if bare(thumb) == bare(original):                 # ต้นฉบับเล็กกว่าที่ขอ → Commons ส่งไฟล์เดิมมา (thumbnail_unscaled)
        return True
    return bool(key) and f"/wikipedia/commons/thumb/{key}/" in bare(thumb)


def online(items: list, names: dict, rep: Report, page_cache: dict, sha: bool = False):
    for it in items:
        k = it["id"]
        kind, x = names.get(k, (None, None))
        if it.get("file") and x:
            title = urllib.parse.unquote(it["source_page"].split("/wiki/", 1)[1]).replace("_", " ")
            try:
                info = commons_info(title)
                if info is None:
                    rep.add(k, "❌", f"ไม่พบไฟล์บน Commons: {title}")
            except Exception as e:                                  # noqa: BLE001
                rep.add(k, "⚠️", f"ถาม Commons ไม่ได้ (ไม่ใช่ว่าไม่มีไฟล์): {e}")
                info = None
            if info is None:
                pass
            else:
                it["_commons"] = info
                if bare(info["url"]) != bare(it.get("original_url")):
                    rep.add(k, "⚠️", f"original_url ไม่ตรงกับ Commons ({info['url']})")
                thumb = (it.get("thumb_url") or "")
                if thumb:
                    if same_file(info["url"], thumb):
                        rep.add(k, "✅", "รูปย่อมาจากไฟล์ต้นฉบับบนหน้านี้ (path เดียวกัน)")
                    else:
                        rep.add(k, "❌", f"thumb_url ไม่ใช่รูปย่อของไฟล์นี้: {thumb}")
                if sha:
                    try:
                        got = hashlib.sha1(get(bare(info["url"]), raw=True)).hexdigest()
                        rep.add(k, *(("✅", "ไฟล์ต้นฉบับมาจากหน้านี้จริง (SHA1 ตรง)") if got == info["sha1"]
                                     else ("❌", "SHA1 ของไฟล์ต้นฉบับไม่ตรงกับที่ Commons บันทึก")))
                    except Exception as e:                          # noqa: BLE001
                        rep.add(k, "⚠️", f"โหลดต้นฉบับไม่ได้: {e}")
                if info["license"].lower() != (it.get("license") or "").lower():
                    rep.add(k, "❌", f"สัญญาอนุญาตบน Commons = {info['license']!r} แต่รายการเขียน {it.get('license')!r}")
                if not LICENSE_OK.match(info["license"]) or re.search(r"\bNC\b|\bND\b", info["license"]):
                    rep.add(k, "❌", f"สัญญาอนุญาตบน Commons ใช้ไม่ได้: {info['license']!r}")
                if "assumed" in info["artist"].lower() or "assumed" in info.get("credit_src", "").lower():
                    rep.add(k, "⚠️", "Commons ระบุผู้สร้างแบบสันนิษฐาน (assumed) — สิทธิ์อาจไม่ชัด ดูหน้าไฟล์")
                a, c = info["artist"].lower(), (it.get("credit") or "").lower()
                if a and c and c not in a and a not in c:
                    rep.add(k, "⚠️", f"เครดิต {it.get('credit')!r} ไม่ตรงผู้ถ่ายบน Commons {info['artist'][:60]!r}")
                hay = " ".join([title, info["desc"], info["object"], info["cats"]]).lower()
                words = name_words(kind, x)
                hit = [w for w in words if w in hay]
                if k in VISUAL_OK:
                    rep.add(k, "✅", f"ดูด้วยตาแล้ว: {VISUAL_OK[k][:50]}…")
                elif hit:
                    rep.add(k, "✅", f"รูปพูดถึง {', '.join(hit[:3])}")
                else:
                    rep.add(k, "⚠️", f"ชื่อไฟล์/คำอธิบาย/หมวดไม่มีชื่อ {', '.join(words[:3])} — ดูด้วยตา")
        # ลิงก์ดูรูปเพิ่มที่ WCR ต้องเป็นหน้าของพันธุ์นั้นจริง (เคยชี้ Castillo ไปหน้า Caturra)
        mp = it.get("more_photos") or {}
        if mp.get("site") == "World Coffee Research" and x:
            try:
                t = get(mp["url"])
                m = re.search(r"<title>([^<]*)", t)
                first = re.split(r"[-\s/]", x["en"].lower())[0]
                if m and first in m.group(1).lower():
                    rep.add(k, "✅", f"ลิงก์ WCR ตรงพันธุ์ ({plain(m.group(1))[:40]})")
                else:
                    rep.add(k, "❌", f"ลิงก์ WCR ไม่ใช่หน้าของ {x['en']}: {mp['url']}")
            except Exception as e:                                  # noqa: BLE001
                rep.add(k, "⚠️", f"เปิดลิงก์ WCR ไม่ได้: {e}")
        # คำบรรยายลักษณะ: ตัวเลขต้องอยู่ในแหล่ง
        texts = []
        for u in it.get("look_sources", []):
            if u in MANUAL_OK:
                rep.add(k, "✅", f"แหล่งยืนยันด้วยมือ: {MANUAL_OK[u][:60]}…")
                continue
            if u not in page_cache:
                try:
                    page_cache[u] = plain(get(u))
                except Exception as e:                              # noqa: BLE001
                    page_cache[u] = None
                    rep.add(k, "❌", f"หน้าอ้างอิงเปิดไม่ได้: {u} ({e})")
            if page_cache[u]:
                texts.append(page_cache[u])
        if texts:
            joined = " ".join(texts).replace(",", "")
            nums = {n.replace(",", "") for n in NUM.findall((it.get("look_en") or "") + " " + (it.get("look_th") or ""))}
            missing = sorted(n for n in nums if n not in joined)
            if missing:
                rep.add(k, "⚠️", f"ตัวเลขในคำบรรยายไม่เจอในแหล่ง: {', '.join(missing)}")
            elif nums:
                rep.add(k, "✅", "ตัวเลขในคำบรรยายเจอในแหล่ง")


# ---------------------------------------------------------------- หน้าให้ดูด้วยตา
def review_html(items: list, names: dict, rep: Report) -> Path:
    out = ROOT / "build" / "images-review.html"
    cards = []
    for it in items:
        k = it["id"]
        x = names.get(k, (None, {}))[1] or {}
        flags = "".join(f"<li>{lv} {html.escape(m)}</li>" for lv, m in rep.rows.get(k, []))
        img = (f'<img src="../web/worker/public/{html.escape(it["file"])}" loading="lazy">' if it.get("file")
               else f'<div class="none">ไม่มีรูป — {html.escape((it.get("reason") or ""))}</div>')
        bad = any(lv in ("❌", "⚠️") for lv, _ in rep.rows.get(k, []))
        cards.append(f'<div class="c{" bad" if bad else ""}">{img}<b>{html.escape((x.get("th") or k))}</b> '
                     f'<small>{html.escape(it["kind"])}:{html.escape(k)}</small>'
                     f'<p>📷 {html.escape((it.get("subject_th") or ""))}</p><p>👁 {html.escape((it.get("look_th") or ""))}</p>'
                     f'<p class="m">{html.escape((it.get("credit") or ""))} · {html.escape((it.get("license") or ""))} · '
                     f'<a href="{html.escape((it.get("source_page") or "#"))}">Commons</a></p><ul>{flags}</ul></div>')
    out.parent.mkdir(exist_ok=True)
    out.write_text("<!doctype html><meta charset=utf-8><title>ตรวจรูป</title><style>"
                   "body{font:14px system-ui;margin:16px;background:#fafafa}.g{display:grid;"
                   "grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:12px}.c{background:#fff;"
                   "border:1px solid #ddd;border-radius:10px;padding:8px}.c.bad{border:2px solid #e6a100}"
                   ".c img{width:100%;height:180px;object-fit:cover;border-radius:6px}.none{height:180px;display:flex;"
                   "align-items:center;justify-content:center;background:#eee;border-radius:6px;color:#777;padding:8px}"
                   "p{margin:4px 0}.m{color:#777;font-size:12px}ul{margin:4px 0;padding-left:18px;font-size:12px}"
                   "</style><h1>ตรวจรูปเมล็ด/เมนู</h1><p>กรอบเหลือง = มี ⚠️/❌ ต้องดูด้วยตา</p>"
                   f'<div class="g">{"".join(cards)}</div>', encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--online", action="store_true")
    ap.add_argument("--sha", action="store_true")
    args = ap.parse_args()
    items, names = load()
    rep = Report()
    if not items:
        print("ยังไม่มี data/images_*.json — ข้าม")
        return 0
    offline(items, names, rep)
    if args.online:
        online(items, names, rep, {}, sha=args.sha)
        print(f"หน้าให้ดูด้วยตา: {review_html(items, names, rep)}")
    for k, rows in rep.rows.items():
        for lv, m in rows:
            if lv != "✅":
                print(f"{lv} {k}: {m}")
    with_file = sum(1 for it in items if it.get("file"))
    total = sum((PUBLIC / it["file"]).stat().st_size for it in items if it.get("file") and (PUBLIC / it["file"]).exists())
    print(f"รูป {with_file}/{len(items)} · รวม {total / 1e6:.1f} MB · ❌ {rep.count('❌')} · ⚠️ {rep.count('⚠️')}"
          + (f" · ✅ {rep.count('✅')}" if args.online else ""))
    return 1 if rep.count("❌") else 0


if __name__ == "__main__":
    sys.exit(main())
