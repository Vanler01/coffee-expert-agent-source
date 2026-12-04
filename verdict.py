"""ตอบ 2 จังหวะ (Verdict-First) — ระบบ 5 ขั้นตามสคริปต์นำเสนอ ★6 (v8 · 11 ต.ค. 2569)

จังหวะแรก = คำตอบสั้นทันที ("แนะนำครับ" / "ไม่แนะนำครับ" หรือ "ขอเช็กข้อมูลก่อน") · จังหวะที่สอง = เหตุผลตามมา

1 คัดกรอง     classify()  ปลายปิด (ไหม / หรือเปล่า / ใช่ไหม / ได้ไหม) vs ปลายเปิด (ควร / แนะนำ / ทำไม / เทียบ)
2 ค้นข้อมูลจริง facts()     อ่านคำตอบจาก "ช่องข้อมูล" ของ data/pairings_*.json เช่น {เมล็ด: Geisha, เมนู: ลาเต้, ผล: ไม่แนะนำ}
                           ไม่ให้ AI หรือเวกเตอร์ตัดสิน — เวกเตอร์/BM25 มีไว้ "หา" หัวข้อเท่านั้น
3 ประตูตรวจ    gate()      มั่นใจพอ (conf ≥ τ) · ข้อมูลชัด · ไม่หมดอายุ · ไม่ขัดกันเอง → ส่งจังหวะแรก
                           ไม่ผ่าน → "ขอเช็กข้อมูลก่อน" แล้วให้ AI ดูข้อมูลก่อนตอบ
4 AI อธิบาย    prompt_block()  ล็อกคำตอบแรกส่งให้ AI เขียนเหตุผลจากข้อมูล (บรรทัดแรกต้องเป็น VERDICT: ...)
5 ตรวจย้อน     split_answer() + consistent()  คำอธิบายสวนคำตอบแรก → ให้เขียนใหม่ 1 รอบ ยังสวน → บอกแก้ตรง ๆ

ความมั่นใจ  conf = w1·s + w2·(s1 − s2) + w3·m + w4·t     (ทุกตัว 0–1 · น้ำหนักรวม = 1 → conf อยู่ใน 0–1)
    s       คะแนนการค้น: จับชื่อเมล็ด/เมนู/ระดับคั่วได้ชัดแค่ไหน (ชื่อเจาะจง 1 · ชื่อกว้างอย่าง "เอธิโอเปีย" 0.6)
    s1 − s2 ระยะห่างระหว่างคำตอบอันดับ 1 กับ 2 (แนะนำ vs ไม่แนะนำ) — ห่างจากเส้นตัดสินแค่ไหน
    m       ตรงช่องข้อมูลเป๊ะไหม (มีคำตอบในช่องข้อมูล = 1 · มีแต่ข้อความในฐานความรู้ = 0)
    t       ความน่าเชื่อถือของแหล่ง (จำนวนลิงก์อ้างอิงของเมล็ด/เมนูนั้น)
    w, τ    หาจากการทดสอบ: python eval_verdict.py --fit → data/verdict_weights.json

ไฟล์นี้มีคู่แฝดใน web/engine.js (E.verdict ...) — แก้ฝั่งไหนต้องรัน check.py ให้ JS = Python
"""
import json
import re
from pathlib import Path

import pairings

# ---------------------------------------------------------------- 1) คัดกรอง
CLOSED = (r"ไหม|มั้ย|มั๊ย|หรือเปล่า|รึเปล่า|หรือป่าว|ป่ะ|หรือไม่|ใช่ป่ะ|ได้ป่าว"
          r"|^\s*(?:is|are|can|could|does|do|did|should|would|will|may|has|have)(?:n['’]t)?\b|^\s*(?:won['’]t|cannot)\b"
          r"|\b(?:right|ok|okay)\s*\?\s*$")
WH = (r"อะไร|ตัวไหน|แบบไหน|อันไหน|ไหนดี|ระดับไหน|เท่าไหร่|เท่าไร|กี่|ยังไง|อย่างไร"
      r"|\b(?:what|which|how|where|when)\b")
REASON = r"ทำไม|เพราะอะไร|เหตุผล|อธิบาย|\bwhy\b|explain|reason"
NEGATED = r"ไม่(?:เหมาะ|ควร|แนะนำ|ได้)|\b(?:not|n't)\b"
RX = {k: re.compile(v, re.I) for k, v in {"closed": CLOSED, "wh": WH, "reason": REASON, "negated": NEGATED}.items()}

# ---------------------------------------------------------------- ข้อความ (th/en · ภาษาอื่นแปลในหน้าเว็บ ui/i18n.js)
T = {
    "th": {
        "stance": {"best": "แนะนำครับ", "ok": "ได้ครับ ใช้ได้", "no": "ไม่แนะนำครับ", "green": "ไม่ใช้ชงครับ",
                   "yes": "ใช่ครับ", "depends": "ขึ้นอยู่กับหลายอย่างครับ", "unknown": "ไม่มีข้อมูลในฐานความรู้ครับ", "check": "ขอเช็กข้อมูลก่อนครับ"},
        "field": {"bean": "เมล็ด", "menu": "เมนู", "roast": "ระดับคั่ว", "best_roast": "คั่วที่เข้ากันที่สุด", "near_roast": "คั่วที่ใกล้เคียงที่สุด", "result": "ผล"},
        "status_pair": "กำลังดูข้อมูลการจับคู่…",
        "status_kb": "กำลังค้นหาข้อมูลเพื่อความชัวร์ในการตอบ…",
        "status_check": "กำลังหาข้อมูลในฐานข้อมูล โปรดรอสักครู่",
        "status_explain": "AI กำลังเขียนเหตุผลจากข้อมูลที่ล็อกไว้…",
        "status_open": "กำลังค้นฐานความรู้ · เจอ {n} หัวข้อ",
        "fixed": "⚠️ คำอธิบายของ AI ไม่ตรงกับคำตอบแรก ({ai}) — ยึดตามข้อมูลการจับคู่: {locked}",
        "note": "หมายเหตุจาก AI",
        "why_check": {"conf": "ความมั่นใจ {c:.2f} ต่ำกว่าเกณฑ์ {tau:.2f}", "clear": "ข้อมูลไม่ชัด (ชื่อในคำถามกว้าง/หลายตัว)",
                      "fresh": "หัวข้อในฐานความรู้ถูกแก้/หาย", "conflict": "ข้อมูลขัดกันเอง ({why})",
                      "contested": "เรื่องนี้ขึ้นกับสูตร/รสนิยม ({why})",
                      "none": "ไม่มีคำตอบในช่องข้อมูล ต้องอ่านจากฐานความรู้"},
        "conflict_lists": "ทั้งเมนูและเมล็ดชอบระดับคั่วนี้ แต่รสหลังคั่วไม่ตรงที่เมนูต้องการ",
    },
    "en": {
        "stance": {"best": "Recommended", "ok": "Yes, it works", "no": "Not recommended", "green": "Not brewed",
                   "yes": "Yes", "depends": "It depends", "unknown": "Not in the knowledge base", "check": "Let me check the data first"},
        "field": {"bean": "bean", "menu": "menu", "roast": "roast", "best_roast": "best roast", "near_roast": "closest roast", "result": "result"},
        "status_pair": "Looking up the pairing data…",
        "status_kb": "Searching the knowledge base to be sure…",
        "status_check": "Searching the knowledge base, one moment",
        "status_explain": "AI is writing the reasons from the locked data…",
        "status_open": "Searching the knowledge base · {n} topic(s) found",
        "fixed": "⚠️ The AI explanation disagreed with the first answer ({ai}) — keeping the pairing data: {locked}",
        "note": "Note from the AI",
        "why_check": {"conf": "confidence {c:.2f} below threshold {tau:.2f}", "clear": "unclear data (broad or several names)",
                      "fresh": "knowledge-base topic changed or missing", "conflict": "data disagrees with itself ({why})",
                      "contested": "this depends on recipe/taste ({why})",
                      "none": "no structured answer — must read the knowledge base"},
        "conflict_lists": "both menu and bean favour this roast but the roasted taste misses what the menu needs",
    },
}
YES = {"best", "ok", "yes"}          # stance ที่นับเป็น "ใช่/ได้"
NO = {"no", "green"}

# น้ำหนักเริ่มต้น (ถ้ายังไม่มี data/verdict_weights.json) — แทนที่ด้วยค่าที่ eval_verdict.py --fit หาได้
DEFAULT = {"w": [0.25, 0.45, 0.15, 0.15], "tau": 0.7, "eps": 0.05}
W: dict = dict(DEFAULT)
CONTESTED: list = []      # data/verdict_contested.json — คู่ที่ "ขึ้นอยู่กับ" ไม่ฟันธงในจังหวะแรก


def load(data_dir: Path) -> dict:
    """อ่านน้ำหนัก w และเกณฑ์ τ ที่หาจากการทดสอบ · ไม่มีไฟล์ = ใช้ค่าเริ่มต้น"""
    W.clear()
    W.update(DEFAULT)
    try:
        got = json.loads((data_dir / "verdict_weights.json").read_text(encoding="utf-8"))
        if len(got.get("w", [])) == 4 and 0 <= float(got.get("tau", -1)) <= 1:
            W.update({"w": [float(x) for x in got["w"]], "tau": float(got["tau"]), "eps": float(got.get("eps", 0.05))})
    except (OSError, ValueError, TypeError):
        pass
    CONTESTED.clear()
    try:
        CONTESTED.extend(json.loads((data_dir / "verdict_contested.json").read_text(encoding="utf-8")).get("rules", []))
    except (OSError, ValueError, AttributeError):
        pass
    return W


def contested(bean, menu, roast) -> dict | None:
    """กฎแรกใน CONTESTED ที่ทุกช่องที่ระบุตรงกับคำถาม (ช่องที่คำถามไม่ได้พูดถึง = ไม่ตรง)"""
    have = {"bean": bean, "menu": menu, "roast": roast}
    for rule in CONTESTED:
        dims = [k for k in ("bean", "menu", "roast") if k in rule]
        if dims and all(have[k] in rule[k] for k in dims):
            return rule
    return None


def classify(text: str) -> dict:
    """ขั้น 1 คัดกรอง → {"type": "closed"|"open", "reason": ถามเหตุผลด้วยไหม, "negated": คำถามแบบปฏิเสธ}"""
    t = " ".join(str(text or "").split())
    closed = bool(RX["closed"].search(t)) and not RX["wh"].search(t)
    return {"type": "closed" if closed else "open", "reason": bool(RX["reason"].search(t)),
            "negated": bool(RX["negated"].search(t))}


# ---------------------------------------------------------------- 2) ค้นข้อมูลจริง (ช่องข้อมูล)
def _weak_ids(text: str) -> set:
    """id ที่จับได้จากชื่อกว้าง (weak alias เช่น "เอธิโอเปีย" → Heirloom) — ใช้ลดคะแนน s"""
    s = text.lower()
    return {id_ for alias, kind, id_, weak in pairings._ENTRIES if weak and alias in s}


def _other_family(text: str, bean_id: str) -> bool:
    """มีชื่อกว้าง (เอธิโอเปีย/อินโดนีเซีย) ในคำถามที่ไม่ใช่ "ตระกูล" ของเมล็ดที่จับได้ → ถามถึงอีกเมล็ดหนึ่ง
    (ชื่อกว้างอยู่ในชื่อเต็มของเมล็ดนั้น เช่น "เอธิโอเปีย เยอกาเชฟ" = ตระกูลเดียวกัน)"""
    s, b = text.lower(), pairings.P["B"][bean_id]
    full = (b["th"] + " " + b["en"]).lower()
    return any(weak and alias in s and alias not in full for alias, _, _, weak in pairings._ENTRIES)


def _trust(*items) -> float:
    """t = ความน่าเชื่อถือของแหล่ง: ลิงก์อ้างอิงของเมล็ด/เมนู (≥ 2 ลิงก์ต่อตัว = เต็ม)"""
    vals = [min(1.0, len(x.get("sources", [])) / 2) for x in items if x is not None]
    return round(sum(vals) / len(vals), 3) if vals else 0.0


def _margin(sc: dict) -> float:
    """s1 − s2: คำตอบอันดับ 1 (แนะนำ/ไม่แนะนำ) ห่างอันดับ 2 แค่ไหน — วัดจากระยะถึงเส้นตัดสินของกฎใน pairings.score
    · ตัดด้วยกฎเด็ดขาด (เมนูหรือเมล็ดไม่รับคั่วนี้เลย) = ห่างเต็ม 1
    · ตัดด้วยรสหลังคั่ว (fit < 2) = ห่างตามจำนวนรสที่พลาด
    · ตัดด้วยคะแนนรวม (เส้นอยู่ที่ 4.5 จาก 0–11)"""
    if sc["verdict"] == "green" or sc["sm"] == 0 or sc["sb"] == 0:
        return 1.0
    if sc["fit"] < 2:
        return round((2 - sc["fit"]) / 2, 3)
    return round(min(1.0, abs(sc["total"] - 4.5) / 6.5), 3)


def facts(text: str, lang: str = "th") -> dict | None:
    """ขั้น 2: คำตอบจากช่องข้อมูล (เมล็ด × เมนู × ระดับคั่ว) · None = ไม่มีช่องข้อมูลที่ตอบได้"""
    if not pairings.P:
        return None
    f = pairings.find(text)
    ms, rs, bs = f["menu"], f["roast"], f["bean"]
    many = len(ms) > 1 or len(rs) > 1 or len(bs) > 1
    m, r, b = (ms or [None])[0], (rs or [None])[0], (bs or [None])[0]
    if sum(x is not None for x in (m, r, b)) < 2:
        return None
    P = pairings.P
    lg = lang if lang in T else "en"
    weak = bool(_weak_ids(text) & {x for x in (m, r, b) if x})
    if b and not weak and _other_family(text, b):
        many = True                                    # "เคนยากับเอธิโอเปีย" — find() ทิ้งชื่อกว้างไป แต่จริง ๆ คือ 2 เมล็ด
    s = 0.6 if weak else 1.0
    if many:
        s = 0.3                                        # หลายตัวในคำถามเดียว = เทียบ → ช่องข้อมูลตอบตรง ๆ ไม่ได้
    menu, bean = P["M"].get(m) if m else None, P["B"].get(b) if b else None
    out = {"bean": b, "menu": m, "roast": r, "best_roast": None, "conflict": "", "contested": ""}
    rule = contested(b, m, r)
    if rule:
        out["contested"] = rule.get(f"why_{lg}") or rule.get("why_en", "")
    if m and b:
        if r:
            sc = pairings.score(r, m, b)
        else:
            out["best_roast"], sc = pairings.best_roast(m, b)[0]
        stance, margin = sc["verdict"], _margin(sc)
        if sc["verdict"] == "no" and sc["sm"] == 2 and sc["sb"] == 2:
            out["conflict"] = T[lg]["conflict_lists"]
    elif m and r:
        sm = 2 if r in menu["roast_best"] else 1 if r in menu["roast_ok"] else 0
        if r == "green" or m == "green-coffee-drink":
            sm = 2 if (r == "green" and m == "green-coffee-drink") else 0
        stance = {2: "best", 1: "ok", 0: "green" if r == "green" else "no"}[sm]
        margin = {2: 1.0, 1: 0.5, 0: 0.8}[sm]
    else:                                              # เมล็ด × ระดับคั่ว
        if r == "green":
            stance, margin = "green", 1.0
        else:
            sb = 2 if r in bean["roast_best"] else 1 if r in bean["roast_ok"] else 0
            stance = {2: "best", 1: "ok", 0: "no"}[sb]
            margin = {2: 1.0, 1: 0.5, 0: 0.8}[sb]
    out.update({"stance": stance, "s": s, "margin": margin, "m": 1.0, "t": _trust(menu, bean),
                "clear": not many and not weak})
    out["fields"] = fields(out, lg)
    out["sources"] = [lb for lb in ([pairings.menu_label(m)] if m else []) + ([pairings.bean_label(b)] if b else [])
                      + ([pairings.roast_label(r)] if r else [])] + [pairings.RULE_LABEL]
    return out


def fields(fx: dict, lang: str) -> dict:
    """ช่องข้อมูลที่แสดงให้ผู้ใช้เห็น เช่น {"เมล็ด": "Geisha", "เมนู": "ลาเต้", "ผล": "ไม่แนะนำ"}"""
    P, t = pairings.P, T[lang]
    name = lambda tbl, id_: P[tbl][id_][lang].split(" (")[0]   # noqa: E731
    out = {}
    if fx["bean"]:
        out[t["field"]["bean"]] = name("B", fx["bean"])
    if fx["menu"]:
        out[t["field"]["menu"]] = name("M", fx["menu"])
    if fx["roast"]:
        out[t["field"]["roast"]] = name("R", fx["roast"])
    if fx["best_roast"]:
        out[t["field"]["near_roast" if fx["stance"] in NO else "best_roast"]] = name("R", fx["best_roast"])
    out[t["field"]["result"]] = pairings.VERDICT[lang][fx["stance"]].split(" ", 1)[-1]
    return out


# ---------------------------------------------------------------- 3) ประตูตรวจ
def confidence(s: float, margin: float, m: float, t: float, w: list | None = None) -> float:
    w = w or W["w"]
    return round(w[0] * s + w[1] * margin + w[2] * m + w[3] * t, 4)


def gate(fx: dict | None, known_labels=None, tau: float | None = None) -> dict:
    """ผ่านทุกข้อ → ส่งจังหวะแรกได้ · ไม่ผ่าน → บอกเหตุผล (เปิดดูได้ในหน้าเว็บ)"""
    tau = W["tau"] if tau is None else tau
    if not fx:
        return {"pass": False, "conf": 0.0, "tau": tau, "fail": ["none"]}
    conf = confidence(fx["s"], fx["margin"], fx["m"], fx["t"])
    fresh = known_labels is None or all(lb in known_labels for lb in fx["sources"] if lb != pairings.RULE_LABEL)
    fail = [k for k, bad in (("conf", conf < tau), ("clear", not fx["clear"]), ("fresh", not fresh),
                             ("conflict", bool(fx["conflict"])), ("contested", bool(fx.get("contested")))) if bad]
    return {"pass": not fail, "conf": conf, "tau": tau, "fail": fail}


def decide(text: str, lang: str = "th", known_labels=None) -> dict:
    """ขั้น 1–3 รวมกัน → จังหวะแรกที่ส่งให้หน้าเว็บทันที (ไม่เรียก AI ไม่ใช้เน็ต)

    {"type": "closed"|"open", "reason": bool,
     "stance": "best"|"ok"|"no"|"green"|"check"|None,   None = คำถามปลายเปิด (ไม่มีคำตอบสั้น)
     "locked": bool,          True = ผ่านประตูตรวจ คำตอบแรกถูกล็อก AI ห้ามเปลี่ยน
     "conf", "tau", "fail", "fields", "features", "status", "label", "sources"}"""
    lg = lang if lang in T else "en"
    c = classify(text)
    out = {"type": c["type"], "reason": c["reason"], "stance": None, "locked": False, "conf": 0.0,
           "tau": W["tau"], "fail": [], "fields": {}, "features": {}, "status": "", "label": "", "sources": []}
    fx = facts(text, lg)
    if c["type"] != "closed":
        if fx and fx["clear"]:      # ปลายเปิดแต่มีช่องข้อมูล (เช่น "ทำไม Geisha ไม่เหมาะกับลาเต้") → ไม่ฟันธง แต่ส่งข้อมูลให้ AI อ้างได้
            out.update({"fields": fx["fields"], "sources": fx["sources"], "status": T[lg]["status_pair"]})
        return out
    g = gate(fx, known_labels)
    out.update({"conf": g["conf"], "tau": g["tau"], "fail": g["fail"]})
    if fx:
        out.update({"fields": fx["fields"], "sources": fx["sources"],
                    "features": {"s": fx["s"], "margin": fx["margin"], "m": fx["m"], "t": fx["t"]},
                    "data_stance": fx["stance"], "conflict": fx["conflict"], "contested": fx["contested"]})
    if g["pass"]:
        out.update({"stance": fx["stance"], "locked": True, "label": T[lg]["stance"][fx["stance"]],
                    "status": T[lg]["status_explain"] if c["reason"] else T[lg]["status_pair"]})
    else:
        out.update({"stance": "check", "label": T[lg]["stance"]["check"],
                    "status": T[lg]["status_pair"] if fx else T[lg]["status_check"]})
    out["why"] = why_check(out, lg)
    return out


def why_check(v: dict, lang: str) -> list:
    t = T[lang if lang in T else "en"]["why_check"]
    out = []
    for k in v.get("fail", []):
        if k == "conf":
            out.append(t["conf"].format(c=v["conf"], tau=v["tau"]))
        elif k in ("conflict", "contested"):
            out.append(t[k].format(why=v.get(k, "")))
        else:
            out.append(t[k])
    return out


# ---------------------------------------------------------------- 4) AI อธิบาย (ส่งไปกับคำถาม)
VERDICT_WORD = {"best": "YES", "ok": "YES", "yes": "YES", "no": "NO", "green": "NO", "depends": "DEPENDS", "unknown": "UNKNOWN"}


def prompt_block(v: dict) -> str:
    """ข้อความที่แนบไปกับคำถามเมื่อให้ AI อธิบาย · ปลายเปิด = ไม่มีบล็อกนี้ (ตอบตามปกติ)"""
    if not v or v.get("type") != "closed":
        return ""
    data = json.dumps(v.get("fields") or {}, ensure_ascii=False)
    if v.get("locked"):
        word = VERDICT_WORD[v["stance"]]
        return ("<verdict>\nThe user asked a yes/no question. The first answer was already shown to the user, "
                f"decided from structured data: {word} ({v['label']}).\nData: {data}\n"
                f'Start your reply with exactly one line "VERDICT: {word}". Then explain the reasons using this data '
                "and the knowledge passages. Do not change the verdict. If you believe the data is wrong, keep the "
                'verdict line and add one line starting with "NOTE:" that explains the doubt.\n</verdict>')
    hint = f"\nStructured data (low confidence, not confirmed): {data}" if v.get("fields") else ""
    return ("<verdict>\nThe user asked a yes/no question that could not be confirmed from structured data." + hint +
            '\nStart your reply with exactly one line: "VERDICT: YES", "VERDICT: NO", "VERDICT: DEPENDS" or '
            '"VERDICT: UNKNOWN" (English, uppercase), decided only from the knowledge passages — DEPENDS = the passages '
            "say it depends on conditions, UNKNOWN = the passages do not contain the answer. "
            "Then explain.\n</verdict>")


# ---------------------------------------------------------------- 5) ตรวจย้อน
_VLINE = re.compile(r"^\s*[*_`>#-]*\s*VERDICT\s*[:：]\s*\**\s*(YES|NO|DEPENDS|UNKNOWN)\b[^\n]*\n?", re.I)
_STANCE_NO = re.compile(r"ไม่แนะนำ|ไม่เหมาะ|ไม่ควร|ไม่ได้|ไม่ใช่|ไม่ค่อยเหมาะ|not recommended|not (?:a )?(?:good|suitable|ideal)"
                        r"|\bno\b|isn't|doesn't|shouldn't|wouldn't|avoid", re.I)
_STANCE_YES = re.compile(r"แนะนำ|เหมาะ|ได้ครับ|ได้ค่ะ|ใช้ได้|ใช่|\byes\b|recommended|suitable|works? well|good (?:choice|fit|match)", re.I)


def split_answer(answer: str) -> tuple[str | None, str]:
    """แยกบรรทัด "VERDICT: ..." ออกจากคำตอบ AI → (YES|NO|DEPENDS|UNKNOWN|None, ข้อความที่เหลือ)"""
    m = _VLINE.match(answer or "")
    if not m:
        return None, answer
    return m.group(1).upper(), answer[m.end():].lstrip("\n")


def text_stance(text: str) -> str | None:
    """ท่าทีของประโยคแรก (ไทย/อังกฤษ) — ใช้จับคำอธิบายที่บรรทัด VERDICT ตรงแต่เนื้อความพูดสวน"""
    body = (text or "").strip()
    if body.startswith("🧪"):
        return None                                   # AI จำลองแค่แปะข้อความที่ค้นเจอ ไม่มีท่าทีของตัวเอง (โหมดทดสอบ)
    first = re.split(r"(?<=[.!?。])\s|\n", body, maxsplit=1)[0][:200]
    no, yes = _STANCE_NO.search(first), _STANCE_YES.search(first)
    if no and yes:                                    # "ได้ครับ ไม่ได้ขมมาก" = YES · ดูว่าคำไหนมาก่อน
        return "NO" if no.start() <= yes.start() else "YES"
    return "NO" if no else "YES" if yes else None


def consistent(v: dict, answer: str) -> dict:
    """ขั้น 5: คำอธิบายไปทางเดียวกับคำตอบแรกไหม → {"ok", "ai": YES|NO|DEPENDS|None, "want", "issue"}
    · ไม่มีคำตอบแรกที่ล็อกไว้ = ไม่มีอะไรให้ขัด (ok) แต่ยังต้องมีบรรทัด VERDICT สำหรับคำถามปลายปิด"""
    ai, body = split_answer(answer)
    want = VERDICT_WORD.get(v.get("stance") or "", None) if v.get("locked") else None
    if v.get("type") != "closed":
        return {"ok": True, "ai": ai, "want": None, "issue": ""}
    if ai is None:
        return {"ok": False, "ai": None, "want": want, "issue": 'The reply must start with one line "VERDICT: YES", '
                '"VERDICT: NO", "VERDICT: DEPENDS" or "VERDICT: UNKNOWN".' + (f' Use "VERDICT: {want}".' if want else "")}
    if want and ai != want:
        return {"ok": False, "ai": ai, "want": want,
                "issue": f'Your verdict line says {ai} but the locked verdict from the data is {want}. Write "VERDICT: {want}" '
                         'and explain it; if you disagree with the data, say so only in a line starting with "NOTE:".'}
    ts = text_stance(body)
    if want in ("YES", "NO") and ts and ts != want:
        return {"ok": False, "ai": ai, "want": want,
                "issue": f"The first sentence of your explanation reads as {ts} but the verdict is {want}. "
                         "Rewrite the explanation so it supports the verdict."}
    return {"ok": True, "ai": ai, "want": want, "issue": ""}


def stance_of(word: str | None) -> str | None:
    """YES/NO/DEPENDS ของ AI → stance ที่หน้าเว็บใช้"""
    return {"YES": "yes", "NO": "no", "DEPENDS": "depends", "UNKNOWN": "unknown"}.get(word or "")
