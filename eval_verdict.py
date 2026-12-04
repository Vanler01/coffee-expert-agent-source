"""วัดผลระบบ "ตอบ 2 จังหวะ" (Verdict-First · v8) ตามตัวชี้วัดในสคริปต์นำเสนอ ★6 — ไม่ใช้เน็ต ไม่กินโควตา

    python eval_verdict.py              รายงานทุกตัวชี้วัดที่น้ำหนัก w / เกณฑ์ τ ปัจจุบัน (data/verdict_weights.json)
    python eval_verdict.py --fit        หา w, τ ใหม่จากคลังคำถาม (แบ่ง train/holdout) แล้วเขียน data/verdict_weights.json
    python eval_verdict.py --log [ไฟล์]  สรุปการใช้งานจริงจาก verdict_log.jsonl (ค่าเริ่มต้น = โฟลเดอร์ผู้ใช้)
    python eval_verdict.py --mock       เดิน flow จริงผ่าน server.Session ด้วย AI จำลอง (โฟลเดอร์ชั่วคราว ไม่แตะของจริง)
    python eval_verdict.py --check      1 บรรทัด · exit 1 ถ้าความเสี่ยงเกิน ε หรือความครอบคลุมต่ำกว่าเกณฑ์ (ใช้ใน check.py)
    python eval_verdict.py --out        เขียนรายงานลง build/release-texts/VERDICT-METRICS.txt ด้วย
    ตัวเลือกเพิ่ม: --eps 0.05  --l2 3000 (ms)  --ai-acc 0.9  --lam1 0.1  --lam2 0.1

ตัวชี้วัด (นิยามตรงตามสคริปต์)
    ความครอบคลุม   C(τ) = N_fast / N_closed           ปลายปิดที่ตอบได้ในจังหวะแรก (ผ่านประตูตรวจ)
    ความเสี่ยง     R(τ) = N_fast,ผิด / N_fast
    τ*            = argmax_τ C(τ) โดยที่ R(τ) ≤ ε
    E[L]          = Σ p_i·L_i   ชั้น 0 = คัดกรอง+การ์ดในเครื่อง · 1 = ข้อมูลจริง/cache · 2 = AI
    E[cost]       = Σ p_i·c_i   c0 = c1 = 0 บาท · c2 ≈ 0.1 บาท/คำถาม (ค่าประมาณในสคริปต์)
    TTV / TTC     เวลาถึงคำตอบแรก / เวลาถึงคำตอบครบ
    ความสอดคล้อง  N_agree / N_explained  (ต้องมี AI อธิบาย → วัดจาก --mock หรือ --log)
    ECE           Σ_b (n_b/N)·|acc_b − conf_b|  10 ช่อง
    U             Acc − λ1·E[L]/L_ref − λ2·E[cost]/cost_ref   (ref = ส่งทุกคำถามให้ AI)

กติกาให้คะแนน (ดู tests/verdict_corpus.py): จังหวะแรกถูก ⇔ (จริง yes, stance best/ok) หรือ (จริง no, stance no/green)
· จังหวะแรกบนข้อ "depends" = ผิด · stance "check" = เลื่อนไปให้ AI = ไม่นับว่าครอบคลุม
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
WEIGHTS = DATA / "verdict_weights.json"
OUT = ROOT / "build" / "release-texts" / "VERDICT-METRICS.txt"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

if "--mock" in sys.argv:
    # ต้องตั้งก่อน import config/server: ทุกไฟล์ที่ระบบเขียน (.env, cache, โควตา, log, ความจำ) ไปอยู่โฟลเดอร์ชั่วคราว
    os.environ["COFFEE_AGENT_HOME"] = tempfile.mkdtemp(prefix="verdict-mock-")
    os.environ["COFFEE_AGENT_TEST_MODE"] = "1"
    os.environ.pop("GEMINI_API_KEY", None)

import quick_answers  # noqa: E402
import verdict  # noqa: E402
from answer_cache import AnswerCache  # noqa: E402
from verdict_corpus import CORPUS  # noqa: E402

TODAY = "2026-10-11"
YES_STANCE, NO_STANCE = {"best", "ok"}, {"no", "green"}
TAUS = [round(0.50 + i / 100, 2) for i in range(50)]          # 0.50 … 0.99
L2_ASSUMED = 3000.0          # ms — สมมติฐานในสคริปต์ (AI ตอบ ~3 วินาที)
L2_LIVE = (13.7, 13.6, 11.4)  # วินาที — วัดจริงกับ Gemini 11 ต.ค. 2569 (3 คำถาม, 4 requests) โดย AI
COST_AI = 0.1                # บาท/คำถาม — ค่าประมาณในสคริปต์ (ไม่ใช่บิลจริง · โควตาฟรีจริงคือ 0 บาท)
FLOOR_RATIO = 0.8            # --check: ความครอบคลุมต้อง ≥ 80% ของค่าที่ fit ได้ (กันข้อมูล/alias หายแล้วเงียบ)


def arg(name: str, default=None, cast=float):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv) and not sys.argv[i + 1].startswith("--"):
            return cast(sys.argv[i + 1])
    return default


def holdout(i: int) -> bool:
    """แบ่งแบบตายตัว: ทุกข้อที่ 3 (index 2, 5, 8, …) = holdout ไม่ใช้ตอน fit"""
    return i % 3 == 2


def correct(truth: str, stance: str | None) -> bool:
    return (truth == "yes" and stance in YES_STANCE) or (truth == "no" and stance in NO_STANCE)


# ---------------------------------------------------------------- เตรียมข้อมูลของแต่ละข้อ (ไม่ขึ้นกับ w, τ)
def known_labels() -> set:
    from retrieval import load_pack
    return {c.label for c in load_pack(DATA / "coffee")}


def prepare() -> list[dict]:
    """คัดกรอง + ช่องข้อมูล + ประตูส่วนที่ไม่ขึ้นกับ w (ชัด/สด/ไม่ขัด) + การ์ดในเครื่อง + ชุดเตรียมล่วงหน้า"""
    quick_answers.bind(DATA)
    labels = known_labels()
    seed = AnswerCache(DATA / "answer_seed.json", writable=False)       # อ่านอย่างเดียว
    valid = lambda e: all(lb in labels for lb in e.get("sources", []))   # noqa: E731 — แทน server.fresh_entry (ไม่เช็ก digest)
    items = []
    for i, (q, lang, truth, note, group) in enumerate(CORPUS):
        c = verdict.classify(q)
        fx = verdict.facts(q, lang)
        g = verdict.gate(fx, labels, tau=0.0) if fx else {"fail": ["none"]}
        static_ok = bool(fx) and not [f for f in g["fail"] if f != "conf"]
        seed_hit = bool(seed.get(lang, q, valid) or seed.similar(lang, q, quick_answers.anchors, valid))
        items.append({"i": i, "q": q, "lang": lang, "truth": truth, "note": note, "group": group,
                      "closed": c["type"] == "closed", "reason": c["reason"], "fx": fx,
                      "feat": (fx["s"], fx["margin"], fx["m"], fx["t"]) if fx else None,
                      "data_stance": fx["stance"] if fx else None, "static_ok": static_ok,
                      "static_fail": [f for f in g["fail"] if f != "conf"],
                      "card": quick_answers.answer(q, lang) is not None, "seed": seed_hit,
                      "hold": holdout(i)})
    return items


def conf_of(it: dict, w: list) -> float:
    return verdict.confidence(*it["feat"], w=w) if it["feat"] else 0.0


def stance(it: dict, w: list, tau: float) -> str | None:
    """stance ของจังหวะแรก — เหมือน verdict.decide แต่ใช้ w, τ ที่ส่งมา · None = ปลายเปิด"""
    if not it["closed"]:
        return None
    if it["static_ok"] and conf_of(it, w) >= tau:
        return it["data_stance"]
    return "check"


def cover_risk(items: list[dict], w: list, tau: float) -> dict:
    n = len(items)
    fast = [it for it in items if stance(it, w, tau) not in (None, "check")]
    wrong = [it for it in fast if not correct(it["truth"], it["data_stance"])]
    flips = [it for it in wrong if it["truth"] != "depends"]                 # yes↔no สลับขั้วจริง ๆ
    return {"n": n, "fast": len(fast), "wrong": len(wrong), "flips": len(flips),
            "C": len(fast) / n if n else 0.0, "R": len(wrong) / len(fast) if fast else 0.0,
            "wrong_items": wrong}


def ece(items: list[dict], w: list, bins: int = 10) -> tuple[float, list]:
    """ความมั่นใจตรงกับความถูกจริงไหม — ทุกข้อปลายปิดที่มีช่องข้อมูล (ไม่สนว่าผ่านประตูไหม):
    conf = ความน่าจะเป็นที่คำตอบจากช่องข้อมูลถูก · acc = สัดส่วนที่ถูกจริงในช่องนั้น"""
    rows = [(conf_of(it, w), correct(it["truth"], it["data_stance"])) for it in items if it["closed"] and it["fx"]]
    if not rows:
        return 0.0, []
    table, total = [], 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = [(c, ok) for c, ok in rows if lo <= c < hi or (b == bins - 1 and c == 1.0)]
        if not sel:
            continue
        conf_b = sum(c for c, _ in sel) / len(sel)
        acc_b = sum(ok for _, ok in sel) / len(sel)
        total += len(sel) / len(rows) * abs(acc_b - conf_b)
        table.append((lo, hi, len(sel), conf_b, acc_b))
    return total, table


def tau_star(items: list[dict], w: list, eps: float) -> tuple[float | None, dict | None]:
    """τ* = argmax C(τ) โดย R(τ) ≤ ε · C เท่ากันหลายค่า → เลือกค่ากลางของช่วงนั้น (ห่างขอบทั้งสองข้าง)"""
    best_c, taus = -1.0, []
    for tau in TAUS:
        r = cover_risk(items, w, tau)
        if r["fast"] and r["R"] <= eps:
            if r["C"] > best_c + 1e-12:
                best_c, taus = r["C"], [tau]
            elif abs(r["C"] - best_c) < 1e-12:
                taus.append(tau)
    if not taus:
        return None, None
    tau = taus[len(taus) // 2]
    return tau, cover_risk(items, w, tau)


# ---------------------------------------------------------------- 2) หา w, τ
def weight_grid(step: float = 0.05):
    k = round(1 / step)
    for a in range(k + 1):
        for b in range(k + 1 - a):
            for c in range(k + 1 - a - b):
                d = k - a - b - c
                yield [round(a * step, 2), round(b * step, 2), round(c * step, 2), round(d * step, 2)]


def fit(items: list[dict], eps: float) -> dict:
    """grid w (≥ 0, Σ = 1, ทีละ 0.05) × τ (0.50–0.99) — สูงสุด C บน train โดย R ≤ ε
    เสมอกัน → ECE ต่ำกว่า → น้ำหนัก margin (w2) มากกว่า → w ที่ไม่ต้องพึ่ง t (w4) มาก"""
    train = [it for it in items if not it["hold"]]
    best = None
    for w in weight_grid():
        tau, r = tau_star(train, w, eps)
        if tau is None:
            continue
        e, _ = ece(train, w)
        key = (round(r["C"], 6), -round(e, 6), w[1], -w[3])
        if best is None or key > best[0]:
            best = (key, w, tau)
    if best is None:
        return {}
    _, w, tau = best
    return {"w": w, "tau": tau}


# ---------------------------------------------------------------- 3) เวลา + เส้นทาง (ตาม server._chat)
def timings(items: list[dict], reps: int = 30) -> dict:
    """วัดเวลาจริงของฟังก์ชันในเครื่อง (ms/คำถาม) ด้วย time.perf_counter ซ้ำหลายรอบ"""
    labels = known_labels()
    seed = AnswerCache(DATA / "answer_seed.json", writable=False)
    valid = lambda e: all(lb in labels for lb in e.get("sources", []))   # noqa: E731
    qs = [(it["q"], it["lang"]) for it in items]

    def per_q(fn) -> float:
        fn(*qs[0])                                    # อุ่นเครื่อง
        t0 = time.perf_counter()
        for _ in range(reps):
            for q, lg in qs:
                fn(q, lg)
        return (time.perf_counter() - t0) * 1000 / (reps * len(qs))

    return {"decide": per_q(lambda q, lg: verdict.decide(q, lg, labels)),
            "card": per_q(lambda q, lg: quick_answers.answer(q, lg)),
            "seed": per_q(lambda q, lg: seed.get(lg, q, valid) or seed.similar(lg, q, quick_answers.anchors, valid)),
            "reps": reps}


def route(it: dict, w: list, tau: float) -> tuple[int, bool]:
    """ชั้นที่จบ (0 การ์ด · 1 ชุดเตรียมล่วงหน้า · 2 AI) + ล็อกได้ไหม — ตาม server._chat (มีคีย์ · คำถามแรก · cache ผู้ใช้ว่าง)"""
    st = stance(it, w, tau)
    locked = st not in (None, "check")
    closed = it["closed"]
    want_ai = closed and ((locked and it["reason"]) or (not locked and bool(it["fx"])))
    if not want_ai and it["card"]:
        return 0, locked
    if not want_ai and it["seed"]:
        return 1, locked
    return 2, locked


def latency(items: list[dict], w: list, tau: float, tm: dict, l2: float) -> dict:
    """E[L], E[cost], p_i, TTV, TTC ของคลังคำถามทั้งชุด (เทียบกับ ref = ส่งทุกข้อให้ AI)"""
    L = {0: tm["decide"] + tm["card"], 1: tm["decide"] + tm["seed"], 2: tm["decide"] + l2}
    layers, ttv, ttc, ttv_l, ttv_d = [], [], [], [], []
    for it in items:
        layer, locked = route(it, w, tau)
        layers.append(layer)
        ttc.append(L[layer])
        if it["closed"]:
            # ล็อกได้ = เห็นคำตอบแรกทันทีที่ decide เสร็จ · เลื่อน = รอ AI (ถ้าจบที่การ์ด/ชุดเตรียม = คำตอบนั้นแหละ)
            ttv.append(tm["decide"] if locked else L[layer])
            (ttv_l if locked else ttv_d).append(ttv[-1])
    n = len(items)
    p = {i: layers.count(i) / n for i in (0, 1, 2)}
    el = sum(p[i] * L[i] for i in p)
    cost = p[2] * COST_AI
    mean = lambda xs: sum(xs) / len(xs) if xs else 0.0   # noqa: E731
    return {"p": p, "L": L, "EL": el, "cost": cost, "ttv": mean(ttv), "ttc": mean(ttc),
            "ttv_locked": mean(ttv_l), "ttv_deferred": mean(ttv_d), "n_locked": len(ttv_l), "n_deferred": len(ttv_d),
            "L_ref": tm["decide"] + l2, "cost_ref": COST_AI}


def utility(cr: dict, lat: dict, ai_acc: float, lam1: float, lam2: float) -> dict:
    """Acc = (ตอบจังหวะแรกถูก + ai_acc × ข้อที่เลื่อนไปให้ AI) / N — ai_acc เป็นสมมติฐาน (ยังไม่มีชุดตัดสินคำตอบ AI)"""
    n = cr["n"]
    acc = ((cr["fast"] - cr["wrong"]) + ai_acc * (n - cr["fast"])) / n
    u = acc - lam1 * lat["EL"] / lat["L_ref"] - lam2 * lat["cost"] / lat["cost_ref"]
    return {"acc": acc, "U": u, "acc_ref": ai_acc, "U_ref": ai_acc - lam1 - lam2}


# ---------------------------------------------------------------- 4) log การใช้งานจริง
def read_log(path: Path) -> list[dict]:
    try:
        return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except (OSError, ValueError):
        return []


def summarize_log(rows: list[dict]) -> dict:
    mean = lambda xs: sum(xs) / len(xs) if xs else None   # noqa: E731
    n = len(rows)
    out = {"n": n}
    if not n:
        return out
    out["p"] = {i: sum(1 for r in rows if r.get("layer") == i) / n for i in (0, 1, 2)}
    out["L"] = {i: mean([r["ttc_ms"] for r in rows if r.get("layer") == i and r.get("ttc_ms") is not None])
                for i in (0, 1, 2)}
    out["L2_real"] = mean([r["ttc_ms"] for r in rows if r.get("kind") == "ai" and r.get("ttc_ms") is not None])
    out["n_real_ai"] = sum(1 for r in rows if r.get("kind") == "ai")
    out["ttv"] = mean([r["ttv_ms"] for r in rows if r.get("ttv_ms") is not None])
    out["ttc"] = mean([r["ttc_ms"] for r in rows if r.get("ttc_ms") is not None])
    closed = [r for r in rows if r.get("type") == "closed"]
    out["closed"] = len(closed)
    out["C"] = sum(1 for r in closed if r.get("locked")) / len(closed) if closed else None
    expl = [r for r in rows if r.get("consistent") is not None]
    out["explained"] = len(expl)
    out["consistency"] = sum(1 for r in expl if r["consistent"]) / len(expl) if expl else None
    out["calls"] = sum(r.get("calls", 0) or 0 for r in rows)
    return out


# ---------------------------------------------------------------- 5) เดิน flow จริงด้วย AI จำลอง
def mock_run(items: list[dict]) -> dict:
    """server.Session ในโหมดทดสอบ (AI จำลอง) ทุกข้อในคลัง — โฟลเดอร์ผู้ใช้ชั่วคราว (ตั้งไว้ตอนเริ่มไฟล์)"""
    import config
    home = Path(os.environ.get("COFFEE_AGENT_HOME", ""))
    if not os.environ.get("COFFEE_AGENT_HOME") or config.USER_DIR != home.resolve():
        raise SystemExit("--mock ต้องรันแยก (python eval_verdict.py --mock) เพื่อให้ใช้โฟลเดอร์ชั่วคราวเท่านั้น")
    import server
    tmp = config.USER_DIR
    s = server.Session()
    s.tracer = server.CollectingTracer(tmp / "logs")
    s.cache = AnswerCache(tmp / "answer_cache.json")
    s.quota = server.QuotaTracker(tmp / "quota.json", server.MODEL_CHAIN)
    s.metrics_file = tmp / "verdict_log.jsonl"
    s.feedback_file = tmp / "feedback.jsonl"
    s.set_test_mode(True)
    rows = []
    for it in items:
        s.lang = it["lang"] if it["lang"] in server.LANGUAGES else "th"
        if s.agent is not None:
            s.agent.stm.turns.clear()                # ทุกข้อ = คำถามแรกของบทสนทนา
        r = s.chat(it["q"])
        v, v2 = r.get("verdict") or {}, r.get("verdict2")
        rows.append({"q": it["q"], "kind": r.get("kind", "error"), "stance": v.get("stance"),
                     "locked": bool(v.get("locked")), "v2": v2, "error": r.get("error")})
    log = read_log(tmp / "verdict_log.jsonl")
    leaked = any(it["q"] in json.dumps(row, ensure_ascii=False) for row in log for it in items)
    expl = [r for r in rows if r["v2"] and r["kind"] == "test"]
    agree = [r for r in expl if r["v2"].get("consistent")]
    ai_words = {}
    for r in expl:
        ai_words[r["v2"].get("ai") or "-"] = ai_words.get(r["v2"].get("ai") or "-", 0) + 1
    return {"rows": rows, "log": summarize_log(log), "explained": len(expl), "agree": len(agree),
            "ai_words": ai_words, "errors": [r for r in rows if r["error"]], "leaked": leaked,
            "home": str(tmp)}


# ---------------------------------------------------------------- รายงาน
def load_weights() -> dict:
    W = verdict.load(DATA)
    meta = {}
    try:
        meta = json.loads(WEIGHTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {"w": list(W["w"]), "tau": W["tau"], "eps": W.get("eps", 0.05), "meta": meta,
            "source": "data/verdict_weights.json" if meta else "verdict.DEFAULT (ยังไม่มีไฟล์)"}


def pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def fmt_cr(r: dict) -> str:
    return f"C = {r['fast']}/{r['n']} = {pct(r['C'])} · R = {r['wrong']}/{r['fast']} = {pct(r['R'])} (สลับขั้ว yes↔no {r['flips']})"


def rule_issues(items: list[dict]) -> list[dict]:
    """ข้อที่ช่องข้อมูล/กฎให้คำตอบผิดทั้งที่ผ่านเงื่อนไขอื่นของประตู (ชัด สด ไม่ขัด) — ปรับ w/τ แก้ไม่ได้จริง"""
    return [it for it in items if it["closed"] and it["static_ok"] and not correct(it["truth"], it["data_stance"])]


def report(items: list[dict], W: dict, eps: float, l2: float, ai_acc: float, lam1: float, lam2: float,
           log: dict | None = None, mock: dict | None = None) -> str:
    w, tau = W["w"], W["tau"]
    out = []
    p = out.append
    hold = [it for it in items if it["hold"]]
    train = [it for it in items if not it["hold"]]
    full = cover_risk(items, w, tau)
    e, table = ece(items, w)
    from collections import Counter
    lab = Counter(it["truth"] for it in items)
    p("รายงานตอบ 2 จังหวะ (Verdict-First · v8) — python eval_verdict.py")
    p(f"วันที่ {TODAY} · คลังคำถาม tests/verdict_corpus.py {len(items)} ข้อ (yes {lab['yes']} · no {lab['no']} · "
      f"depends {lab['depends']}) · คำตอบจริงตั้งโดย AI จากแนวปฏิบัติทั่วไป — ผู้พัฒนา ควรทวน")
    p(f"น้ำหนัก w = {w} · τ = {tau:.2f} · ε = {eps:.2f} · ที่มา: {W['source']}")
    p("")
    p("1) ความครอบคลุม / ความเสี่ยง (จังหวะแรก)")
    p(f"   ทั้งชุด   {fmt_cr(full)}")
    p(f"   train    {fmt_cr(cover_risk(train, w, tau))}")
    p(f"   holdout  {fmt_cr(cover_risk(hold, w, tau))}   (ทุกข้อที่ 3 · ไม่ได้ใช้ตอน fit)")
    miss_cls = [it for it in items if not it["closed"]]
    if miss_cls:
        p(f"   คัดกรองพลาด (คำถามปลายปิดแต่ classify ว่าเปิด): {len(miss_cls)} ข้อ — " +
          " · ".join(repr(it["q"]) for it in miss_cls))
    p("")
    p("2) ข้อที่ตอบจังหวะแรกผิด (ฟีเจอร์ s, s1−s2, m, t → conf)")
    for it in full["wrong_items"]:
        f = it["feat"]
        p(f"   ✗ {it['q']!r} จริง={it['truth']} ระบบ={it['data_stance']} · s={f[0]} m1−m2={f[1]} m={f[2]} t={f[3]}"
          f" conf={conf_of(it, w):.2f} · {it['note']}")
    if not full["wrong_items"]:
        p("   (ไม่มี)")
    p("")
    p("3) เส้นความครอบคลุม–ความเสี่ยง ตาม τ (w ปัจจุบัน)")
    p("   τ      C        R        N_fast  ผิด")
    for t in TAUS:
        if round(t * 100) % 5 == 0 or abs(t - tau) < 1e-9:
            r = cover_risk(items, w, t)
            p(f"   {t:.2f}  {pct(r['C']):>7}  {pct(r['R']):>7}  {r['fast']:>6}  {r['wrong']:>3}" + ("  ← τ ปัจจุบัน" if abs(t - tau) < 1e-9 else ""))
    for ep in sorted({eps, 0.01}):
        ts, r = tau_star(items, w, ep)
        p(f"   τ* (ε = {ep:.2f}) = " + (f"{ts:.2f} → {fmt_cr(r)}" if ts is not None else "ไม่มี τ ไหนทำได้ (ความเสี่ยงเกิน ε ทุกค่า)"))
    p("")
    p(f"4) ECE (10 ช่อง · ทุกข้อปลายปิดที่มีช่องข้อมูล · conf = โอกาสที่คำตอบจากช่องข้อมูลถูก) = {e:.3f}")
    p("   ช่อง        n    conf เฉลี่ย  ถูกจริง")
    for lo, hi, n, cb, ab in table:
        p(f"   {lo:.1f}–{hi:.1f}  {n:>4}   {cb:.3f}       {ab:.3f}")
    p("")
    tm = timings(items)
    meas_l2 = None
    if log and log.get("L2_real"):
        meas_l2 = log["L2_real"]
    live = sum(L2_LIVE) / len(L2_LIVE) * 1000
    scen = [("สมมติฐานสคริปต์ 3 วินาที", l2), (f"วัดจริง Gemini n={len(L2_LIVE)} (11 ต.ค. 2569)", live)]
    if meas_l2:
        scen.append((f"วัดจริงจาก log n={log['n_real_ai']}", meas_l2))
    p(f"5) เวลาในเครื่อง (วัดจริง · perf_counter × {tm['reps']} รอบ × {len(items)} ข้อ)")
    p(f"   decide (ขั้น 1–3) {tm['decide']:.3f} ms · การ์ดในเครื่อง {tm['card']:.3f} ms · ชุดเตรียมล่วงหน้า (L1) {tm['seed']:.3f} ms")
    p(f"   L2 (AI) ไม่ได้วัดในเครื่องนี้ — ใช้ทั้ง 2 สถานการณ์ด้านล่าง · ค่าใช้จ่าย c2 = {COST_AI} บาท/คำถาม (ค่าประมาณในสคริปต์)")
    lat0 = latency(items, w, tau, tm, l2)
    p(f"   สัดส่วนเส้นทาง p0 การ์ดในเครื่อง {pct(lat0['p'][0])} · p1 ชุดเตรียม/cache {pct(lat0['p'][1])} · p2 AI {pct(lat0['p'][2])}")
    p(f"   ข้อสมมติ: ผู้ใช้มีคีย์ · เป็นคำถามแรกของบทสนทนา · cache ผู้ใช้ว่าง (ชุดเตรียมล่วงหน้าใช้ของจริงแบบอ่านอย่างเดียว)")
    for name, l2v in scen:
        lat = latency(items, w, tau, tm, l2v)
        u = utility(full, lat, ai_acc, lam1, lam2)
        p(f"   ── L2 = {l2v / 1000:.1f} s ({name})")
        p(f"      E[L] = {lat['EL']:.0f} ms  (ref ส่งทุกข้อให้ AI {lat['L_ref']:.0f} ms · ลดลง {pct(1 - lat['EL'] / lat['L_ref'])})")
        p(f"      E[cost] = {lat['cost']:.3f} บาท/คำถาม  (ref {lat['cost_ref']:.3f} · ประมาณ)")
        p(f"      TTV เฉลี่ย (ปลายปิด) = {lat['ttv']:.0f} ms — ล็อกได้ {lat['n_locked']} ข้อ {lat['ttv_locked']:.2f} ms ·"
          f" เลื่อน {lat['n_deferred']} ข้อ {lat['ttv_deferred']:.0f} ms · TTC เฉลี่ย (ทุกข้อ) = {lat['ttc']:.0f} ms")
        p(f"      U = {u['U']:.3f}  (Acc {u['acc']:.3f} · ref U {u['U_ref']:.3f} · Acc ref {u['acc_ref']:.2f})")
    p(f"   U: λ1 = {lam1} · λ2 = {lam2} · Acc ของคำตอบ AI สมมติ = {ai_acc} (--ai-acc) — ยังไม่มีชุดตัดสินคำตอบ AI จริง")
    p("")
    p("6) ความสอดคล้อง (คำอธิบายของ AI ไปทางเดียวกับคำตอบแรก) = N_agree / N_explained")
    if mock:
        p(f"   AI จำลอง (--mock): {mock['agree']}/{mock['explained']} = {pct(mock['agree'] / mock['explained'] if mock['explained'] else None)}"
          f" · คำ VERDICT ของ AI {mock['ai_words']} · error {len(mock['errors'])} ข้อ")
        lg = mock["log"]
        if lg.get("n"):
            p(f"   log จาก flow จำลอง: {lg['n']} แถว · p0/p1/p2 = {pct(lg['p'][0])}/{pct(lg['p'][1])}/{pct(lg['p'][2])}"
              f" · C จริง {pct(lg['C'])} · ไม่มีข้อความคำถามใน log: {'ใช่' if not mock['leaked'] else 'ไม่ — รั่ว!'}")
        p("   หมายเหตุ: AI จำลองทำตามบรรทัด VERDICT ที่สั่งเสมอ → ตัวเลขนี้ตรวจ \"ท่อ\" ไม่ได้วัดคุณภาพ AI จริง")
    if log and log.get("n"):
        p(f"   ใช้งานจริง (--log): {pct(log['consistency'])} จาก {log['explained']} คำตอบที่ AI อธิบาย")
    if not mock and not (log and log.get("n")):
        p("   ยังไม่ได้วัด — รัน --mock (ท่อ) หรือ --log (ใช้งานจริง)")
    if log is not None:
        p("")
        p("7) log การใช้งานจริง (--log)")
        if not log.get("n"):
            p("   ไม่มีแถว (ยังไม่มีการใช้งานจริง หรือไฟล์ไม่อยู่)")
        else:
            p(f"   {log['n']} คำถาม · ปลายปิด {log['closed']} · ล็อกได้ {pct(log['C'])} · requests รวม {log['calls']}")
            p(f"   p0/p1/p2 = {pct(log['p'][0])}/{pct(log['p'][1])}/{pct(log['p'][2])}")
            p("   L0/L1/L2 (ms) = " + " / ".join("—" if log['L'][i] is None else f"{log['L'][i]:.0f}" for i in (0, 1, 2))
              + f" · AI จริง {log['n_real_ai']} แถว")
            p(f"   TTV เฉลี่ย {log['ttv'] or 0:.0f} ms · TTC เฉลี่ย {log['ttc'] or 0:.0f} ms")
    p("")
    issues = rule_issues(items)
    p(f"8) ปัญหาที่ช่องข้อมูล/กฎ (ไม่ใช่น้ำหนัก) — ผ่านเงื่อนไขชัด/สด/ไม่ขัด แต่คำตอบจากข้อมูลผิด {len(issues)} ข้อ")
    for it in issues:
        kind = ("จับชื่อพลาด: เทียบ 2 เมล็ดแต่เหลือ 1" if it["group"] == "เทียบ" else
                "สลับขั้ว" if it["truth"] != "depends" else "ข้อมูลฟันธงแต่จริง ๆ ก้ำกึ่ง")
        p(f"   • [{kind}] {it['q']!r} ข้อมูล={it['data_stance']} จริง={it['truth']} — {it['note']}")
    if issues:
        p("   ข้อเสนอ: แก้ที่ข้อมูล — คู่ก้ำกึ่งเพิ่มใน data/verdict_contested.json (ประตูตรวจจะไม่ฟันธง) ·"
          " คู่ที่ข้อมูลสลับขั้วแก้ roast_best/roast_ok ใน data/pairings_*.json แล้ว make_pairings_md.py → embed_kb.py → --fit")
    else:
        p(f"   (คู่ก้ำกึ่งที่ข้อมูลเคยฟันธง → data/verdict_contested.json {len(verdict.CONTESTED)} กฎ · ไม่ฟันธงในจังหวะแรก)")
    meta = W.get("meta") or {}
    if meta.get("fitted"):
        p("")
        p(f"9) ผล --fit ล่าสุด ({meta['fitted']}): train C {pct(meta['train']['C'])} R {pct(meta['train']['R'])} · "
          f"holdout C {pct(meta['holdout']['C'])} R {pct(meta['holdout']['R'])} · {meta.get('note', '')}")
    return "\n".join(out)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """ช่วงความเชื่อมั่น 95% ของสัดส่วน k/n (Wilson) — holdout มีไม่กี่สิบข้อ ผิด 1 ข้อ = หลายเปอร์เซ็นต์"""
    if not n:
        return 0.0, 1.0
    ph = k / n
    mid = (ph + z * z / (2 * n)) / (1 + z * z / n)
    half = z * ((ph * (1 - ph) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    return max(0.0, mid - half), min(1.0, mid + half)


def check(items: list[dict], W: dict, eps: float) -> int:
    w, tau = W["w"], W["tau"]
    full = cover_risk(items, w, tau)
    hold = cover_risk([it for it in items if it["hold"]], w, tau)
    e, _ = ece(items, w)
    meta = W.get("meta") or {}
    floor = FLOOR_RATIO * meta.get("full", {}).get("C", 0.0) if meta.get("full") else 0.0
    floor = max(floor, 1 / len(items))                      # อย่างน้อยต้องตอบจังหวะแรกได้ 1 ข้อ
    bad = []
    if full["R"] > eps:
        bad.append(f"R ทั้งชุด {pct(full['R'])} > ε")
    if hold["R"] > eps:
        bad.append(f"R holdout {pct(hold['R'])} > ε")
    if full["C"] < floor:
        bad.append(f"C {pct(full['C'])} < เกณฑ์ {pct(floor)}")
    lo, hi = wilson(hold["wrong"], hold["fast"])
    print(f"C {pct(full['C'])} · R {pct(full['R'])} (holdout C {pct(hold['C'])} R {pct(hold['R'])}"
          f" ช่วง 95% {pct(lo)}–{pct(hi)} จาก {hold['fast']} ข้อ) · τ {tau:.2f} · ECE {e:.3f} · ε {eps:.2f}"
          + (" · " + "; ".join(bad) if bad else ""))
    return 1 if bad else 0


def main() -> int:
    W = load_weights()
    eps = arg("--eps", W.get("eps", 0.05) if W["meta"] else 0.05)
    l2 = arg("--l2", L2_ASSUMED)
    ai_acc = arg("--ai-acc", 0.9)
    lam1, lam2 = arg("--lam1", 0.1), arg("--lam2", 0.1)
    items = prepare()

    if "--check" in sys.argv:
        return check(items, W, eps)

    if "--fit" in sys.argv:
        got = fit(items, eps)
        if not got:
            print(f"ไม่มี w, τ ไหนทำให้ R ≤ {eps} บน train ได้เลย — ไม่เขียนไฟล์ (ดูหัวข้อ 8: ต้องแก้ข้อมูล)")
            return 1
        w, tau = got["w"], got["tau"]
        tr = cover_risk([it for it in items if not it["hold"]], w, tau)
        ho = cover_risk([it for it in items if it["hold"]], w, tau)
        fu = cover_risk(items, w, tau)
        e, _ = ece(items, w)
        issues = rule_issues(items)
        note = (f"grid w step 0.05 × τ 0.50–0.99 · train = {tr['n']} ข้อ, holdout = ทุกข้อที่ 3 ({ho['n']} ข้อ) · "
                f"ECE ทั้งชุด {e:.3f} · s และ m คงที่ (=1) ในทุกข้อที่ผ่านเงื่อนไขอื่นของประตู จึงแยกถูก/ผิดด้วย s1−s2 และ t เท่านั้น · "
                f"ปัญหาที่ข้อมูล/กฎ {len(issues)} ข้อ" + (" แก้ด้วยน้ำหนักไม่ได้ — ดู eval_verdict.py หัวข้อ 8" if issues else
                f" (แก้ที่ข้อมูลแล้ว: verdict_contested.json {len(verdict.CONTESTED)} กฎ + espresso รับ Italian) · "
                "ผิด 0 ข้อทั้ง train/holdout → หลายชุดน้ำหนักได้ coverage สูงสุดเท่ากัน เลือกตัวที่ ECE ต่ำสุด · "
                "ข้อควรระวัง: กฎ contested เขียนหลังเห็นข้อผิดในชุดนี้ holdout จึงไม่อิสระเต็มที่"))
        out = {"w": w, "tau": tau, "eps": eps, "fitted": TODAY, "n": len(items),
               "train": {"C": round(tr["C"], 4), "R": round(tr["R"], 4), "n": tr["n"]},
               "holdout": {"C": round(ho["C"], 4), "R": round(ho["R"], 4), "n": ho["n"]},
               "full": {"C": round(fu["C"], 4), "R": round(fu["R"], 4)}, "ece": round(e, 4), "note": note}
        WEIGHTS.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"เขียน {WEIGHTS.relative_to(ROOT)}: w = {w} · τ = {tau:.2f} · ε = {eps}")
        print(f"  train   {fmt_cr(tr)}\n  holdout {fmt_cr(ho)}\n  ทั้งชุด  {fmt_cr(fu)} · ECE {e:.3f}")
        W = load_weights()

    log = None
    if "--log" in sys.argv:
        path = arg("--log", None, cast=str)
        if not path:
            import config                                   # อ่านอย่างเดียว
            path = config.USER_DIR / "verdict_log.jsonl"
        log = summarize_log(read_log(Path(path)))
        log["path"] = str(path)
    mock = mock_run(items) if "--mock" in sys.argv else None

    text = report(items, W, eps, l2, ai_acc, lam1, lam2, log, mock)
    print(text)
    if "--out" in sys.argv:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(text + "\n", encoding="utf-8")
        print(f"\nเขียนรายงานลง {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
