"""โหมดทดสอบ — โมเดลจำลอง ไม่เรียก API ไม่ใช้โควตา ไม่ต้องมีเน็ต

แนวเดียวกับ KitchenFlow ที่เทสต์ทุก flow ด้วยคำตอบ AI จำลอง: agent ยังเดินครบทุกขั้นจริง
(วางแผน → เรียก search_domain → ตรวจทาน → ตอบ) แต่ "สมอง" ตรงกลางเป็นสคริปต์
คำตอบ = ข้อความที่ค้นเจอในฐานความรู้ตรง ๆ จึงใช้ทดสอบหน้าเว็บ/ลำดับขั้น/ที่มา/ข้อผิดพลาดได้ไม่จำกัดรอบ
แต่ **ไม่ได้บอกว่า AI จริงจะตอบดีแค่ไหน**
"""
import json
import re

from providers.base import Reply, ToolCall, ToolResult

PREFIX = "🧪 คำตอบจำลอง (โหมดทดสอบ — ไม่ได้ใช้ AI จริง) · ข้อความที่ค้นเจอในฐานความรู้:"


def _question(parts: list[dict]) -> str:
    """ข้อความผู้ใช้จริง — agent ใส่ <context> มาก่อนและ <plan> ไว้ท้าย"""
    texts = [p["text"] for p in parts if p.get("type") == "text"
             and not p["text"].startswith(("<context>", "<plan>"))]
    return texts[-1] if texts else ""


def _verdict_line(context: str) -> str:
    """คำถามปลายปิด (v8): ขึ้นต้นด้วย VERDICT ตามที่ล็อกไว้ · ไม่ได้ล็อก = DEPENDS (AI จำลองตัดสินเองไม่ได้)"""
    if "<verdict>" not in context:
        return ""
    import re
    m = re.search(r'exactly one line "VERDICT: (YES|NO|DEPENDS|UNKNOWN)"', context)
    return f"VERDICT: {m.group(1) if m else 'DEPENDS'}\n"


class MockConversation:
    def __init__(self, provider, tools: list[dict]):
        self.provider = provider
        self.can_search = any(t["name"] == "search_domain" for t in tools)
        self.question = ""
        self.results: list[ToolResult] = []
        self.searched = False
        self.knowledge = ""                          # ข้อความที่ agent ค้นไว้ล่วงหน้า (โหมดประหยัด)

    def add_user(self, parts: list[dict]) -> None:
        q = _question(parts)
        if q and not q.startswith("[Self-critique]"):
            self.question, self.results, self.searched = q, [], False
            self.knowledge = next((p["text"] for p in parts if p.get("type") == "text"
                                   and "<knowledge>" in p["text"]), "")

    def add_assistant_text(self, text: str) -> None:
        pass

    def add_tool_results(self, results: list[ToolResult]) -> None:
        self.results += results

    def send(self) -> Reply:
        self.provider.requests += 1                  # นับรอบเหมือนของจริง (แต่ไม่ถูกส่งไปนับโควตา)
        if self.knowledge and not self.results:      # โหมดประหยัด: มีข้อมูลแล้ว ตอบเลย (1 รอบเหมือนของจริง)
            body = self.knowledge.split("<knowledge>", 1)[1].split("</knowledge>", 1)[0]
            lines = []
            for block in body.strip().split("\n\n")[:2]:
                head, _, text = block.partition("\n")
                text = text.split("\n", 1)[-1] if "\n" in text else text
                lines.append(f"- **{head.split('§ ', 1)[-1]}** — {text[:220]}{'…' if len(text) > 220 else ''}")
            return Reply(_verdict_line(self.knowledge) + PREFIX + "\n" + "\n".join(lines or ["- (ไม่พบข้อมูลที่เกี่ยวข้องในฐานความรู้)"]))
        if self.can_search and not self.searched:
            self.searched = True
            return Reply("", [ToolCall("mock-1", "search_domain", {"query": self.question})],
                         thinking=["(จำลอง) ค้นฐานความรู้ด้วยคำถามของผู้ใช้"])
        lines = []
        for r in self.results:
            try:
                hits = json.loads(r.content)
            except ValueError:
                lines.append(r.content[:200])
                continue
            for h in hits[:2] if isinstance(hits, list) else []:
                body = h["text"].split("\n", 1)[-1]
                lines.append(f"- **{h['source'].split('§ ', 1)[-1]}** — {body[:220]}{'…' if len(body) > 220 else ''}")
        if not lines:
            lines.append("- (ไม่พบข้อมูลที่เกี่ยวข้องในฐานความรู้)")
        return Reply(PREFIX + "\n" + "\n".join(lines))


class MockProvider:
    name = "test"
    supports_web_search = False

    def __init__(self, model: str = "mock"):
        self.model = model
        self.input_tokens = 0
        self.output_tokens = 0
        self.requests = 0

    def conversation(self, system: str, tools: list[dict], web_search: bool = False) -> MockConversation:
        return MockConversation(self, tools)

    def structured(self, system: str, parts: list[dict], schema: dict) -> dict:
        self.requests += 1
        props = schema.get("properties", {})
        if "components" in props:                    # v9.1: ร่างสูตรเมนูใหม่ — ผลคงที่ (ข้อความผู้ใช้อยู่ระหว่าง <request>…</request>)
            text = next((m.group(1) for p in parts if p.get("type") == "text"
                         for m in [re.search(r"<request>\n(.*)\n</request>", p.get("text", ""), re.S)] if m), "")
            return {"th": "🧪 " + text, "en": "🧪 " + text, "temp": "iced", "similar_menu_id": "iced-latte", "prep_s": 90,
                    "components": [
                        {"key": "espresso", "label_th": "เอสเปรสโซ", "label_en": "Espresso", "amount": 2, "unit": "shot",
                         "min": 1, "max": 3, "step": 1},
                        {"key": "milk", "label_th": "นม", "label_en": "Milk", "amount": 180, "unit": "ml",
                         "min": 100, "max": 250, "step": 10},
                        {"key": "ice", "label_th": "น้ำแข็ง", "label_en": "Ice", "amount": 120, "unit": "g",
                         "min": 0, "max": 200, "step": 10}],
                    "steps_th": "🧪 จำลอง: ขั้นตอนตัวอย่าง", "steps_en": "🧪 Mock: sample steps"}
        if "items" in props:                         # v9 บาริสต้า: แยกออร์เดอร์ — จำลองไม่ parse อะไร ให้ผลคงที่
            text = next((m.group(1) for p in parts if p.get("type") == "text"
                         for m in [re.search(r"<order>\n(.*)\n</order>", p.get("text", ""), re.S)] if m), "")
            return {"items": [{"menu_id": "americano", "qty": 1, "temp": None, "sweet": None, "milk": None,
                               "note": "🧪"}], "leftover": [], "unknown_drinks": [text]}
        if "origin_country" in props:                # ฉลากถุงกาแฟ: data URL สั้น (< 2,000 ตัวอักษร) = อ่านไม่ได้ ไม่งั้นค่าคงที่
            url = next((f"data:{p['media_type']};base64,{p['data']}" for p in parts if p.get("type") == "image"), "")
            if len(url) < 2000:
                return {"origin_country": "", "region": "", "farm": "", "producer": "", "variety": "", "process": "",
                        "roast_level": "", "roast_date": "", "altitude_m": "", "tasting_notes": [],
                        "bean_id": "none", "roast_id": "none"}
            return {"origin_country": "🧪 Ethiopia", "region": "Yirgacheffe", "farm": "", "producer": "",
                    "variety": "heirloom", "process": "washed", "roast_level": "light", "roast_date": "",
                    "altitude_m": "1900–2200", "tasting_notes": ["jasmine", "lemon"],
                    "bean_id": "yirgacheffe", "roast_id": "city"}
        if "menu_id" in props:                       # v9: ดูรูป — data URL สั้น (< 2,000 ตัวอักษร) = ไม่เจอ ไม่งั้นลาเต้
            url = next((f"data:{p['media_type']};base64,{p['data']}" for p in parts if p.get("type") == "image"), "")
            if len(url) < 2000:
                return {"menu_id": None, "confidence": 0, "description": "🧪 จำลอง: ไม่เจอเครื่องดื่มในรูป"}
            return {"menu_id": "latte", "confidence": 0.9, "description": "🧪 จำลอง: ดูเหมือนลาเต้"}
        if "subgoals" in props:                      # แผน
            return {"intent": _question(parts)[:120] or "(จำลอง)", "key_information": [],
                    "category": "knowledge",
                    "subgoals": ["ค้นฐานความรู้ด้วย search_domain", "สรุปคำตอบจากผลค้น"]}
        return {"approved": True, "issues": [], "lesson": ""}    # ตรวจทาน: ผ่านเสมอ
