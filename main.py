"""CLI ของ AI Agent

  python main.py "What are the top sales prospects for today?"
  python main.py "อธิบายภาพนี้" --image ../AI-agent_architecture.jpg
  python main.py --provider gemini "..."          # หรือ --provider ollama
  python main.py                                  # โหมดแชต
"""
import argparse
from pathlib import Path

from agent import Agent
from config import PROVIDER
from perception import Percept
from providers import PROVIDERS, get_provider
from providers.base import AgentRefusal, ProviderAuthError, ProviderConnectionError, ProviderError, ProviderRateLimit


def ask_approval(code: str) -> bool:
    print("\n--- Code Interpreter ขอรันโค้ดนี้ ---\n" + code + "\n------------------------------------")
    return input("อนุญาตให้รันไหม? [y/N] ").strip().lower() == "y"


def ask(agent: Agent, percept: Percept) -> bool:
    """คืนค่า False เมื่อควรหยุดโปรแกรม (เช่น API key ไม่ถูกต้อง)"""
    try:
        answer = agent.run(percept)
    except ProviderAuthError as e:
        print(e)
        return False
    except (ProviderRateLimit, ProviderConnectionError) as e:
        print(e)
        return True
    except AgentRefusal as e:
        print(f"โมเดลปฏิเสธคำขอนี้: {e}")
        return True
    except ProviderError as e:
        print(e)
        return True
    except (ValueError, OSError, RuntimeError) as e:
        print(f"เกิดข้อผิดพลาด: {e}")
        return True
    print(f"\nAgent> {answer}")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Agent: Perception → Cognition → Action")
    parser.add_argument("question", nargs="?", help="คำถามหรือเป้าหมาย (ไม่ใส่ = เข้าโหมดแชต)")
    parser.add_argument("--provider", choices=PROVIDERS, default=PROVIDER, help="ค่ายโมเดล (ค่าเริ่มต้น anthropic)")
    parser.add_argument("--model", help="ชื่อโมเดล (ค่าเริ่มต้นตาม provider ดูใน config.py)")
    parser.add_argument("--image", action="append", default=[], type=Path, help="ภาพ (png/jpg/gif/webp)")
    parser.add_argument("--audio", action="append", default=[], type=Path, help="transcript เสียง (.txt)")
    parser.add_argument("--sensor", action="append", default=[], type=Path, help="ค่าจากเซนเซอร์ (.json)")
    parser.add_argument("--web", action="store_true", help="เปิด web search ฝั่งเซิร์ฟเวอร์ (เฉพาะ anthropic)")
    parser.add_argument("--domain", help="เปิด knowledge pack เฉพาะทาง เช่น --domain coffee (ดูโฟลเดอร์ data/)")
    parser.add_argument("--embed", action="store_true",
                        help="ใช้ embedding ของ Gemini ค้นฐานความรู้แทน BM25 (ต้องมี GEMINI_API_KEY)")
    parser.add_argument("--allow-web", action="store_true",
                        help="เปิดเครื่องมือ fetch_url ให้ดึงหน้าเว็บในรายการที่อนุญาต (ใช้ได้ทุก provider)")
    parser.add_argument("--yes", action="store_true", help="ให้ code interpreter รันโค้ดได้โดยไม่ต้องถาม")
    args = parser.parse_args()

    embedder = None
    if args.embed:
        if not args.domain:
            print("--embed ต้องใช้คู่กับ --domain")
            return
        try:
            from retrieval import gemini_embedder
            embedder = gemini_embedder()
        except (ImportError, RuntimeError) as e:
            print(f"เปิด embedding ไม่ได้ ({e}) — จะใช้ BM25 แทน")

    try:
        provider = get_provider(args.provider, args.model)
        agent = Agent(provider, approve_code=(lambda code: True) if args.yes else ask_approval,
                      web_search=args.web, domain=args.domain, embedder=embedder,
                      allow_web=args.allow_web)
    except ModuleNotFoundError as e:
        print(f"ยังไม่ได้ติดตั้ง package '{e.name}' — รัน pip install -r requirements.txt")
        return
    except (ProviderError, ValueError) as e:
        print(e)
        return
    except OSError as e:
        print(f"อ่านไฟล์ข้อมูลไม่ได้ — ตรวจว่าโฟลเดอร์ data/ อยู่ครบ ({e})")
        return
    print(f"ใช้ {provider.name}: {provider.model}")
    if agent.kb.retriever:
        n = len(agent.kb.retriever.chunks)
        print(f"knowledge pack '{args.domain}': {n} ก้อนความรู้ · ค้นด้วย {agent.kb.retriever.mode}")
    for problem in agent.kb.problems:
        print(f"  [ข้อมูล] {problem}")

    if args.question:
        ask(agent, Percept(args.question, args.image, args.audio, args.sensor))
        return

    print("โหมดแชต — /memory ดูความจำระยะยาว, /feedback <ข้อความ> สอน agent, /exit ออก")
    first = True
    while True:
        try:
            line = input("\nคุณ> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        if line == "/exit":
            break
        if line == "/memory":
            for item in agent.ltm.items:
                print(f"- [{', '.join(item['tags'])}] {item['text']}")
            continue
        if line.startswith("/feedback "):
            agent.ltm.add(line.removeprefix("/feedback ").strip(), ["lesson", "feedback"])
            print("บันทึกเป็นบทเรียนแล้ว")
            continue
        # ไฟล์ที่ส่งมาทาง --image/--audio/--sensor ใช้กับคำถามแรกของโหมดแชต
        percept = Percept(line, args.image, args.audio, args.sensor) if first else Percept(line)
        first = False
        if not ask(agent, percept):
            break


if __name__ == "__main__":
    main()
