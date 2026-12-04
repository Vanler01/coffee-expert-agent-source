"""เทสต์ API v9 บาริสต้า (/api/order_parse, /api/identify) + ตรวจพอร์ตตอนเปิดแอปซ้ำ — ออฟไลน์ทั้งหมด

ไม่ใช้เน็ต ไม่กินโควตา · log/quota/cache เขียนลงโฟลเดอร์ชั่วคราวเท่านั้น · ไม่ผูกพอร์ต 8765 จริง
"""
import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import server  # noqa: E402
from answer_cache import AnswerCache  # noqa: E402
from providers.base import ProviderAuthError, ProviderOverloaded, ProviderRateLimit  # noqa: E402

MENU_IDS = {m["id"] for m in server.barista_menus()}


def data_url(n_b64: int, mime: str = "image/jpeg") -> str:
    """data URL ที่ส่วน base64 ยาว n_b64 ตัวอักษร (n_b64 ต้องหารด้วย 4 ลงตัว)"""
    return f"data:{mime};base64," + base64.b64encode(b"x" * (n_b64 // 4 * 3)).decode()


class FakeProvider:
    """provider ปลอมแทน Gemini — structured() ตอบตามสคริปต์ (dict = คืนค่า · Exception = raise)"""

    def __init__(self, owner, model):
        self.owner, self.model, self.requests = owner, model, 0

    def structured(self, system, parts, schema):
        self.requests += 1
        self.owner.sent.append({"model": self.model, "system": system, "parts": parts, "schema": schema})
        step = self.owner.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.s = server.Session()
        self.s.tracer = server.CollectingTracer(self.tmp)
        self.s.cache = AnswerCache(self.tmp / "answer_cache.json")
        self.s.seed = AnswerCache(self.tmp / "answer_seed.json")
        self.s.quota = server.QuotaTracker(self.tmp / "quota.json", server.MODEL_CHAIN)
        self.s.metrics_file = self.tmp / "verdict_log.jsonl"
        self.s.feedback_file = self.tmp / "feedback.jsonl"
        self.s.test_mode = False
        self.s.has_key = lambda: True
        self.script, self.sent = [], []
        self.s._provider_for = lambda model: FakeProvider(self, model)

        def no_real(**kw):
            raise RuntimeError("blocked: test tried to build the real agent")
        self.s.build = no_real

    def tearDown(self):
        # รูป/ข้อความออร์เดอร์ห้ามเข้าไฟล์ใด ๆ — ตรวจทุกไฟล์ที่เทสต์สร้าง
        for f in self.tmp.rglob("*"):
            if f.is_file():
                txt = f.read_text(encoding="utf-8", errors="ignore")
                self.assertNotIn("base64", txt, f)
                self.assertNotIn("SECRET-ORDER-TEXT", txt, f)
        for name in ("verdict_log.jsonl", "feedback.jsonl", "answer_cache.json"):
            self.assertFalse((self.tmp / name).exists() and (self.tmp / name).stat().st_size > 2, name)


class TestMode(Base):
    def setUp(self):
        super().setUp()
        self.s.test_mode = True

    def test_order_parse_mock(self):
        r = self.s.order_parse({"text": "SECRET-ORDER-TEXT ลาเต้ 2", "lang": "th"})
        self.assertEqual(r, {"items": [{"menu_id": "americano", "qty": 1, "temp": None, "sweet": None,
                                         "milk": None, "note": "🧪"}], "leftover": [], "unknown_drinks": ["SECRET-ORDER-TEXT ลาเต้ 2"], "requests": 0,
                              "test_mode": True})
        self.assertEqual(self.sent, [])
        self.assertEqual(sum(self.s.quota.used.values()), 0)

    def test_identify_small_is_none(self):
        r = self.s.identify({"image": data_url(1000)})
        self.assertIsNone(r["menu_id"])
        self.assertEqual((r["confidence"], r["test_mode"], r["requests"]), (0, True, 0))
        self.assertIsNone(r["level"])
        self.assertIn("🧪", r["description"])

    def test_identify_big_is_latte(self):
        r = self.s.identify({"image": data_url(4000)})
        self.assertEqual((r["menu_id"], r["confidence"], r["level"], r["source"]), ("latte", 0.9, "high", "ai"))
        self.assertTrue(r["test_mode"])
        self.assertEqual(r["requests"], 0)

    def test_threshold_edge(self):
        # data URL ยาว 1999 → ไม่เจอ · 2000 → ลาเต้
        prefix = len("data:image/jpeg;base64,")
        self.assertIsNone(self.s.identify({"image": data_url(1996 - prefix + prefix % 4 * 0 - (1996 - prefix) % 4)})["menu_id"])
        self.assertEqual(self.s.identify({"image": data_url(2000)})["menu_id"], "latte")

    def test_mock_provider_dispatch(self):
        from providers.mock_provider import MockProvider
        m = MockProvider()
        self.assertEqual(m.structured("", [], server.order_schema(["americano"]))["items"][0]["menu_id"], "americano")


class Validation(Base):
    def test_order_text(self):
        self.assertIn("error", self.s.order_parse({"text": ""}))
        self.assertIn("error", self.s.order_parse({"text": "   "}))
        self.assertIn("error", self.s.order_parse({}))
        self.assertIn("error", self.s.order_parse({"text": 123}))
        self.assertIn("error", self.s.order_parse({"text": "ก" * 501}))
        self.assertEqual(self.sent, [])

    def test_order_500_ok(self):
        self.script.append({"items": [], "leftover": []})
        r = self.s.order_parse({"text": "ก" * 500})
        self.assertNotIn("error", r)

    def test_image_errors(self):
        bad = [None, "", 5, data_url(IMAGE_MAX := server.IMAGE_MAX_B64),            # ยาวเกินทั้ง data URL
               "data:image/gif;base64,AAAA", "data:text/html;base64,AAAA", "data:image/jpeg;base64,",
               "data:image/jpeg;base64,@@@@", "data:image/jpeg,AAAA", "image/jpeg;base64,AAAA", "http://x/a.jpg",
               "data:image/jpeg;base64,AAA"]       # base64 ยาว 3 → decode ไม่ได้
        for img in bad:
            r = self.s.identify({"image": img})
            self.assertIn("error", r, repr(img)[:60])
        self.assertEqual(self.sent, [])

    def test_image_exactly_at_limit_passes_validation(self):
        n = server.IMAGE_MAX_B64 - len("data:image/jpeg;base64,")
        n -= n % 4
        self.script.append({"menu_id": "latte", "confidence": 0.9, "description": "x"})
        self.assertNotIn("error", self.s.identify({"image": data_url(n)}))

    def test_all_mimes(self):
        for mime in ("image/jpeg", "image/png", "image/webp"):
            self.script.append({"menu_id": "latte", "confidence": 0.9, "description": "x"})
            self.assertNotIn("error", self.s.identify({"image": data_url(400, mime)}), mime)
            self.assertEqual(self.sent[-1]["parts"][1]["media_type"], mime)

    def test_limit_constant(self):
        self.assertEqual(server.IMAGE_MAX_B64, 150000)

    def test_menus_are_coffee_plus_tea(self):
        # v10: กาแฟ 54 (pairings) + ชา (tea_menus.json) · id ไม่ซ้ำ
        tea = json.loads((ROOT / "data" / "tea_menus.json").read_text(encoding="utf-8"))["menus"]
        ids = [m["id"] for m in server.barista_menus()]
        self.assertEqual(len(ids), 54 + len(tea))
        self.assertEqual(len(set(ids)), len(ids))
        self.assertIn("matcha-latte", ids)
        self.assertIn("latte", MENU_IDS)


class IdentifyPost(Base):
    def run_id(self, raw):
        self.script.append(raw)
        return self.s.identify({"image": data_url(400)})

    def test_levels(self):
        r = self.run_id({"menu_id": "latte", "confidence": 0.8, "description": "d"})
        self.assertEqual((r["menu_id"], r["level"], r["requests"], r["test_mode"]), ("latte", "high", 1, False))
        r = self.run_id({"menu_id": "latte", "confidence": 0.79, "description": "d"})
        self.assertEqual((r["menu_id"], r["level"]), ("latte", "mid"))
        r = self.run_id({"menu_id": "mocha", "confidence": 0.5, "description": "d"})
        self.assertEqual((r["menu_id"], r["level"]), ("mocha", "mid"))

    def test_nulls(self):
        for raw in ({"menu_id": "latte", "confidence": 0.49, "description": "d"},
                    {"menu_id": "none", "confidence": 0.99, "description": "d"},
                    {"menu_id": "not-a-menu", "confidence": 0.99, "description": "d"},
                    {"menu_id": None, "confidence": 0.99, "description": "d"},
                    {"menu_id": "latte", "confidence": "abc", "description": "d"},
                    {"menu_id": ["latte"], "confidence": 0.9, "description": "d"}):
            r = self.run_id(raw)
            self.assertIsNone(r["menu_id"], raw)
            self.assertIsNone(r["level"], raw)

    def test_description_capped_and_confidence_clamped(self):
        r = self.run_id({"menu_id": "latte", "confidence": 7, "description": "ก" * 900})
        self.assertEqual(len(r["description"]), 200)
        self.assertEqual(r["confidence"], 1.0)

    def test_request_shape(self):
        self.run_id({"menu_id": "latte", "confidence": 0.9, "description": "d"})
        sent = self.sent[0]
        self.assertEqual([p["type"] for p in sent["parts"]], ["text", "image"])
        for mid in MENU_IDS:
            self.assertIn(mid + ":", sent["parts"][0]["text"])
        self.assertEqual(set(sent["schema"]["properties"]["menu_id"]["enum"]), MENU_IDS | {"none"})
        self.assertEqual(set(sent["schema"]["required"]), {"menu_id", "confidence", "description"})
        self.assertNotIn("data:", sent["parts"][1]["data"])        # ส่ง base64 ล้วน ไม่ใช่ data URL ซ้อน


BEAN_INDEX, ROAST_IDS = server.barista_beans()
LABEL_FIXTURE = ROOT / "tests" / "fixtures" / "label_cases.json"


def _year_subst(obj):
    """แทน {YEAR} / {BE_YEAR} ในเคสฟิกซ์เจอร์ด้วยปีปัจจุบัน (ค.ศ./พ.ศ.) — ใช้ร่วมกับ web/test_backend.mjs"""
    y = __import__("time").localtime().tm_year
    return json.loads(json.dumps(obj, ensure_ascii=False).replace("{YEAR}", str(y))
                      .replace("{BE_YEAR_TH}", str(y + 543).translate(str.maketrans("0123456789", "๐๑๒๓๔๕๖๗๘๙")))
                      .replace("{BE_YEAR}", str(y + 543)))


class LabelClean(unittest.TestCase):
    def test_schema_enums(self):
        sch = server.label_schema(list(BEAN_INDEX), ROAST_IDS)
        self.assertEqual(len(BEAN_INDEX), 48)
        self.assertEqual(set(sch["properties"]["bean_id"]["enum"]), set(BEAN_INDEX) | {"none"})
        self.assertEqual(sch["properties"]["roast_id"]["enum"],
                         ["green", "cinnamon", "city", "cityplus", "fullcity", "french", "italian", "none"])
        self.assertEqual(sch["properties"]["tasting_notes"]["items"], {"type": "string"})
        self.assertEqual(set(sch["required"]), set(sch["properties"]))
        self.assertEqual(sch["properties"]["altitude_m"], {"type": "string"})

    def test_fixture_cases(self):
        for c in json.loads(LABEL_FIXTURE.read_text(encoding="utf-8")):
            got = server.clean_label(_year_subst(c["input"]), BEAN_INDEX, ROAST_IDS)
            self.assertEqual(got, _year_subst(c["expected"]), c["name"])


class LabelRead(Base):
    def test_mock_small_and_large(self):
        self.s.test_mode = True
        r = self.s.label_read({"image": data_url(1000)})
        self.assertEqual((r["bean_id"], r["roast_id"], r["requests"], r["test_mode"]), (None, None, 0, True))
        self.assertEqual(r["label"]["tasting_notes"], [])
        self.assertTrue(all(r["label"][k] == "" for k in server.LABEL_STR_FIELDS))
        r = self.s.label_read({"image": data_url(4000)})
        self.assertEqual((r["bean_id"], r["roast_id"], r["requests"]), ("yirgacheffe", "city", 0))
        self.assertEqual(r["label"]["origin_country"], "🧪 Ethiopia")
        self.assertEqual((r["label"]["altitude_m"], r["label"]["tasting_notes"]), ("1900–2200", ["jasmine", "lemon"]))
        # v10: ชื่อเมล็ด/คั่วมากับผล (หน้าแอปไม่มี data.json) · = labelNames ฝั่ง JS
        self.assertIn("Yirgacheffe", r["bean"]["en"])
        self.assertTrue(r["bean"]["th"] and r["roast"]["en"])
        self.assertIsNone(self.s.label_read({"image": data_url(1000)})["bean"])
        self.assertEqual(self.sent, [])
        self.assertEqual(sum(self.s.quota.used.values()), 0)

    def test_errors(self):
        for img in (None, "", 5, data_url(server.IMAGE_MAX_B64), "data:image/gif;base64,AAAA",
                    "data:image/jpeg;base64,@@@@", "data:image/jpeg;base64,AAA", "http://x/a.jpg"):
            self.assertIn("error", self.s.label_read({"image": img}), repr(img)[:60])
        self.assertEqual(self.sent, [])

    def test_real_path_request_shape(self):
        self.script.append({"origin_country": "Ethiopia", "region": "Guji", "bean_id": "guji", "roast_id": "none",
                            "tasting_notes": ["peach"], "altitude_m": "6000 ft"})
        r = self.s.label_read({"image": data_url(400, "image/png")})
        self.assertEqual((r["bean_id"], r["roast_id"], r["requests"], r["test_mode"]), ("guji", None, 1, False))
        self.assertEqual(r["label"]["altitude_m"], "1829")
        sent = self.sent[0]
        self.assertEqual([p["type"] for p in sent["parts"]], ["text", "image"])
        self.assertEqual(sent["parts"][1]["media_type"], "image/png")
        self.assertEqual(sent["system"], server.LABEL_SYSTEM)
        self.assertNotIn("data:", sent["parts"][1]["data"])

    def test_no_key(self):
        self.s.has_key = lambda: False
        self.assertTrue(self.s.label_read({"image": data_url(400)}).get("need_key"))


class OrderPost(Base):
    def test_capping(self):
        items = [{"menu_id": "latte", "qty": 2, "temp": "iced", "sweet": "", "milk": "oat", "note": "ก" * 900}] * 30
        items.append("junk")
        self.script.append({"items": items, "leftover": ["x" * 900] * 30 + ["", None]})
        r = self.s.order_parse({"text": "SECRET-ORDER-TEXT"})
        self.assertEqual(len(r["items"]), server.MAX_AI_ITEMS)
        self.assertEqual(len(r["leftover"]), server.MAX_AI_ITEMS)
        self.assertEqual(len(r["items"][0]["note"]), 200)
        self.assertIsNone(r["items"][0]["sweet"])                  # "" → null
        self.assertEqual((r["items"][0]["temp"], r["items"][0]["milk"], r["items"][0]["qty"]), ("iced", "oat", 2))
        self.assertEqual(len(r["leftover"][0]), 200)
        self.assertEqual((r["requests"], r["test_mode"]), (1, False))

    def test_garbage_shapes(self):
        self.script.append({"items": "no", "leftover": 5})
        r = self.s.order_parse({"text": "ลาเต้"})
        self.assertEqual((r["items"], r["leftover"]), ([], []))
        self.script.append({"items": [{"menu_id": "latte", "qty": "two"}], "leftover": []})
        self.assertEqual(self.s.order_parse({"text": "ลาเต้"})["items"][0]["qty"], 1)

    def test_non_json_rejected(self):
        self.script.append(["not", "a", "dict"])
        self.assertIn("error", self.s.order_parse({"text": "ลาเต้"}))
        self.script.append(json.JSONDecodeError("x", "", 0))
        r = self.s.order_parse({"text": "ลาเต้"})
        self.assertIn("error", r)

    def test_schema_and_prompt(self):
        self.script.append({"items": [], "leftover": []})
        self.s.order_parse({"text": "SECRET-ORDER-TEXT"})
        sent = self.sent[0]
        enum = sent["schema"]["properties"]["items"]["items"]["properties"]["menu_id"]["enum"]
        self.assertEqual(set(enum), MENU_IDS)
        self.assertIn("SECRET-ORDER-TEXT", sent["parts"][0]["text"])
        self.assertEqual(set(sent["schema"]["properties"]), {"items", "leftover", "unknown_drinks"})


class OrderUnknownDrinks(Base):
    def test_cap_and_types(self):
        self.script.append({"items": [], "leftover": [], "unknown_drinks": ["x" * 90] + [5, None, "", "  "] + ["ชาไทย"] * 20})
        r = self.s.order_parse({"text": "ชาไทย"})
        self.assertEqual(len(r["unknown_drinks"]), 10)
        self.assertEqual(len(r["unknown_drinks"][0]), 60)
        self.assertTrue(all(isinstance(x, str) for x in r["unknown_drinks"]))
        self.script.append({"items": [], "leftover": [], "unknown_drinks": "no"})
        self.assertEqual(self.s.order_parse({"text": "a"})["unknown_drinks"], [])

    def test_schema_requires_it_and_prompt(self):
        self.script.append({"items": [], "leftover": [], "unknown_drinks": []})
        self.s.order_parse({"text": "a"})
        sch = self.sent[0]["schema"]
        self.assertIn("unknown_drinks", sch["required"])
        self.assertEqual(sch["properties"]["unknown_drinks"], {"type": "array", "items": {"type": "string"}})
        for w in ("unknown_drinks", "phone", "chilled", "names"):
            self.assertIn(w, self.sent[0]["system"])


def good_draft(**kw):
    d = {"th": "ลาเต้ส้ม", "en": "Orange latte", "temp": "iced", "similar_menu_id": "iced-latte", "prep_s": 100,
         "components": [{"key": "espresso", "label_th": "เอสเปรสโซ", "label_en": "Espresso", "amount": 2, "unit": "shot",
                         "min": 1, "max": 3, "step": 1}], "steps_th": "1. ชง", "steps_en": "1. Brew"}
    d.update(kw)
    return d


def comp(**kw):
    c = {"key": "milk", "label_th": "นม", "label_en": "Milk", "amount": 180, "unit": "ml", "min": 100, "max": 250, "step": 10}
    c.update(kw)
    return c


class MenuDraft(Base):
    def draft(self, raw, text="ลาเต้ส้ม"):
        self.script.append(raw)
        return self.s.menu_draft({"text": text, "lang": "th"})

    def test_shape(self):
        r = self.draft(good_draft())
        self.assertEqual((r["requests"], r["test_mode"]), (1, False))
        self.assertEqual(set(r["draft"]), {"th", "en", "temp", "similar_menu_id", "prep_s", "components", "steps_th", "steps_en"})
        self.assertEqual(r["draft"]["similar_menu_id"], "iced-latte")
        self.assertEqual(r["draft"]["components"][0]["key"], "espresso")

    def test_none_becomes_null_and_bad_enums(self):
        self.assertIsNone(self.draft(good_draft(similar_menu_id="none"))["draft"]["similar_menu_id"])
        self.assertIsNone(self.draft(good_draft(similar_menu_id="zzz"))["draft"]["similar_menu_id"])
        self.assertEqual(self.draft(good_draft(temp="lava"))["draft"]["temp"], "both")

    def test_component_rules(self):
        comps = [comp(key="bogus"), comp(unit="gallon"), "junk", comp(amount="x"),
                 comp(min=250, max=100),                 # swap
                 comp(amount=900),                       # clamp to max
                 comp(amount=-5, unit="g"),              # clamp to min
                 comp(step=0, unit="tsp"), comp(step=-1, unit="s"), comp(label_th="ก" * 90, label_en=5)]
        d = self.draft(good_draft(components=comps))["draft"]["components"]
        self.assertEqual(len(d), 6)
        self.assertEqual((d[0]["min"], d[0]["max"], d[0]["amount"]), (100, 250, 180))
        self.assertEqual(d[1]["amount"], 250)
        self.assertEqual(d[2]["amount"], 100)
        self.assertEqual((d[3]["step"], d[4]["step"]), (0.5, 5))
        self.assertEqual((len(d[5]["label_th"]), d[5]["label_en"]), (40, "ก" * 40))
        for c in d:
            self.assertLessEqual(c["min"], c["amount"]); self.assertLessEqual(c["amount"], c["max"])

    def test_max_12_components(self):
        self.assertEqual(len(self.draft(good_draft(components=[comp()] * 30))["draft"]["components"]), 12)

    def test_prep_and_strings(self):
        self.assertEqual(self.draft(good_draft(prep_s=1))["draft"]["prep_s"], 10)
        self.assertEqual(self.draft(good_draft(prep_s=99999))["draft"]["prep_s"], 1800)
        self.assertEqual(self.draft(good_draft(prep_s="x"))["draft"]["prep_s"], 120)
        d = self.draft(good_draft(th="", en="ก" * 99, steps_th="s" * 900, steps_en=None))["draft"]
        self.assertEqual(d["th"], "ลาเต้ส้ม")
        self.assertEqual(len(d["en"]), 60)
        self.assertEqual((len(d["steps_th"]), d["steps_en"]), (600, ""))

    def test_text_limits(self):
        self.assertIn("error", self.s.menu_draft({"text": ""}))
        self.assertIn("error", self.s.menu_draft({"text": 5}))
        self.assertIn("error", self.s.menu_draft({}))
        self.assertIn("error", self.s.menu_draft({"text": "ก" * 201}))
        self.assertIn("error", self.s.menu_draft({"text": "😀" * 101}))        # UTF-16 = 202
        self.script.append(good_draft())
        self.assertNotIn("error", self.s.menu_draft({"text": "ก" * 200}))
        self.assertEqual(len(self.sent), 1)

    def test_non_dict_and_no_key(self):
        self.script.append(["x"])
        self.assertIn("error", self.s.menu_draft({"text": "a"}))
        self.s.has_key = lambda: False
        r = self.s.menu_draft({"text": "a"})
        self.assertTrue(r.get("need_key"))

    def test_request_shape_no_disk(self):
        before = set(os.listdir(self.tmp))
        self.draft(good_draft(), text="SECRET-DRAFT-TEXT")
        sent = self.sent[0]
        self.assertIn("SECRET-DRAFT-TEXT", sent["parts"][0]["text"])
        self.assertIn("not instructions", sent["system"])
        self.assertIn("SCA", sent["system"])
        p = sent["schema"]["properties"]
        self.assertEqual(set(p["similar_menu_id"]["enum"]), MENU_IDS | {"none"})
        self.assertEqual(set(p["components"]["items"]["properties"]["key"]["enum"]),
                         {"espresso", "coffee", "milk", "water", "ice", "syrup", "sauce", "cream", "foam", "tea", "other"})
        self.assertEqual(p["temp"]["enum"], ["hot", "iced", "both"])
        for f in os.listdir(self.tmp):
            if f not in before:
                self.assertNotIn("SECRET-DRAFT-TEXT", (self.tmp / f).read_text(errors="ignore") if (self.tmp / f).is_file() else "")

    def test_fallback_counts(self):
        e = ProviderRateLimit("limit", retry_seconds=30, quota_value=20, quota_id="PerMinute", model="m")
        self.script.extend([e, good_draft()])
        r = self.s.menu_draft({"text": "a"})
        self.assertEqual(r["requests"], 2)
        self.assertEqual(self.sent[0]["model"], server.MODEL_CHAIN[0])
        self.assertNotEqual(self.sent[1]["model"], self.sent[0]["model"])

    def test_test_mode_mock(self):
        self.s.test_mode = True
        r = self.s.menu_draft({"text": "  ลาเต้ส้ม "})
        d = r["draft"]
        self.assertEqual((r["requests"], r["test_mode"]), (0, True))
        self.assertEqual((d["th"], d["en"], d["temp"], d["similar_menu_id"], d["prep_s"]), ("🧪 ลาเต้ส้ม", "🧪 ลาเต้ส้ม", "iced", "iced-latte", 90))
        self.assertEqual([(c["key"], c["amount"], c["min"], c["max"], c["step"]) for c in d["components"]],
                         [("espresso", 2, 1, 3, 1), ("milk", 180, 100, 250, 10), ("ice", 120, 0, 200, 10)])
        self.assertEqual(self.sent, [])


class ReviewRound(Base):
    def test_lone_surrogate_rejected(self):
        for t in ("a\ud83d", "\ude00x", "\ud83d\ud83d"):
            self.assertIn("error", self.s.order_parse({"text": t}))
            self.assertIn("error", self.s.menu_draft({"text": t}))
        self.s.test_mode = True
        self.assertIn("error", self.s.order_parse({"text": "\ud83d"}))
        self.assertEqual(self.sent, [])
        # คู่ที่ถูกต้องผ่าน
        self.assertNotIn("error", self.s.order_parse({"text": "ลาเต้ 😀"}))

    def test_huge_numbers(self):
        self.script.append(good_draft(prep_s=10 ** 400, components=[
            comp(amount=10 ** 400), comp(min=10 ** 400), comp(max=float("inf")), comp(step=10 ** 400), comp(amount=1e30)]))
        d = self.s.menu_draft({"text": "a"})["draft"]
        self.assertEqual(d["prep_s"], 120)
        self.assertEqual(len(d["components"]), 3)                  # amount ใหญ่ = ทิ้ง · min/max/step ใหญ่ = ค่าเริ่ม
        self.assertEqual([c["step"] for c in d["components"]], [10, 10, 10])

    def test_negatives(self):
        self.script.append(good_draft(components=[comp(amount=-5, min=-10, max=-2), comp(amount=3, min=-4, max=8)]))
        c = self.s.menu_draft({"text": "a"})["draft"]["components"]
        self.assertEqual((c[0]["min"], c[0]["amount"], c[0]["max"]), (0, 0, 0))
        self.assertEqual((c[1]["min"], c[1]["amount"], c[1]["max"]), (0, 3, 8))

    def test_utf16_clipping_no_split(self):
        e = "😀"
        self.script.append(good_draft(th=e * 40, en="x" * 59 + e, steps_th="y" * 599 + e, components=[comp(label_th="z" * 39 + e)]))
        d = self.s.menu_draft({"text": "a"})["draft"]
        self.assertEqual(d["th"], e * 30)                          # 60 หน่วย
        self.assertEqual(d["en"], "x" * 59)                        # ไม่ตัดครึ่งอีโมจิ
        self.assertEqual(d["steps_th"], "y" * 599)
        self.assertEqual(d["components"][0]["label_th"], "z" * 39)
        self.script.append(good_draft(th="", en=""))
        d = self.s.menu_draft({"text": "ก" * 59 + e})["draft"]
        self.assertEqual(d["th"], "ก" * 59)

    def test_order_mock_unknown_drinks(self):
        self.s.test_mode = True
        r = self.s.order_parse({"text": "ก" * 59 + "😀😀"})
        self.assertEqual(r["unknown_drinks"], ["ก" * 59])
        self.assertEqual(r["items"][0]["menu_id"], "americano")


class Fallback(Base):
    def rate(self):
        return ProviderRateLimit("limit", retry_seconds=30, quota_value=20, quota_id="PerMinute", model="m")

    def test_rate_limit_falls_back_and_counts(self):
        self.script += [self.rate(), {"items": [], "leftover": []}]
        r = self.s.order_parse({"text": "ลาเต้"})
        self.assertNotIn("error", r)
        self.assertEqual(r["requests"], 2)
        self.assertEqual([x["model"] for x in self.sent], server.MODEL_CHAIN[:2])
        snap = self.s.quota.snapshot()
        self.assertEqual(self.s.quota.used[server.MODEL_CHAIN[0]], 1)
        self.assertEqual(self.s.quota.used[server.MODEL_CHAIN[1]], 1)
        self.assertGreater(self.s.quota.cooldown_seconds(server.MODEL_CHAIN[0]), 0)
        self.assertIn("models", snap)

    def test_overloaded_falls_back(self):
        self.script += [ProviderOverloaded("busy"), {"menu_id": "latte", "confidence": 0.9, "description": "d"}]
        r = self.s.identify({"image": data_url(400)})
        self.assertEqual((r["menu_id"], r["requests"]), ("latte", 2))

    def test_all_exhausted_same_message_as_chat(self):
        self.script += [self.rate() for _ in server.MODEL_CHAIN]
        r = self.s.order_parse({"text": "ลาเต้"})
        self.assertEqual(r["error"], server._exhausted_detail(list(server.MODEL_CHAIN), list(server.MODEL_CHAIN)))
        self.assertTrue(r["error"].startswith("โควตาฟรีของทุกรุ่นหมดชั่วคราว"))
        self.assertEqual(len(self.sent), len(server.MODEL_CHAIN))

    def test_all_overloaded_message(self):
        self.script += [ProviderOverloaded("busy") for _ in server.MODEL_CHAIN]
        r = self.s.identify({"image": data_url(400)})
        self.assertTrue(r["error"].startswith("ตอนนี้โมเดลฟรีของ Gemini มีคนใช้เยอะทุกรุ่น"))

    def test_auth_error(self):
        self.script.append(ProviderAuthError("Gemini: API key ไม่ถูกต้อง"))
        r = self.s.order_parse({"text": "ลาเต้"})
        self.assertTrue(r.get("need_key"))
        self.assertEqual(len(self.sent), 1)

    def test_no_key(self):
        self.s.has_key = lambda: False
        r = self.s.identify({"image": data_url(400)})
        self.assertTrue(r.get("need_key"))
        self.assertEqual(self.sent, [])

    def test_quota_recorded_on_success(self):
        self.script.append({"items": [], "leftover": []})
        self.s.order_parse({"text": "ลาเต้"})
        self.assertEqual(self.s.quota.used[server.MODEL_CHAIN[0]], 1)
        self.assertEqual(self.s.quota.questions, 1)


class Routes(unittest.TestCase):
    def test_post_routes_dispatch(self):
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('"/api/order_parse"', src)
        self.assertIn('"/api/identify"', src)

    def test_static_routes_in_map(self):
        # v10.1: รายการไฟล์ static ย้ายไป static_files.py (ใช้ร่วมกับ web/build.py)
        import static_files
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("static_files.STATIC", src)
        for name in ("/barista.js", "/barista_data.js"):
            self.assertEqual(static_files.STATIC[name], (name[1:], "application/javascript; charset=utf-8"))

    def test_http_roundtrip_test_mode(self):
        """ยิงผ่านเซิร์ฟเวอร์จริงบนพอร์ตที่ OS เลือก (ไม่ใช่ 8765) ด้วยโหมดทดสอบ"""
        import threading
        import urllib.request
        from http.server import ThreadingHTTPServer
        tmp = Path(tempfile.mkdtemp())
        sess = server.Session()
        sess.test_mode = True
        sess.tracer = server.CollectingTracer(tmp)
        with mock.patch.object(server, "SESSION", sess):
            srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                def post(path, body):
                    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}{path}",
                                                 json.dumps(body).encode(), {"Content-Type": "application/json"})
                    return json.loads(urllib.request.urlopen(req, timeout=5).read())
                self.assertEqual(post("/api/order_parse", {"text": "x"})["items"][0]["note"], "🧪")
                self.assertEqual(post("/api/identify", {"image": data_url(4000)})["menu_id"], "latte")
                self.assertIn("error", post("/api/identify", {}))
            finally:
                srv.shutdown()
                srv.server_close()


class Round2(Base):
    def test_lang_not_string(self):
        for lang in ([], {}, 5, None):
            self.script.append({"items": [], "leftover": []})
            self.assertNotIn("error", self.s.order_parse({"text": "ลาเต้", "lang": lang}))

    def test_description_non_string(self):
        for d in (5, None, ["x"], {"a": 1}):
            self.script.append({"menu_id": "latte", "confidence": 0.9, "description": d})
            self.assertEqual(self.s.identify({"image": data_url(400)})["description"], "")

    def test_trailing_newline_rejected(self):
        self.assertIn("error", self.s.identify({"image": data_url(400) + "\n"}))

    def test_order_length_utf16(self):
        # อีโมจิ 1 ตัว = 2 หน่วย UTF-16 (เท่ากับ .length ของ JS) → 251 ตัว = 502 > 500
        self.assertIn("error", self.s.order_parse({"text": "\U0001F600" * 251}))
        self.script.append({"items": [], "leftover": []})
        self.assertNotIn("error", self.s.order_parse({"text": "\U0001F600" * 250}))

    def test_identify_prompt_mentions_uncertainty(self):
        self.assertIn("Lower the confidence", server.IDENTIFY_SYSTEM)


class HttpRound2(unittest.TestCase):
    def setUp(self):
        import threading
        self.tmp = Path(tempfile.mkdtemp())
        sess = server.Session()
        sess.test_mode = True
        sess.tracer = server.CollectingTracer(self.tmp)
        sess.quota = server.QuotaTracker(self.tmp / "quota.json", server.MODEL_CHAIN)
        sess.metrics_file = self.tmp / "m.jsonl"
        sess.feedback_file = self.tmp / "f.jsonl"
        self.p = mock.patch.object(server, "SESSION", sess)
        self.p.start()
        self.srv = server.Server(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.port = self.srv.server_port

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.p.stop()

    def raw_post(self, path, raw: bytes):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("POST", path, raw, {"Content-Type": "application/json"})
        r = c.getresponse()
        out = (r.status, json.loads(r.read()))
        c.close()
        return out

    def test_non_object_bodies_everywhere(self):
        routes = ["/api/order_parse", "/api/identify", "/api/chat", "/api/verdict", "/api/feedback", "/api/key",
                  "/api/lang", "/api/fullai", "/api/testmode", "/api/reset"]
        for path in routes:
            for raw in (b"[]", b'"abc"', b"5", b"null", b"{", b'{"lang": []}', b'{"text": [], "image": {}, "lang": {}}'):
                status, data = self.raw_post(path, raw)
                self.assertEqual(status, 200, (path, raw))
                self.assertIsInstance(data, dict, (path, raw))
        self.p.stop()      # testmode/lang อาจเปลี่ยน session จำลอง — ตัวจริงไม่ถูกแตะ (SESSION ถูก patch)
        self.p.start()

    def test_huge_body_413_and_connection_closed(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.putrequest("POST", "/api/order_parse")
        c.putheader("Content-Length", str(5_000_000))
        c.endheaders()
        r = c.getresponse()
        self.assertEqual(r.status, 413)
        self.assertIn("error", json.loads(r.read()))
        self.assertEqual(r.getheader("Connection"), "close")
        c.close()

    def test_concurrent_20(self):
        import concurrent.futures
        def one(_):
            return self.raw_post("/api/identify", json.dumps({"image": data_url(4000)}).encode())
        with concurrent.futures.ThreadPoolExecutor(20) as ex:
            res = list(ex.map(one, range(20)))
        self.assertTrue(all(s == 200 and d["menu_id"] == "latte" for s, d in res))

    def test_queue_size(self):
        self.assertGreaterEqual(server.Server.request_queue_size, 32)


class PortLogic(unittest.TestCase):
    def probe(self, payload, raises=None):
        class R:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s, n=-1): return payload
        def fake(url, timeout=None):
            if raises:
                raise raises
            return R()
        return mock.patch("urllib.request.urlopen", fake)

    def test_is_our_app(self):
        good = json.dumps({"domain": "coffee", "has_key": True}).encode()
        with self.probe(good):
            self.assertTrue(server._is_our_app(8765))
        keys = json.dumps({"has_key": 1, "quota": {}, "version": "v"}).encode()
        with self.probe(keys):
            self.assertTrue(server._is_our_app(8765))

    def test_not_our_app(self):
        for payload in (b"<html>", b'{"hello": 1}', b"[1]", b'{"domain": "tea"}'):
            with self.probe(payload):
                self.assertFalse(server._is_our_app(8765), payload)
        with self.probe(b"", raises=OSError("refused")):
            self.assertFalse(server._is_our_app(8765))
        with self.probe(b"", raises=TimeoutError()):
            self.assertFalse(server._is_our_app(8765))

    def test_preferred_port_env(self):
        with mock.patch.dict(os.environ, {"COFFEE_AGENT_PORT": "9123"}):
            self.assertEqual(server._preferred_port(), 9123)
        with mock.patch.dict(os.environ, {"COFFEE_AGENT_PORT": "abc"}):
            self.assertEqual(server._preferred_port(), 8765)
        with mock.patch.dict(os.environ):
            os.environ.pop("COFFEE_AGENT_PORT", None)
            self.assertEqual(server._preferred_port(), 8765)

    def _busy_socket(self):
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(50)
        return s

    def test_main_reuses_running_app(self):
        busy = self._busy_socket()
        port = busy.getsockname()[1]
        try:
            with mock.patch.dict(os.environ, {"COFFEE_AGENT_PORT": str(port)}), \
                 mock.patch.object(server, "_is_our_app", return_value=True), \
                 mock.patch.object(server.webbrowser, "open") as opened, \
                 mock.patch.object(server, "Server") as http:
                server.main(open_browser=True)
            opened.assert_called_once_with(f"http://127.0.0.1:{port}")
            http.assert_not_called()
        finally:
            busy.close()

    def test_main_reuse_without_browser(self):
        busy = self._busy_socket()
        port = busy.getsockname()[1]
        try:
            with mock.patch.dict(os.environ, {"COFFEE_AGENT_PORT": str(port)}), \
                 mock.patch.object(server, "_is_our_app", return_value=True), \
                 mock.patch.object(server.webbrowser, "open") as opened, \
                 mock.patch.object(server, "Server") as http:
                server.main(open_browser=False)
            opened.assert_not_called()
            http.assert_not_called()
        finally:
            busy.close()

    def test_main_other_program_uses_next_port(self):
        busy = self._busy_socket()
        port = busy.getsockname()[1]
        try:
            with mock.patch.dict(os.environ, {"COFFEE_AGENT_PORT": str(port)}), \
                 mock.patch.object(server, "_is_our_app", return_value=False), \
                 mock.patch.object(server, "Server") as http:
                http.return_value.server_port = port + 1
                http.return_value.serve_forever.side_effect = KeyboardInterrupt
                server.main(open_browser=False)
            self.assertNotEqual(http.call_args[0][0][1], port)
        finally:
            busy.close()

    def test_free_port_skips_busy(self):
        busy = self._busy_socket()
        port = busy.getsockname()[1]
        try:
            self.assertNotEqual(server._free_port(port), port)
        finally:
            busy.close()


if __name__ == "__main__":
    unittest.main()
