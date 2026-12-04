"""คำถามขอรายชื่อ (pairings.catalog) — ตอบจากข้อมูลในเครื่อง ไม่ใช้ AI (27 พ.ย. 2569)"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import quick_answers as qa  # noqa: E402

MENUS = json.loads((ROOT / "data" / "pairings_menus.json").read_text(encoding="utf-8"))["menus"]
MILKY = {"milk", "cream", "condensed-milk"}


class Catalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        qa.bind(ROOT / "data")

    def card(self, q, lang="th"):
        return qa.answer(q, lang)

    def test_milk_menus_match_data(self):
        c = self.card("กาแฟใส่นมมีเมนูไหนบ้าง")
        self.assertEqual(c["id"], "cat:menu")
        n = sum(1 for m in MENUS if MILKY & set(m["mix"]))
        self.assertIn(f"{n} เมนู", c["title"])

    def test_no_milk(self):
        c = self.card("เมนูที่ไม่ใส่นม")
        n = sum(1 for m in MENUS if not MILKY & set(m["mix"]))
        self.assertIn(f"{n} เมนู", c["title"])
        self.assertNotIn("ลาเต้ (ร้อน)", " ".join(c["lines"]))

    def test_thai_substring_trap(self):
        # "เย็นมี" / "ร้อนมี" มี น+ม ติดกัน — ต้องไม่กลายเป็น "ใส่นม"
        for q, temp in (("เมนูเย็นมีอะไรบ้าง", "iced"), ("เมนูร้อนมีกี่เมนู", "hot")):
            c = self.card(q)
            n = sum(1 for m in MENUS if m["temp"] in (temp, "both"))
            self.assertIn(f"{n} เมนู", c["title"], q)
            self.assertNotIn("นม", c["title"], q)

    def test_beans_and_origins(self):
        self.assertEqual(self.card("เมล็ดกาแฟมีพันธุ์อะไรบ้าง")["id"], "cat:variety")
        self.assertEqual(self.card("แหล่งปลูกกาแฟมีประเทศไหนบ้าง")["id"], "cat:origin")
        self.assertIn("(Arabica)", self.card("สายพันธุ์อาราบิก้ามีอะไรบ้าง")["title"])
        self.assertEqual(self.card("which coffee origins are there", "en")["id"], "cat:origin")

    def test_leaves_other_questions_alone(self):
        self.assertIsNone(self.card("แนะนำเมนูใส่นมหน่อย"))                     # แนะนำ = ให้ AI
        self.assertTrue(self.card("ลาเต้ใช้เมล็ดอะไรดี")["id"].startswith("pair:"))  # มีชื่อเมนู = การ์ดจับคู่เดิม
        self.assertEqual(self.card("ระดับคั่วมีอะไรบ้าง")["id"], "roast-levels")


if __name__ == "__main__":
    unittest.main()
