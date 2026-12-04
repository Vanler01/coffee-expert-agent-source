"""ตรวจทุกอย่างในคำสั่งเดียว — แนวเดียวกับ `npm run check` ของ KitchenFlow · ไม่ใช้เน็ต ไม่กินโควตา รันกี่รอบก็ได้

    python check.py

1. unit test ทั้งหมด (AI ใช้ตัวจำลอง เทสต์ถูกบล็อกไม่ให้ยิง API จริง)
2. bench: คลังคำถาม → เลือกทางถูกไหม + RAG ค้นเจอหัวข้อถูกไหม · ตอบ 2 จังหวะ: ความเสี่ยง/ความครอบคลุมของคำตอบแรก (eval_verdict.py --check)
3. compile ทุกไฟล์ .py · node --check ไฟล์ JS ของหน้าเว็บ · ข้อความ i18n ครบทุกภาษา
4. ลองทั้ง flow ผ่าน server ด้วย AI จำลอง (โหมดทดสอบ): ตอบทันที / คิดสูตร / AI / ที่มา / /flavors.json
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable
results: list[tuple[str, bool, str]] = []


def step(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'✅' if ok else '❌'} {name}" + (f" — {detail}" if detail else ""), flush=True)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, **kw)


def tea_history_ok() -> tuple[bool, str]:
    try:
        h = json.loads((ROOT / "data" / "tea_history.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, f"อ่านไม่ได้: {e}"
    conf = {"documented", "traditional", "disputed"}
    ids = [n.get("id") for n in h.get("nodes", [])]
    bad = []
    if len(ids) != len(set(ids)):
        bad.append("id ซ้ำ")
    for n in h.get("nodes", []):
        if n.get("confidence") not in conf or not n.get("sources") or not n.get("th") or not n.get("en"):
            bad.append(f"โหนด {n.get('id')}")
    for e in h.get("edges", []):
        if e.get("from") not in ids or e.get("to") not in ids or e.get("confidence") not in conf:
            bad.append(f"เส้น {e.get('from')}→{e.get('to')}")
    for w in h.get("words", []):
        if not w.get("sources"):
            bad.append(f"คำ {w.get('form')}")
    if not h.get("handwritten_diff_th"):
        bad.append("ไม่มี handwritten_diff_th")
    detail = f"{len(ids)} โหนด · {len(h.get('edges', []))} เส้น · {len(h.get('words', []))} คำ"
    return not bad, detail + (f" · ผิด: {', '.join(bad[:5])}" if bad else "")


def main() -> int:
    r = run([PY, "-m", "unittest", "discover", "tests"])
    last = (r.stderr.strip().splitlines() or [""])
    ran = next((ln for ln in last if ln.startswith("Ran ")), "")
    step("unit tests", r.returncode == 0, ran + ("" if r.returncode == 0 else " · " + last[-1]))

    r = run([PY, "bench.py", "--fail"])
    step("bench (เลือกทาง + RAG)", r.returncode == 0, " · ".join(" ".join(ln.split())
                                                            for ln in r.stdout.splitlines()[:3]))
    if r.returncode:
        print(r.stdout)

    # v8: ประตูตรวจของคำตอบแรก — ความเสี่ยง ≤ ε ทั้งชุดและ holdout + ความครอบคลุมไม่ตกจากที่ fit ไว้ (tests/verdict_corpus.py)
    r = run([PY, "eval_verdict.py", "--check"])
    step("ตอบ 2 จังหวะ (Verdict-First)", r.returncode == 0,
         (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:]])[-1])

    r = run([PY, "-m", "compileall", "-q", ".", "-x", r"\.venv|build"])
    step("compile .py", r.returncode == 0, r.stdout.strip()[:200])

    r = run([PY, "check_images.py"])             # รูป/คำบรรยายลักษณะ (ในเครื่อง) · ตรวจกับ Commons จริง: --online
    step("รูป + ลักษณะ", r.returncode == 0, (r.stdout.strip().splitlines() or [""])[-1])
    if r.returncode:
        print(r.stdout)

    node = shutil.which("node")
    if node:
        bad = []
        for f in ("ui/i18n.js", "ui/panels.js", "ui/barista.js", "ui/barista_data.js"):
            if run([node, "--check", f]).returncode:
                bad.append(f)
        html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        script = html[html.rindex("<script>\n") + 9:html.rindex("</script>")]
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tmp:
            tmp.write(script)
        if run([node, "--check", tmp.name]).returncode:
            bad.append("index.html <script>")
        step("JS syntax", not bad, ", ".join(bad))
        r = run([node, "-e", """
const fs=require('fs'); global.window={}; eval(fs.readFileSync('ui/i18n.js','utf8'));
const base=Object.keys(window.I18N.th); const out=[];
for (const [l,p] of Object.entries(window.I18N)) { const m=base.filter(k=>!(k in p)); if (m.length) out.push(l+': '+m.join(',')); }
console.log(JSON.stringify({langs:Object.keys(window.I18N).length, keys:base.length, missing:out}));"""])
        info = json.loads(r.stdout or "{}")
        step("i18n ครบทุกภาษา", r.returncode == 0 and not info.get("missing"),
             f"{info.get('langs')} ภาษา × {info.get('keys')} ข้อความ" + (f" · ขาด {info['missing']}" if info.get("missing") else ""))
        # v9 Barista: ข้อมูลเมนูที่หน้าเว็บใช้ต้องตรงต้นทาง (54/54 มี prep_s) + คิว/parser/ตัวจับเวลา (นาฬิกาปลอม)
        r1 = run([PY, "make_barista_data.py", "--check"])
        r2 = run([node, "web/test_barista.mjs"]) if r1.returncode == 0 else r1
        last = lambda x: (x.stdout.strip().splitlines() or [x.stderr.strip()[-200:]])[-1]   # noqa: E731
        step("Barista (คิว + parser)", r2.returncode == 0, f"{last(r1)} · {last(r2)}")
        # v11 เครื่องชง: ข้อมูลตรงต้นทาง + schema/ช่วงค่า · ไฟล์ 3D ไวยากรณ์ถูก · brewcalc ทุกชุดค่าไม่หลุดช่วง
        r1 = run([PY, "make_machines_data.py", "--check"])
        bad3d = [f.name for f in sorted((ROOT / "ui" / "brew3d").glob("*.js")) if run([node, "--check", str(f)]).returncode]
        bad3d += [f for f in ("ui/brewcalc.js", "ui/machines_data.js") if run([node, "--check", f]).returncode]
        r2 = run([node, "web/test_brewcalc.mjs"]) if r1.returncode == 0 and not bad3d else r1
        r3 = run([node, "web/test_labels.mjs"])          # v11.1 วางป้ายเส้นชี้ไม่ทับกัน (plan §4.11.2)
        step("เครื่องชง (ข้อมูล + brewcalc + เส้นชี้ + 3D)", r1.returncode == 0 and not bad3d and r2.returncode == 0 and r3.returncode == 0,
             f"{last(r1)} · {last(r2)} · {last(r3)}" + (f" · syntax ผิด {bad3d}" if bad3d else ""))
        # v10: ประวัติชา — โครงสร้างถูก (id ไม่ซ้ำ · เส้นชี้โหนดที่มี · confidence · ทุกโหนด/คำมีแหล่ง) · URL จริงตรวจด้วย check_sources.py (ใช้เน็ต)
        step("ประวัติชา (tea_history.json)", *tea_history_ok())
        import globe_data_check as gdc   # plan §4.9 R6: schema · ทะเล · ครบ origin · คำแปลครบ/ไม่ค้าง
        ok_g, info_g, probs_g = gdc.run()
        step("ลูกโลก 3D (ข้อมูล + คำแปล)", ok_g, info_g + ("" if ok_g else " · " + " · ".join(probs_g[:3])))
    else:
        step("JS / i18n", True, "ข้าม — ไม่มี node ในเครื่องนี้")

    # เว็บเวอร์ชัน: JS ต้องให้ผลตรงกับ Python ทุกข้อ + หลังบ้านเว็บทำงานถูก (Gemini จำลอง)
    if node and (ROOT / "web" / "test_engine.mjs").exists():
        r = run([PY, "web/export_data.py"])
        r1 = run([node, "web/test_engine.mjs"]) if r.returncode == 0 else r
        r2 = run([node, "web/test_backend.mjs"]) if r1.returncode == 0 else r1
        last = lambda x: (x.stdout.strip().splitlines() or [x.stderr.strip()[-200:]])[-1]   # noqa: E731
        step("เว็บ (JS = Python)", r2.returncode == 0, f"{last(r1)} · หลังบ้าน {last(r2)}")

    # ลอง flow จริงผ่าน Session ด้วย AI จำลอง ในโฟลเดอร์ชั่วคราว (ไม่แตะ .env / cache / โควตาของจริง)
    r = run([PY, "-c", """
import json, tempfile
from pathlib import Path
import server
from answer_cache import AnswerCache
tmp = Path(tempfile.mkdtemp())
s = server.Session()
s.tracer = server.CollectingTracer(tmp)
s.cache = AnswerCache(tmp / 'c.json'); s.quota = server.QuotaTracker(tmp / 'q.json', server.MODEL_CHAIN)
s.set_test_mode(True)
out = {}
out['local'] = s.chat('อยากชงโคลด์บรูว์ ใช้อัตราส่วนเท่าไหร่')['kind']
out['calc'] = s.chat('กาแฟ 20 กรัม ดริป ใช้น้ำเท่าไหร่')['kind']
r = s.chat('ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ', force_ai=True)
out['ai'] = r['kind']; out['sources'] = len(r['sources'])
out['steps'] = sorted({t['step'] for t in r['trace']})
out['flavors'] = len(json.loads((server.config.DATA_DIR / 'flavors.json').read_text()))
out['seed'] = len(s.seed)
print(json.dumps(out, ensure_ascii=False))
"""], env={**__import__("os").environ, "COFFEE_AGENT_HOME": tempfile.mkdtemp()})
    try:
        o = json.loads(r.stdout.strip().splitlines()[-1])
        ok = (o["local"], o["calc"], o["ai"]) == ("local", "calc", "test") and o["sources"] > 0 \
            and {"planning", "reflection", "output"} <= set(o["steps"])
        step("flow ผ่าน server (AI จำลอง)", ok,
             f"ตอบทันที/คิดสูตร/AI ครบ · ที่มา {o['sources']} · กลิ่นรส {o['flavors'] - 1} · คำตอบเตรียมไว้ {o['seed']} ข้อ")
    except (ValueError, IndexError, KeyError):
        step("flow ผ่าน server (AI จำลอง)", False, (r.stderr or r.stdout)[-300:])

    failed = [n for n, ok, _ in results if not ok]
    print("\n" + ("ผ่านทั้งหมด ✅" if not failed else f"ไม่ผ่าน {len(failed)} ข้อ: {', '.join(failed)}"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
