"""ทำเวกเตอร์ของฐานความรู้ไว้ล่วงหน้า → data/kb_vectors.json (ใช้คีย์ GEMINI_API_KEY ใน .env)

    .venv/bin/python embed_kb.py            embed เฉพาะหัวข้อที่ใหม่/แก้ไข (หัวข้อเดิมไม่ยิงซ้ำ)
    .venv/bin/python embed_kb.py --check    แค่บอกว่าหัวข้อไหนยังไม่มีเวกเตอร์ (ไม่ใช้เน็ต)

ใช้โควตา embedding (แยกจากโควตาตอบคำถาม) เท่ากับจำนวนหัวข้อที่ต้องทำใหม่ · รันหลังแก้ data/coffee/*.md ทุกครั้ง
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402,F401  (โหลด .env)
import embeddings as E  # noqa: E402
from retrieval import load_pack  # noqa: E402

CHARS = 20_000    # ตัวอักษรต่อก้อน (ไทย ~1 โทเค็น/1–2 ตัวอักษร → ไม่เกินโควตาต่อนาทีของรุ่นฟรี)
PAUSE = 62        # วินาทีระหว่างก้อน (โควตารีเซ็ตทุกนาที)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    data = ROOT / "data"
    chunks = load_pack(data / "coffee")
    missing = E.stale(data, chunks)
    if args.check or not missing:
        print(f"หัวข้อทั้งหมด {len(chunks)} · ยังไม่มีเวกเตอร์ {len(missing)}")
        for m in missing[:10]:
            print("  -", m)
        return 1 if (args.check and missing) else 0
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        print("ไม่มี GEMINI_API_KEY ใน .env")
        return 1
    todo = [c for c in chunks if c.label in set(missing)]
    # Gemini ฟรีจำกัดโทเค็นต่อนาที (ส่งทั้งฐานความรู้รวดเดียวได้ 429) → แบ่งก้อนละ ~CHARS ตัวอักษร พัก PAUSE วิ
    # บันทึกลงไฟล์ทุกก้อน — หลุดกลางทางรันใหม่ก็ทำต่อเฉพาะที่ขาด
    groups, cur, size = [], [], 0
    for c in todo:
        if cur and size + len(c.text) > CHARS:
            groups.append(cur)
            cur, size = [], 0
        cur.append(c)
        size += len(c.text)
    if cur:
        groups.append(cur)
    have = E.load_vectors(data, chunks)
    items = {c.label: {"d": E.digest(c.text), "v": have[c.label]} for c in chunks if c.label in have}
    done = 0
    for gi, g in enumerate(groups, 1):
        for attempt in range(3):
            try:
                vecs = E.embed_texts([c.text for c in g], "RETRIEVAL_DOCUMENT", key,
                                     titles=[c.title or c.source for c in g], timeout=60)
                break
            except RuntimeError as e:
                if "429" not in str(e) or attempt == 2:
                    raise
                print(f"  ก้อน {gi}: โควตาต่อนาทีเต็ม พัก {PAUSE} วิ แล้วลองใหม่")
                time.sleep(PAUSE)
        for c, v in zip(g, vecs):
            items[c.label] = {"d": E.digest(c.text), "v": v}
        done += len(g)
        out = {"model": E.MODEL, "dim": E.DIM, "items": {c.label: items[c.label] for c in chunks if c.label in items}}
        (data / E.VECTORS_FILE).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"  ก้อน {gi}/{len(groups)}: {len(g)} หัวข้อ ({sum(len(c.text) for c in g):,} ตัวอักษร) · รวม {done}/{len(todo)}")
        if gi < len(groups):
            time.sleep(PAUSE)
    print(f"✅ embed ใหม่ {len(todo)} หัวข้อ (ใช้โควตา embedding {len(todo)} ครั้ง ใน {len(groups)} คำขอ)"
          f" · รวม {len(chunks)} หัวข้อ → data/{E.VECTORS_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
