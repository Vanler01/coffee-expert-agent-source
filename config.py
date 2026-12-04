"""ค่าตั้งค่ากลางของ agent"""
import os
import sys
from pathlib import Path

_BASE = Path(__file__).resolve().parent

# เวลาถูกแพ็กเป็น .app / .exe ด้วย PyInstaller ไฟล์จะถูกแยกเป็นสองกลุ่ม
#   RESOURCE_DIR = ที่อยู่ของไฟล์ที่อ่านอย่างเดียว (ui/, data/) ซึ่งฝังอยู่ในตัวโปรแกรม
#   USER_DIR     = ที่อยู่ของไฟล์ที่ต้องเขียนได้ (.env, logs/, ความจำระยะยาว)
#                  ต้องอยู่นอกตัวโปรแกรม เพราะข้างในเป็น read-only
FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", _BASE))
    if sys.platform == "darwin":
        USER_DIR = Path.home() / "Library" / "Application Support" / "CoffeeExpertAgent"
    elif sys.platform.startswith("win"):
        USER_DIR = Path(os.environ.get("APPDATA", Path.home())) / "CoffeeExpertAgent"
    else:
        USER_DIR = Path.home() / ".coffee_expert_agent"
    USER_DIR.mkdir(parents=True, exist_ok=True)
else:
    RESOURCE_DIR = USER_DIR = _BASE

# เปลี่ยนที่เก็บไฟล์ที่เขียนได้ (.env, logs, ความจำระยะยาว) ไปที่อื่นได้
# ใช้ตอนทดสอบเพื่อไม่ให้ไปเขียนทับ .env ตัวจริง และใช้แยกโปรไฟล์ผู้ใช้ได้ด้วย
if os.environ.get("COFFEE_AGENT_HOME"):
    USER_DIR = Path(os.environ["COFFEE_AGENT_HOME"]).expanduser().resolve()
    USER_DIR.mkdir(parents=True, exist_ok=True)


def _load_dotenv(path: Path | None = None) -> None:
    """อ่านไฟล์ .env ให้อัตโนมัติตอนสตาร์ต จะได้ไม่ต้องสั่ง source เองทุกครั้ง

    ตัวแปรที่ตั้งไว้ใน shell อยู่แล้วมีสิทธิ์เหนือกว่าไฟล์ .env เสมอ
    รองรับรูปแบบง่าย ๆ คือ KEY=VALUE บรรทัดละคู่ ข้ามบรรทัดว่างและบรรทัดที่ขึ้นต้นด้วย #
    """
    path = path or (USER_DIR / ".env")
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return                                   # ไม่มีไฟล์ .env ก็ไม่เป็นไร
    for line in lines:
        line = line.strip().removeprefix("export ").strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


# ลำดับความสำคัญของคีย์: ตัวแปรใน shell > .env ที่ผู้ใช้ตั้งเอง > คีย์ที่แถมมากับโปรแกรม
# (ตัวที่อ่านก่อนชนะ เพราะ _load_dotenv ไม่ทับค่าที่มีอยู่แล้ว)
_load_dotenv(USER_DIR / ".env")
_load_dotenv(RESOURCE_DIR / "bundled.env")

# ค่ายโมเดลที่ใช้: anthropic (Claude), gemini, ollama — เปลี่ยนได้ด้วย --provider หรือ AGENT_PROVIDER
PROVIDER = os.environ.get("AGENT_PROVIDER", "anthropic")
DEFAULT_MODELS = {
    "anthropic": os.environ.get("ANTHROPIC_MODEL", "claude-opus-5"),
    # ทดสอบจริงเมื่อ 17 ก.ย. 2569 ด้วย free tier:
    #   gemini-3.6-flash      ใช้ได้ดี  <- ค่าเริ่มต้น
    #   gemini-3.5-flash-lite ใช้ได้ดี เร็วกว่า โควตาเยอะกว่า เหมาะเวลาติด rate limit
    #   gemini-3.8-flash      ตอบ 503 "high demand" บ่อย
    #   gemini-2.5-flash      ถูกปิดสำหรับผู้ใช้ใหม่แล้ว (404)
    # เปลี่ยนได้ด้วย --model หรือ export GEMINI_MODEL=...
    "gemini": os.environ.get("GEMINI_MODEL", "gemini-3.6-flash"),
    "ollama": os.environ.get("OLLAMA_MODEL", "gpt-oss:20b"),
}
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1/")

MAX_TOOL_TURNS = 12     # กันลูปไม่รู้จบในขั้น Action
MAX_REVISIONS = 1       # จำนวนรอบที่ให้แก้คำตอบหลัง Self-critique
SHORT_TERM_TURNS = 10   # ความจำระยะสั้นเก็บบทสนทนาล่าสุดกี่รอบ

# เฉพาะ Claude
MAX_TOKENS = 16000
# Server-side refusal fallback: ถ้าโมเดลปฏิเสธคำขอ API จะส่งต่อให้โมเดลสำรองที่เหมาะสมให้เอง
BETAS = ["server-side-fallback-2026-07-01"]
FALLBACKS = "default"

BASE_DIR = _BASE
DATA_DIR = RESOURCE_DIR / "data"      # อ่านอย่างเดียว (knowledge pack, csv, calendar)
# เวอร์ชันของโปรแกรม — แสดงในหน้าตั้งค่า และ release.py ใช้ตั้งชื่อโฟลเดอร์เก็บเวอร์ชัน
# ออกเวอร์ชันใหม่: แก้เลขนี้ → build → python release.py "สรุปสั้น ๆ ว่าเปลี่ยนอะไร"
VERSION = "v11.0"
VERSION_DATE = "3 ธ.ค. 2569"

# รูปเมล็ด/เมนู (Wikimedia Commons) เก็บที่ Cloudflare Worker ไม่ใส่ในแอป — แอปเก็บแค่รายการรูปใน data/images_*.json
IMAGE_BASE = os.environ.get("CEA_IMAGE_BASE", "https://your-worker.invalid/")   # ลิงก์ Worker ที่เก็บรูป (ดู README) · ไม่ตั้ง = รูปโหลดไม่ได้ → ซ่อนเอง

UI_DIR = RESOURCE_DIR / "ui"
ENV_FILE = USER_DIR / ".env"
LOG_DIR = USER_DIR / "logs"           # ต้องเขียนได้
MEMORY_FILE = USER_DIR / "long_term_memory.json"
