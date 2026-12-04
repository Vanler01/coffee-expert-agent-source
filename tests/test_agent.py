"""เทสต์แบบ offline (ไม่เรียก API จริง) — python -m unittest discover tests"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import Agent  # noqa: E402
from agent_types import GoalBasedAgent, LearningAgent, ModelBasedReflexAgent, UtilityBasedAgent, VacuumWorld, _run_reflex  # noqa: E402
from config import DATA_DIR  # noqa: E402
from knowledge_base import KnowledgeBase  # noqa: E402
from memory import LongTermMemory, ShortTermMemory  # noqa: E402
from monitor import Tracer  # noqa: E402
from perception import Percept, fuse  # noqa: E402
from planning import PLAN_SCHEMA  # noqa: E402
from providers.anthropic_provider import AnthropicProvider  # noqa: E402
from providers.base import AgentRefusal, ProviderAuthError, check_schema  # noqa: E402
from retrieval import tokenize  # noqa: E402
from tools import calculate  # noqa: E402
from web import _host_allowed, fetch_url, html_to_text  # noqa: E402

HAS_OPENAI = importlib.util.find_spec("openai") is not None
TODAY = date(2026, 9, 16)
PLAN = {"intent": "หาลูกค้าที่ควรติดต่อวันนี้", "key_information": ["วันนี้"], "category": "sales",
        "subgoals": ["จัดอันดับลูกค้าด้วย top_prospects", "สรุปคำตอบ"]}
APPROVED = json.dumps({"approved": True, "issues": [], "lesson": ""})


class FakeEndpoint:
    """แทน messages.create / chat.completions.create: ตอบตามสคริปต์และจดคำขอไว้ตรวจ"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def make_agent(provider, **kwargs):
    tmp = Path(tempfile.mkdtemp())
    return Agent(provider, tracer=Tracer(tmp, verbose=False), memory_file=tmp / "memory.json", today=TODAY, **kwargs)


# ---------- Claude (Anthropic) ----------
def text(t):
    return SimpleNamespace(type="text", text=t)


def tool_use(id_, name, input_):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=input_)


def message(stop_reason, *blocks):
    return SimpleNamespace(stop_reason=stop_reason, content=list(blocks), stop_details=None,
                           usage=SimpleNamespace(input_tokens=100, output_tokens=20))


def claude(responses):
    endpoint = FakeEndpoint(responses)
    return AnthropicProvider("claude-opus-5", client=SimpleNamespace(beta=SimpleNamespace(messages=endpoint))), endpoint


class ClaudeAgentTest(unittest.TestCase):
    def test_full_pipeline_with_tool_call(self):
        provider, api = claude([
            message("end_turn", text(json.dumps(PLAN, ensure_ascii=False))),
            message("tool_use", tool_use("t1", "top_prospects", {"limit": 3, "as_of": "2026-09-16"})),
            message("end_turn", text("อันดับ 1 คือ Bangkok Logistics Hub")),
            message("end_turn", text(APPROVED)),
        ])
        agent = make_agent(provider)
        answer = agent.run(Percept("What are the top sales prospects for today?"))

        self.assertEqual(answer, "อันดับ 1 คือ Bangkok Logistics Hub")
        self.assertEqual(len(api.calls), 4)                      # plan → tool → answer → critique
        self.assertTrue(all(c["fallbacks"] == "default" for c in api.calls))
        self.assertTrue(api.calls[1]["tools"][0]["strict"])
        # ลำดับท้ายสุด: assistant(tool_use) → user(tool_result) → assistant(คำตอบ)
        tool_result = api.calls[2]["messages"][-2]["content"][0]
        self.assertEqual(tool_result["tool_use_id"], "t1")
        self.assertIn("Bangkok Logistics Hub", tool_result["content"])
        self.assertEqual(agent.stm.turns[-1], ("What are the top sales prospects for today?", answer))
        self.assertEqual(provider.input_tokens, 400)

    def test_self_critique_triggers_revision_and_saves_lesson(self):
        provider, api = claude([
            message("end_turn", text(json.dumps(PLAN, ensure_ascii=False))),
            message("end_turn", text("draft")),
            message("end_turn", text(json.dumps({"approved": False, "issues": ["ไม่ได้ใช้ข้อมูลจากเครื่องมือ"],
                                                  "lesson": "ต้องเรียก top_prospects ก่อนตอบเรื่องลูกค้า"}))),
            message("end_turn", text("revised")),
            message("end_turn", text(APPROVED)),
        ])
        agent = make_agent(provider)
        answer = agent.run(Percept("ลูกค้าคนไหนน่าติดต่อวันนี้"))

        self.assertEqual(answer, "revised")
        self.assertIn("[Self-critique]", api.calls[3]["messages"][-2]["content"][0]["text"])
        self.assertEqual(agent.ltm.recent(1, tag="lesson")[0]["text"], "ต้องเรียก top_prospects ก่อนตอบเรื่องลูกค้า")


# ---------- Gemini / Ollama (OpenAI-compatible) ----------
class FakeToolCall:
    def __init__(self, id_, name, arguments, extra=None):
        self.id = id_
        self.type = "function"
        self.function = SimpleNamespace(name=name, arguments=arguments)
        self.extra = extra or {}

    def model_dump(self, exclude_none=True):
        return {"id": self.id, "type": "function",
                "function": {"name": self.function.name, "arguments": self.function.arguments}, **self.extra}


def completion(finish_reason, content=None, tool_calls=None):
    msg = SimpleNamespace(content=content, tool_calls=tool_calls, refusal=None, model_extra={})
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish_reason, message=msg)],
                           usage=SimpleNamespace(prompt_tokens=50, completion_tokens=10))


def compat(name, json_mode, responses):
    from providers.openai_compat import OpenAICompatProvider
    endpoint = FakeEndpoint(responses)
    client = SimpleNamespace(chat=SimpleNamespace(completions=endpoint))
    return OpenAICompatProvider(name, name.title(), f"{name}-model", client, json_mode=json_mode), endpoint


@unittest.skipUnless(HAS_OPENAI, "ต้องติดตั้ง openai (pip install -r requirements.txt)")
class OpenAICompatAgentTest(unittest.TestCase):
    def test_gemini_style_flow(self):
        signature = {"extra_content": {"google": {"thought_signature": "sig-123"}}}
        provider, api = compat("gemini", "json_schema", [
            completion("stop", json.dumps(PLAN, ensure_ascii=False)),
            completion("tool_calls", None, [FakeToolCall("c1", "top_prospects", '{"limit": 3, "as_of": "2026-09-16"}', signature)]),
            completion("stop", "อันดับ 1 คือ Bangkok Logistics Hub"),
            completion("stop", APPROVED),
        ])
        tmp = Path(tempfile.mkdtemp())
        (tmp / "cam.png").write_bytes(b"fake")
        answer = make_agent(provider).run(Percept("ลูกค้าไหนน่าติดต่อวันนี้", images=[tmp / "cam.png"]))

        self.assertEqual(answer, "อันดับ 1 คือ Bangkok Logistics Hub")
        self.assertEqual(api.calls[0]["response_format"]["type"], "json_schema")
        self.assertTrue(all("tool_choice" not in c for c in api.calls))
        image = next(p for p in api.calls[0]["messages"][1]["content"] if p["type"] == "image_url")
        self.assertEqual(image["image_url"]["url"], "data:image/png;base64,ZmFrZQ==")
        tool_spec = api.calls[1]["tools"][0]
        self.assertEqual(tool_spec["type"], "function")
        self.assertNotIn("additionalProperties", tool_spec["function"]["parameters"])

        history = api.calls[1]["messages"]
        replay = next(m for m in history if m.get("tool_calls"))
        self.assertEqual(replay["tool_calls"][0]["extra_content"], signature["extra_content"])   # thought signature ไม่หาย
        tool_msg = next(m for m in history if m["role"] == "tool")
        self.assertEqual(tool_msg["tool_call_id"], "c1")
        self.assertIn("Bangkok Logistics Hub", tool_msg["content"])
        self.assertEqual((provider.input_tokens, provider.output_tokens), (200, 40))

    def test_ollama_style_json_mode_and_bad_tool_arguments(self):
        provider, api = compat("ollama", "json_object", [
            completion("stop", "```json\n" + json.dumps(PLAN, ensure_ascii=False) + "\n```"),
            completion("tool_calls", None, [FakeToolCall("c1", "calculator", "{not json")]),
            completion("stop", "คำนวณไม่ได้"),
            completion("stop", APPROVED),
        ])
        answer = make_agent(provider).run(Percept("1+1 เท่ากับเท่าไร"))

        self.assertEqual(answer, "คำนวณไม่ได้")
        self.assertEqual(api.calls[0]["response_format"], {"type": "json_object"})
        self.assertIn("JSON Schema", api.calls[0]["messages"][0]["content"])
        tool_msg = next(m for m in api.calls[1]["messages"] if m["role"] == "tool")
        self.assertTrue(tool_msg["content"].startswith("Error: INVALID_JSON"))

    def test_content_filter_is_refusal(self):
        provider, _ = compat("gemini", "json_schema", [completion("content_filter", "")])
        with self.assertRaises(AgentRefusal):
            provider.structured("sys", [{"type": "text", "text": "hi"}], PLAN_SCHEMA)

    def test_gemini_requires_key_and_ollama_has_no_web_search(self):
        from providers import get_provider
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            with self.assertRaises(ProviderAuthError):
                get_provider("gemini")
        with self.assertRaises(ValueError):
            make_agent(get_provider("ollama"), web_search=True)


# ---------- เครื่องมือ / ข้อมูล / ความจำ ----------
class ComponentTest(unittest.TestCase):
    def test_calculator(self):
        self.assertEqual(calculate("1,200,000 * 0.7"), 840000.0)
        with self.assertRaises(ValueError):
            calculate("__import__('os').system('ls')")

    def test_data_cleaning_and_utility_ranking(self):
        kb = KnowledgeBase(DATA_DIR)
        self.assertEqual(len(kb.problems), 2)                   # แถวซ้ำ 1 + ไม่มีมูลค่าดีล 1
        korat = next(p for p in kb.prospects if p.id == "P007")
        self.assertEqual((korat.company, korat.stage, korat.deal_value_thb, korat.win_probability),
                         ("Korat Solar Energy", "proposal", 1_500_000, 0.45))
        top = kb.top_prospects(3, TODAY)
        self.assertEqual([p["id"] for p in top], ["P002", "P004", "P006"])
        self.assertNotIn("P005", [p["id"] for p in kb.top_prospects(20, TODAY)])  # ปิดการขายแล้ว

    def test_knowledge_search_thai(self):
        results = KnowledgeBase(DATA_DIR).search("ส่วนลดสูงสุด")
        self.assertTrue(results and "ส่วนลด" in results[0]["text"])

    def test_long_term_memory_persists(self):
        path = Path(tempfile.mkdtemp()) / "memory.json"
        LongTermMemory(path).add("ลูกค้าชอบให้ส่งใบเสนอราคาเป็น PDF", ["preference"])
        self.assertEqual(len(LongTermMemory(path).search("ใบเสนอราคา")), 1)

    def test_short_term_memory_window(self):
        stm = ShortTermMemory(max_turns=2)
        for i in range(3):
            stm.add_turn(f"q{i}", f"a{i}")
        self.assertEqual(stm.turns, [("q1", "a1"), ("q2", "a2")])

    def test_perception_fusion(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "cam.webp").write_bytes(b"fake")
        (tmp / "s.json").write_text('{"temp": 30}', encoding="utf-8")
        parts = fuse(Percept("hi", images=[tmp / "cam.webp"], sensors=[tmp / "s.json"]))
        self.assertEqual(parts[0]["media_type"], "image/webp")
        self.assertEqual(parts[-1], {"type": "text", "text": "hi"})
        with self.assertRaises(ValueError):
            fuse(Percept("hi", audio=[tmp / "voice.wav"]))

    def test_schema_check_rejects_incomplete_plan(self):
        with self.assertRaises(ValueError):
            check_schema({"intent": "x", "key_information": [], "category": "sales"}, PLAN_SCHEMA)
        with self.assertRaises(ValueError):
            check_schema({**PLAN, "category": "unknown"}, PLAN_SCHEMA)


# ---------- 5 ประเภทของ agent ----------
class AgentTypesTest(unittest.TestCase):
    def test_model_based_stops_when_clean(self):
        world = VacuumWorld({"A": 1, "B": 0, "C": 1})
        trace = _run_reflex(ModelBasedReflexAgent(), world)
        self.assertTrue(trace[-1].endswith("NoOp") and world.all_clean())

    def test_goal_based_shortest_plan(self):
        self.assertEqual(GoalBasedAgent().plan(0, {"A", "C"}), ["Suck", "Right", "Right", "Suck"])

    def test_utility_based_skips_unprofitable_room(self):
        self.assertEqual(UtilityBasedAgent().choose(1, {"A": 0, "B": 0, "C": 1}), (-1, None))

    def test_learning_agent_learns_to_suck(self):
        learner = LearningAgent()
        learner.train()
        self.assertTrue(all(learner.act((room, True), explore=False) == "Suck" for room in "ABC"))


class MissingDataFileTest(unittest.TestCase):
    """กันบั๊กเดิมกลับมา: ไฟล์ prospects.csv หายต้องไม่ทำให้โปรแกรมล่ม"""

    def test_missing_prospects_csv_does_not_raise(self):
        with tempfile.TemporaryDirectory() as tmp:
            kb = KnowledgeBase(Path(tmp))          # โฟลเดอร์ว่าง ไม่มีไฟล์ข้อมูลเลย
            self.assertEqual(kb.prospects, [])
            self.assertTrue(any("prospects.csv" in p for p in kb.problems))
            self.assertEqual(kb.search("อะไรก็ได้"), [])


class RetrievalTest(unittest.TestCase):
    """RAG: แบ่งก้อนความรู้ ตัดคำไทย และจัดอันดับด้วย BM25"""

    @classmethod
    def setUpClass(cls):
        cls.kb = KnowledgeBase(DATA_DIR, domain="coffee")

    def test_pack_loaded_and_chunked_by_heading(self):
        self.assertIsNotNone(self.kb.retriever)
        self.assertGreater(len(self.kb.retriever.chunks), 20)
        self.assertEqual(self.kb.retriever.mode, "bm25")   # ไม่มีคีย์ก็ต้องใช้ BM25 ได้

    def test_thai_tokenizer_makes_ngrams(self):
        # ไทยยาวเกิน 3 ตัวถูกตัดเป็น n-gram แบบเลื่อนทีละตัว
        self.assertEqual(tokenize("กาแฟ"), ["กาแ", "าแฟ"])
        self.assertEqual(tokenize("ชา"), ["ชา"])              # สั้นกว่า n-gram เก็บทั้งคำ
        # อังกฤษ/ตัวเลขตัดเป็นคำและแปลงเป็นตัวพิมพ์เล็ก
        self.assertIn("espresso", tokenize("Espresso ที่ดี"))
        self.assertIn("18", tokenize("ใช้กาแฟ 18 กรัม"))

    def test_retrieves_the_right_chunk(self):
        for query, expected in [
            ("เกอิชาปลูกที่ความสูงเท่าไหร่", "Geisha"),
            ("คั่วแบบไหนเหมาะกับลาเต้", "Medium-Dark"),
            ("อัตราส่วนชง cold brew", "Cold Brew"),
        ]:
            titles = [hit["source"] for hit in self.kb.search_domain(query, k=2)]
            self.assertTrue(any(expected.lower() in t.lower() for t in titles),
                            f"ค้น '{query}' ไม่เจอ {expected} — ได้ {titles}")

    def test_unknown_domain_reports_problem(self):
        kb = KnowledgeBase(DATA_DIR, domain="ไม่มีโดเมนนี้")
        self.assertIsNone(kb.retriever)
        self.assertIsInstance(kb.search_domain("อะไรก็ได้"), str)


class WebFetchTest(unittest.TestCase):
    """fetch_url: ตรวจ allowlist และแปลง HTML เป็นข้อความ โดยไม่ต่อเน็ตจริง"""

    def test_html_to_text_strips_script_and_nav(self):
        title, text = html_to_text(
            "<html><head><title>กาแฟ</title></head><body>"
            "<nav>เมนู ห้ามติดมา</nav><script>var x = 'ห้ามติดมา';</script>"
            "<p>อาราบิก้าปลูกที่ 1,200 เมตร</p><p>Robusta ปลูกที่ต่ำกว่า</p>"
            "</body></html>")
        self.assertEqual(title, "กาแฟ")
        self.assertIn("อาราบิก้าปลูกที่ 1,200 เมตร", text)
        self.assertIn("Robusta", text)
        self.assertNotIn("ห้ามติดมา", text)

    def test_blocks_domain_outside_allowlist(self):
        result = fetch_url("https://example.com/coffee", allowlist=("wikipedia.org",))
        self.assertIsInstance(result, str)
        self.assertIn("allowlist", result)

    def test_blocks_non_http_scheme(self):
        self.assertIn("http/https", fetch_url("file:///etc/passwd"))

    def test_allows_subdomain_of_allowlisted_domain(self):
        self.assertTrue(_host_allowed("th.wikipedia.org", ("wikipedia.org",)))
        self.assertTrue(_host_allowed("www.wikipedia.org", ("wikipedia.org",)))
        self.assertFalse(_host_allowed("wikipedia.org.evil.com", ("wikipedia.org",)))


if __name__ == "__main__":
    unittest.main()
