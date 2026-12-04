"""วัดคุณภาพการตอบแบบไม่กินโควตา — แนวเดียวกับ `npm run bench` ของ KitchenFlow

    python bench.py           พิมพ์คะแนน + ข้อที่พลาด
    python bench.py --fail    exit 1 ถ้ามีข้อพลาด (ใช้ก่อนบอกว่าเสร็จ)

วัด 2 อย่างจาก tests/qa_corpus.py
1. ตัวเลือกเส้นทาง: คำถามไปถูกทางไหม (ตอบทันที / คิดสูตร / ส่ง AI)
2. RAG: ถ้าส่ง AI แล้ว BM25 ค้นเจอหัวข้อที่ถูกใน 3 อันดับแรกไหม (agent ค้นด้วยภาษาไทยตาม prompt
   แต่ที่นี่ค้นด้วยคำถามดิบ = กรณีแย่สุด)
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import quick_answers  # noqa: E402
from knowledge_base import KnowledgeBase  # noqa: E402
from qa_corpus import CORPUS  # noqa: E402


def route(text: str, lang: str):
    r = quick_answers.answer(text, lang)
    if r is None:
        return None
    return f"calc:{r['id']}" if r["kind"] == "calc" else r["id"]


def run() -> dict:
    quick_answers.bind(ROOT / "data")
    kb = KnowledgeBase(ROOT / "data", domain="coffee")
    route_ok, rag_n, rag_ok = 0, 0, 0
    fails = []
    t0 = time.perf_counter()
    for text, lang, want, head in CORPUS:
        got = route(text, lang)
        if got == want:
            route_ok += 1
        else:
            fails.append(f"เส้นทาง  {text!r} [{lang}] ควรเป็น {want} ได้ {got}")
        if head:
            rag_n += 1
            hits = kb.search_domain(quick_answers.expand_query(text), k=3)
            titles = [h["source"].split("§ ", 1)[-1] for h in hits] if isinstance(hits, list) else []
            if any(t.startswith(head) for t in titles):
                rag_ok += 1
            else:
                fails.append(f"RAG     {text!r} ควรเจอ '{head}' ได้ {[t[:24] for t in titles]}")
    ms = (time.perf_counter() - t0) * 1000 / len(CORPUS)
    local = sum(1 for _, _, w, _ in CORPUS if w)
    return {"n": len(CORPUS), "route": route_ok, "rag_n": rag_n, "rag": rag_ok, "local": local,
            "ms": ms, "fails": fails}


def main() -> int:
    r = run()
    pct = lambda a, b: f"{a}/{b} ({a * 100 / max(b, 1):.0f}%)"  # noqa: E731
    print(f"เส้นทางถูก         {pct(r['route'], r['n'])}")
    print(f"RAG เจอใน 3 อันดับ  {pct(r['rag'], r['rag_n'])}")
    print(f"ตอบได้โดยไม่ใช้โควตา {pct(r['local'], r['n'])} ของคลังคำถาม")
    print(f"เวลาเฉลี่ย          {r['ms']:.1f} ms/คำถาม")
    for f in r["fails"]:
        print("  ✗", f)
    return 1 if "--fail" in sys.argv and r["fails"] else 0


if __name__ == "__main__":
    sys.exit(main())
