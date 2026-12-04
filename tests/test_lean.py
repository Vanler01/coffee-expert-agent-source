"""โหมดประหยัด (lean): ค้นล่วงหน้า + วางแผน/ตรวจทานในเครื่อง → เรียกโมเดลน้อยที่สุด (ไม่ใช้เน็ต)"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import planning  # noqa: E402
from agent import Agent  # noqa: E402
from monitor import Tracer  # noqa: E402
from perception import Percept  # noqa: E402
from providers.base import Reply  # noqa: E402


class ScriptedProvider:
    """ตอบตามสคริปต์ทีละรอบ และนับว่าโดนเรียกกี่ครั้ง (structured = วางแผน/ตรวจทานด้วย LLM)"""
    name, model, supports_web_search = "fake", "fake", False

    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = 0
        self.structured_calls = 0
        self.input_tokens = self.output_tokens = 0
        self.seen: list[list[dict]] = []

    def structured(self, system, parts, schema):
        self.structured_calls += 1
        raise AssertionError("โหมดประหยัดต้องไม่เรียก LLM วางแผน/ตรวจทาน")

    def conversation(self, system, tools, web_search=False):
        provider = self

        class Conv:
            def add_user(self, parts): provider.seen.append(parts)
            def add_assistant_text(self, text): pass
            def add_tool_results(self, results): pass

            def send(self):
                provider.requests += 1
                return Reply(provider.answers.pop(0))
        return Conv()


def make(provider, **kw):
    tmp = Path(tempfile.mkdtemp())
    return Agent(provider, domain="coffee", tracer=Tracer(tmp, verbose=False), memory_file=tmp / "m.json",
                 lean=True, **kw)


class LeanAgentTest(unittest.TestCase):
    def test_one_model_call_per_question(self):
        p = ScriptedProvider(["Cold brew ใช้อัตราส่วน 1:8–1:10 แช่ 12–24 ชั่วโมง"])
        a = make(p)
        answer = a.run(Percept("cold brew ใช้อัตราส่วนเท่าไหร่", [], [], []))
        self.assertIn("1:8", answer)
        self.assertEqual(p.requests, 1)
        self.assertEqual(p.structured_calls, 0)
        self.assertIn("coffee/brewing.md § Cold Brew", a.toolbox.sources)
        sent = " ".join(x["text"] for x in p.seen[-1] if x.get("type") == "text")
        self.assertIn("<knowledge>", sent)                       # ข้อมูลถูกแนบไปกับคำถามแล้ว
        self.assertIn("1:8 ถึง 1:10", sent)

    def test_invented_number_triggers_one_revision(self):
        p = ScriptedProvider(["Cold brew แช่ 36 ชั่วโมง", "Cold brew แช่ 12–24 ชั่วโมง"])
        answer = make(p).run(Percept("cold brew แช่นานแค่ไหน", [], [], []))
        self.assertEqual(p.requests, 2)
        self.assertIn("12–24", answer)
        self.assertIn("36", " ".join(x["text"] for x in p.seen[-1]))   # บอกโมเดลว่าเลขไหนผิด

    def test_weak_prefetch_asks_model_to_search_in_thai(self):
        p = ScriptedProvider(["ok"])
        make(p).run(Percept("巴拿马瑰夏种植在多高的海拔？", [], [], []))
        sent = " ".join(x["text"] for x in p.seen[-1] if x.get("type") == "text")
        self.assertIn("search_domain with Thai keywords", sent)

    def test_english_question_finds_thai_passage(self):
        p = ScriptedProvider(["Sumatra / Indonesia"])
        a = make(p)
        a.run(Percept("I want a low-acid, full-bodied coffee — what do you suggest?", [], [], []))
        self.assertTrue(any("อินโดนีเซีย" in s for s in a.toolbox.sources), a.toolbox.sources)
        sent = " ".join(x["text"] for x in p.seen[-1] if x.get("type") == "text")
        self.assertNotIn("weak match", sent)

    def test_local_check_rules(self):
        ok = planning.local_check("q", "1. ใช้ 1:15\n2. น้ำ 92–96°C", "อัตราส่วน 1:15 น้ำ 92–96 องศา")
        self.assertTrue(ok["approved"])                          # เลขลำดับข้อ 1. 2. ไม่นับ
        bad = planning.local_check("q", "Brewed at 95°C", "92–96 องศา")
        self.assertFalse(bad["approved"])
        thai = planning.local_check("q", "Il caffè (กาแฟ) è buono", "", "Italian (Italiano)")
        self.assertFalse(thai["approved"])
        self.assertTrue(planning.local_check("q", "กาแฟ", "", "Thai (ภาษาไทย)")["approved"])


if __name__ == "__main__":
    unittest.main()
