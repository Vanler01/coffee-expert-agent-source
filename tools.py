"""Tools — Calendar(), Calculator(), CodeInterpreter(), Search() และ ...more ตามภาพ

นิยามเครื่องมือเป็นรูปแบบกลาง (name / description / parameters) แล้ว adapter แปลงให้แต่ละค่าย
"""
import ast
import json
import operator
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

from providers.base import ToolCall, ToolResult


def _tool(name: str, description: str, properties: dict) -> dict:
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


DATE = {"type": "string", "description": "Date in YYYY-MM-DD format"}

TOOL_SPECS = [
    _tool("calendar_list", "List calendar events on a date.", {"date": DATE}),
    _tool("calendar_add", "Add an event to the calendar.", {
        "date": DATE,
        "time": {"type": "string", "description": "Start time, HH:MM 24-hour"},
        "title": {"type": "string"},
    }),
    _tool("calculator", "Evaluate an arithmetic expression using + - * / // % ** and parentheses.",
          {"expression": {"type": "string"}}),
    _tool("code_interpreter",
          "Run a short Python 3 script and return its stdout/stderr. Print the results you need. "
          "The user must approve every run, and it may be declined.",
          {"code": {"type": "string"}}),
    _tool("search_knowledge", "Search the company knowledge base: sales playbook and prospect notes.",
          {"query": {"type": "string"}}),
    _tool("top_prospects",
          "Rank open sales prospects by utility score (expected deal value x follow-up urgency x contact freshness).",
          {"limit": {"type": "integer", "description": "How many prospects to return (1-20)"}, "as_of": DATE}),
    _tool("remember", "Save a durable fact, user preference or lesson to long-term memory.", {
        "text": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
    }),
    _tool("recall", "Search long-term memory.", {"query": {"type": "string"}}),
]

# เครื่องมือที่เปิดใช้เฉพาะเมื่อสั่ง --domain (RAG) และ --allow-web (ดึงหน้าเว็บ)
DOMAIN_TOOL = _tool(
    "search_domain",
    "Search the loaded domain knowledge pack (retrieval-augmented generation). "
    "Use this first for any question about the agent's specialist subject, "
    "and answer only from what it returns.",
    {"query": {"type": "string"}},
)
WEB_TOOL = _tool(
    "fetch_url",
    "Fetch one web page from the allowlisted domains and return its readable text. "
    "Use only when the knowledge pack does not have the answer.",
    {"url": {"type": "string", "description": "Full http(s) URL"}},
)


def tool_specs(domain: str | None = None, allow_web: bool = False) -> list[dict]:
    """รายการเครื่องมือที่ส่งให้โมเดล — เพิ่มตามความสามารถที่เปิดใช้จริงเท่านั้น"""
    specs = list(TOOL_SPECS)
    if domain:
        specs.append(DOMAIN_TOOL)
    if allow_web:
        specs.append(WEB_TOOL)
    return specs

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}


def calculate(expression: str) -> float:
    """คำนวณแบบปลอดภัย: ยอมรับเฉพาะตัวเลขและเครื่องหมายคณิตศาสตร์ ไม่ใช้ eval()"""

    def ev(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("exponent too large")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError(f"unsupported expression element: {type(node).__name__}")

    return ev(ast.parse(expression.replace(",", ""), mode="eval").body)


def run_python(code: str, timeout: int = 10) -> str:
    """รันใน process แยก (isolated mode) พร้อม timeout — ไม่ใช่ sandbox เต็มรูปแบบ จึงต้องให้ผู้ใช้อนุมัติก่อน"""
    proc = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True, text=True, timeout=timeout, cwd=tempfile.gettempdir(),
    )
    output = f"exit code {proc.returncode}\nstdout:\n{proc.stdout}"
    if proc.stderr:
        output += f"\nstderr:\n{proc.stderr}"
    return output[:4000]


class Calendar:
    def __init__(self, path: Path):
        self.path = path
        self.events = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []

    def events_on(self, day: str):
        date.fromisoformat(day)
        events = sorted((e for e in self.events if e["date"] == day), key=lambda e: e["time"])
        return events or f"No events on {day}."

    def add(self, day: str, time: str, title: str) -> dict:
        date.fromisoformat(day)
        datetime.strptime(time, "%H:%M")
        event = {"date": day, "time": time, "title": title}
        self.events.append(event)
        self.path.write_text(json.dumps(self.events, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"added": event}


class Toolbox:
    def __init__(self, kb, ltm, calendar: Calendar, approve_code, allow_web: bool = False):
        self.approve_code = approve_code
        self.handlers = {
            "calendar_list": lambda a: calendar.events_on(a["date"]),
            "calendar_add": lambda a: calendar.add(a["date"], a["time"], a["title"]),
            "calculator": lambda a: calculate(a["expression"]),
            "code_interpreter": lambda a: self._run_code(a["code"]),
            "search_knowledge": lambda a: kb.search(a["query"]),
            "top_prospects": lambda a: kb.top_prospects(a["limit"], date.fromisoformat(a["as_of"])),
            "remember": lambda a: ltm.add(a["text"], a["tags"]),
            "recall": lambda a: ltm.search(a["query"]) or "No matching memories.",
            "search_domain": lambda a: self._search_domain(kb, a["query"]),
        }
        self.sources: list[str] = []    # หัวข้อในฐานความรู้ที่ค้นเจอในคำถามล่าสุด (แสดงเป็น "ที่มา")
        if allow_web:
            from web import fetch_url
            self.handlers["fetch_url"] = lambda a: fetch_url(a["url"])

    def _search_domain(self, kb, query: str):
        from quick_answers import expand_query
        hits = kb.search_domain(expand_query(query))
        if isinstance(hits, list):
            for h in hits[:3]:
                if h["source"] not in self.sources:
                    self.sources.append(h["source"])
        return hits

    def _run_code(self, code: str) -> str:
        if not self.approve_code(code):
            return "The user declined to run this code."
        return run_python(code)

    def execute(self, call: ToolCall) -> ToolResult:
        """รันเครื่องมือ 1 ครั้ง ข้อผิดพลาดส่งกลับเป็นผลลัพธ์ is_error=True ให้โมเดลปรับแผนเอง"""
        if call.error:
            return ToolResult(call.id, call.name, f"Error: {call.error}", is_error=True)
        handler = self.handlers.get(call.name)
        if handler is None:
            return ToolResult(call.id, call.name, f"Error: unknown tool {call.name}", is_error=True)
        try:
            result = handler(call.args)
        except Exception as e:  # รายงานกลับให้โมเดล ไม่ให้ agent ล่มทั้งตัว
            return ToolResult(call.id, call.name, f"Error: {e}", is_error=True)
        content = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
        return ToolResult(call.id, call.name, content)
