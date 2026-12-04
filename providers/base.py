"""รูปแบบกลางที่ agent ใช้คุยกับทุกค่าย — adapter แต่ละตัวแปลงไปเป็นรูปแบบ API ของตัวเอง

content part กลาง:  {"type": "text", "text": ...}
                    {"type": "image", "media_type": "image/png", "data": <base64>}
tool spec กลาง:     {"name": ..., "description": ..., "parameters": <JSON Schema>}
"""
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict
    error: str | None = None     # arguments ที่ parse ไม่ได้


@dataclass
class ToolResult:
    call_id: str
    name: str
    content: str
    is_error: bool = False


@dataclass
class Reply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    thinking: list[str] = field(default_factory=list)         # สรุปความคิด (ถ้าค่ายนั้นส่งมา)
    server_actions: list[str] = field(default_factory=list)   # เครื่องมือที่รันฝั่งเซิร์ฟเวอร์ เช่น web search


class ProviderError(RuntimeError):
    """ข้อผิดพลาดจาก API ของค่ายโมเดล"""


class AgentRefusal(ProviderError):
    """โมเดลปฏิเสธคำขอ"""


class ProviderAuthError(ProviderError):
    """ไม่มีหรือ API key ไม่ถูกต้อง"""


class ProviderRateLimit(ProviderError):
    """เรียกถี่เกินโควตา

    เก็บรายละเอียดที่ API แนบมาด้วย เพื่อให้หน้าเว็บบอกผู้ใช้ได้ว่าเหลือกี่ครั้งและต้องรอนานแค่ไหน
      retry_seconds — ต้องรออีกกี่วินาทีจึงจะลองใหม่ได้ (จาก RetryInfo)
      quota_value   — เพดานของโควตานั้น เช่น 20 (จาก QuotaFailure)
      quota_id      — ชื่อโควตา บอกได้ว่าเป็นรายวันหรือรายนาที
    """

    def __init__(self, message: str, *, retry_seconds: float | None = None,
                 quota_value: int | None = None, quota_id: str = "", model: str = ""):
        super().__init__(message)
        self.retry_seconds = retry_seconds
        self.quota_value = quota_value
        self.quota_id = quota_id
        self.model = model

    @property
    def per_day(self) -> bool:
        return "PerDay" in self.quota_id


class ProviderOverloaded(ProviderError):
    """ฝั่งผู้ให้บริการรับงานไม่ไหวชั่วคราว (HTTP 503/529) — ลองรุ่นอื่นหรือลองใหม่ทีหลังได้"""


class ProviderConnectionError(ProviderError):
    """เชื่อมต่อ API ไม่ได้"""


class Conversation(Protocol):
    def add_user(self, parts: list[dict]) -> None: ...
    def add_assistant_text(self, text: str) -> None: ...
    def add_tool_results(self, results: list[ToolResult]) -> None: ...
    def send(self) -> Reply: ...


class Provider(Protocol):
    name: str
    model: str
    supports_web_search: bool
    input_tokens: int
    output_tokens: int

    def conversation(self, system: str, tools: list[dict], web_search: bool = False) -> Conversation: ...
    def structured(self, system: str, parts: list[dict], schema: dict) -> dict: ...


_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "number": (int, float)}


def check_schema(data, schema: dict, path: str = "$") -> None:
    """ตรวจ JSON ตาม schema แบบย่อ — จำเป็นกับค่ายที่ไม่บังคับ schema ให้ (เช่น JSON mode ของ Ollama)"""
    kind = schema["type"]
    if not isinstance(data, _TYPES[kind]) or (kind in ("integer", "number") and isinstance(data, bool)):
        raise ValueError(f"{path}: expected {kind}")
    if "enum" in schema and data not in schema["enum"]:
        raise ValueError(f"{path}: must be one of {schema['enum']}")
    if kind == "object":
        for key in schema.get("required", []):
            if key not in data:
                raise ValueError(f"{path}: missing '{key}'")
        for key, sub in schema.get("properties", {}).items():
            if key in data:
                check_schema(data[key], sub, f"{path}.{key}")
    if kind == "array" and "items" in schema:
        for i, item in enumerate(data):
            check_schema(item, schema["items"], f"{path}[{i}]")
