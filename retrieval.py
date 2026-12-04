"""Retrieval — ค้นฐานความรู้แบบ RAG

ประกอบด้วยสองชั้น
1. BM25 เขียนด้วย Python ล้วน ไม่ต้องลง dependency เพิ่ม ใช้งานได้แบบออฟไลน์เสมอ
2. Embedding (ทางเลือก) เรียก Gemini ผ่าน API รูปแบบ OpenAI แล้ว cache ลงไฟล์ JSON
   ถ้าไม่มีคีย์หรือเรียกไม่สำเร็จ จะถอยกลับไปใช้ BM25 ให้อัตโนมัติ

เหตุผลที่ใช้ BM25 แทน embedding เป็นค่าเริ่มต้น: ไลบรารี embedding แบบรันในเครื่อง
(sentence-transformers + torch) กินพื้นที่ประมาณ 3 GB ซึ่งหนักเกินไปสำหรับงานส่งวิชา
ขณะที่ BM25 ให้ผลดีพอสำหรับฐานความรู้ขนาดนี้และอธิบายกลไกได้ชัดเจนกว่า
"""
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

THAI = re.compile(r"[฀-๿]+")
LATIN = re.compile(r"[a-zA-Z0-9]+")
NGRAM = 3

# พารามิเตอร์มาตรฐานของ BM25
K1 = 1.5
B = 0.75
# v10: คำฟุ่มเฟือยในคำถาม ("ช่วยอธิบาย … หน่อย") ไม่บอกเรื่อง — ตัดออกจากคำค้นก่อนตัดคำ (เอกสารไม่ตัด)
# เดิมไม่มีปัญหาเพราะฐานกาแฟไม่มีคำเหล่านี้ · tea.md มี "อธิบาย" ในเนื้อหา → แย่งผลค้น Maillard
QUERY_FILLER = re.compile(r"ช่วย|อธิบาย|หน่อย|ครับ|ค่ะ|ให้ฟัง|\bplease\b|\bexplain\b|\btell me\b", re.I)


@dataclass
class Chunk:
    """ความรู้หนึ่งก้อน = หนึ่งหัวข้อย่อยในไฟล์ markdown"""
    source: str          # เช่น "coffee/roast.md"
    title: str           # หัวข้อ ## ของก้อนนั้น
    text: str

    @property
    def label(self) -> str:
        return f"{self.source} § {self.title}" if self.title else self.source


def tokenize(text: str) -> list[str]:
    """ตัดคำแบบผสม: อังกฤษ/ตัวเลขตัดตามช่องว่าง ส่วนไทยไม่มีช่องว่างจึงใช้ n-gram ระดับตัวอักษร"""
    tokens = [word.lower() for word in LATIN.findall(text)]
    for run in THAI.findall(text):
        if len(run) <= NGRAM:
            tokens.append(run)
        else:
            tokens += [run[i:i + NGRAM] for i in range(len(run) - NGRAM + 1)]
    return tokens


def split_markdown(path: Path, source: str) -> list[Chunk]:
    """แบ่งไฟล์ markdown เป็นก้อนตามหัวข้อ ## — หนึ่งหัวข้อคือหนึ่งเรื่องที่ตอบได้จบในตัว"""
    chunks, title, buffer = [], "", []

    def flush():
        text = "\n".join(buffer).strip()
        if text:
            # ใส่หัวข้อไว้ในเนื้อด้วย เพราะคำสำคัญมักอยู่ที่หัวข้อ
            chunks.append(Chunk(source, title, f"{title}\n{text}" if title else text))

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            flush()
            title, buffer = line[3:].strip(), []
        elif line.startswith("# "):
            continue                      # หัวเรื่องของไฟล์ ข้ามไป
        else:
            buffer.append(line)
    flush()
    return chunks


def load_pack(pack_dir: Path) -> list[Chunk]:
    """อ่านไฟล์ความรู้ทุกไฟล์ในโฟลเดอร์หนึ่งชุด (.md ตอนพัฒนา · .txt ในชุดส่งงาน — เนื้อหาเหมือนกัน)

    ชื่ออ้างอิง (label) ใช้ "<ชุด>/<ชื่อ>.md" เสมอไม่ว่าไฟล์จริงจะเป็นนามสกุลไหน
    เพื่อให้ที่มา คำตอบที่เตรียมไว้ (digest) และหัวข้อตอบทันทีชี้ตรงกันทั้งสองแบบ"""
    if not pack_dir.is_dir():
        return []
    chunks, seen = [], set()
    for path in sorted([*pack_dir.glob("*.md"), *pack_dir.glob("*.txt")], key=lambda p: (p.stem, p.suffix != ".md")):
        if path.stem in seen:
            continue                                # มีทั้ง .md และ .txt ใช้ .md
        seen.add(path.stem)
        chunks += split_markdown(path, f"{pack_dir.name}/{path.stem}.md")
    return chunks


class BM25:
    """BM25 Okapi — ให้คะแนนตามความถี่ของคำในเอกสารเทียบกับความถี่ในคลังทั้งหมด"""

    # คำในหัวข้อบ่งบอกเรื่องของก้อนนั้นตรงกว่าคำในเนื้อ จึงนับซ้ำเพื่อถ่วงน้ำหนักให้สูงขึ้น
    TITLE_WEIGHT = 3

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.docs = [tokenize(c.title) * self.TITLE_WEIGHT + tokenize(c.text) for c in chunks]
        self.freqs = [Counter(d) for d in self.docs]
        self.lengths = [len(d) for d in self.docs]
        self.avg_len = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0
        df = Counter()
        for freq in self.freqs:
            df.update(freq.keys())
        total = len(self.docs)
        self.idf = {
            term: math.log(1 + (total - count + 0.5) / (count + 0.5))
            for term, count in df.items()
        }

    def search(self, query: str, k: int = 5, min_score: float = 0.5) -> list[tuple[float, Chunk]]:
        terms = tokenize(QUERY_FILLER.sub(" ", query)) or tokenize(query)
        if not terms or not self.docs:
            return []
        scored = []
        for i, freq in enumerate(self.freqs):
            length = self.lengths[i]
            score = 0.0
            for term in terms:
                count = freq.get(term)
                if not count:
                    continue
                norm = count * (K1 + 1) / (count + K1 * (1 - B + B * length / (self.avg_len or 1)))
                score += self.idf.get(term, 0.0) * norm
            if score > 0:
                scored.append((score, self.chunks[i]))
        scored.sort(key=lambda s: s[0], reverse=True)
        return [s for s in scored[:k] if s[0] >= min_score]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class Retriever:
    """รวม BM25 กับ embedding ไว้หลังหน้าตาเดียว — ใช้ embedding เมื่อเปิดใช้และเรียกได้เท่านั้น"""

    def __init__(self, chunks: list[Chunk], embedder=None, cache_path: Path | None = None,
                 kb_vectors: dict | None = None, query_embedder=None):
        self.chunks = chunks
        self.bm25 = BM25(chunks)
        self.embedder = embedder
        self.cache_path = cache_path
        self.vectors: list[list[float]] | None = None
        self.note = ""
        # hybrid: เวกเตอร์ของฐานความรู้ทำไว้ล่วงหน้า (embed_kb.py) + แปลงคำถามตอนใช้งาน (embeddings.QueryEmbedder)
        self.kb_vectors = kb_vectors or {}
        self.query_embedder = query_embedder
        self.last_mode = "bm25"
        if embedder is not None:
            self._prepare_vectors()

    def _prepare_vectors(self):
        cache = {}
        if self.cache_path and self.cache_path.exists():
            try:
                cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cache = {}
        missing = [c for c in self.chunks if c.label not in cache]
        if missing:
            try:
                vectors = self.embedder([c.text for c in missing])
            except Exception as e:                       # noqa: BLE001 — ถอยไป BM25 ไม่ว่าพังด้วยเหตุใด
                self.note = f"ใช้ embedding ไม่ได้ ({e}) — ใช้ BM25 แทน"
                self.embedder = None
                return
            for chunk, vector in zip(missing, vectors):
                cache[chunk.label] = vector
            if self.cache_path:
                try:
                    self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                    self.cache_path.write_text(json.dumps(cache), encoding="utf-8")
                except OSError:
                    pass                                 # cache ไม่ได้ก็ไม่เป็นไร
        self.vectors = [cache[c.label] for c in self.chunks]

    @property
    def mode(self) -> str:
        if self.vectors:
            return "embedding"
        return "hybrid" if (self.kb_vectors and self.query_embedder) else "bm25"

    def hybrid_search(self, query: str, k: int = 5, pool: int = 10) -> list[dict] | None:
        """BM25 + เวกเตอร์ รวมอันดับด้วย RRF · None = แปลงคำถามไม่ได้ (ให้ใช้ BM25)
        score ที่คืนยังเป็นคะแนน BM25 (0 ถ้ามาจากเวกเตอร์อย่างเดียว) เพื่อให้เกณฑ์ WEAK_MATCH เดิมใช้ต่อได้ · cos แยกไว้"""
        import embeddings
        qv = self.query_embedder(query)
        if qv is None:
            return None
        bm = [(c.label, s) for s, c in self.bm25.search(query, pool)]
        by = {c.label: c for c in self.chunks}
        cos = sorted(((lb, embeddings.dot(qv, v)) for lb, v in self.kb_vectors.items() if lb in by),
                     key=lambda x: -x[1])[:pool]
        bm_s, cos_s = dict(bm), dict(cos)
        self.last_mode = "hybrid"
        return [{"source": lb, "text": by[lb].text, "score": round(bm_s.get(lb, 0.0), 2),
                 "cos": round(cos_s.get(lb, 0.0), 3), "mode": "hybrid"}
                for lb, _ in embeddings.fuse(bm, cos, k)]

    def search(self, query: str, k: int = 5) -> list[dict]:
        self.last_mode = "bm25"
        if self.kb_vectors and self.query_embedder and not self.vectors:
            hits = self.hybrid_search(query, k)
            if hits is not None:
                return hits
        if self.vectors:
            try:
                qv = self.embedder([query])[0]
            except Exception as e:                       # noqa: BLE001
                self.note = f"embed คำถามไม่สำเร็จ ({e}) — ใช้ BM25 แทน"
                self.vectors = None
            else:
                scored = sorted(
                    ((_cosine(qv, v), self.chunks[i]) for i, v in enumerate(self.vectors)),
                    key=lambda s: s[0], reverse=True,
                )
                return [
                    {"source": c.label, "text": c.text, "score": round(s, 3), "mode": "embedding"}
                    for s, c in scored[:k] if s > 0.3
                ]
        return [
            {"source": c.label, "text": c.text, "score": round(s, 2), "mode": "bm25"}
            for s, c in self.bm25.search(query, k)
        ]


def gemini_embedder(model: str = "gemini-embedding-001", dimensions: int = 768):
    """คืนฟังก์ชันสร้าง embedding ผ่าน endpoint รูปแบบ OpenAI ของ Gemini (ต้องมี GEMINI_API_KEY)"""
    import os

    from openai import OpenAI

    import config

    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("ไม่พบ GEMINI_API_KEY — ตั้งค่าก่อนจึงจะใช้ embedding ได้")
    client = OpenAI(api_key=key, base_url=config.GEMINI_BASE_URL)

    def embed(texts: list[str]) -> list[list[float]]:
        out = []
        for i in range(0, len(texts), 32):               # ยิงทีละชุดกัน payload ใหญ่เกิน
            batch = client.embeddings.create(model=model, input=texts[i:i + 32],
                                             dimensions=dimensions)
            out += [item.embedding for item in batch.data]
        return out

    return embed
