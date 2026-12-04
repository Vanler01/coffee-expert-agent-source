"""AI Agent — Perception → Organizing → Decision-making → Action → Output (+ Reflection)

คุยกับโมเดลผ่าน provider (Claude / Gemini / Ollama) จึงเปลี่ยนค่ายได้โดยไม่ต้องแก้ไฟล์นี้
"""
import json
from datetime import date
from pathlib import Path

import planning
import verdict as verdict_mod
from config import DATA_DIR, LOG_DIR, MAX_REVISIONS, MAX_TOOL_TURNS, MEMORY_FILE, SHORT_TERM_TURNS
from knowledge_base import KnowledgeBase
from memory import LongTermMemory, ShortTermMemory
from monitor import Tracer
from perception import Percept, fuse
from providers.base import ToolCall
from tools import Calendar, Toolbox, tool_specs

EXECUTOR_SYSTEM = """You are an AI agent that completes the user's goal by following the given plan and using tools.
- Work through the subgoals in order. Call tools for facts, schedules, calculations and data instead of guessing.
- When the user shares a durable fact or preference, save it with the remember tool.
- If a tool fails or returns nothing useful, adapt the plan or say what is missing.
- Give the final answer in the user's language, concise and grounded in the tool results."""


# คะแนน BM25 สูงสุดของการค้นล่วงหน้าที่ต่ำกว่านี้ถือว่า "ตรงน้อย" (วัด 2 ต.ค. 2569: ตรง 20–60, ไม่ตรง 3–6)
WEAK_MATCH = 12
COS_STRONG = 0.75   # cosine ของ hybrid ที่ถือว่า "ตรงความหมาย" (วัดจาก bench.py --retrieval hybrid)


def _text(text: str) -> dict:
    return {"type": "text", "text": text}


def _one_line(text: str, limit: int = 300) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "…"


class Agent:
    def __init__(self, provider, *, approve_code=lambda code: False, web_search: bool = False,
                 tracer: Tracer | None = None, data_dir: Path = DATA_DIR, memory_file: Path = MEMORY_FILE,
                 today: date | None = None, domain: str | None = None, embedder=None,
                 allow_web: bool = False, answer_language: str | None = None, lean: bool = False,
                 query_embedder=None):
        if web_search and not provider.supports_web_search:
            raise ValueError(f"web search ใช้ได้เฉพาะ provider anthropic (ตอนนี้ใช้ {provider.name})")
        self.provider = provider
        self.web_search = web_search
        self.domain = domain
        # lean = โหมดประหยัด: ค้นข้อมูลล่วงหน้า + วางแผน/ตรวจทานในเครื่อง → เรียกโมเดลราว 1 ครั้งต่อคำถาม
        # (ปกติ 4–5 ครั้ง: วางแผน → เรียกเครื่องมือ → ตอบ → ตรวจทาน) ใช้เฉพาะเมื่อมี knowledge pack
        self.lean = lean
        self.answer_language = answer_language
        self.today = today or date.today()
        self.stm = ShortTermMemory(SHORT_TERM_TURNS)
        self.ltm = LongTermMemory(memory_file)
        self.kb = KnowledgeBase(data_dir, domain=domain, embedder=embedder, query_embedder=query_embedder)
        self.toolbox = Toolbox(self.kb, self.ltm, Calendar(data_dir / "calendar.json"), approve_code,
                               allow_web=allow_web)
        self.tools = tool_specs(domain if self.kb.retriever else None, allow_web)
        self.tracer = tracer or Tracer(LOG_DIR)

    def run(self, percept: Percept, verdict: dict | None = None) -> str:
        """verdict = จังหวะแรกจาก verdict.decide() (v8) — คำถามปลายปิดจะถูกขอให้ขึ้นต้นด้วย "VERDICT: ..."
        และถ้าคำตอบแรกถูกล็อกไว้ AI ต้องอธิบายตามนั้น (ขั้น 5 ตรวจย้อนอยู่ใน Reflection ด้านล่าง)"""
        t = self.tracer
        self.last_consistency = None

        self.toolbox.sources = []

        # STEP 01 Perception: รวมข้อมูลหลาย modality
        parts = fuse(percept)
        t.event("perception", f"input: {', '.join(percept.modalities())}")

        # STEP 02 Organizing & context understanding: ดึง Memory + Knowledge base ที่เกี่ยวข้อง
        context = self._organize(percept.text)
        lean = self.lean and self.kb.retriever is not None
        evidence = ""
        if lean:
            # ค้นฐานความรู้ล่วงหน้าเอง (ไม่ต้องรอให้โมเดลสั่ง) แล้วแนบไปกับคำถามเลย ประหยัด 1–3 รอบ
            evidence = self._prefetch(percept.text)
            context += "\n" + evidence
        block = verdict_mod.prompt_block(verdict or {})
        if block:
            context += "\n" + block
            t.event("verdict", ("ล็อกคำตอบแรก: " + verdict_mod.VERDICT_WORD[verdict["stance"]]) if verdict.get("locked")
                    else "คำถามปลายปิด ยังไม่มีคำตอบแรก → ให้ AI ตัดสินจากข้อมูลก่อน")

        # STEP 03 Decision-making: วางแผนแบบ subgoal decomposition
        if lean:
            plan = planning.local_plan(percept.text, self.toolbox.sources, self.answer_language)
            t.event("planning", f"(วางแผนในเครื่อง) {len(plan['subgoals'])} subgoal(s)", plan=plan)
        else:
            plan = planning.make_plan(self.provider, parts, context)
            t.event("planning", f"{plan['intent']} → {len(plan['subgoals'])} subgoal(s)", plan=plan)

        # STEP 04 Action query: เรียกเครื่องมือจนทำตามแผนเสร็จ
        conversation = self.provider.conversation(self._system(), self.tools, self.web_search)
        for user_text, answer in self.stm.turns:   # Short-term memory
            conversation.add_user([_text(user_text)])
            conversation.add_assistant_text(answer)
        conversation.add_user([_text(context), *parts, _text(f"<plan>\n{planning.format_plan(plan)}\n</plan>")])
        tool_log: list[str] = []
        answer = self._act(conversation, tool_log)

        # Reflection + Self-critics: ตรวจคำตอบ ถ้าไม่ผ่านให้แก้ แล้วเก็บบทเรียนไว้ (Learning agent)
        for attempt in range(MAX_REVISIONS + 1):
            if lean:
                review = planning.local_check(percept.text, answer, evidence + "\n".join(tool_log),
                                              self.answer_language)
                t.event("reflection", "(ตรวจในเครื่อง) " + ("approved" if review["approved"]
                                                             else "; ".join(review["issues"])), review=review)
            else:
                review = planning.critique(self.provider, percept.text, plan, answer, tool_log)
                t.event("reflection", "approved" if review["approved"] else "; ".join(review["issues"]), review=review)
            if block:                                # ขั้น 5 ตรวจย้อน: คำอธิบายต้องไปทางเดียวกับคำตอบแรก
                cons = verdict_mod.consistent(verdict, answer)
                self.last_consistency = cons
                t.event("verdict", "ตรวจย้อน: " + ("ตรงกับคำตอบแรก" if cons["ok"] else cons["issue"]))
                if not cons["ok"]:
                    review = {**review, "approved": False, "issues": [*review["issues"], cons["issue"]]}
            if review["lesson"] and not review["approved"]:
                self.ltm.add(review["lesson"], ["lesson"])
            if review["approved"] or attempt == MAX_REVISIONS:
                break
            issues = "\n".join(f"- {issue}" for issue in review["issues"])
            conversation.add_user([_text(f"[Self-critique] Revise your answer to fix these issues:\n{issues}")])
            answer = self._act(conversation, tool_log)

        # STEP 05 Output
        self.stm.add_turn(percept.text, answer)
        p = self.provider
        t.event("output", f"done ({p.name}:{p.model}) — tokens in {p.input_tokens:,} / out {p.output_tokens:,}")
        return answer

    def _system(self) -> str:
        """system prompt — เติมกติกาของ RAG และภาษาที่ต้องตอบเข้าไป"""
        system = EXECUTOR_SYSTEM
        if self.answer_language:
            # บังคับภาษาคำตอบ แต่ยังค้นฐานความรู้ด้วยภาษาต้นฉบับได้ (ฐานความรู้เป็นภาษาไทย)
            system += (f"\n\nAlways write your final answer in {self.answer_language}, "
                       f"regardless of the language the user writes in. "
                       f"The knowledge base is written in Thai — search it in Thai when helpful, "
                       f"then translate the facts into {self.answer_language} for your answer. "
                       f"Write the answer entirely in {self.answer_language}: do not leave Thai text, "
                       f"Thai units or Thai glosses in parentheses anywhere in it. "
                       f"Proper nouns keep their standard international spelling "
                       f"(variety names like Geisha, place names like Boquete, "
                       f"process names like Washed), and numbers use the conventions of "
                       f"{self.answer_language}.")
        if not self.kb.retriever:
            return system
        if self.lean:
            return system + f"""

You are a specialist assistant for the subject: {self.domain}.
- Passages from the knowledge base were retrieved in advance and are given inside <knowledge>.
  Answer from them directly. Call search_domain only if they clearly do not cover the question
  (write that query in Thai — the knowledge base is Thai — with the English term too).
- Ground every fact in the passages. If they do not contain the answer, say you do not know
  rather than guessing, and mention which part was missing.
- Numbers such as altitude, temperature, ratios and roast temperatures must be copied from the
  passages verbatim, never from memory. Be concise."""
        return system + f"""

You are a specialist assistant for the subject: {self.domain}.
- Always call search_domain before answering a question about {self.domain}.
- The knowledge base is written in Thai. Write every search_domain query in Thai,
  even when the user writes in another language — translate the key terms first.
  Include the English/original spelling too when the term is a loanword
  (for example: "คาปูชิโน่ cappuccino", "คั่วกลางค่อนเข้ม medium dark roast").
- If the first search misses, try again with different Thai keywords before giving up.
- Ground every fact in what search_domain returns. If it is not there, say you do not know
  rather than guessing, and mention which part was missing.
- Numbers such as altitude, temperature, ratios and roast temperatures must come from the
  retrieved text verbatim, never from memory."""

    def _prefetch(self, question: str, k: int = 4) -> str:
        """ค้นล่วงหน้าด้วยเครื่องมือเดียวกับที่โมเดลใช้ (ได้ขยายคำค้น + จดที่มาเหมือนกัน)"""
        call = ToolCall("prefetch", "search_domain", {"query": question})
        hits = self.toolbox.execute(call)
        mode = getattr(self.kb.retriever, "last_mode", "bm25")
        self.tracer.event("action", f"search_domain (ค้นล่วงหน้าในเครื่อง · {mode}) → {len(self.toolbox.sources)} หัวข้อ")
        try:
            items = json.loads(hits.content)
        except ValueError:
            items = []
        if not isinstance(items, list) or not items:
            self.tracer.event("action", "ค้นล่วงหน้าไม่เจอ → ให้โมเดลค้นเองเป็นภาษาไทย")
            return ("<knowledge>\n(no matching passage found — call search_domain with Thai keywords "
                    "before answering)\n</knowledge>")
        blocks = [f"[{i}] {h['source']}\n{h['text']}" for i, h in enumerate(items[:k], start=1)]
        strong_vec = max(h.get("cos", 0) for h in items) >= COS_STRONG       # hybrid: ความหมายตรงแม้คำไม่ตรง
        if max(h.get("score", 0) for h in items) < WEAK_MATCH and not strong_vec:
            # คะแนนต่ำ = คำถามภาษาอื่น/คำไม่ตรงฐานความรู้ (วัดจริง: ตรง ≥ 20, ไม่ตรง < 10)
            # ยอมเสียอีก 1 request ให้โมเดลแปลคำค้นเป็นไทยเอง ดีกว่าประหยัดแล้วตอบผิด
            self.tracer.event("action", "ผลค้นล่วงหน้าตรงน้อย → ให้โมเดลค้นเพิ่มเป็นภาษาไทย")
            return ("<knowledge>\n(weak match — these passages may not answer the question. "
                    "Call search_domain with Thai keywords before answering.)\n\n"
                    + "\n\n".join(blocks) + "\n</knowledge>")
        return "<knowledge>\n" + "\n\n".join(blocks) + "\n</knowledge>"

    def _organize(self, question: str) -> str:
        memories = self.ltm.search(question)
        lessons = [m for m in self.ltm.recent(3, tag="lesson") if m not in memories]
        lines = [f"Today is {self.today.isoformat()} ({self.today:%A})."]
        if memories or lessons:
            lines.append("Relevant long-term memory and lessons learned:")
            lines += [f"- {m['text']}" for m in memories + lessons]
        self.tracer.event("organize", f"recalled {len(memories)} memory item(s), {len(lessons)} lesson(s)")
        return "<context>\n" + "\n".join(lines) + "\n</context>"

    def _act(self, conversation, tool_log: list[str]) -> str:
        for _ in range(MAX_TOOL_TURNS):
            reply = conversation.send()
            for thought in reply.thinking:
                self.tracer.event("chain-of-thought", _one_line(thought))
            for action in reply.server_actions:
                self.tracer.event("action", action)
            if not reply.tool_calls:
                return reply.text

            results = []
            for call in reply.tool_calls:
                signature = f"{call.name}({json.dumps(call.args, ensure_ascii=False)})"
                self.tracer.event("action", signature)
                result = self.toolbox.execute(call)
                tool_log.append(f"{signature} -> {result.content[:1500]}")
                results.append(result)
            conversation.add_tool_results(results)
        raise RuntimeError(f"stopped after {MAX_TOOL_TURNS} tool turns without a final answer")
