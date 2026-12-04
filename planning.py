"""Planning — Subgoal decomposition, Reflection และ Self-Critics (ใช้ได้กับทุก provider)"""
import json

from providers.base import check_schema

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string"},
        "key_information": {"type": "array", "items": {"type": "string"}},
        "category": {"type": "string", "enum": ["sales", "scheduling", "calculation", "coding", "knowledge", "general"]},
        "subgoals": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["intent", "key_information", "category", "subgoals"],
    "additionalProperties": False,
}

CRITIC_SCHEMA = {
    "type": "object",
    "properties": {
        "approved": {"type": "boolean"},
        "issues": {"type": "array", "items": {"type": "string"}},
        "lesson": {"type": "string"},
    },
    "required": ["approved", "issues", "lesson"],
    "additionalProperties": False,
}

PLANNER_SYSTEM = """You are the planning module of an AI agent.
Read the user's request (text, images, audio transcripts, sensor readings) together with the recalled context.
1. Perception: state the user's intent and extract the key information.
2. Organizing: classify the request into one category.
3. Planning: break the goal into 1-6 ordered subgoals that an executor can carry out with its tools:
   calendar, calculator, Python code interpreter, knowledge-base search, sales prospect ranking,
   long-term memory, and (when enabled) web search.
Write in the same language as the user."""

CRITIC_SYSTEM = """You are the reflection and self-critique module of an AI agent.
Check the draft answer against the user's request, the plan, and the tool results it was based on.
Approve it only if it covers every subgoal, agrees with the tool results, and states no unsupported facts.
Otherwise list concrete, fixable issues.
Also write one short lesson that would help with similar tasks in the future, or an empty string if there is none."""


def make_plan(provider, parts: list[dict], context: str) -> dict:
    plan = provider.structured(PLANNER_SYSTEM, [{"type": "text", "text": context}, *parts], PLAN_SCHEMA)
    check_schema(plan, PLAN_SCHEMA)
    return plan


def critique(provider, question: str, plan: dict, draft: str, tool_log: list[str]) -> dict:
    evidence = "\n".join(tool_log[-12:]) or "(no tool calls)"
    prompt = (
        f"<request>\n{question}\n</request>\n"
        f"<plan>\n{json.dumps(plan, ensure_ascii=False, indent=2)}\n</plan>\n"
        f"<tool_results>\n{evidence}\n</tool_results>\n"
        f"<draft_answer>\n{draft}\n</draft_answer>"
    )
    review = provider.structured(CRITIC_SYSTEM, [{"type": "text", "text": prompt}], CRITIC_SCHEMA)
    check_schema(review, CRITIC_SCHEMA)
    return review


def format_plan(plan: dict) -> str:
    lines = [f"Intent: {plan['intent']}", f"Category: {plan['category']}", "Key information:"]
    lines += [f"- {item}" for item in plan["key_information"]]
    lines.append("Subgoals:")
    lines += [f"{i}. {goal}" for i, goal in enumerate(plan["subgoals"], start=1)]
    return "\n".join(lines)


# ------------------------------------------------------------------ โหมดประหยัด (lean)
# วางแผนและตรวจทานด้วยกฎในเครื่อง ไม่เรียกโมเดล — ใช้กับคำถามโดเมนที่ค้นข้อมูลไว้ล่วงหน้าแล้ว
# ยังเป็นขั้น Planning / Reflection ตามภาพในวิชา แต่ "สมอง" ของสองขั้นนี้เป็นกฎ (classical AI) แทน LLM
import re  # noqa: E402

_NUM = re.compile(r"\d+(?:[.,]\d+)*")
_LIST_MARK = re.compile(r"^\s*\d+[.)]\s", re.M)       # "1. " / "2) " เลขลำดับข้อ ไม่ใช่ข้อมูล
_THAI = re.compile(r"[\u0E00-\u0E7F]")


def local_plan(question: str, sources: list[str], language: str | None = None) -> dict:
    heads = [s.split("§ ", 1)[-1] for s in sources]
    plan = {
        "intent": " ".join(question.split())[:160],
        "key_information": heads[:4] or ["(ค้นล่วงหน้าแล้วไม่พบหัวข้อที่ตรง)"],
        "category": "knowledge",
        "subgoals": [
            "อ่านข้อความจากฐานความรู้ที่ค้นไว้ล่วงหน้า (" + (", ".join(heads[:3]) or "ไม่มี") + ")",
            "ถ้ายังไม่พอ ค้นเพิ่มด้วย search_domain ไม่งั้นบอกว่าไม่รู้",
            f"เรียบเรียงคำตอบเป็น{language or 'ภาษาเดียวกับผู้ใช้'} ตัวเลขต้องตรงกับข้อความที่ค้นได้",
        ],
    }
    check_schema(plan, PLAN_SCHEMA)
    return plan


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM.findall(_LIST_MARK.sub("", text))}


def local_check(question: str, answer: str, evidence: str, language: str | None = None) -> dict:
    """ตรวจทานในเครื่อง: คำตอบไม่ว่าง · ตัวเลขทุกตัวต้องมีในข้อความที่ค้นได้ (กันมั่วตัวเลข)
    · ตอบภาษาอื่นแต่มีภาษาไทยปน (บั๊กที่เคยเจอ)"""
    issues = []
    if not answer.strip():
        issues.append("The answer is empty.")
    allowed = _numbers(evidence) | _numbers(question) | {str(i) for i in range(11)}
    extra = sorted(_numbers(answer) - allowed, key=lambda x: (len(x), x))
    if extra:
        issues.append("These numbers are not in the retrieved knowledge text: " + ", ".join(extra[:8])
                      + ". Use only numbers that appear in the knowledge text, or remove them.")
    if language and not language.lower().startswith("thai") and _THAI.search(answer):
        issues.append(f"The answer contains Thai text; write it entirely in {language}.")
    review = {"approved": not issues, "issues": issues, "lesson": ""}
    check_schema(review, CRITIC_SCHEMA)
    return review
