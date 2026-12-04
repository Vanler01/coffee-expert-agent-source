"""Adapter สำหรับ API ที่ใช้รูปแบบ OpenAI Chat Completions — ใช้กับ Gemini และ Ollama

- Gemini:  https://generativelanguage.googleapis.com/v1beta/openai/  (ต้องมี GEMINI_API_KEY)
- Ollama:  http://localhost:11434/v1/  (รันโมเดลบนเครื่อง ไม่ต้องใช้ key)
"""
import json
import os
from contextlib import contextmanager

import openai

from config import GEMINI_BASE_URL, OLLAMA_BASE_URL
from providers.base import (
    AgentRefusal, ProviderAuthError, ProviderConnectionError, ProviderError, ProviderOverloaded,
    ProviderRateLimit,
    Reply, ToolCall, ToolResult,
)


def _without_additional_properties(schema):
    """ตัด additionalProperties ออกจาก schema ของเครื่องมือ — บางค่ายรองรับ JSON Schema ไม่ครบ"""
    if isinstance(schema, dict):
        return {k: _without_additional_properties(v) for k, v in schema.items() if k != "additionalProperties"}
    if isinstance(schema, list):
        return [_without_additional_properties(v) for v in schema]
    return schema


def _content(parts: list[dict]):
    if len(parts) == 1 and parts[0]["type"] == "text":
        return parts[0]["text"]
    content = []
    for part in parts:
        if part["type"] == "image":   # ทั้ง Gemini และ Ollama รับภาพเป็น base64 data URL
            content.append({"type": "image_url", "image_url": {"url": f"data:{part['media_type']};base64,{part['data']}"}})
        else:
            content.append({"type": "text", "text": part["text"]})
    return content


def _parse_json(text: str | None):
    text = (text or "").strip()
    if text.startswith("```"):   # บางโมเดลห่อ JSON ด้วย code fence
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return json.loads(text)


class OpenAICompatProvider:
    supports_web_search = False

    def __init__(self, name: str, label: str, model: str, client, *, json_mode: str, connect_hint: str = ""):
        self.name = name
        self.label = label
        self.model = model
        self.client = client
        self.json_mode = json_mode          # "json_schema" (บังคับ schema) หรือ "json_object" (JSON mode)
        self.connect_hint = connect_hint
        self.input_tokens = 0
        self.output_tokens = 0
        self.requests = 0               # นับจำนวนครั้งที่ยิง API จริง ใช้คำนวณโควตาที่เหลือ

    def _rate_limit(self, error) -> ProviderRateLimit:
        """แกะรายละเอียดโควตาที่ Gemini แนบมากับ error 429

        ตัวอย่างที่ได้จริง: quotaValue=20, quotaId=GenerateRequestsPerDayPerProjectPerModel-FreeTier,
        retryDelay=46s → เอาไปบอกผู้ใช้ได้ว่าเหลือกี่ครั้งและต้องรออีกนานแค่ไหน
        """
        retry_seconds = quota_value = None
        quota_id = ""
        body = getattr(error, "body", None)
        if isinstance(body, list) and body:
            body = body[0]
        details = (body or {}).get("error", {}).get("details", []) if isinstance(body, dict) else []
        for detail in details:
            kind = detail.get("@type", "")
            if kind.endswith("RetryInfo"):
                raw = str(detail.get("retryDelay", "")).rstrip("s")
                try:
                    retry_seconds = float(raw)
                except ValueError:
                    pass
            elif kind.endswith("QuotaFailure"):
                for violation in detail.get("violations", []):
                    quota_id = violation.get("quotaId", quota_id)
                    try:
                        quota_value = int(violation.get("quotaValue"))
                    except (TypeError, ValueError):
                        pass
        return ProviderRateLimit(
            f"{self.label}: รุ่น {self.model} ใช้ครบโควตาฟรีแล้ว",
            retry_seconds=retry_seconds, quota_value=quota_value,
            quota_id=quota_id, model=self.model,
        )

    @contextmanager
    def _translate_errors(self):
        try:
            yield
        except openai.AuthenticationError as e:
            raise ProviderAuthError(f"{self.label}: API key ไม่ถูกต้อง") from e
        except openai.RateLimitError as e:
            raise self._rate_limit(e) from e
        except openai.APIStatusError as e:
            # Gemini ตอบคีย์ผิดมาเป็น 400 INVALID_ARGUMENT ไม่ใช่ 401 จึงต้องดูข้อความด้วย
            if e.status_code == 400 and "api key" in str(e.message).lower():
                raise ProviderAuthError(
                    f"{self.label}: API key ไม่ถูกต้อง — ตรวจว่าก๊อปคีย์มาครบจาก Google AI Studio") from e
            if e.status_code in (503, 529):
                raise ProviderOverloaded(
                    f"{self.label}: รุ่น {self.model} มีคนใช้เยอะจนรับไม่ไหวชั่วคราว") from e
            raise ProviderError(f"{self.label} API error {e.status_code}: {e.message}") from e
        except openai.APIConnectionError as e:
            raise ProviderConnectionError(f"เชื่อมต่อ {self.label} ไม่ได้ {self.connect_hint}".strip()) from e

    def create(self, **kwargs):
        self.requests += 1
        with self._translate_errors():
            response = self.client.chat.completions.create(model=self.model, **kwargs)
        usage = getattr(response, "usage", None)
        if usage is not None:
            self.input_tokens += usage.prompt_tokens or 0
            self.output_tokens += usage.completion_tokens or 0
        choice = response.choices[0]
        if choice.finish_reason == "content_filter" or getattr(choice.message, "refusal", None):
            raise AgentRefusal(getattr(choice.message, "refusal", None) or "response blocked by content filter")
        if choice.finish_reason == "length":
            raise ProviderError("response was cut off (finish_reason=length)")
        return choice.message

    def structured(self, system: str, parts: list[dict], schema: dict) -> dict:
        if self.json_mode == "json_schema":
            response_format = {"type": "json_schema", "json_schema": {"name": "result", "schema": schema, "strict": True}}
        else:
            response_format = {"type": "json_object"}
            system += "\n\nRespond with one JSON object that follows this JSON Schema exactly:\n" + json.dumps(schema)
        message = self.create(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": _content(parts)}],
            response_format=response_format,
        )
        return _parse_json(message.content)

    def conversation(self, system: str, tools: list[dict], web_search: bool = False) -> "_Conversation":
        specs = [{"type": "function", "function": {
            "name": t["name"], "description": t["description"],
            "parameters": _without_additional_properties(t["parameters"]),
        }} for t in tools]
        return _Conversation(self, system, specs)


class _Conversation:
    def __init__(self, provider: OpenAICompatProvider, system: str, tools: list[dict]):
        self.provider = provider
        self.tools = tools
        self.messages: list[dict] = [{"role": "system", "content": system}]

    def add_user(self, parts: list[dict]) -> None:
        self.messages.append({"role": "user", "content": _content(parts)})

    def add_assistant_text(self, text: str) -> None:
        self.messages.append({"role": "assistant", "content": text})

    def add_tool_results(self, results: list[ToolResult]) -> None:
        for r in results:
            self.messages.append({"role": "tool", "tool_call_id": r.call_id, "content": r.content})

    def send(self) -> Reply:
        # ไม่ส่ง tool_choice เพราะ Ollama ไม่รองรับ (ค่าเริ่มต้นคือ auto อยู่แล้ว)
        message = self.provider.create(messages=self.messages, tools=self.tools)
        extra = message.model_extra or {}

        replay = {"role": "assistant", "content": message.content or ""}
        if message.tool_calls:
            # เก็บทุก field ของ tool call ไว้ (เช่น extra_content ที่ Gemini ใช้ส่ง thought signature)
            replay["tool_calls"] = [tc.model_dump(exclude_none=True) for tc in message.tool_calls]
        if "extra_content" in extra:
            replay["extra_content"] = extra["extra_content"]
        self.messages.append(replay)

        calls = []
        for tc in message.tool_calls or []:
            try:
                args, error = json.loads(tc.function.arguments or "{}"), None
            except json.JSONDecodeError:
                args, error = {}, f"INVALID_JSON: {tc.function.arguments}"
            if not isinstance(args, dict):
                args, error = {}, "tool arguments must be a JSON object"
            calls.append(ToolCall(tc.id, tc.function.name, args, error))

        reasoning = extra.get("reasoning") or extra.get("reasoning_content")
        return Reply(text=message.content or "", tool_calls=calls, thinking=[reasoning] if reasoning else [])


def gemini(model: str) -> OpenAICompatProvider:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ProviderAuthError("ไม่พบ GEMINI_API_KEY — สร้าง key ที่ Google AI Studio แล้ว export GEMINI_API_KEY=...")
    client = openai.OpenAI(api_key=key, base_url=GEMINI_BASE_URL)
    return OpenAICompatProvider("gemini", "Gemini", model, client, json_mode="json_schema")


def ollama(model: str) -> OpenAICompatProvider:
    # Ollama บนเครื่องไม่ตรวจ key แต่ SDK ต้องมีค่า — ถ้าใช้ Ollama cloud ให้ตั้ง OLLAMA_API_KEY
    client = openai.OpenAI(api_key=os.environ.get("OLLAMA_API_KEY", "ollama"), base_url=OLLAMA_BASE_URL)
    return OpenAICompatProvider(
        "ollama", "Ollama", model, client, json_mode="json_object",
        connect_hint=f"— เปิด `ollama serve` และ `ollama pull {model}` แล้วหรือยัง",
    )
