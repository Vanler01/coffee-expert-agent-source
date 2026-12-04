"""เทสต์การตอบทันที (quick_answers) + เครื่องคิดสูตรชง + คลังคำถาม — ไม่ใช้เน็ต ไม่กินโควตา"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import quick_answers as qa  # noqa: E402
from qa_corpus import CORPUS  # noqa: E402

NUM = re.compile(r"\d+(?:[.,]\d+)*")


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUM.findall(text)}


class QuickAnswerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.missing = qa.bind(ROOT / "data")

    def test_every_source_exists_in_knowledge_pack(self):
        self.assertEqual(self.missing, [])

    def test_numbers_in_cards_come_from_the_sources(self):
        """ตัวเลขทุกตัวที่โชว์ต้องมีในหัวข้อที่อ้าง — กันพิมพ์ผิด/จำผิดแบบที่ AI ชอบทำ"""
        for t in qa.TOPICS:
            allowed = numbers(" ".join(t.texts)) | {"1", "2"}   # "1:15", "2×", "#1" ใช้เลขเล็กเป็นตัวอักษร
            for lang in qa.LANGS:
                self.assertTrue(t.lines.get(lang), f"{t.id} ไม่มีภาษา {lang}")
                for line in t.lines[lang]:
                    extra = numbers(line) - allowed
                    self.assertFalse(extra, f"{t.id}/{lang}: {extra} ไม่มีในแหล่ง — {line}")

    def test_corpus_routes(self):
        bad = [(q, w, self._route(q, lang)) for q, lang, w, _ in CORPUS if self._route(q, lang) != w]
        self.assertEqual(bad, [])

    @staticmethod
    def _route(text, lang):
        r = qa.answer(text, lang)
        return None if r is None else (f"calc:{r['id']}" if r["kind"] == "calc" else r["id"])

    def test_brew_calculator_math(self):
        r = qa.answer("กาแฟ 20 กรัม ดริป ใช้น้ำเท่าไหร่", "th")
        self.assertIn("300–340 g", r["title"])
        r = qa.answer("น้ำ 500 มล. V60 ใช้กาแฟกี่กรัม", "th")
        self.assertIn("29–33 g", r["title"])            # 500/17 = 29.4, 500/15 = 33.3
        r = qa.answer("espresso 18g", "en")
        self.assertIn("36 g", r["title"])
        self.assertIn("in the cup", r["title"])
        r = qa.answer("cold brew 1,5 g", "th")             # ทศนิยมแบบจุลภาค
        self.assertIn("12–15 g", r["title"])

    def test_brew_calc_directions_and_variants(self):
        def calc(q, lang="th"):
            r = qa.answer(q, lang)
            self.assertIsNotNone(r, q)
            return r["title"], " ".join(r["lines"])
        # น้ำกาแฟที่ได้ ≠ ผงกาแฟ (บั๊กเดิม: ตอบว่าใช้กาแฟ 36 g ได้ 72 g)
        t, body = calc("ชงเอสเปรสโซ ได้น้ำกาแฟ 36 กรัม ต้องกดกี่วินาที แรงดันเท่าไหร่")
        self.assertIn("กาแฟบด 18 g", t)
        self.assertIn("36 ÷ 2 = 18 g", body)
        self.assertIn("25–30 วินาที", body)
        self.assertIn("9 บาร์", body)
        self.assertIn("กาแฟบด 18 g → น้ำกาแฟในถ้วย 18–27 g", calc("ristretto 18 กรัม ได้กี่กรัม")[0])
        self.assertIn("54 g or more", calc("lungo 18g", "en")[0])
        self.assertIn("20 g ground coffee", calc("espresso 40 g out, how much coffee?", "en")[0])
        # Bloom = 2 × กาแฟ · เวลารวมต้องอยู่ในการ์ดเมื่อถามเวลา
        t, body = calc("กาแฟ 20 กรัม ดริป ใช้น้ำเท่าไหร่")
        self.assertIn("2 × 20 = 40 g", body)
        self.assertIn("2:30–3:30", calc("ดริปน้ำ 300 มล. ต้องใช้เวลากี่นาที")[1])
        # แก้ว: มีขนาด → คูณ · ไม่มีขนาด → บอกให้ระบุ (ไม่เดาขนาดแก้วเอง)
        t, body = calc("ดริป 2 แก้ว แก้วละ 200 มล. ใช้กาแฟกี่กรัม")
        self.assertIn("24–27 g", t)
        self.assertIn("2 แก้ว × 200 มล. = 400 มล.", body)
        r = qa.answer("ชง 2 แก้ว ดริป ใช้กาแฟกี่กรัม", "th")
        self.assertEqual(r["kind"], "local")
        self.assertIn("ไม่ได้กำหนดขนาด 1 แก้ว", r["lines"][0])
        self.assertIn("67 g", calc("french press 1 ลิตร ใช้กาแฟกี่กรัม")[0])
        # ข้อมูลที่เพิ่ม 3 ต.ค. 2569 (Moka 1:10 · ถ้วยตามฐานความรู้ · ตุรกี ≥ 7 g/ถ้วย · เจือจาง 2:1–1:1 · ช็อต ~7 g)
        self.assertIn("กาแฟ 20 g : น้ำ 200 ml", calc("moka pot น้ำ 200 มล. ใช้กาแฟกี่กรัม")[0])
        t, body = calc("moka pot 3 ถ้วย ใช้กาแฟเท่าไหร่")
        self.assertIn("กาแฟ 15 g", t)
        self.assertIn("3 ถ้วย × 50 มล.", body)
        self.assertIn("อย่างน้อย 14 g", calc("กาแฟตุรกี 2 ถ้วย ใช้กาแฟกี่กรัม")[0])
        self.assertIn("3 cups", calc("turkish coffee 300 ml", "en")[0])
        t, body = calc("หัวเชื้อ cold brew 200 มล. ผสมน้ำเท่าไหร่")
        self.assertIn("น้ำหรือนม 100–200 ml", t)
        self.assertIn("กาแฟบด 14 g", calc("เอสเปรสโซ 2 ช็อต ใช้กาแฟเท่าไหร่")[0])
        self.assertIn("14 g", calc("double espresso how much coffee", "en")[0])
        self.assertIn("กาแฟบด 18 g", calc("เอสเปรสโซ double 18 กรัม ได้กี่กรัม")[0])   # ให้กรัมมา → ใช้กรัมนั้น ไม่ใช่ 7 × 2

    def test_ratios_match_knowledge_pack(self):
        """อัตราส่วนในเครื่องคิดต้องตรงกับไฟล์ brewing.md"""
        for method, (_, _, lo, hi) in qa.RATIOS.items():
            text = " ".join(qa.BY_ID.get(method, qa.BY_ID["espresso"]).texts)
            self.assertIn(f"1:{qa._r(lo)}", text, method)
            if hi is not None:
                self.assertIn(f"1:{qa._r(hi)}", text, method)
        text = " ".join(qa.BY_ID["espresso"].texts)
        for fixed in ("25–30 วินาที", "9 บาร์", "90–94"):                 # ค่าคงที่ของเอสเปรสโซในการ์ด
            self.assertIn(fixed, text)
        self.assertIn("สองเท่าของน้ำหนักกาแฟ", " ".join(qa.BY_ID["pourover"].texts))   # ที่มาของ Bloom = 2 × กาแฟ

    def test_cards_have_sources_and_follow_ups(self):
        r = qa.answer("อยากชงโคลด์บรูว์ ใช้อัตราส่วนเท่าไหร่", "th")
        self.assertIn("coffee/brewing.md § Cold Brew", r["sources"])
        self.assertTrue(r["related"])
        self.assertTrue(all(isinstance(x, str) and x for x in r["related"]))

    def test_other_languages_go_to_agent(self):
        self.assertIsNone(qa.answer("cold brew ratio", "it"))
        self.assertIsNone(qa.answer("cold brew ratio", "zh"))

    def test_flavor_data_covers_wheel_and_md_is_fresh(self):
        import json
        import make_flavors_md
        info = json.loads(make_flavors_md.JSON_FILE.read_text(encoding="utf-8"))
        names = set()
        for cat in make_flavors_md.wheel():
            for node in [cat, *cat.get("children", [])]:
                names |= {x["name"] for x in [node, *node.get("children", [])]}
        self.assertEqual(names, set(info) - {"_note"})
        for name, x in info.items():
            if name != "_note":
                self.assertTrue(all(x.get(k) for k in ("th", "en", "from_th", "from_en")), name)
                self.assertIn(x["kind"], ("good", "defect", "neutral"), name)
        self.assertEqual(make_flavors_md.MD_FILE.read_text(encoding="utf-8"), make_flavors_md.build(),
                         "flavors.md ล้าหลัง flavors.json — รัน python make_flavors_md.py")

    def test_expand_query_adds_flavor_category(self):
        self.assertIn("กลิ่นรสหมวด FRUITY", qa.expand_query("กาแฟที่ให้กลิ่นรส BLUEBERRY มาจากไหน"))
        self.assertNotIn("กลิ่นรสหมวด", qa.expand_query("PINEAPPLES"))   # ต้องเป็นคำเต็ม
        # ตัวพิมพ์ใหญ่เท่านั้น (ชื่อแบบในวงล้อ) — "honey process" ธรรมดาต้องไม่ถูกดึงไปหมวด SWEET
        self.assertNotIn("กลิ่นรสหมวด", qa.expand_query("is honey process sweeter"))

    def test_txt_knowledge_pack_gives_same_labels(self):
        """ชุดส่งงานแปลง .md → .txt — ต้องได้ chunk และชื่ออ้างอิงเหมือนเดิมทุกตัว (ที่มา/digest ไม่เพี้ยน)"""
        import shutil
        import tempfile
        from retrieval import load_pack
        tmp = Path(tempfile.mkdtemp()) / "coffee"
        shutil.copytree(ROOT / "data" / "coffee", tmp)
        for f in tmp.glob("*.md"):
            f.rename(f.with_suffix(".txt"))
        a = [(c.label, c.text) for c in load_pack(ROOT / "data" / "coffee")]
        b = [(c.label, c.text) for c in load_pack(tmp)]
        self.assertEqual(a, b)
        self.assertFalse(list(tmp.glob("*.md")))

    def test_expand_query_adds_thai_heading(self):
        q = qa.expand_query("How long should beans rest after roasting?")
        self.assertIn("การพักเมล็ด", q)
        self.assertEqual(qa.expand_query("สวัสดี"), "สวัสดี")


class ServerRoutingTest(unittest.TestCase):
    """เส้นทางใน server.Session ที่ไม่ต้องใช้ AI — ต้องทำงานได้แม้ไม่มีคีย์ และไม่ยิงเน็ต"""

    def setUp(self):
        import tempfile
        import server
        from answer_cache import AnswerCache
        self.tmp = Path(tempfile.mkdtemp())
        self.s = server.Session()
        self.s.lang = "th"                            # เทสต์นี้ใช้คำถาม/คำตอบภาษาไทย (ค่าเริ่มต้นแอปเป็น en ตั้งแต่ 3 ธ.ค. 2569)
        self.s.tracer = server.CollectingTracer(self.tmp)   # log ลงโฟลเดอร์ชั่วคราว ไม่ใช่ logs/ ของโปรเจกต์
        self.s.has_key = lambda: False               # ห้ามแตะคีย์จริงใน .env
        self.s.cache = AnswerCache(self.tmp / "answer_cache.json")
        self.s.seed = AnswerCache(self.tmp / "answer_seed.json")          # ไม่ใช้ชุดเตรียมล่วงหน้าของจริง
        self.s.quota = server.QuotaTracker(self.tmp / "quota.json", server.MODEL_CHAIN)   # ไม่อ่านตัวนับจริง
        self.s.metrics_file = self.tmp / "verdict_log.jsonl"                # v8: ไม่เขียน log วัดผลลงโฟลเดอร์จริง
        self.s.feedback_file = self.tmp / "feedback.jsonl"
        real_build = self.s.build

        def no_network_build(**kw):
            # เทสต์ห้ามยิง API จริงเด็ดขาด (เคยหลุดไปยิง Gemini จริงจนเสียโควตา 2 ต.ค. 2569) — ใช้ได้แค่ AI จำลอง
            if not self.s.test_mode:
                raise RuntimeError("blocked: test tried to call the real API")
            return real_build(**kw)
        self.s.build = no_network_build

    def test_local_answer_without_key(self):
        r = self.s.chat("อยากชงโคลด์บรูว์ ใช้อัตราส่วนเท่าไหร่")
        self.assertEqual(r["kind"], "local")
        self.assertIn("1:8–1:10", r["card"]["lines"][0])

    def test_cache_hit_is_served_without_key(self):
        self.s.cache.put("th", "ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "เพราะ SL28", ["coffee/origins.md § เคนยา (Kenya)"], "m")
        r = self.s.chat("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ ครับ?")     # ลงท้ายต่างกันก็ต้องเจอ
        self.assertEqual(r["kind"], "cache")
        self.assertEqual(r["answer"], "เพราะ SL28")
        self.assertTrue((self.tmp / "answer_cache.json").exists())

    def test_force_ai_skips_local_and_cache(self):
        self.s.build = lambda **kw: (_ for _ in ()).throw(RuntimeError("ไม่ควรถูกเรียกถ้าไม่ force"))
        r = self.s.chat("cold brew ratio", force_ai=True)
        self.assertNotIn(r.get("kind"), ("local", "cache"))

    def test_set_lang_without_key_is_ok(self):
        self.assertEqual(self.s.set_lang("en"), {"ok": True, "lang": "en"})
        r = self.s.chat("Which roast level works best for a latte?")
        self.assertEqual(r["card"]["title"], "Caffè latte (hot): roast levels and beans")

    def test_test_mode_runs_full_agent_without_quota(self):
        self.s.set_test_mode(True)
        r = self.s.chat("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ")
        self.assertEqual(r["kind"], "test")
        self.assertIn("โหมดทดสอบ", r["answer"])
        self.assertTrue(r["sources"])
        steps = [t["step"] for t in r["trace"]]
        for step in ("planning", "action", "reflection", "output"):
            self.assertIn(step, steps)
        self.assertEqual(len(self.s.cache), 0)                   # คำตอบจำลองไม่เข้า cache
        before = self.s.quota.snapshot()
        self.s.chat("แล้วโคลอมเบียล่ะ", force_ai=True)
        self.assertEqual(self.s.quota.snapshot(), before)         # ไม่นับโควตา
        self.s.set_test_mode(False)
        self.assertNotEqual(self.s.model, "mock")

    def test_seed_is_served_mid_conversation_but_cache_is_not(self):
        import server
        src = ["coffee/origins.md § เคนยา (Kenya)"]
        q = "กาแฟที่ให้กลิ่นรส BLACKBERRY มักมาจากแหล่งไหน"
        self.s.seed.put("th", q, "เคนยา", src, "m", server.digest(src))
        self.s.cache.put("th", "ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "SL28", src, "m", server.digest(src))
        self.s._fresh = lambda: False                                    # กำลังคุยต่อเนื่องอยู่
        self.assertEqual(self.s.chat(q)["how"], "seed")
        self.s.build = lambda **kw: (_ for _ in ()).throw(RuntimeError("stop"))
        self.assertNotEqual(self.s.chat("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ").get("kind"), "cache")

    def test_similar_question_hits_but_other_topic_does_not(self):
        import server
        src = ["coffee/origins.md § เคนยา (Kenya)"]
        self.s.cache.put("th", "ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "SL28", src, "m", server.digest(src))
        r = self.s.chat("ทำไมกาแฟเคนยาถึงมีรสชาติลูกเกดดำคะ")
        self.assertEqual((r["kind"], r["how"]), ("cache", "similar"))
        self.s.build = lambda **kw: (_ for _ in ()).throw(RuntimeError("stop"))
        r = self.s.chat("ทำไมกาแฟโคลอมเบียถึงมีรสลูกเกดดำ")              # ประโยคคล้าย แต่คนละประเทศ
        self.assertNotEqual(r.get("kind"), "cache")

    def test_similarity_threshold_separates_paraphrases(self):
        from answer_cache import SIMILAR, similarity
        same = [("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "ทำไมกาแฟเคนยาถึงมีรสชาติลูกเกดดำคะ"),
                ("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "กาแฟเคนยาทำไมมีรสลูกเกดดำ"),
                ("กาแฟสุมาตราทำไมมีกลิ่นดิน", "ทำไมกาแฟสุมาตรามีกลิ่นดินครับ"),
                ("อยากได้กาแฟที่ไม่เปรี้ยว บอดี้หนัก แนะนำอะไรดี", "อยากได้กาแฟไม่เปรี้ยว บอดี้หนัก แนะนำหน่อย"),
                ("Why does Kenyan coffee taste like blackcurrant?", "why do kenyan coffees taste like blackcurrant")]
        diff = [("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "ทำไมกาแฟเคนยาถึงเปรี้ยว"),
                ("ทำไมคั่วอ่อนถึงเปรี้ยวกว่าคั่วเข้ม", "ทำไมคั่วเข้มถึงขมกว่าคั่วอ่อน"),
                ("Why does Kenyan coffee taste like blackcurrant?", "Why is Kenyan coffee so acidic?"),
                ("อยากได้กาแฟที่ไม่เปรี้ยว บอดี้หนัก แนะนำอะไรดี", "อยากได้กาแฟที่เปรี้ยวสดชื่น บอดี้เบา แนะนำอะไรดี")]
        for a, b in same:
            self.assertGreaterEqual(similarity(a, b), SIMILAR, (a, b))
        for a, b in diff:
            self.assertLess(similarity(a, b), SIMILAR, (a, b))

    def test_stale_answer_is_not_used(self):
        src = ["coffee/origins.md § เคนยา (Kenya)"]
        self.s.cache.put("th", "ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "เก่า", src, "m", "digest-ของข้อมูลเก่า")
        self.s.build = lambda **kw: (_ for _ in ()).throw(RuntimeError("stop"))
        self.assertNotEqual(self.s.chat("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ").get("kind"), "cache")

    def test_known_exhausted_model_is_skipped(self):
        import server
        from providers.base import ProviderAuthError
        first = server.MODEL_CHAIN[0]
        self.s.model = first
        self.s.quota.used[first] = self.s.quota.limit[first]               # รู้แล้วว่าโควตาวันนี้หมด
        tried = []

        def build(force=False, model=None):
            tried.append(model)
            raise ProviderAuthError("stop")
        self.s.build = build
        self.s.chat("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", force_ai=True)
        self.assertNotEqual(tried[0], first)

    def test_cache_normalize_and_cap(self):
        from answer_cache import MAX_ENTRIES, normalize
        self.assertEqual(normalize("  Cold   Brew?? ครับ "), "cold brew")
        for i in range(MAX_ENTRIES + 5):
            self.s.cache.data[f"th|q{i}"] = {"answer": "a", "at": i}
        self.s.cache.put("th", "ล่าสุด", "b", [], "m")
        self.assertEqual(len(self.s.cache), MAX_ENTRIES)
        self.assertIsNone(self.s.cache.get("th", "q0"))
        self.assertIsNotNone(self.s.cache.get("th", "ล่าสุด"))


if __name__ == "__main__":
    unittest.main()
