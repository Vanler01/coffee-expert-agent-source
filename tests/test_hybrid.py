"""เทสต์ hybrid RAG (BM25 + เวกเตอร์) — embedder จำลองทั้งหมด ไม่ใช้เน็ต ไม่กินโควตา"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import embeddings as E  # noqa: E402
from retrieval import Chunk, Retriever, load_pack  # noqa: E402


def unit(i: int, dim: int = E.DIM) -> list[float]:
    v = [0.0] * dim
    v[i] = 1.0
    return v


class FuseTest(unittest.TestCase):
    def test_rrf_uses_ranks_only(self):
        bm = [("a", 50.0), ("b", 3.0)]
        cos = [("b", 0.9), ("c", 0.8)]
        out = dict(E.fuse(bm, cos, 3))
        self.assertAlmostEqual(out["b"], round(1 / 62 + 1 / 61, 6))     # อันดับ 2 ใน BM25 + อันดับ 1 ในเวกเตอร์
        self.assertEqual(E.fuse(bm, cos, 3)[0][0], "b")
        self.assertEqual(len(E.fuse(bm, cos, 2)), 2)

    def test_normalize(self):
        v = E.normalize([3.0, 4.0])
        self.assertEqual(v, [0.6, 0.8])


class RetrieverHybridTest(unittest.TestCase):
    def setUp(self):
        self.chunks = [Chunk(source="t.md", title=t, text=f"{t}\n{body}") for t, body in [
            ("เคนยา", "กาแฟเคนยา เปรี้ยวสดใส ลูกเกดดำ"),
            ("บราซิล", "กาแฟบราซิล ถั่ว ช็อกโกแลต บอดี้หนัก"),
            ("เอธิโอเปีย", "กาแฟเอธิโอเปีย ดอกไม้ มะลิ"),
        ]]
        self.vecs = {c.label: unit(i) for i, c in enumerate(self.chunks)}

    def test_hybrid_brings_in_vector_only_match(self):
        """คำถามที่ไม่มีคำตรงกับหัวข้อเลย แต่เวกเตอร์ใกล้ → ยังได้หัวข้อนั้น (จุดประสงค์ของ hybrid)"""
        r = Retriever(self.chunks, kb_vectors=self.vecs, query_embedder=lambda q: unit(2))
        hits = r.search("กาแฟกลิ่นหอมเหมือนดอกไม้", 2)
        self.assertEqual(r.last_mode, "hybrid")
        self.assertIn(self.chunks[2].label, [h["source"] for h in hits])
        self.assertTrue(all(h["mode"] == "hybrid" and "cos" in h for h in hits))

    def test_embed_failure_falls_back_to_bm25(self):
        r = Retriever(self.chunks, kb_vectors=self.vecs, query_embedder=lambda q: None)
        hits = r.search("กาแฟบราซิล", 2)
        self.assertEqual(r.last_mode, "bm25")
        self.assertEqual(hits[0]["source"], self.chunks[1].label)

    def test_no_vectors_is_plain_bm25(self):
        calls = []
        r = Retriever(self.chunks, kb_vectors={}, query_embedder=lambda q: calls.append(q) or unit(0))
        self.assertEqual(r.mode, "bm25")
        r.search("กาแฟเคนยา", 2)
        self.assertEqual(calls, [])                      # ไม่มีเวกเตอร์ฐานความรู้ = ไม่เสียโควตา embed คำถาม


class VectorsFileTest(unittest.TestCase):
    def test_stale_after_edit(self):
        tmp = Path(tempfile.mkdtemp())
        c1, c2 = Chunk(source="a.md", title="A", text="aaa"), Chunk(source="a.md", title="B", text="bbb")
        items = {c.label: {"d": E.digest(c.text), "v": unit(0)} for c in (c1, c2)}
        (tmp / E.VECTORS_FILE).write_text(json.dumps({"model": E.MODEL, "dim": E.DIM, "items": items}), encoding="utf-8")
        self.assertEqual(E.stale(tmp, [c1, c2]), [])
        edited = Chunk(source="a.md", title="B", text="bbb แก้แล้ว")
        self.assertEqual(E.stale(tmp, [c1, edited]), [edited.label])

    def test_real_vectors_file_matches_knowledge_pack(self):
        """data/kb_vectors.json ต้องครบทุกหัวข้อ — แก้ data/coffee/*.md แล้วลืมรัน embed_kb.py จะฟ้องตรงนี้"""
        chunks = load_pack(ROOT / "data" / "coffee")
        if not (ROOT / "data" / E.VECTORS_FILE).exists():
            self.skipTest("ยังไม่มี data/kb_vectors.json")
        self.assertEqual(E.stale(ROOT / "data", chunks), [], "รัน .venv/bin/python embed_kb.py")


class QueryEmbedderTest(unittest.TestCase):
    def test_memo_and_pause(self):
        sent = []

        def send(texts, task, key, url=None):
            sent.append(texts[0])
            if texts[0] == "พัง":
                raise RuntimeError("embed HTTP 429")
            return [unit(1)]

        q = E.QueryEmbedder(key_fn=lambda: "k", send=send)
        self.assertEqual(q("ก"), unit(1))
        self.assertEqual(q("ก"), unit(1))
        self.assertEqual(sent, ["ก"])                    # คำถามเดิมไม่ยิงซ้ำ
        self.assertIsNone(q("พัง"))
        self.assertIsNone(q("ข"))                        # พัก 60 วิ ไม่ลองต่อ
        self.assertEqual(sent, ["ก", "พัง"])

    def test_no_key_no_call(self):
        q = E.QueryEmbedder(key_fn=lambda: "", send=lambda *a, **k: self.fail("ไม่ควรเรียก"))
        self.assertIsNone(q("ก"))


if __name__ == "__main__":
    unittest.main()
