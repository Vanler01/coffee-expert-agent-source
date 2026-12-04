"""จำคำตอบของ AI ไว้ — ถามซ้ำหรือถามคล้ายเดิม ตอบได้ทันทีโดยไม่กินโควตา

มีสองชุด ใช้คลาสเดียวกัน
- cache ของผู้ใช้ (USER_DIR/answer_cache.json) — เก็บจากที่ถามจริง เฉพาะคำถามแรกของบทสนทนา
  เพราะคำถามต่อเนื่องอย่าง "แล้วอันนั้นล่ะ" ความหมายขึ้นกับคำถามก่อนหน้า ตอบจาก cache จะผิด
- คำตอบเตรียมล่วงหน้า (data/answer_seed.json) — สร้างด้วย `python prefetch.py` ติดไปกับแอป
  คำถามในชุดนี้เขียนให้อ่านรู้เรื่องในตัว (ปุ่มตัวอย่าง, "ถามเพิ่มเติม" ของวงล้อ) จึงตอบได้ทุกจังหวะ

ทุกคำตอบจด digest ของหัวข้อที่อ้าง ถ้าฐานความรู้ตรงนั้นถูกแก้ คำตอบเก่าจะไม่ถูกใช้อีก (กันตอบข้อมูลเก่า)
"""
import json
import re
import time
from pathlib import Path

MAX_ENTRIES = 300
# ความเหมือนขั้นต่ำ (Dice ของ character trigram) — วัดจริง 2 ต.ค. 2569: ถามซ้ำคนละสำนวน 0.78–0.88,
# คนละคำถามแต่เรื่องเดียวกัน ≤ 0.70 (เช่น "ไม่เปรี้ยว บอดี้หนัก" vs "เปรี้ยวสดชื่น บอดี้เบา") → ตั้งไว้ตรงช่องว่าง
# คู่ตัวอย่างอยู่ใน tests/test_quick.py ถ้าจะปรับเลขนี้ต้องให้เทสต์นั้นผ่าน
SIMILAR = 0.77
_TAIL = re.compile(r"[\s?？!！.。]+$|(ครับ|ค่ะ|คะ|นะ|จ้า|จ้ะ|หน่อย)+$")


def normalize(text: str) -> str:
    t = " ".join(str(text).lower().split())
    for _ in range(3):
        t = _TAIL.sub("", t).strip()
    return t


def _grams(text: str) -> set[str]:
    t = normalize(text).replace(" ", "")
    return {t[i:i + 3] for i in range(max(len(t) - 2, 1))}


def similarity(a: str, b: str) -> float:
    """Dice ของ character trigram — ใช้ได้ทั้งไทย (ไม่มีเว้นวรรค) และอังกฤษ"""
    ga, gb = _grams(a), _grams(b)
    return 2 * len(ga & gb) / (len(ga) + len(gb)) if ga and gb else 0.0


class AnswerCache:
    def __init__(self, path: Path, writable: bool = True):
        self.path = path
        self.writable = writable
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}

    @staticmethod
    def _key(lang: str, question: str) -> str:
        return f"{lang}|{normalize(question)}"

    def get(self, lang: str, question: str, valid=lambda e: True) -> dict | None:
        e = self.data.get(self._key(lang, question))
        return e if e and valid(e) else None

    def similar(self, lang: str, question: str, anchors=lambda q: set(), valid=lambda e: True):
        """คำถามที่ใกล้เคียงที่สุด (≥ SIMILAR) และพูดถึงเรื่องเดียวกัน (anchors เท่ากัน)
        เช่น "cold brew ใช้อัตราส่วนเท่าไรครับ" ≈ "cold brew ใช้อัตราส่วนเท่าไหร่"
        แต่ "ทำไมกาแฟเคนยา..." ≠ "ทำไมกาแฟโคลอมเบีย..." แม้ประโยคเกือบเหมือน เพราะ anchors ต่างกัน
        คืน (คะแนน, entry) หรือ None"""
        want = anchors(question)
        best = None
        for key, e in self.data.items():
            k_lang, _, k_q = key.partition("|")
            if k_lang != lang or not valid(e):
                continue
            q = e.get("question", k_q)
            score = similarity(question, q)
            if score >= SIMILAR and anchors(q) == want and (best is None or score > best[0]):
                best = (score, e)
        return best

    def put(self, lang: str, question: str, answer: str, sources: list[str], model: str,
            digest: str = "") -> None:
        if not normalize(question) or not answer.strip():
            return
        self.data[self._key(lang, question)] = {"question": question.strip(), "answer": answer,
                                                "sources": sources, "model": model, "digest": digest,
                                                "at": int(time.time())}
        if len(self.data) > MAX_ENTRIES and self.writable and self.path.name == "answer_cache.json":
            for k in sorted(self.data, key=lambda k: self.data[k].get("at", 0))[:len(self.data) - MAX_ENTRIES]:
                del self.data[k]                    # ทิ้งอันเก่าสุด (เฉพาะ cache ผู้ใช้ ชุดเตรียมล่วงหน้าไม่จำกัด)
        self.save()

    def save(self) -> None:
        if not self.writable:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass                                    # เขียนไม่ได้ก็แค่จำไม่ได้ ไม่ทำให้คำตอบพัง

    def __len__(self) -> int:
        return len(self.data)
