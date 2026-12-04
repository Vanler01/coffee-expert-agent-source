"""ติดตามโควตาฟรีของ Gemini เพื่อบอกผู้ใช้ว่าเหลือถามได้อีกกี่ครั้ง และต้องรออีกนานแค่ไหน

ทำไมต้องนับเอง: Google ไม่มี API ให้ถามว่าเหลือโควตาเท่าไร และไม่ประกาศตัวเลขในเอกสารแล้ว
สิ่งที่ทำได้คือ
  1. นับจำนวนครั้งที่ยิง API เอง (provider.requests)
  2. พอโดน 429 จริง API จะแนบ quotaValue กับ retryDelay มาให้ → เอามาแก้ค่าที่เดาไว้ให้ตรงของจริง
  3. บันทึกลงไฟล์ เพื่อให้ปิดเปิดโปรแกรมใหม่แล้วตัวเลขไม่หาย

ค่าที่พบจริงเมื่อ 18 ก.ย. 2569: โควตาฟรี = 20 requests/วัน ต่อโมเดล (ต่อโปรเจกต์)
"""
import json
import time
from pathlib import Path

# ค่าเริ่มต้นก่อนที่จะเคยโดน 429 — จะถูกแทนที่ด้วยค่าจริงจาก API ทันทีที่โดนครั้งแรก
DEFAULT_DAILY_LIMIT = 20

# คำถาม 1 ข้อเรียกโมเดลกี่ครั้ง — โหมดประหยัด (ค่าเริ่มต้นของหน้าเว็บ) ≈ 1 ครั้ง, บางข้อ 2 (ค้นเพิ่ม/แก้คำตอบ)
# โหมด AI เต็มรูปแบบ (วางแผน → เรียกเครื่องมือ → ตรวจทาน) ≈ 4–5 ครั้ง
# ใช้เป็นค่าตั้งต้น แล้วปรับตามค่าเฉลี่ยที่วัดได้จริงของวันนั้นเรื่อย ๆ
DEFAULT_CALLS_PER_QUESTION = 1.5


def _today() -> str:
    return time.strftime("%Y-%m-%d")


class QuotaTracker:
    def __init__(self, path: Path, models: list[str]):
        self.path = path
        self.models = models
        self.day = _today()
        self.used: dict[str, int] = {m: 0 for m in models}
        self.limit: dict[str, int] = {m: DEFAULT_DAILY_LIMIT for m in models}
        self.cooldown_until: dict[str, float] = {}
        self.questions = 0
        self.calls_for_questions = 0
        self._load()

    # ------------------------------------------------------------ เก็บ/อ่านไฟล์
    def _load(self) -> None:
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if saved.get("day") != self.day:
            return                                  # ข้ามวันแล้ว เริ่มนับใหม่
        self.used.update({k: int(v) for k, v in saved.get("used", {}).items()})
        self.limit.update({k: int(v) for k, v in saved.get("limit", {}).items()})
        self.cooldown_until.update({k: float(v) for k, v in saved.get("cooldown_until", {}).items()})
        self.questions = int(saved.get("questions", 0))
        self.calls_for_questions = int(saved.get("calls_for_questions", 0))

    def _save(self) -> None:
        payload = {
            "day": self.day, "used": self.used, "limit": self.limit,
            "cooldown_until": self.cooldown_until,
            "questions": self.questions, "calls_for_questions": self.calls_for_questions,
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass                                    # บันทึกไม่ได้ก็ยังใช้งานต่อได้

    def _roll_day(self) -> None:
        if _today() != self.day:
            self.day = _today()
            self.used = {m: 0 for m in self.models}
            self.cooldown_until = {}
            self._save()

    # ------------------------------------------------------------ บันทึกการใช้งาน
    def record_calls(self, model: str, calls: int) -> None:
        self._roll_day()
        if calls > 0:
            self.used[model] = self.used.get(model, 0) + calls
            self._save()

    def record_question(self, calls: int) -> None:
        """จบคำถาม 1 ข้อ — เก็บไว้คำนวณค่าเฉลี่ยว่า 1 คำถามใช้กี่ครั้ง"""
        self.questions += 1
        self.calls_for_questions += max(calls, 1)
        self._save()

    def record_rate_limit(self, model: str, retry_seconds: float | None,
                          quota_value: int | None, per_day: bool) -> None:
        self._roll_day()
        if quota_value:
            self.limit[model] = quota_value
            if per_day:
                # โดน 429 แบบรายวัน = ใช้ครบเพดานแล้วแน่นอน ปรับตัวนับให้ตรงความจริง
                self.used[model] = max(self.used.get(model, 0), quota_value)
        if retry_seconds:
            self.cooldown_until[model] = time.time() + retry_seconds
        self._save()

    def clear_cooldown(self, model: str) -> None:
        if self.cooldown_until.pop(model, None) is not None:
            self._save()

    # ------------------------------------------------------------ อ่านสถานะ
    @property
    def calls_per_question(self) -> float:
        if self.questions >= 2:
            return max(self.calls_for_questions / self.questions, 1.0)
        return DEFAULT_CALLS_PER_QUESTION

    def cooldown_seconds(self, model: str) -> int:
        remaining = self.cooldown_until.get(model, 0) - time.time()
        return int(remaining) if remaining > 0 else 0

    def available(self, model: str) -> bool:
        return self.cooldown_seconds(model) == 0 and self.used.get(model, 0) < self.limit.get(model, DEFAULT_DAILY_LIMIT)

    def snapshot(self) -> dict:
        self._roll_day()
        models = []
        calls_left = 0
        for m in self.models:
            left = max(self.limit.get(m, DEFAULT_DAILY_LIMIT) - self.used.get(m, 0), 0)
            calls_left += left
            models.append({
                "model": m,
                "used": self.used.get(m, 0),
                "limit": self.limit.get(m, DEFAULT_DAILY_LIMIT),
                "calls_left": left,
                "cooldown_seconds": self.cooldown_seconds(m),
            })
        per_q = self.calls_per_question
        questions_left = int(calls_left / per_q)

        if any(m["calls_left"] > 0 and m["cooldown_seconds"] == 0 for m in models):
            status = "ok"
        elif calls_left > 0:
            status = "cooldown"                     # ยังมีโควตาเหลือ แต่ติดรอเวลา
        else:
            status = "exhausted"                    # โควตารายวันหมดจริง

        waits = [m["cooldown_seconds"] for m in models if m["cooldown_seconds"] > 0 and m["calls_left"] > 0]
        return {
            "status": status,
            "models": models,
            "questions_left": questions_left,
            "calls_left": calls_left,
            "calls_per_question": round(per_q, 1),
            "questions_asked": self.questions,
            "wait_seconds": min(waits) if waits else 0,
            "seconds_to_reset": _seconds_to_midnight_pacific(),
        }


def _seconds_to_midnight_pacific() -> int:
    """โควตารายวันของ Google รีเซ็ตเที่ยงคืนตามเวลาแปซิฟิก (UTC-7/-8)

    ใช้ UTC-8 เป็นค่าประมาณ คลาดเคลื่อนได้ 1 ชั่วโมงช่วงเปลี่ยน daylight saving
    ซึ่งยอมรับได้เพราะเอาไว้บอกคร่าว ๆ ว่าอีกนานแค่ไหนจะใช้ได้อีก
    """
    now = time.time()
    offset = -8 * 3600
    seconds_into_day = (now + offset) % 86400
    return int(86400 - seconds_into_day)
