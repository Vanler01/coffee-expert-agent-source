"""เทสต์ข้อมูลจับคู่ คั่ว × เมนู × เมล็ด (pairings.py + data/pairings_*.json) — ไม่ใช้เน็ต"""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import make_pairings_md  # noqa: E402
import pairings  # noqa: E402
import quick_answers as qa  # noqa: E402
import server  # noqa: E402  (import ตอนนี้เลย — import กลางเทสต์จะโหลดข้อมูลทับข้อมูลจำลอง)


class PairingDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        qa.bind(ROOT / "data")
        cls.P = pairings.P
        cls.roast_ids = {r["id"] for r in cls.P["roasts"]}

    def test_md_is_up_to_date(self):
        """แก้ json แล้วลืมรัน make_pairings_md.py → ฐานความรู้ (RAG) กับการ์ดตอบทันทีจะไม่ตรงกัน"""
        for name, text in make_pairings_md.build().items():
            self.assertEqual((ROOT / "data" / "coffee" / name).read_text(encoding="utf-8"), text,
                             f"{name} ล้าหลัง — รัน .venv/bin/python make_pairings_md.py")

    def test_every_item_is_complete(self):
        for kind in ("beans", "menus"):
            for x in self.P[kind]:
                self.assertTrue(x.get("sources"), f"{x['id']} ไม่มีแหล่งอ้างอิง")
                self.assertTrue(all(u.startswith("https://") for u in x["sources"]), x["id"])
                self.assertTrue(set(x["roast_best"]) <= self.roast_ids and set(x["roast_ok"]) <= self.roast_ids, x["id"])
                self.assertFalse(set(x["roast_best"]) & set(x["roast_ok"]), f"{x['id']} ระดับคั่วซ้ำใน best/ok")
                self.assertTrue(x["th"] and x["en"] and x["aliases"], x["id"])
        for m in self.P["menus"]:
            for a in pairings.ATTRS:
                lo, hi = m["want"][a]
                self.assertTrue(1 <= lo <= hi <= 5, f"{m['id']} want.{a}")
            self.assertTrue(m["why_th"] and m["why_en"] and m["recipe_th"] and m["recipe_en"], m["id"])
        for b in self.P["beans"]:
            for a in (*pairings.ATTRS, "complexity"):
                self.assertIn(b[a], range(1, 6), f"{b['id']}.{a}")

    def test_ids_unique(self):
        for kind in ("roasts", "beans", "menus"):
            ids = [x["id"] for x in self.P[kind]]
            self.assertEqual(len(ids), len(set(ids)), kind)

    def test_every_wheel_flavor_has_a_bean(self):
        """ทุกกลิ่น "ดี" ในวงล้อต้องมีเมล็ดอย่างน้อย 1 ตัว (ปุ่ม "ถามเพิ่มเติม" ในวงล้อจะได้ตอบได้)"""
        missing = [f for f in self.P["good_flavors"] if not pairings.flavor_beans(f)]
        self.assertEqual(missing, [])

    def test_bean_flavors_exist_in_wheel(self):
        wheel = set(qa._FLAVOR_CAT)
        for b in self.P["beans"]:
            self.assertFalse(set(b["flavors"]) - wheel, f"{b['id']}: กลิ่นที่ไม่มีในวงล้อ")


class PairingRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        qa.bind(ROOT / "data")

    def v(self, roast, menu, bean):
        return pairings.score(roast, menu, bean)["verdict"]

    def test_expected_verdicts(self):
        """ผลที่คนชงกาแฟส่วนใหญ่เห็นตรงกัน — กฎใหม่ต้องไม่ทำให้ข้อเหล่านี้พลิก"""
        self.assertEqual(self.v("city", "pour-over", "geisha"), "best")
        self.assertEqual(self.v("french", "pour-over", "geisha"), "no")
        self.assertEqual(self.v("fullcity", "latte", "brazil"), "best")
        self.assertEqual(self.v("cinnamon", "latte", "brazil"), "no")
        self.assertEqual(self.v("green", "latte", "brazil"), "green")
        # Geisha ทำลาเต้: ไม่มีระดับคั่วไหนได้ "ใช้ได้" (บอดี้บาง สู้นมไม่ได้ · เคยหลุดเป็น "ใช้ได้" ที่ City+)
        self.assertTrue(all(s["verdict"] == "no" for _, s in pairings.best_roast("latte", "geisha")))

    def test_fit_below_two_is_never_recommended(self):
        for m in pairings.P["menus"]:
            for b in pairings.P["beans"][::5]:
                for r in pairings.P["roasts"]:
                    s = pairings.score(r["id"], m["id"], b["id"])
                    if s["verdict"] in ("best", "ok") and r["id"] != "green":
                        self.assertGreaterEqual(s["fit"], 2, f"{r['id']}/{m['id']}/{b['id']}")

    def test_weak_country_alias_yields_to_specific(self):
        self.assertEqual(pairings.find("เมล็ดเอธิโอเปีย")["bean"], ["heirloom"])
        self.assertEqual(pairings.find("เอธิโอเปีย เยอกาเชฟ")["bean"], ["yirgacheffe"])
        self.assertEqual(pairings.find("อินโดนีเซีย ชวา")["bean"], ["java"])

    def test_dark_chocolate_is_not_chocolate(self):
        r = qa.answer("Which coffees taste of DARK CHOCOLATE?", "en")
        self.assertEqual(r["id"], "pair:flavor:DARK CHOCOLATE")

    def test_card_numbers_are_inferred_label(self):
        """ทุกการ์ดจับคู่ต้องบอกว่าเป็นการอนุมาน + อ้างหัวข้อที่มีอยู่จริงในฐานความรู้"""
        from retrieval import load_pack
        labels = {c.label for c in load_pack(ROOT / "data" / "coffee")}
        for q, lang in [("Geisha ทำลาเต้ได้ไหม", "th"), ("ลาเต้ใช้เมล็ดอะไรดี", "th"),
                        ("Robusta คั่วเข้ม ทำเอสเปรสโซได้ไหม", "th"), ("คั่วกลางเหมาะกับเมนูอะไร", "th"),
                        ("กาแฟที่ให้กลิ่น JASMINE มาจากเมล็ดอะไร", "th"), ("Which roast suits Kenya?", "en")]:
            r = qa.answer(q, lang)
            self.assertIsNotNone(r, q)
            self.assertTrue(r["id"].startswith("pair:"), q)
            self.assertEqual(r["lines"][-1], pairings.T[lang]["src_note"], q)
            self.assertFalse(set(r["sources"]) - labels, f"{q}: อ้างหัวข้อที่ไม่มี")
            self.assertFalse(re.search(r"\{\w+\}", " ".join(r["lines"]) + r["title"]), f"{q}: template ไม่ถูกแทน")


class ImagesTest(unittest.TestCase):
    """รูป + ลักษณะ — ใช้ข้อมูลจำลอง (ไม่ขึ้นกับว่ามีรูปจริงหรือยัง) แล้วคืนค่าเดิมหลังเทสต์"""

    @classmethod
    def setUpClass(cls):
        qa.bind(ROOT / "data")
        cls.saved = dict(pairings.P["IMG"])
        pairings.P["IMG"].clear()
        pairings.P["IMG"].update({
            "latte": {"kind": "menu", "id": "latte", "file": "img/menu-latte.webp", "width": 800, "height": 600,
                      "subject_th": "ลาเต้ในถ้วย", "subject_en": "A latte", "look_th": "ฟองนมบาง ลายลาเต้อาร์ต",
                      "look_en": "Thin foam with latte art", "credit": "A", "license": "CC BY-SA 4.0",
                      "license_url": "https://creativecommons.org/licenses/by-sa/4.0", "source_page": "https://commons.wikimedia.org/wiki/File:L.jpg"},
            "geisha": {"kind": "bean", "id": "geisha", "file": None, "reason": "ไม่พบรูปพันธุ์นี้",
                       "look_th": "ต้นสูง ใบยาว ผลสุกสีแดง", "look_en": "Tall plant, elongated leaves, red cherries"},
        })

    @classmethod
    def tearDownClass(cls):
        pairings.P["IMG"].clear()
        pairings.P["IMG"].update(cls.saved)

    def test_look_card(self):
        r = qa.answer("ลาเต้หน้าตาเป็นยังไง", "th")
        self.assertEqual(r["id"], "pair:look:latte")
        self.assertEqual(r["lines"][0], "ฟองนมบาง ลายลาเต้อาร์ต")
        self.assertIn("ลาเต้ในถ้วย", r["lines"][1])
        e = qa.answer("What does Geisha look like?", "en")
        self.assertEqual(e["id"], "pair:look:geisha")
        self.assertIn("No photo in the app", e["lines"][1])

    def test_look_needs_single_subject(self):
        self.assertNotEqual((qa.answer("Geisha ทำลาเต้หน้าตาเป็นยังไง", "th") or {}).get("id"), "pair:look:latte")
        self.assertIsNone(qa.answer("รูปแบบการชงลาเต้กับคาปูชิโน่ต่างกันยังไง", "th"))   # "รูปแบบ" ไม่ใช่ถามรูป

    def test_images_attached_to_all_three_kinds(self):
        card = qa.answer("Geisha ทำลาเต้ได้ไหม", "th")                 # ตอบทันที
        self.assertEqual([i["id"] for i in pairings.images_for("Geisha ทำลาเต้ได้ไหม", card, card["sources"])], ["latte"])
        self.assertEqual([i["id"] for i in pairings.images_for("ทำไมลาเต้ต้องคั่วเข้ม", None, [])], ["latte"])   # AI: ชื่อในคำถาม
        src = [pairings.menu_label("latte")]                             # AI: จากที่มา
        self.assertEqual([i["id"] for i in pairings.images_for("ทำไมนมกลบความเปรี้ยว", None, src)], ["latte"])
        self.assertEqual(pairings.images_for("Geisha ปลูกที่ไหน", None, []), [])   # ไม่มีไฟล์รูป = ไม่แนบ

    def test_photo_links_from_manifest(self):
        pairings.P["IMG"]["geisha"]["more_photos"] = {"site": "World Coffee Research", "url": "https://varieties.worldcoffeeresearch.org/varieties/geisha-panama"}
        links = pairings.photo_links(["latte", "geisha"])
        self.assertEqual([(l["id"], l["site"]) for l in links], [("geisha", "World Coffee Research")])

    def test_ai_answer_images_only_what_was_asked(self):
        """คำตอบ AI: คำถามระบุชื่อ → ไม่แนบรูปจากที่มาที่ติดมาแบบหลวม · ไม่ระบุชื่อ → เอาแค่ที่มาแรก"""
        src = [pairings.menu_label("latte"), pairings.bean_label("geisha"), pairings.menu_label("espresso")]
        self.assertEqual(pairings.answer_ids("ทำไมลาเต้ต้องคั่วเข้ม", None, src), ["latte"])
        self.assertEqual(pairings.answer_ids("ทำไมนมกลบความเปรี้ยว", None, src), ["latte"])

    def test_look_in_cards_and_server(self):
        self.assertIn("ลักษณะ: ฟองนมบาง ลายลาเต้อาร์ต", qa.answer("ลาเต้ใช้เมล็ดอะไรดี", "th")["lines"])
        im = server.with_urls(pairings.images_for("ลาเต้หน้าตาเป็นยังไง", None, []))
        self.assertTrue(im[0]["url"].startswith("https://") and im[0]["url"].endswith("img/menu-latte.webp"))


class RealImagesTest(unittest.TestCase):
    """data/images_*.json ของจริง (ถ้ามีแล้ว): ไฟล์มีจริงใน web/worker/public · สัญญาอนุญาตใช้ได้ · มีเครดิต"""
    OK = re.compile(r"^(CC0|Public domain|PD.*|CC BY(-SA)? \d\.\d.*|CC BY(-SA)?)$", re.I)

    def test_manifest(self):
        files = [ROOT / "data" / n for n in ("images_menus.json", "images_beans.json")]
        if not any(f.exists() for f in files):
            self.skipTest("ยังไม่มีรายการรูป")
        pairings.load(ROOT / "data")
        ids = {"menu": {m["id"] for m in pairings.P["menus"]}, "bean": {b["id"] for b in pairings.P["beans"]}}
        for f in files:
            if not f.exists():
                continue
            items = json.loads(f.read_text(encoding="utf-8"))["items"]
            kind = items[0]["kind"]
            self.assertEqual(sorted(i["id"] for i in items), sorted(ids[kind]), f"{f.name}: ต้องครบทุกตัว ไม่ซ้ำ")
            for it in items:
                self.assertTrue(it.get("look_th") and it.get("look_en"), f"{it['id']} ไม่มีคำบรรยายลักษณะ")
                if not it.get("file"):
                    self.assertTrue(it.get("reason"), it["id"])
                    continue
                path = ROOT / "web" / "worker" / "public" / it["file"]
                self.assertTrue(path.exists(), f"{it['file']} ไม่มีไฟล์")
                self.assertLess(path.stat().st_size, 150_000, f"{it['file']} ใหญ่เกิน")
                self.assertRegex(it["license"], self.OK, f"{it['id']}: สัญญาอนุญาต {it['license']}")
                self.assertNotRegex(it["license"], r"NC|ND", it["id"])
                self.assertTrue(it.get("credit") and it["source_page"].startswith("https://commons.wikimedia.org/"), it["id"])

    def test_castillo_link_is_not_caturra(self):
        pairings.load(ROOT / "data")
        mp = pairings.P["IMG"].get("castillo", {}).get("more_photos") or {}
        self.assertNotIn("caturra", mp.get("url", ""))

    def test_images_not_in_app_data(self):
        """รูปต้องไม่อยู่ใน data/ หรือ ui/ (ไม่งั้นติดไปกับแอป)"""
        for d in ("data", "ui"):
            big = [p.name for p in (ROOT / d).rglob("*") if p.suffix.lower() in (".webp", ".jpg", ".jpeg", ".png")
                   and p.relative_to(ROOT).as_posix() != "ui/vendor/earth-nasa-2048.jpg"]  # ภาพโลก NASA public domain (ลูกโลก 3D)
            self.assertEqual(big, [], d)


if __name__ == "__main__":
    unittest.main()
