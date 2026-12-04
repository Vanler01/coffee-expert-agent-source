"""Adapter สำหรับ Claude (Anthropic SDK)"""
import json
from contextlib import contextmanager

import anthropic

from config import BETAS, FALLBACKS, MAX_TOKENS
from providers.base import (
    AgentRefusal, ProviderAuthError, ProviderConnectionError, ProviderError, ProviderOverloaded,
    ProviderRateLimit, Reply, ToolCall, ToolResult,
)

# Search() บนอินเทอร์เน็ต: server tool ที่รันบนเซิร์ฟเวอร์ Anthropic
WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search", "max_uses": 3}
MAX_PAUSE_CONTINUES = 5


@contextmanager
def _translate_errors():
    try:
        yield
    except anthropic.AuthenticationError as e:
        raise ProviderAuthError("Claude API key ไม่ถูกต้อง — ตรวจ ANTHROPIC_API_KEY") from e
    except anthropic.RateLimitError as e:
        raise ProviderRateLimit("Claude API ติด rate limit ลองใหม่ภายหลัง") from e
    except anthropic.APIStatusError as e:
        if e.status_code in (503, 529):
            raise ProviderOverloaded("Claude: เซิร์ฟเวอร์รับงานไม่ไหวชั่วคราว ลองใหม่อีกครั้ง") from e
        raise ProviderError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise ProviderConnectionError("เชื่อมต่อ Claude API ไม่ได้ — ตรวจอินเทอร์เน็ต") from e


def _blocks(parts: list[dict]) -> list[dict]:
    blocks = []
    for part in parts:
        if part["type"] == "image":
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": part["media_type"], "data": part["data"]}})
        else:
            blocks.append({"type": "text", "text": part["text"]})
    return blocks


def _text(response) -> str:
    return "".join(block.text for block in response.content if block.type == "text")


class AnthropicProvider:
    name = "anthropic"
    supports_web_search = True

    def __init__(self, model: str, client=None):
        self.client = client or anthropic.Anthropic()
        # SDK รับ key จาก ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN หรือ profile ของ `ant auth login`
        if client is None and not (self.client.api_key or self.client.auth_token or getattr(self.client, "_token_cache", None)):
            raise ProviderAuthError("ไม่พบ credentials ของ Claude API — ตั้งค่าก่อน เช่น export ANTHROPIC_API_KEY=sk-ant-...")
        self.model = model
        self.input_tokens = 0
        self.output_tokens = 0
        self.requests = 0

    def create(self, **kwargs):
        with _translate_errors():
            response = self.client.beta.messages.create(
                model=self.model, max_tokens=MAX_TOKENS, betas=BETAS, fallbacks=FALLBACKS, **kwargs,
            )
        usage = getattr(response, "usage", None)
        if usage is not None:
            self.input_tokens += usage.input_tokens or 0
            self.output_tokens += usage.output_tokens or 0
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            raise AgentRefusal(getattr(details, "explanation", None) or "request declined")
        if response.stop_reason == "max_tokens":
            raise ProviderError("response was cut off at max_tokens")
        return response

    def structured(self, system: str, parts: list[dict], schema: dict) -> dict:
        response = self.create(
            system=system,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": _blocks(parts)}],
        )
        return json.loads(_text(response))

    def conversation(self, system: str, tools: list[dict], web_search: bool = False) -> "_Conversation":
        specs = [{"name": t["name"], "description": t["description"], "strict": True, "input_schema": t["parameters"]}
                 for t in tools]
        return _Conversation(self, system, specs + ([WEB_SEARCH] if web_search else []))


class _Conversation:
    def __init__(self, provider: AnthropicProvider, system: str, tools: list[dict]):
        self.provider = provider
        self.system = system
        self.tools = tools
        self.messages: list[dict] = []

    def add_user(self, parts: list[dict]) -> None:
        self.messages.append({"role": "user", "content": _blocks(parts)})

    def add_assistant_text(self, text: str) -> None:
        self.messages.append({"role": "assistant", "content": text})

    def add_tool_results(self, results: list[ToolResult]) -> None:
        # ผลของทุกเครื่องมือส่งกลับใน user message เดียว
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r.call_id, "content": r.content, **({"is_error": True} if r.is_error else {})}
            for r in results
        ]})

    def send(self) -> Reply:
        thinking, server_actions = [], []
        for _ in range(MAX_PAUSE_CONTINUES + 1):
            response = self.provider.create(
                system=self.system,
                thinking={"type": "adaptive", "display": "summarized"},   # Chain of Thoughts แบบสรุป
                tools=self.tools,
                messages=self.messages,
            )
            self.messages.append({"role": "assistant", "content": response.content})   # ส่งกลับไม่แก้ไข (รวม thinking blocks)
            for block in response.content:
                if block.type == "thinking" and getattr(block, "thinking", ""):
                    thinking.append(block.thinking)
                elif block.type == "server_tool_use":
                    server_actions.append(f"{block.name} {json.dumps(block.input, ensure_ascii=False)}")
            if response.stop_reason != "pause_turn":   # pause_turn = server tool ยังทำไม่เสร็จ ส่งกลับไปให้ทำต่อ
                break
        else:
            raise ProviderError("server tool was still paused after several continuations")

        calls = []
        if response.stop_reason == "tool_use":
            calls = [ToolCall(b.id, b.name, b.input) for b in response.content if b.type == "tool_use"]
        return Reply(text=_text(response), tool_calls=calls, thinking=thinking, server_actions=server_actions)
