"""Memory — Short-Term Memory (บทสนทนาใน session) และ Long-Term Memory (ไฟล์ JSON อยู่ข้าม session)"""
import json
import uuid
from datetime import datetime
from pathlib import Path


def _grams(text: str) -> set[str]:
    text = " ".join(text.lower().split())
    return {text[i:i + 3] for i in range(max(len(text) - 2, 1))}


def similarity(query: str, text: str) -> float:
    """สัดส่วน character trigram ของ query ที่พบใน text — ใช้ได้ทั้งไทย (ไม่มีเว้นวรรค) และอังกฤษ
    ระบบจริงควรเปลี่ยนเป็น embeddings + vector database"""
    q = _grams(query)
    return len(q & _grams(text)) / len(q) if q else 0.0


class ShortTermMemory:
    """ความจำระยะสั้น: คำถาม/คำตอบล่าสุด ส่งกลับเข้า context window ทุกครั้ง"""

    def __init__(self, max_turns: int):
        self.max_turns = max_turns
        self.turns: list[tuple[str, str]] = []

    def add_turn(self, user_text: str, answer: str) -> None:
        self.turns.append((user_text, answer))
        del self.turns[:-self.max_turns]


class LongTermMemory:
    """ความจำระยะยาว: ข้อเท็จจริง ความชอบของผู้ใช้ และบทเรียน (lesson) ที่ agent เรียนรู้"""

    def __init__(self, path: Path):
        self.path = path
        self.items: list[dict] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []

    def add(self, text: str, tags=()) -> dict:
        item = {
            "id": uuid.uuid4().hex[:8],
            "text": text,
            "tags": list(tags),
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        self.items.append(item)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.items, ensure_ascii=False, indent=2), encoding="utf-8")
        return item

    def search(self, query: str, k: int = 5, threshold: float = 0.2) -> list[dict]:
        scored = [(similarity(query, item["text"] + " " + " ".join(item["tags"])), item) for item in self.items]
        scored = [s for s in scored if s[0] >= threshold]
        scored.sort(key=lambda s: s[0], reverse=True)
        return [item for _, item in scored[:k]]

    def recent(self, k: int, tag: str | None = None) -> list[dict]:
        items = [i for i in self.items if tag is None or tag in i["tags"]]
        return items[-k:]
