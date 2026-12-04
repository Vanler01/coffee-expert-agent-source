"""Embedding ของ Gemini สำหรับค้นแบบ hybrid (BM25 + เวกเตอร์)

- เวกเตอร์ของฐานความรู้ทำไว้ล่วงหน้าตอน build (python embed_kb.py → data/kb_vectors.json) ไม่เสียโควตาตอนใช้งาน
- ตอนใช้งานแปลงแค่ "คำถาม" 1 ครั้ง (เฉพาะคำถามที่ต้องไปถึง AI) ด้วย QueryEmbedder
- เน็ตหลุด / โควตาหมด / ช้าเกิน → คืน None แล้วค้นด้วย BM25 อย่างเดียว คำตอบยังออกได้เสมอ
- เรียก REST ของ Gemini ตรง (batchEmbedContents) ด้วย urllib ของ Python เอง (ไม่ต้องลงไลบรารีเพิ่ม · httpx ไม่ได้มากับ openai 3.x)
"""
import hashlib
import json
import math
import os
import time
from pathlib import Path

MODEL = "gemini-embedding-001"
DIM = 256                     # ตัดเหลือ 256 มิติ (Matryoshka) — เล็กพอใส่ในเว็บ ความแม่นยังดี
URL = "https://generativelanguage.googleapis.com/v1beta/models/{m}:batchEmbedContents"
VECTORS_FILE = "kb_vectors.json"
RRF_K = 60                    # ค่ามาตรฐานของ Reciprocal Rank Fusion
TIMEOUT = 4.0


def digest(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def normalize(v: list[float]) -> list[float]:
    """ทำให้ยาว 1 (Gemini แนะนำเมื่อตัดมิติ) แล้วปัด 4 ตำแหน่ง → cosine = dot product"""
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [round(x / n, 4) for x in v]


def dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def embed_texts(texts: list[str], task: str, key: str, titles: list[str] | None = None,
                timeout: float = TIMEOUT, url: str | None = None) -> list[list[float]]:
    """แปลงข้อความเป็นเวกเตอร์ (ยิงทีละ 100) · task = RETRIEVAL_DOCUMENT หรือ RETRIEVAL_QUERY"""
    import urllib.error
    import urllib.request
    out = []
    for i in range(0, len(texts), 100):
        reqs = []
        for j, t in enumerate(texts[i:i + 100]):
            r = {"model": f"models/{MODEL}", "content": {"parts": [{"text": t}]},
                 "taskType": task, "outputDimensionality": DIM}
            if titles and task == "RETRIEVAL_DOCUMENT":
                r["title"] = titles[i + j]
            reqs.append(r)
        headers = {"Content-Type": "application/json", **({"x-goog-api-key": key} if key else {})}
        req = urllib.request.Request(url or URL.format(m=MODEL), data=json.dumps({"requests": reqs}).encode("utf-8"),
                                     headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"embed HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}") from None
        out += [normalize(e["values"]) for e in body["embeddings"]]
    return out


def load_vectors(data_dir: Path, chunks) -> dict[str, list[float]]:
    """เวกเตอร์ของ chunk ที่ยังตรงกับเนื้อหาปัจจุบัน (digest ตรง) · chunk ที่แก้แล้วแต่ยังไม่ embed ใหม่จะไม่มีเวกเตอร์"""
    path = data_dir / VECTORS_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if data.get("model") != MODEL or data.get("dim") != DIM:
        return {}
    items = data.get("items", {})
    return {c.label: items[c.label]["v"] for c in chunks
            if c.label in items and items[c.label].get("d") == digest(c.text)}


def stale(data_dir: Path, chunks) -> list[str]:
    """chunk ที่ยังไม่มีเวกเตอร์หรือเวกเตอร์ล้าหลัง (ให้ check.py / release.py ฟ้อง)"""
    have = load_vectors(data_dir, chunks)
    return [c.label for c in chunks if c.label not in have]


def fuse(bm25: list[tuple[str, float]], cos: list[tuple[str, float]], k: int) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion: คะแนน = Σ 1/(60 + อันดับ) จากทั้งสองรายการ (อันดับเริ่ม 1)
    ไม่ต้องปรับสเกลคะแนน BM25 กับ cosine ให้เท่ากัน เพราะใช้แค่อันดับ"""
    score: dict[str, float] = {}
    order: list[str] = []
    for lst in (bm25, cos):
        for rank, (label, _) in enumerate(lst, start=1):
            if label not in score:
                score[label] = 0.0
                order.append(label)
            score[label] += 1.0 / (RRF_K + rank)
    ranked = sorted(order, key=lambda lb: (-score[lb], order.index(lb)))
    return [(lb, round(score[lb], 6)) for lb in ranked[:k]]


class QueryEmbedder:
    """แปลงคำถามเป็นเวกเตอร์ · จำผลล่าสุดไว้ (คำถามเดิม = ไม่ยิงซ้ำ) · พลาดแล้วพัก 60 วิ ไม่ถ่วงทุกคำถาม"""

    def __init__(self, key_fn=lambda: os.environ.get("GEMINI_API_KEY", ""), url: str | None = None,
                 send=embed_texts):
        self.key_fn, self.url, self.send = key_fn, url, send
        self.memo: dict[str, list[float]] = {}
        self.pause_until = 0.0
        self.calls = 0
        self.note = ""

    def __call__(self, text: str) -> list[float] | None:
        if text in self.memo:
            return self.memo[text]
        if time.time() < self.pause_until:
            return None
        key = self.key_fn()
        if not key and not self.url:
            return None
        try:
            self.calls += 1
            v = self.send([text], "RETRIEVAL_QUERY", key, url=self.url)[0]
        except Exception as e:                       # noqa: BLE001 — ถอยไป BM25 ไม่ว่าพังด้วยเหตุใด
            self.note = f"embed คำถามไม่สำเร็จ ({str(e)[:80]}) — ใช้ BM25 อย่างเดียว"
            self.pause_until = time.time() + 60
            return None
        if len(self.memo) > 64:
            self.memo.clear()
        self.memo[text] = v
        return v
