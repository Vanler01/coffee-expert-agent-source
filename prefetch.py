"""เตรียมคำตอบไว้ล่วงหน้า → data/answer_seed.json (ติดไปกับแอป ผู้ใช้กดแล้วได้คำตอบทันที ไม่ใช้โควตา)

    python prefetch.py --dry-run          ดูรายการคำถามที่จะเตรียม (ไม่ยิง API)
    python prefetch.py --test --limit 5   ลองทั้งระบบด้วย AI จำลอง (ไม่ใช้โควตา เขียนลงไฟล์ชั่วคราว)
    python prefetch.py --limit 15         ยิงจริง 15 ข้อ (โหมดประหยัด ≈ 1 request/ข้อ) แล้วหยุด
                                          รันซ้ำวันถัดไปได้ — ข้อที่ทำแล้วจะข้าม (resume)

คำถามที่เตรียม (เฉพาะข้อที่ต้องใช้ AI — ข้อที่ตอบทันทีในเครื่องได้อยู่แล้วจะข้าม)
  1. ปุ่มคำถามตัวอย่างหน้าแรก (ไทย + อังกฤษ)
  2. ปุ่ม "ถามเพิ่มเติม" ของวงล้อกลิ่นรส 108 กลิ่น (ไทย)
  3. คำถามในคลังทดสอบ tests/qa_corpus.py ที่ส่ง AI และมีเรื่องในฐานความรู้

กติกา
- ใช้โควตาฟรีของ Gemini ทีละข้อ · ถ้าโควตาหมดทุกรุ่น หยุดเองแล้วบอกว่าเหลือกี่ข้อ
- คำตอบจด digest ของหัวข้อที่อ้าง — แก้ฐานความรู้ตรงไหน คำตอบที่อ้างตรงนั้นจะถูกข้ามและเตรียมใหม่ได้
- ตัวนับโควตาของสคริปต์นี้แยกจากของแอป (.app นับในโฟลเดอร์ของมันเอง) แต่ Google นับรวม
"""
import argparse
import json
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEED = ROOT / "data" / "answer_seed.json"


def _js_block(js: str, lang: str) -> str:
    start = js.index(f"\n  {lang}: {{\n")
    nxt = re.search(r"\n  [a-z]{2}: \{\n", js[start + 5:])
    return js[start:start + 5 + nxt.start()] if nxt else js[start:]


def ui_questions() -> list[tuple[str, str]]:
    """ปุ่มคำถามตัวอย่าง (th/en) + "ถามเพิ่มเติม" ของทุกกลิ่นในวงล้อ (th) — อ่านจากไฟล์หน้าเว็บตรง ๆ
    จะได้ตรงกับข้อความที่ปุ่มส่งจริงทุกตัวอักษร"""
    js = (ROOT / "ui" / "i18n.js").read_text(encoding="utf-8")
    out = []
    for lang in ("th", "en"):
        block = _js_block(js, lang)
        arr = block[block.index("suggestions: ["):]
        arr = arr[:arr.index("],")]
        out += [(lang, q) for q in re.findall(r'"((?:[^"\\]|\\.)*)"', arr)]
    th = _js_block(js, "th")
    tmpl = re.search(r"askAbout: f => `([^`]*)`", th).group(1)
    from make_flavors_md import wheel
    names = []
    for cat in wheel():
        for node in [cat, *cat.get("children", [])]:
            for leaf in [node, *node.get("children", [])]:
                if leaf["name"] not in names:
                    names.append(leaf["name"])
    out += [("th", tmpl.replace("${f}", n)) for n in names]
    return out


def corpus_questions() -> list[tuple[str, str]]:
    sys.path.insert(0, str(ROOT / "tests"))
    from qa_corpus import CORPUS
    return [(lang, q) for q, lang, route, head in CORPUS if route is None and head and lang in ("th", "en")]


def plan(seed, fresh_entry) -> list[tuple[str, str]]:
    import quick_answers
    todo, seen = [], set()
    for lang, q in ui_questions() + corpus_questions():
        key = (lang, q)
        if key in seen or quick_answers.answer(q, lang) is not None:
            continue                                # ตอบในเครื่องได้อยู่แล้ว ไม่ต้องใช้ AI
        seen.add(key)
        if seed.get(lang, q, fresh_entry):
            continue                                # เตรียมไว้แล้วและข้อมูลยังสด
        todo.append(key)
    return todo


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=15, help="ทำกี่ข้อแล้วหยุด (ค่าเริ่มต้น 15)")
    ap.add_argument("--dry-run", action="store_true", help="แค่แสดงรายการ ไม่ยิง API")
    ap.add_argument("--test", action="store_true", help="ใช้ AI จำลอง ไม่ใช้โควตา (เขียนลงไฟล์ชั่วคราว)")
    ap.add_argument("--pause", type=float, default=13,
                    help="พักกี่วินาทีระหว่างข้อ (ค่าเริ่มต้น 13) — Gemini ฟรีจำกัดต่อนาทีด้วย ยิงรัวจะโดน 429 เสีย request เปล่า")
    args = ap.parse_args()

    import server
    from answer_cache import AnswerCache
    out = Path(tempfile.mkdtemp()) / "answer_seed.json" if args.test else SEED
    seed = AnswerCache(out)
    if not args.test:
        seed.data = AnswerCache(SEED).data          # เริ่มจากของเดิม (resume)
    todo = plan(seed, server.fresh_entry)
    print(f"ต้องเตรียม {len(todo)} ข้อ (มีแล้ว {len(seed)} ข้อ) · รอบนี้ทำไม่เกิน {args.limit} ข้อ")
    if args.dry_run:
        for lang, q in todo:
            print(f"  [{lang}] {q}")
        return 0

    s = server.Session()
    s.cache = AnswerCache(Path(tempfile.mkdtemp()) / "answer_cache.json")   # ไม่ปน cache ของผู้ใช้
    if args.test:
        s.set_test_mode(True)
    elif not s.has_key():
        print("ไม่พบ GEMINI_API_KEY (.env) — ใส่คีย์ก่อน หรือใช้ --test")
        return 1
    done = calls = 0
    for i, (lang, q) in enumerate(todo[:args.limit]):
        if i and not args.test:
            time.sleep(args.pause)
        s.set_lang(lang)
        s.reset()                                   # ทุกข้อเริ่มบทสนทนาใหม่ คำตอบจะไม่พึ่งข้อก่อนหน้า
        t0 = time.time()
        r = s.chat(q, force_ai=True)
        used = r.get("calls", 0)                    # นับจากที่ server ยิงจริง (ตัวนับรายวันรีเซ็ตตอนเที่ยงคืนได้)
        calls += used
        if r.get("error"):
            print(f"  ✗ [{lang}] {q[:50]} — {r['error'].splitlines()[0]}")
            if "โควตา" in r["error"] or "คนใช้เยอะ" in r["error"]:
                print("หยุด: โควตาหมด/คนแน่น ลองใหม่ทีหลัง (รันคำสั่งเดิม จะทำต่อจากข้อที่ค้าง)")
                break
            continue
        seed.put(lang, q, r["answer"], r.get("sources", []), r.get("model", ""), server.digest(r.get("sources", [])))
        done += 1
        print(f"  ✓ [{lang}] {q[:60]} · {time.time() - t0:.0f} วิ · {used} request · ที่มา {len(r.get('sources', []))}")
    print(f"เสร็จ {done} ข้อ · ใช้ {calls} request · เหลือ {len(todo) - done} ข้อ · ไฟล์ {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
