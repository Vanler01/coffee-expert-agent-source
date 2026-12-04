"""เลือก adapter ตามชื่อค่าย — import SDK เฉพาะค่ายที่ใช้ (ใช้ Claude อย่างเดียวก็ไม่ต้องติดตั้ง openai)"""
from config import DEFAULT_MODELS

PROVIDERS = ("anthropic", "gemini", "ollama")


def get_provider(name: str, model: str | None = None):
    model = model or DEFAULT_MODELS[name]
    if name == "anthropic":
        from providers.anthropic_provider import AnthropicProvider
        return AnthropicProvider(model)
    if name == "gemini":
        from providers.openai_compat import gemini
        return gemini(model)
    if name == "ollama":
        from providers.openai_compat import ollama
        return ollama(model)
    raise ValueError(f"unknown provider: {name} (choose from {', '.join(PROVIDERS)})")
