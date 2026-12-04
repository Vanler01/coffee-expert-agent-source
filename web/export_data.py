"""ส่งออกข้อมูลทั้งหมดที่เว็บเวอร์ชันต้องใช้ จากโค้ด Python ตัวจริง (แหล่งเดียว ไม่เขียนข้อมูลซ้ำด้วยมือ)

    .venv/bin/python web/export_data.py
    → web/build/data.json      ข้อมูลที่หน้าเว็บโหลด (ฐานความรู้, หัวข้อตอบทันที, regex, ข้อความ, คำตอบเตรียมไว้)
    → web/build/expected.json  ผลจากฝั่ง Python สำหรับเทสต์ว่า JS ให้ผลตรงกันทุกข้อ (web/test_engine.mjs)
"""
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import answer_cache  # noqa: E402
import config  # noqa: E402
import pairings  # noqa: E402
import planning  # noqa: E402
import quick_answers as qa  # noqa: E402
import server  # noqa: E402  (bind + digest + fresh_entry)
import verdict  # noqa: E402  (v8 ตอบ 2 จังหวะ — server โหลดน้ำหนักแล้ว)
from agent import WEAK_MATCH, Agent  # noqa: E402
from knowledge_base import KnowledgeBase  # noqa: E402
from monitor import Tracer  # noqa: E402
from providers.mock_provider import MockProvider  # noqa: E402
from qa_corpus import CORPUS  # noqa: E402
from retrieval import B, K1, NGRAM, BM25, QUERY_FILLER, load_pack  # noqa: E402
from tools import tool_specs  # noqa: E402

OUT = WEB / "build"


def topic_json(t) -> dict:
    return {"id": t.id, "rx": t.rx.pattern, "title": t.title, "lines": t.lines, "labels": t.labels,
            "related": t.related, "covers": t.covers, "allow_compare": t.allow_compare, "ask": t.ask}


def pairings_json() -> dict | None:
    """ข้อมูล + ข้อความของ pairings.py (qa.bind() โหลดไว้แล้ว) · ฝั่ง JS คำนวณคะแนนเองด้วยกฎเดียวกัน"""
    P = pairings.P
    if not P:
        return None
    return {
        "roasts": P["roasts"], "beans": P["beans"], "menus": P["menus"], "good_flavors": P.get("good_flavors", []),
        "entries": [list(e) for e in pairings._ENTRIES],
        "IMG": P.get("IMG", {}),
        "rx": {k: v.pattern for k, v in pairings.RX.items()},
        "T": pairings.T, "VERDICT": pairings.VERDICT, "LEVEL": pairings.LEVEL,
        "ATTR_NAME": pairings.ATTR_NAME, "KIND": pairings.KIND, "CAT": pairings.CAT,
        "labels": {"rule": pairings.RULE_LABEL,
                   "menu": {m["id"]: pairings.menu_label(m["id"]) for m in P["menus"]},
                   "bean": {b["id"]: pairings.bean_label(b["id"]) for b in P["beans"]},
                   "roast": {r["id"]: pairings.roast_label(r["id"]) for r in P["roasts"]},
                   "flavor": {c: pairings.flavor_label(c) for c in sorted(set(qa._FLAVOR_CAT.values()))}},
    }


def vectors_json(chunks) -> dict | None:
    """เวกเตอร์ฐานความรู้ (data/kb_vectors.json) → int8 base64 (~48 KB แทน ~340 KB) · เฉพาะหัวข้อที่ยังสด"""
    import base64
    import embeddings
    have = embeddings.load_vectors(config.DATA_DIR, chunks)
    idx = [i for i, c in enumerate(chunks) if c.label in have]
    if not idx:
        return None
    raw = bytearray()
    for i in idx:
        raw += bytes((max(-127, min(127, round(x * 127))) & 0xFF) for x in have[chunks[i].label])
    return {"model": embeddings.MODEL, "dim": embeddings.DIM, "rrf_k": embeddings.RRF_K, "idx": idx,
            "q": base64.b64encode(bytes(raw)).decode("ascii")}


def verdict_json() -> dict:
    """v8 ตอบ 2 จังหวะ: regex + ข้อความ + น้ำหนัก/เกณฑ์ ของ verdict.py · ฝั่ง JS คำนวณเองด้วยกฎเดียวกัน"""
    return {"rx": {k: v.pattern for k, v in verdict.RX.items()}, "T": verdict.T, "word": verdict.VERDICT_WORD,
            "W": verdict.W, "yes": sorted(verdict.YES), "no": sorted(verdict.NO),
            "vline": verdict._VLINE.pattern, "stance_no": verdict._STANCE_NO.pattern,
            "stance_yes": verdict._STANCE_YES.pattern, "first_split": r"(?<=[.!?。])\s|\n",
            "contested": verdict.CONTESTED}


# คำถามเขียนเอง: ปลายปิด/เปิด/ทำไม/ปฏิเสธ/อังกฤษ/เทียบ/ชื่อกว้าง/เมล็ดสาร/ภาษาอื่น
VERDICT_QS = [
    ("Geisha ทำลาเต้ได้ไหม", "th"), ("Geisha ทำลาเต้ได้มั้ย", "th"), ("ทำไม Geisha ไม่เหมาะกับลาเต้", "th"),
    ("Geisha ไม่เหมาะกับลาเต้ใช่ไหม", "th"), ("Geisha ทำลาเต้ได้ไหม ทำไม", "th"), ("Geisha ทำลาเต้ได้ไหม เพราะอะไร", "th"),
    ("เอธิโอเปีย คั่วเข้ม ทำเอสเปรสโซได้ไหม", "th"), ("เอธิโอเปีย ทำลาเต้ได้ไหม", "th"), ("กาแฟเอธิโอเปียคั่วอ่อนดีไหม", "th"),
    ("Geisha กับ Bourbon อันไหนดีกว่าสำหรับลาเต้", "th"), ("Geisha กับ Bourbon ทำลาเต้ได้ไหม", "th"),
    ("green coffee ทำเอสเปรสโซได้ไหม", "th"), ("เมล็ดสารชงลาเต้ได้ไหม", "th"), ("Geisha เมล็ดสาร ได้ไหม", "th"),
    ("green coffee green ได้ไหม", "th"), ("Brazil dark roast ทำเอสเปรสโซได้ไหม", "th"),
    ("บราซิล คั่วเข้ม ทำเอสเปรสโซได้ไหม", "th"), ("Kenya light roast for espresso?", "en"),
    ("Can I use Geisha for a latte?", "en"), ("Is Brazil good for espresso?", "en"), ("Should I use dark roast for pour over?", "en"),
    ("Why is Geisha not good for latte?", "en"), ("Is Geisha not suitable for latte?", "en"), ("Geisha latte, right?", "en"),
    ("Geisha latte ok?", "en"), ("Which roast suits Geisha for latte?", "en"), ("what roast for latte?", "en"),
    ("Does Ethiopia work for cold brew?", "en"), ("Is Sumatra french roast good?", "en"), ("Is Indonesian coffee good for mocha?", "en"),
    ("คั่วเข้มทำลาเต้ได้ไหม", "th"), ("ลาเต้ใช้คั่วอ่อนได้ไหม", "th"), ("Geisha คั่วอ่อนได้ไหม", "th"),
    ("Robusta คั่วอ่อน ได้หรือเปล่า", "th"), ("โรบัสต้าทำเอสเปรสโซรึเปล่า", "th"), ("ลาเต้ควรใช้เมล็ดอะไร", "th"),
    ("แนะนำเมล็ดสำหรับลาเต้หน่อย", "th"), ("Geisha ทำลาเต้ได้ไหม", "ja"), ("Can I use Geisha for a latte?", "de"),
    ("Kenya ทำคาปูชิโน่ได้ไหม", "en"), ("Yirgacheffe เอธิโอเปีย คั่วอ่อน ดริปได้ไหม", "th"), ("cold brew ได้ไหม", "th"),
    ("กาแฟดีไหม", "th"), ("", "th"), ("   ", "th"), ("ทำไมคั่วเข้มถึงขม", "th"), ("Explain why Brazil suits espresso", "en"),
    ("Brazil espresso ok", "en"), ("Is it ok?", "en"), ("Colombia ทำ cappuccino ได้ป่ะ", "th"),
]


# คำถามขอรายชื่อ (pairings.catalog) — ทั้งที่ต้องตอบและที่ต้องไม่ตอบ
CATALOG_TH = ["กาแฟใส่นมมีเมนูไหนบ้าง", "มีเมนูอะไรบ้าง", "เมนูเย็นมีอะไรบ้าง", "เมนูร้อนมีกี่เมนู", "เมนูที่ไม่ใส่นม",
              "เมนูนมเย็นมีอะไรบ้าง", "เมนูกาแฟใส่นมข้นมีอะไรบ้าง", "มีเมนูช็อกโกแลตอะไรบ้าง", "เมนูใส่โทนิคมีอะไรบ้าง",
              "เมล็ดกาแฟมีพันธุ์อะไรบ้าง", "สายพันธุ์อาราบิก้ามีอะไรบ้าง", "โรบัสต้ามีพันธุ์อะไรบ้าง", "แหล่งปลูกกาแฟมีประเทศไหนบ้าง",
              "แนะนำเมนูใส่นมหน่อย", "เมนูไหนเหมาะกับคั่วเข้ม", "ลาเต้มีกี่แบบ", "กาแฟเย็นทำยังไง", "เมนูร้อนมั้ย"]
CATALOG_EN = ["which coffee drinks have milk", "what iced drinks are there", "which coffee origins are there",
              "what coffee varieties are there", "list drinks without milk", "which arabica varieties are there",
              "what hot drinks do you have", "recommend a milk drink"]


def pairing_questions() -> list:
    """คำถามจับคู่ครอบคลุมทุกเมนู/เมล็ด/ระดับคั่ว/กลิ่น + สุ่มคู่สาม (seed คงที่) — ให้ JS ต้องตรงกับ Python ทุกการ์ด"""
    import random
    P = pairings.P
    if not P:
        return []
    rnd = random.Random(4)
    al = lambda x: x["aliases"][0]  # noqa: E731
    qs = [(f"ทำ{al(m)}ใช้เมล็ดอะไรดี", "th") for m in P["menus"]]
    qs += [(f"Which beans suit {m['en'].split(' (')[0]}?", "en") for m in P["menus"][::3]]
    qs += [(f"{al(b)} เหมาะกับเมนูอะไร", "th") for b in P["beans"]]
    qs += [(f"Which roast suits {al(b)}?", "en") for b in P["beans"][::4]]
    qs += [(f"{al(r)} เหมาะกับเมนูอะไร", "th") for r in P["roasts"] if r["aliases"]]
    qs += [(f"กาแฟที่ให้กลิ่น {f} มาจากเมล็ดอะไร", "th") for f in P.get("good_flavors", [])[::2]]
    qs += [(q, "th") for q in CATALOG_TH] + [(q, "en") for q in CATALOG_EN]
    qs += [(f"{al(m)} หน้าตาเป็นยังไง", "th") for m in P["menus"][::2]]
    qs += [(f"What does {al(b)} look like?", "en") for b in P["beans"][::3]]
    for _ in range(40):
        m, b, r = rnd.choice(P["menus"]), rnd.choice(P["beans"]), rnd.choice(P["roasts"])
        qs.append((f"{al(b)} คั่ว {al(r)} ทำ{al(m)} ได้ไหม", "th"))
        qs.append((f"{al(b)} ทำ{al(m)} ได้ไหม", rnd.choice(["th", "en"])))
        qs.append((f"{al(m)} กับ {al(r)} ใช้เมล็ดอะไร", "th"))
    return qs


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    chunks = load_pack(config.DATA_DIR / "coffee")
    flavors = json.loads((config.DATA_DIR / "flavors.json").read_text(encoding="utf-8"))

    # ---- system prompt ของโหมดประหยัด ทุกภาษา (สร้างจาก Agent ตัวจริง)
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    prompts = {}
    for code, name in server.LANGUAGES.items():
        a = Agent(MockProvider(), domain="coffee", lean=True, answer_language=name,
                  tracer=Tracer(tmp, verbose=False), memory_file=tmp / "m.json")
        prompts[code] = a._system()
    spec = next(s for s in tool_specs("coffee") if s["name"] == "search_domain")

    # ---- คำตอบเตรียมไว้ที่ยังสด (ตรวจ digest ตอนส่งออก — ฝั่งเว็บไม่ต้องคำนวณ digest เอง)
    seed_raw = json.loads((config.DATA_DIR / "answer_seed.json").read_text(encoding="utf-8"))
    seeds = {k: v for k, v in seed_raw.items() if server.fresh_entry(v)}

    data = {
        "version": f"{config.VERSION} · เว็บ",
        "version_date": config.VERSION_DATE,
        "chunks": [{"label": c.label, "title": c.title, "text": c.text} for c in chunks],
        "bm25": {"k1": K1, "b": B, "ngram": NGRAM, "title_weight": BM25.TITLE_WEIGHT, "query_filler": QUERY_FILLER.pattern, "weak_match": WEAK_MATCH},
        "topics": [topic_json(t) for t in qa.TOPICS],
        "rx": {
            "complex": qa.COMPLEX.pattern, "not_local": qa.NOT_LOCAL.pattern, "coffee_word": qa.COFFEE_WORD.pattern, "question": qa.QUESTION.pattern, "short": qa.SHORT,
            "coffee_amt": qa._COFFEE_AMT.pattern, "water_amt": qa._WATER_AMT.pattern,
            "yield_amt": qa._YIELD_AMT.pattern, "any_g": qa._ANY_G.pattern, "any_ml": qa._ANY_ML.pattern,
            "cups": qa._CUPS.pattern, "per_cup": qa._PER_CUP.pattern, "want_coffee": qa._WANT_COFFEE.pattern,
            "shot_n": qa._SHOT_N.pattern, "double": qa._DOUBLE.pattern, "conc": qa._CONC.pattern,
            "dilute": qa._DILUTE.pattern, "variant": {k: v.pattern for k, v in qa._VARIANT.items()},
            "tail": answer_cache._TAIL.pattern,
        },
        "calc": qa.CALC, "ratios": qa.RATIOS, "shots": list(qa.SHOTS), "no_ratio": list(qa.NO_RATIO),
        "cup_ml": qa.CUP_ML, "shot_g": qa.SHOT_G, "turkish_g": qa.TURKISH_G,
        "langs": list(qa.LANGS), "glossary": qa.GLOSSARY, "flavor_cat": qa._FLAVOR_CAT,
        "similar": answer_cache.SIMILAR, "cache_max": answer_cache.MAX_ENTRIES,
        "flavors": flavors,
        "seeds": seeds,
        "languages": server.LANGUAGES,
        "model_chain": server.MODEL_CHAIN,
        "overload_pause": server.OVERLOAD_PAUSE,
        "step_labels": server.STEP_LABELS,
        "prompts": prompts,
        "tool": spec,
        "max_tool_turns": config.MAX_TOOL_TURNS, "max_revisions": config.MAX_REVISIONS,
        "short_term_turns": config.SHORT_TERM_TURNS,
        "mock_prefix": __import__("providers.mock_provider", fromlist=["PREFIX"]).PREFIX,
        "pairings": pairings_json(),
        "barista_menus": server.barista_menus(),      # v10: เมนูกาแฟ + ชา สำหรับ order_parse/identify (pairings ไม่รู้จักชา ตั้งใจ)
        "vectors": vectors_json(chunks),
        "image_base": config.IMAGE_BASE,
        "verdict": verdict_json(),
    }
    body = json.dumps(data, ensure_ascii=False, sort_keys=True)
    data["kb_hash"] = hashlib.sha1(body.encode()).hexdigest()[:12]      # เปลี่ยนเมื่อข้อมูลเปลี่ยน → ล้าง cache ในเครื่องผู้ใช้
    (OUT / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    # ---- ผลอ้างอิงจาก Python สำหรับเทสต์ JS
    kb = KnowledgeBase(config.DATA_DIR, domain="coffee")
    extra = [
        ("ชงเอสเปรสโซ ได้น้ำกาแฟ 36 กรัม ต้องกดกี่วินาที แรงดันเท่าไหร่", "th"), ("ristretto 18 กรัม ได้กี่กรัม", "th"),
        ("lungo 18g", "en"), ("espresso 40 g out, how much coffee?", "en"), ("ดริปน้ำ 300 มล. ต้องใช้เวลากี่นาที", "th"),
        ("ดริป 2 แก้ว แก้วละ 200 มล. ใช้กาแฟกี่กรัม", "th"), ("ชง 2 แก้ว ดริป ใช้กาแฟกี่กรัม", "th"),
        ("french press 1 ลิตร ใช้กาแฟกี่กรัม", "th"), ("moka pot 3 ถ้วย ใช้กาแฟเท่าไหร่", "th"),
        ("กาแฟตุรกี 2 ถ้วย ใช้กาแฟกี่กรัม", "th"), ("turkish coffee 300 ml", "en"),
        ("หัวเชื้อ cold brew 200 มล. ผสมน้ำเท่าไหร่", "th"), ("เอสเปรสโซ 2 ช็อต ใช้กาแฟเท่าไหร่", "th"),
        ("double espresso how much coffee", "en"), ("เอสเปรสโซ double 18 กรัม ได้กี่กรัม", "th"),
        ("How much coffee for 500 ml of cold brew?", "en"), ("cold brew 1,5 g", "th"), ("aeropress น้ำ 250 มล. ใช้กาแฟเท่าไหร่", "th"),
        ("cold brew 75 g", "en"), ("ดริปน้ำ 250 มล.", "th"), ("ดริป 21 กรัม", "th"), ("cold brew 25g", "th"),
    ]
    questions = [(q, lang) for q, lang, _, _ in CORPUS] + extra + pairing_questions()
    questions += [(q, "en") for q, lang, _, _ in CORPUS if lang == "th"][:40]
    answers = [{"q": q, "lang": lang, "out": qa.answer(q, lang)} for q, lang in questions]
    images = [{"q": a["q"], "card": a["out"], "sources": a["out"]["sources"] if a["out"] else [],
               "out": pairings.images_for(a["q"], a["out"], a["out"]["sources"] if a["out"] else []),
               "links": pairings.photo_links(pairings.answer_ids(a["q"], a["out"], a["out"]["sources"] if a["out"] else []))}
              for a in answers]
    images += [{"q": q, "card": None, "sources": src, "out": pairings.images_for(q, None, src),
                "links": pairings.photo_links(pairings.answer_ids(q, None, src))}
               for q, src in [("ทำไมลาเต้ต้องใช้กาแฟคั่วเข้ม", [pairings.menu_label("latte"), pairings.bean_label("brazil")]),
                              ("Geisha กับ Bourbon ต่างกันยังไง", [pairings.bean_label("typica")])] if pairings.P]
    searches = []
    for q, _, _, _ in CORPUS:
        x = qa.expand_query(q)
        hits = kb.search_domain(x)
        searches.append({"q": q, "expanded": x,
                         "hits": [[h["source"], h["score"]] for h in hits] if isinstance(hits, list) else []})
    pairs = [("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "ทำไมกาแฟเคนยาถึงมีรสชาติลูกเกดดำคะ"),
             ("Why does Kenyan coffee taste like blackcurrant?", "why do kenyan coffees taste like blackcurrant"),
             ("อยากได้กาแฟที่ไม่เปรี้ยว บอดี้หนัก แนะนำอะไรดี", "อยากได้กาแฟที่เปรี้ยวสดชื่น บอดี้เบา แนะนำอะไรดี"),
             ("  Cold   Brew?? ครับ ", "cold brew")]
    sims = [{"a": a, "b": b, "sim": answer_cache.similarity(a, b), "na": answer_cache.normalize(a),
             "anchors_a": sorted(qa.anchors(a)), "anchors_b": sorted(qa.anchors(b))} for a, b in pairs]
    checks = [
        ("q", "1. ใช้ 1:15\n2. น้ำ 92–96°C", "อัตราส่วน 1:15 น้ำ 92–96 องศา", None),
        ("q", "Brewed at 95°C", "92–96 องศา", None),
        ("q", "Il caffè (กาแฟ) è buono", "", "Italian (Italiano)"),
        ("q", "กาแฟ", "", "Thai (ภาษาไทย)"),
        ("cold brew แช่นานแค่ไหน", "Cold brew แช่ 36 ชั่วโมง", "แช่ 12–24 ชั่วโมง 1:8", None),
    ]
    local_checks = [{"args": list(c), "out": planning.local_check(*c)} for c in checks]
    plan = planning.local_plan("cold brew ratio", ["coffee/brewing.md § Cold Brew"], "Thai (ภาษาไทย)")
    # ---- v8 ตอบ 2 จังหวะ (verdict.py) — ส่ง known_labels = ทุกหัวข้อในฐานความรู้ เหมือน server.decide
    known = set(server.SOURCE_TEXT.keys())
    vqs = list(dict.fromkeys(questions + VERDICT_QS))
    vdec = []
    for q, lang in vqs:
        v = verdict.decide(q, lang, known)
        vdec.append({"q": q, "lang": lang, "known": True, "out": v, "block": verdict.prompt_block(v),
                     "classify": verdict.classify(q)})
    for q, lang in VERDICT_QS[:12]:               # ไม่ส่ง known_labels (ถือว่าสดเสมอ) + ฐานความรู้ที่ขาดหัวข้อ (fresh ไม่ผ่าน)
        vdec.append({"q": q, "lang": lang, "known": None, "out": verdict.decide(q, lang)})
        less = sorted(lb for lb in known if "Geisha" not in lb and "menus.md § ลาเต้" not in lb)
        vdec.append({"q": q, "lang": lang, "known": less, "out": verdict.decide(q, lang, less)})
    locked_no = verdict.decide("Geisha ทำลาเต้ได้ไหม", "th", known)
    locked_yes = next((d["out"] for d in vdec if d["out"].get("locked") and d["out"]["stance"] in verdict.YES), locked_no)
    unlocked = verdict.decide("เอธิโอเปีย คั่วเข้ม ทำเอสเปรสโซได้ไหม", "th", known)
    open_q = verdict.decide("ทำไม Geisha ไม่เหมาะกับลาเต้", "th", known)
    answers_v = [
        "VERDICT: NO\nGeisha มีรสละเอียด นมกลบหมด", "VERDICT: YES\nแนะนำครับ เข้ากันดี", "**VERDICT: NO**\nไม่แนะนำครับ",
        "verdict: yes — ok\n\n\nเหมาะครับ", "> VERDICT：DEPENDS\nขึ้นอยู่กับหลายอย่าง", "ไม่มีบรรทัด verdict เลย แนะนำครับ",
        "VERDICT: NO\nแนะนำครับ ใช้ได้ดี. แต่ระวังนม", "VERDICT: YES\nไม่แนะนำครับ เพราะรสอ่อน", "VERDICT: YES\nIt works well. No problem.",
        "VERDICT: NO\nThis is not a good fit! Avoid it.", "VERDICT: YESครับ\nแนะนำ", "  - VERDICT : no extra text\nbody",
        "VERDICT: DEPENDS\nIt depends on the roast.", "VERDICT: UNKNOWN\nไม่มีข้อมูลในฐานความรู้", "VERDICT: unknown.\nNo data.", "", "VERDICT: NO", "## VERDICT: YES\n**แนะนำครับ** กาแฟนี้เหมาะ",
        "VERDICT: NO\n" + "ก" * 250 + " ไม่แนะนำ", "VERDICT: YES\n🧪 คำตอบจำลอง (โหมดทดสอบ — ไม่ได้ใช้ AI จริง)",
    ]
    vcases = []
    for a in answers_v:
        sp = verdict.split_answer(a)
        vcases.append({"answer": a, "split": list(sp), "stance": verdict.text_stance(sp[1]),
                       "cons": {name: verdict.consistent(v, a) for name, v in
                                (("locked_no", locked_no), ("locked_yes", locked_yes), ("unlocked", unlocked), ("open", open_q))}})
    expected_verdict = {"decide": vdec, "cases": vcases,
                        "vs": {"locked_no": locked_no, "locked_yes": locked_yes, "unlocked": unlocked, "open": open_q},
                        "stance_of": {w: verdict.stance_of(w) for w in ("YES", "NO", "DEPENDS", "UNKNOWN", "", "x")}}
    expected = {"verdict": expected_verdict, "answers": answers, "images": images, "searches": searches, "sims": sims, "local_checks": local_checks,
                "plan": {"args": ["cold brew ratio", ["coffee/brewing.md § Cold Brew"], "Thai (ภาษาไทย)"],
                         "out": plan, "formatted": planning.format_plan(plan)},
                "today_example": f"Today is {date(2026, 10, 3).isoformat()} ({date(2026, 10, 3):%A})."}
    (OUT / "expected.json").write_text(json.dumps(expected, ensure_ascii=False), encoding="utf-8")
    print(f"data.json: chunks {len(chunks)} · topics {len(qa.TOPICS)} · seeds {len(seeds)}/{len(seed_raw)} · "
          f"{(OUT / 'data.json').stat().st_size / 1e3:.0f} KB · expected: answers {len(answers)} · searches {len(searches)} · "
          f"verdict {len(vdec)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
