"""เทสต์ระบบตอบ 2 จังหวะ (Verdict-First · v8) — verdict.py + flow ผ่าน server.Session ด้วย AI จำลอง

ไม่ใช้เน็ต ไม่กินโควตา · flow ผ่าน server รันใน subprocess ที่ตั้ง COFFEE_AGENT_HOME เป็นโฟลเดอร์ชั่วคราว
(เหมือน check.py) → .env / cache / โควตา / log / verdict_log.jsonl ของจริงไม่ถูกแตะเลย
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import quick_answers  # noqa: E402
import verdict  # noqa: E402
from retrieval import load_pack  # noqa: E402

LABELS = {c.label for c in load_pack(ROOT / "data" / "coffee")}


def setUpModule():
    quick_answers.bind(ROOT / "data")            # โหลด pairings ให้ facts() ใช้ได้
    verdict.load(ROOT / "data")


class ClassifyTest(unittest.TestCase):
    def check(self, text, typ, reason=False, negated=False):
        c = verdict.classify(text)
        self.assertEqual((c["type"], c["reason"], c["negated"]), (typ, reason, negated), text)

    def test_thai_closed(self):
        self.check("Geisha ทำลาเต้ได้ไหม", "closed")
        self.check("บราซิลทำลาเต้ดีมั้ย", "closed")
        self.check("คั่วเข้มทำลาเต้ได้หรือเปล่า", "closed")

    def test_closed_with_reason(self):
        self.check("Geisha ทำลาเต้ได้ไหม ทำไม", "closed", reason=True)

    def test_wh_word_makes_it_open(self):
        self.check("ใช้เมล็ดอะไรทำลาเต้ดีไหม", "open")
        self.check("กาแฟอะไรเหมาะกับลาเต้", "open")
        self.check("ลาเต้ควรคั่วระดับไหน", "open")

    def test_why_alone_is_open_with_reason(self):
        self.check("ทำไม Geisha ไม่เหมาะกับลาเต้", "open", reason=True, negated=True)

    def test_negated_closed(self):
        self.check("Geisha ไม่เหมาะกับลาเต้ใช่ไหม", "closed", negated=True)

    def test_english(self):
        self.check("Is Brazil good for a latte?", "closed")
        self.check("Can I use Geisha for a latte?", "closed")
        self.check("Which roast is best for espresso?", "open")
        self.check("Why is Geisha bad for a latte?", "open", reason=True)
        self.check("Is Geisha not good for a latte?", "closed", negated=True)

    def test_comparison_is_still_closed(self):
        self.check("Geisha ดีกว่า Kenya สำหรับดริปใช่ไหม", "closed")


class FactsGateTest(unittest.TestCase):
    def test_clear_pair_passes(self):
        v = verdict.decide("Geisha ทำลาเต้ได้ไหม", "th", LABELS)
        self.assertTrue(v["locked"])
        self.assertEqual(v["stance"], "no")
        self.assertEqual(v["label"], verdict.T["th"]["stance"]["no"])

    def test_weak_alias_fails_clear(self):
        fx = verdict.facts("เอธิโอเปียดริปดีไหม")
        self.assertEqual(fx["s"], 0.6)
        self.assertFalse(fx["clear"])
        v = verdict.decide("เอธิโอเปียดริปดีไหม", "th", LABELS)
        self.assertEqual(v["stance"], "check")
        self.assertIn("clear", v["fail"])

    def test_two_beans_defer(self):
        v = verdict.decide("Geisha ดีกว่า Kenya สำหรับดริปใช่ไหม", "th", LABELS)
        self.assertEqual(v["stance"], "check")
        self.assertEqual(v["features"]["s"], 0.3)
        self.assertIn("clear", v["fail"])

    def test_green_beans(self):
        v = verdict.decide("เมล็ดสารดริปได้ไหม", "th", LABELS)
        self.assertEqual(v["data_stance"], "green")
        fx = verdict.facts("ใช้เมล็ดสารทำสารสกัดกาแฟเขียวได้ไหม")
        self.assertIn(fx["stance"], ("best", "ok"))

    def test_conflict_flag(self):
        """เมนูและเมล็ดชอบคั่วเดียวกัน (sm = sb = 2) แต่รสหลังคั่วไม่ตรง → ขัดกันเอง ต้องเลื่อน"""
        v = verdict.decide("โรบัสต้าทำเอสเปรสโซได้ไหม", "th", LABELS)
        self.assertTrue(v["conflict"])
        self.assertIn("conflict", v["fail"])
        self.assertEqual(v["stance"], "check")

    def test_missing_label_is_not_fresh(self):
        v = verdict.decide("Geisha ทำลาเต้ได้ไหม", "th", set())
        self.assertIn("fresh", v["fail"])
        self.assertFalse(v["locked"])
        self.assertIn("fresh", verdict.gate(verdict.facts("Geisha ทำลาเต้ได้ไหม"), set())["fail"])

    def test_no_structured_data(self):
        v = verdict.decide("กาแฟดีแคฟมีคาเฟอีนไหม", "th", LABELS)
        self.assertEqual((v["stance"], v["fail"], v["fields"]), ("check", ["none"], {}))

    def test_decide_keys(self):
        v = verdict.decide("Geisha ทำลาเต้ได้ไหม", "th", LABELS)
        for k in ("type", "reason", "stance", "locked", "conf", "tau", "fail", "fields", "features", "status",
                  "label", "sources", "why", "data_stance", "conflict"):
            self.assertIn(k, v)
        self.assertEqual(set(v["features"]), {"s", "margin", "m", "t"})
        self.assertIn(verdict.T["th"]["field"]["result"], v["fields"])
        o = verdict.decide("กาแฟอะไรเหมาะกับลาเต้", "th", LABELS)
        self.assertEqual((o["type"], o["stance"], o["locked"]), ("open", None, False))

    def test_why_check_text(self):
        v = verdict.decide("เอธิโอเปียดริปดีไหม", "en", LABELS)
        self.assertTrue(v["why"])
        self.assertEqual(v["label"], verdict.T["en"]["stance"]["check"])

    def test_confidence_formula(self):
        self.assertAlmostEqual(verdict.confidence(1, 0.5, 1, 0.5, w=[0.25, 0.45, 0.15, 0.15]), 0.7)
        self.assertAlmostEqual(verdict.confidence(0.6, 1, 1, 1, w=[0.1, 0.2, 0.3, 0.4]), 0.96)
        fx = verdict.facts("Geisha ทำลาเต้ได้ไหม")
        g = verdict.gate(fx, LABELS, tau=0.99)
        self.assertAlmostEqual(g["conf"], verdict.confidence(fx["s"], fx["margin"], fx["m"], fx["t"]))
        self.assertEqual(g["pass"], g["conf"] >= 0.99)


class LoadTest(unittest.TestCase):
    def tearDown(self):
        verdict.load(ROOT / "data")                  # คืนค่าที่ server ใช้จริง

    def test_missing_file_uses_default(self):
        W = verdict.load(Path(tempfile.mkdtemp()))
        self.assertEqual(W["w"], verdict.DEFAULT["w"])
        self.assertEqual(W["tau"], verdict.DEFAULT["tau"])

    def test_invalid_file_uses_default(self):
        d = Path(tempfile.mkdtemp())
        for bad in ("{not json", json.dumps({"w": [1, 0], "tau": 0.5}), json.dumps({"w": [0.25] * 4, "tau": 3}),
                    json.dumps({"w": ["x", 0, 0, 0], "tau": 0.5})):
            (d / "verdict_weights.json").write_text(bad, encoding="utf-8")
            W = verdict.load(d)
            self.assertEqual((W["w"], W["tau"]), (verdict.DEFAULT["w"], verdict.DEFAULT["tau"]), bad)

    def test_valid_file(self):
        d = Path(tempfile.mkdtemp())
        (d / "verdict_weights.json").write_text(json.dumps({"w": [0.1, 0.2, 0.3, 0.4], "tau": 0.8, "eps": 0.01}))
        W = verdict.load(d)
        self.assertEqual((W["w"], W["tau"], W["eps"]), ([0.1, 0.2, 0.3, 0.4], 0.8, 0.01))

    def test_project_weights_file_is_valid(self):
        """data/verdict_weights.json (จาก eval_verdict.py --fit) ต้องโหลดได้จริง ไม่ตกไปใช้ค่าเริ่มต้นเงียบ ๆ"""
        f = ROOT / "data" / "verdict_weights.json"
        if not f.exists():
            self.skipTest("ยังไม่ได้ fit")
        got = json.loads(f.read_text(encoding="utf-8"))
        W = verdict.load(ROOT / "data")
        self.assertEqual((W["w"], W["tau"]), (got["w"], got["tau"]))
        self.assertAlmostEqual(sum(W["w"]), 1.0)


class PromptAndCheckTest(unittest.TestCase):
    def setUp(self):
        self.locked = verdict.decide("Geisha ทำลาเต้ได้ไหม ทำไม", "th", LABELS)
        self.unlocked = verdict.decide("เอธิโอเปียดริปดีไหม", "th", LABELS)
        self.assertTrue(self.locked["locked"])
        self.assertFalse(self.unlocked["locked"])

    def test_prompt_block_locked(self):
        b = verdict.prompt_block(self.locked)
        self.assertIn('"VERDICT: NO"', b)
        self.assertIn("Do not change the verdict", b)
        self.assertIn("NOTE:", b)
        self.assertIn("ลาเต้", b)                  # ช่องข้อมูลถูกแนบไป

    def test_prompt_block_unlocked(self):
        b = verdict.prompt_block(self.unlocked)
        self.assertIn("could not be confirmed", b)
        self.assertIn("VERDICT: DEPENDS", b)
        self.assertIn("low confidence", b)
        self.assertNotIn("Do not change", b)

    def test_prompt_block_open(self):
        self.assertEqual(verdict.prompt_block(verdict.decide("กาแฟอะไรเหมาะกับลาเต้", "th", LABELS)), "")
        self.assertEqual(verdict.prompt_block({}), "")

    def test_split_answer(self):
        self.assertEqual(verdict.split_answer("VERDICT: YES\nเหมาะครับ"), ("YES", "เหมาะครับ"))
        self.assertEqual(verdict.split_answer("**VERDICT: NO**\n\nไม่แนะนำ"), ("NO", "ไม่แนะนำ"))
        self.assertEqual(verdict.split_answer("verdict: depends\nx")[0], "DEPENDS")
        self.assertEqual(verdict.split_answer("ไม่มีบรรทัด"), (None, "ไม่มีบรรทัด"))

    def test_consistent_missing_line(self):
        c = verdict.consistent(self.locked, "ไม่แนะนำครับ")
        self.assertFalse(c["ok"])
        self.assertIn('"VERDICT: NO"', c["issue"])

    def test_consistent_wrong_word(self):
        c = verdict.consistent(self.locked, "VERDICT: YES\nเหมาะครับ")
        self.assertEqual((c["ok"], c["ai"], c["want"]), (False, "YES", "NO"))

    def test_consistent_first_sentence_contradicts(self):
        c = verdict.consistent(self.locked, "VERDICT: NO\nแนะนำครับ Geisha เข้ากับนมดี")
        self.assertFalse(c["ok"])
        self.assertIn("first sentence", c["issue"])

    def test_consistent_ok(self):
        self.assertTrue(verdict.consistent(self.locked, "VERDICT: NO\nไม่แนะนำครับ กลิ่นดอกไม้จมนม")["ok"])
        self.assertTrue(verdict.consistent(self.unlocked, "VERDICT: DEPENDS\nขึ้นกับโพรเซส")["ok"])
        self.assertTrue(verdict.consistent({"type": "open"}, "อะไรก็ได้")["ok"])

    def test_unlocked_needs_line_too(self):
        self.assertFalse(verdict.consistent(self.unlocked, "ขึ้นกับโพรเซส")["ok"])

    def test_stance_of(self):
        self.assertEqual([verdict.stance_of(w) for w in ("YES", "NO", "DEPENDS", None)], ["yes", "no", "depends", None])


# ---------------------------------------------------------------- flow ผ่าน server.Session (subprocess + โฟลเดอร์ชั่วคราว)
FLOW = r"""
import json, sys
from pathlib import Path
import config, server
from answer_cache import AnswerCache
home = config.USER_DIR
s = server.Session()
s.lang = "th"   # คำถาม/คำตอบในเทสต์เป็นภาษาไทย (ค่าเริ่มต้นแอปเป็น en)
s.tracer = server.CollectingTracer(home / "logs")
s.cache = AnswerCache(home / "answer_cache.json")
s.seed = AnswerCache(home / "seed.json", writable=False)
s.quota = server.QuotaTracker(home / "quota.json", server.MODEL_CHAIN)
s.metrics_file = home / "verdict_log.jsonl"
s.feedback_file = home / "feedback.jsonl"
s.set_test_mode(True)
out = {"home": str(home), "metrics_file": str(s.metrics_file)}

def pick(r):
    return {"kind": r.get("kind"), "error": r.get("error"), "verdict": r.get("verdict"), "verdict2": r.get("verdict2"),
            "steps": sorted({t["step"] for t in r.get("trace", [])}), "card": bool(r.get("card"))}

def fresh():
    if s.agent is not None:
        s.agent.stm.turns.clear()

for key, q in [("locked", "Geisha ทำลาเต้ได้ไหม"), ("reason", "Geisha ทำลาเต้ได้ไหม ทำไม"),
               ("unlocked", "เอธิโอเปียดริปดีไหม"), ("open", "Geisha คั่วระดับไหนดี")]:
    fresh()
    out[key] = pick(s.chat(q))
out["questions"] = ["Geisha ทำลาเต้ได้ไหม", "Geisha ทำลาเต้ได้ไหม ทำไม", "เอธิโอเปียดริปดีไหม", "Geisha คั่วระดับไหนดี"]

s.cache.put("th", "ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "เพราะ SL28", [], "m")
out["fb_up"] = s.feedback({"vote": "up", "question": "ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "answer": "เพราะ SL28"})
out["fb_down"] = s.feedback({"vote": "down", "question": "ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "answer": "เพราะ SL28", "note": "ผิด"})
out["fb_bad"] = s.feedback({"vote": "meh"})
out["cache_left"] = len(s.cache)
out["fb_count"] = len(s.feedback_list())
out["metrics"] = [json.loads(l) for l in (home / "verdict_log.jsonl").read_text(encoding="utf-8").splitlines()]
print(json.dumps(out, ensure_ascii=False))
"""


class SessionFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp(prefix="verdict-test-"))
        env = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
        env.update(COFFEE_AGENT_HOME=str(cls.home), COFFEE_AGENT_TEST_MODE="1")
        r = subprocess.run([sys.executable, "-c", FLOW], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
        if r.returncode:
            raise AssertionError(r.stderr[-2000:])
        cls.o = json.loads(r.stdout.strip().splitlines()[-1])

    def test_isolated_home(self):
        self.assertEqual(Path(self.o["home"]).resolve(), self.home.resolve())
        self.assertTrue(Path(self.o["metrics_file"]).resolve().is_relative_to(self.home.resolve()))

    def test_locked_no_reason_is_local_card(self):
        r = self.o["locked"]
        self.assertEqual(r["kind"], "local")
        self.assertTrue(r["card"])
        self.assertTrue(r["verdict"]["locked"])
        self.assertEqual(r["verdict"]["stance"], "no")
        self.assertIsNone(r["verdict2"])

    def test_locked_with_reason_goes_to_ai(self):
        r = self.o["reason"]
        self.assertEqual(r["kind"], "test", r["error"])
        self.assertEqual(r["verdict2"]["stance"], "no")
        self.assertTrue(r["verdict2"]["locked"])
        self.assertTrue(r["verdict2"]["consistent"], r["verdict2"])
        self.assertEqual(r["verdict2"]["ai"], "NO")
        self.assertIn("verdict", r["steps"])

    def test_unlocked_closed_ai_decides(self):
        r = self.o["unlocked"]
        self.assertEqual(r["verdict"]["stance"], "check")
        self.assertEqual(r["kind"], "test")
        self.assertEqual(r["verdict2"]["stance"], "depends")       # AI จำลองตัดสินเองไม่ได้ → DEPENDS
        self.assertFalse(r["verdict2"]["locked"])

    def test_open_has_no_verdict2(self):
        r = self.o["open"]
        self.assertEqual(r["verdict"]["type"], "open")
        self.assertIsNone(r["verdict2"])

    def test_feedback(self):
        self.assertEqual(self.o["fb_up"], {"ok": True, "dropped": False, "count": 1})
        self.assertEqual(self.o["fb_down"], {"ok": True, "dropped": True, "count": 2})
        self.assertIn("error", self.o["fb_bad"])
        self.assertEqual(self.o["cache_left"], 0)
        self.assertEqual(self.o["fb_count"], 2)

    def test_metrics_rows_have_no_question_text(self):
        rows = self.o["metrics"]
        self.assertEqual(len(rows), 4)
        blob = json.dumps(rows, ensure_ascii=False)
        for q in self.o["questions"]:
            self.assertNotIn(q, blob)
        for row in rows:
            self.assertLessEqual({"type", "stance", "locked", "conf", "layer", "kind", "ttv_ms", "ttc_ms", "consistent"},
                                 set(row))
        locked, reason, unlocked, open_ = rows
        self.assertEqual((locked["layer"], reason["layer"], unlocked["layer"]), (0, 2, 2))
        self.assertTrue(locked["locked"] and locked["ttv_ms"] <= locked["ttc_ms"])
        self.assertIs(reason["consistent"], True)
        self.assertIsNone(open_["ttv_ms"])


class EvalVerdictTest(unittest.TestCase):
    """ตัววัดผลเอง: คลังคำถามถูกรูปแบบ + กติกาให้คะแนนตรงตามสคริปต์"""

    def test_corpus_shape(self):
        from verdict_corpus import CORPUS
        self.assertGreaterEqual(len(CORPUS), 90)
        self.assertEqual({r[2] for r in CORPUS}, {"yes", "no", "depends"})

    def test_scoring_rule(self):
        import eval_verdict as ev
        self.assertTrue(ev.correct("yes", "ok") and ev.correct("no", "green"))
        self.assertFalse(ev.correct("depends", "best") or ev.correct("depends", "no") or ev.correct("yes", "check"))
        self.assertEqual(ev.wilson(0, 0), (0.0, 1.0))
        lo, hi = ev.wilson(3, 24)
        self.assertTrue(lo < 0.125 < hi)


if __name__ == "__main__":
    unittest.main()
