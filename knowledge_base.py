"""Knowledge Base — ข้อมูลลูกค้าเป้าหมาย (prospects.csv) และคู่มือการขาย (sales_playbook.md)

รวมขั้นที่ 3 ของภาพ 8 Steps (Gather, clean, and prepare data) และ utility function ของ Utility-based agent
"""
import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from memory import similarity
from retrieval import Retriever, load_pack

REQUIRED = ("id", "company", "stage", "deal_value_thb", "win_probability", "next_followup")
OPEN_STAGES = {"qualified", "proposal", "negotiation"}


@dataclass
class Prospect:
    id: str
    company: str
    contact: str
    stage: str
    deal_value_thb: float
    win_probability: float
    last_contact: date | None
    next_followup: date
    notes: str


def _number(raw: str) -> float:
    return float(raw.replace(",", "").replace("฿", "").strip())


def _probability(raw: str) -> float:
    value = float(raw.rstrip("%"))
    return value / 100 if raw.endswith("%") or value > 1 else value


def load_prospects(path: Path) -> tuple[list[Prospect], list[str]]:
    """อ่าน CSV แล้วทำความสะอาด: ตัดช่องว่าง, ปรับรูปแบบตัวเลข/เปอร์เซ็นต์, ตัดแถวซ้ำและแถวที่ข้อมูลไม่ครบ"""
    clean, problems, seen = [], [], set()
    if not path.exists():
        # ไฟล์หายไม่ควรทำให้ทั้งโปรแกรมล้ม — บันทึกเป็นปัญหาแล้วทำงานต่อด้วยข้อมูลว่าง
        return clean, [f"ไม่พบไฟล์ {path.name} — ข้ามการโหลดรายชื่อลูกค้า"]
    with path.open(encoding="utf-8", newline="") as f:
        for line_no, row in enumerate(csv.DictReader(f), start=2):
            row = {key.strip(): (value or "").strip() for key, value in row.items() if key}
            missing = [key for key in REQUIRED if not row.get(key)]
            if missing:
                problems.append(f"line {line_no}: missing {', '.join(missing)}")
                continue
            if row["id"] in seen:
                problems.append(f"line {line_no}: duplicate id {row['id']}")
                continue
            try:
                prospect = Prospect(
                    id=row["id"],
                    company=row["company"],
                    contact=row.get("contact", ""),
                    stage=row["stage"].lower().replace(" ", "_"),
                    deal_value_thb=_number(row["deal_value_thb"]),
                    win_probability=_probability(row["win_probability"]),
                    last_contact=date.fromisoformat(row["last_contact"]) if row.get("last_contact") else None,
                    next_followup=date.fromisoformat(row["next_followup"]),
                    notes=row.get("notes", ""),
                )
            except ValueError as e:
                problems.append(f"line {line_no}: {e}")
                continue
            seen.add(prospect.id)
            clean.append(prospect)
    return clean, problems


def utility(prospect: Prospect, as_of: date) -> dict:
    """utility = มูลค่าคาดหวัง × ความเร่งด่วน × ความสดของการติดต่อ"""
    expected = prospect.deal_value_thb * prospect.win_probability
    days_to_followup = (prospect.next_followup - as_of).days
    urgency = 1.5 if days_to_followup <= 0 else 1.2 if days_to_followup <= 3 else 1.0
    days_since_contact = (as_of - prospect.last_contact).days if prospect.last_contact else None
    freshness = 0.8 if days_since_contact is not None and days_since_contact > 30 else 1.0
    return {
        "expected_value_thb": round(expected),
        "urgency": urgency,
        "freshness": freshness,
        "days_since_contact": days_since_contact,
        "utility_score": round(expected * urgency * freshness),
    }


class KnowledgeBase:
    """ฐานความรู้ของ agent

    - ข้อมูลลูกค้า/คู่มือการขาย: ค้นด้วย trigram similarity (ของเดิม)
    - knowledge pack เฉพาะโดเมน เช่น data/coffee/: ค้นด้วย BM25 หรือ embedding ผ่าน retrieval.py
    """

    def __init__(self, data_dir: Path, domain: str | None = None, embedder=None, query_embedder=None):
        self.prospects, self.problems = load_prospects(data_dir / "prospects.csv")
        playbook = next((p for p in (data_dir / "sales_playbook.md", data_dir / "sales_playbook.txt") if p.exists()), None)
        text = playbook.read_text(encoding="utf-8") if playbook else ""      # .txt = ชุดส่งงาน
        self.playbook = [p.strip() for p in text.split("\n\n") if p.strip()]

        self.domain = domain
        self.retriever = None
        if domain:
            chunks = load_pack(data_dir / domain)
            if not chunks:
                self.problems.append(f"ไม่พบ knowledge pack ของโดเมน '{domain}' ใน {data_dir / domain}")
            else:
                kb_vectors = {}
                if query_embedder is not None:
                    import embeddings
                    kb_vectors = embeddings.load_vectors(data_dir, chunks)
                self.retriever = Retriever(
                    chunks, embedder=embedder, cache_path=data_dir / f"embeddings_{domain}.json",
                    kb_vectors=kb_vectors, query_embedder=query_embedder if kb_vectors else None,
                )
                if self.retriever.note:
                    self.problems.append(self.retriever.note)

    def search_domain(self, query: str, k: int = 5) -> list[dict] | str:
        """ค้น knowledge pack ของโดเมนที่เปิดใช้อยู่"""
        if self.retriever is None:
            return f"ยังไม่ได้เปิดใช้ knowledge pack — สั่งโปรแกรมด้วย --domain <ชื่อโดเมน> ก่อน"
        return self.retriever.search(query, k) or "ไม่พบข้อมูลที่เกี่ยวข้องในฐานความรู้"

    def top_prospects(self, limit: int, as_of: date) -> list[dict]:
        ranked = []
        for p in self.prospects:
            if p.stage not in OPEN_STAGES:
                continue
            ranked.append({
                "id": p.id,
                "company": p.company,
                "contact": p.contact,
                "stage": p.stage,
                "deal_value_thb": p.deal_value_thb,
                "win_probability": p.win_probability,
                "next_followup": p.next_followup.isoformat(),
                "notes": p.notes,
                **utility(p, as_of),
            })
        ranked.sort(key=lambda r: r["utility_score"], reverse=True)
        return ranked[:max(1, min(limit, 20))]

    def search(self, query: str, k: int = 5, threshold: float = 0.15) -> list[dict]:
        docs = [("playbook", text) for text in self.playbook]
        docs += [(f"prospect:{p.id}", f"{p.company} ({p.stage}) — {p.notes}") for p in self.prospects]
        scored = [(similarity(query, text), source, text) for source, text in docs]
        scored = [s for s in scored if s[0] >= threshold]
        scored.sort(key=lambda s: s[0], reverse=True)
        return [{"source": source, "text": text, "score": round(score, 2)} for score, source, text in scored[:k]]
