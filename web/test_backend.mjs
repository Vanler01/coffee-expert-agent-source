// เทสต์หลังบ้านของเว็บ — node web/test_backend.mjs [--live]
// ปกติใช้ Gemini จำลอง (ไม่ใช้เน็ต/โควตา) · --live = ยิง Gemini จริง 1 คำถาม (ใช้คีย์จาก GEMINI_API_KEY ใน env)
import { readFileSync, mkdtempSync, rmSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { create: createEngine } = require("./engine.js");
const { create } = require("./backend.js");

const D = JSON.parse(readFileSync(new URL("./build/data.json", import.meta.url), "utf8"));
const E = createEngine(D);
const mem = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)) }; };
let fail = 0;
const ok = (cond, name, extra = "") => { if (!cond) { fail++; console.log(`✗ ${name} ${extra}`); } else console.log(`✓ ${name}`); };

// embedding จำลอง: เวกเตอร์ทิศเดียวกับหัวข้อแรกที่มีเวกเตอร์ (ไม่นับเป็นคำขอตอบคำถาม)
const isEmbed = (url) => url.includes("batchEmbedContents") || url.endsWith("/v1/embed");
const embedVec = () => {
  const v = D.vectors, bin = Buffer.from(v.q, "base64");
  return Array.from({ length: v.dim }, (_, j) => (bin[j] > 127 ? bin[j] - 256 : bin[j]) / 127 * 3);   // ×3 = ยังไม่ normalize
};
const embedOk = () => ({ ok: true, status: 200, json: async () => ({ embeddings: [{ values: embedVec() }] }) });

// Gemini จำลอง: ตอบตามสคริปต์ ทีละคำขอ (คำขอ embed ตอบเวกเตอร์ให้เอง นับแยกใน fn.embeds)
function fakeGemini(script) {
  const calls = [], embeds = [];
  const fn = async (url, init) => {
    if (isEmbed(url)) { embeds.push({ url, body: JSON.parse(init.body) }); return embedOk(); }
    calls.push({ url, body: JSON.parse(init.body), key: init.headers["x-goog-api-key"] });
    const s = script.shift();
    if (!s) throw new Error("ไม่มีคำตอบในสคริปต์");
    return { ok: s.status === 200, status: s.status, json: async () => s.body };
  };
  fn.calls = calls;
  fn.embeds = embeds;
  return fn;
}
const text = (t) => ({ status: 200, body: { candidates: [{ content: { role: "model", parts: [{ text: t }] }, finishReason: "STOP" }] } });

// 1) ตอบทันที ไม่เรียก Gemini
{
  const f = fakeGemini([]);
  const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
  const r = await B.handle("chat", { message: "อยากชงโคลด์บรูว์ ใช้อัตราส่วนเท่าไหร่" });
  ok(r.kind === "local" && f.calls.length === 0, "ตอบทันทีไม่เรียก API");
}
// 2) AI 1 request + ที่มา + เก็บ cache → ถามซ้ำไม่เรียกอีก
{
  const f = fakeGemini([text("กาแฟโคลอมเบียมีรสสมดุล คาราเมล ถั่ว ช็อกโกแลตนม")]);
  const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
  const r = await B.handle("chat", { message: "ทำไมกาแฟโคลอมเบียถึงหวาน", force_ai: false });
  ok(r.kind === "ai" && f.calls.length === 1, "AI ใช้ 1 request", JSON.stringify(r).slice(0, 200));
  ok(r.sources.length > 0, "มีที่มา");
  const sent = JSON.stringify(f.calls[0].body);
  ok(sent.includes("<knowledge>") && f.calls[0].key === "k", "แนบข้อมูลที่ค้นล่วงหน้า + ส่งคีย์ในหัว");
  await B.handle("reset", {});
  const r2 = await B.handle("chat", { message: "ทำไมกาแฟโคลอมเบียถึงหวานคะ" });
  ok(r2.kind === "cache" && f.calls.length === 1, "ถามซ้ำ (คนละสำนวน) ตอบจาก cache", JSON.stringify(r2).slice(0, 120));
}
// 2b) แต่งตัวเลขที่ไม่มีในข้อมูล → ตรวจในเครื่องจับได้ → ให้แก้ 1 รอบ (เหมือน planning.local_check)
{
  const f = fakeGemini([text("กาแฟโคลอมเบียปลูกที่ความสูง 9,999 เมตร"), text("กาแฟโคลอมเบียมีรสสมดุล")]);
  const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
  const r = await B.handle("chat", { message: "ทำไมกาแฟโคลอมเบียถึงหวาน" });
  ok(r.kind === "ai" && f.calls.length === 2 && r.answer === "กาแฟโคลอมเบียมีรสสมดุล", "ตัวเลขมั่ว → แก้ 1 รอบ");
  ok(JSON.stringify(f.calls[1].body).includes("9999"), "บอกโมเดลว่าเลขไหนไม่มีในข้อมูล");
}
// 3) โควตาหมด (429) → สลับรุ่นอัตโนมัติ
{
  const f = fakeGemini([{ status: 429, body: { error: { message: "quota", details: [{ "@type": "type.googleapis.com/google.rpc.RetryInfo", retryDelay: "30s" }] } } },
    text("ตอบจากรุ่นที่สอง")]);
  const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
  const r = await B.handle("chat", { message: "ทำไมกาแฟเอธิโอเปียถึงมีกลิ่นดอกไม้" });
  ok(r.kind === "ai" && r.notice && f.calls[0].url !== f.calls[1].url, "429 → สลับรุ่น + แจ้งเตือน", JSON.stringify(r).slice(0, 160));
  const q = await B.handle("quota", {});
  ok(q.models[0].cooldown_seconds > 0, "จดว่ารุ่นแรกติดรอ");
}
// 4) คีย์ถูกล็อกโดเมน (403) → บอกให้ใส่คีย์เอง ไม่ล่ม
{
  const f = fakeGemini([{ status: 403, body: { error: { message: "Requests from referer https://evil.example are blocked." } } }]);
  const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
  const r = await B.handle("chat", { message: "ทำไมกาแฟเอธิโอเปียถึงมีกลิ่นดอกไม้" });
  ok(r.need_key && /ล็อก/.test(r.error), "403 referrer → need_key", r.error);
}
// 5) ไม่มีคีย์ → ส่วนในเครื่องยังใช้ได้ ส่วน AI บอกให้ใส่คีย์
{
  const B = create({ lang: "th", D, E, fetchFn: fakeGemini([]), store: mem(), bundledKey: "" });
  ok((await B.handle("chat", { message: "กาแฟ 20 กรัม ดริป ใช้น้ำเท่าไหร่" })).kind === "calc", "ไม่มีคีย์ → คิดสูตรยังได้");
  const r = await B.handle("chat", { message: "ทำไมกาแฟเอธิโอเปียถึงมีกลิ่นดอกไม้" });
  ok(r.need_key, "ไม่มีคีย์ → need_key");
  ok((await B.handle("status", {})).has_key === false, "status has_key=false");
}
// 6) คำตอบเตรียมไว้ (seed) ตอบได้แม้กำลังคุยต่อเนื่อง · โหมดทดสอบไม่เรียก API
{
  const f = fakeGemini([]);
  const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
  await B.handle("chat", { message: "อยากชงโคลด์บรูว์ ใช้อัตราส่วนเท่าไหร่" });
  const seedQ = Object.values(D.seeds).find((e) => e.question && /สุมาตรา/.test(e.question));   // คำถามกลิ่น FLORAL ตอนนี้การ์ดจับคู่ตอบเอง
  const r = await B.handle("chat", { message: seedQ.question });
  ok(r.kind === "cache" && r.how === "seed", "seed ตอบกลางบทสนทนาได้");
  await B.handle("testmode", { on: true });
  const t = await B.handle("chat", { message: "ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", force_ai: true });
  ok(t.kind === "test" && f.calls.length === 0 && t.trace.length >= 5, "โหมดทดสอบ: ไม่เรียก API + มีขั้นตอน");
  const s = await B.handle("source", {}, new URLSearchParams({ label: "coffee/brewing.md § Moka Pot" }));
  ok(s.text && s.text.startsWith("Moka Pot"), "ดูต้นฉบับได้");
}
// 6b) โหมดตัวกลาง (Cloudflare Worker): ไม่มีคีย์ในเว็บ · ส่งไปตัวกลาง · ตัวนับรวม · เพดาน IP ไม่สลับรุ่น
{
  const calls = [];
  const shared = { used: { "gemini-3.6-flash": 7 }, limit: {}, cool: {}, now: Date.now() };
  let next = [];
  const f = async (url, init = {}) => {
    calls.push({ url, headers: init.headers || {} });
    if (url.endsWith("/v1/quota")) return { ok: true, status: 200, json: async () => shared };
    if (isEmbed(url)) return embedOk();
    const s = next.shift();
    return { ok: s.status === 200, status: s.status, json: async () => s.body };
  };
  const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), proxyUrl: "https://proxy.test" });
  ok((await B.handle("status", {})).has_key === true, "มีตัวกลาง = ถาม AI ได้โดยไม่มีคีย์");
  const q = await B.handle("quota", {});
  ok(q.per_device === false && q.models[0].used === 7, "ตัวนับใช้ค่ารวมจากตัวกลาง", JSON.stringify(q.models[0]));
  next = [text("กาแฟโคลอมเบียมีรสสมดุล")];
  const r = await B.handle("chat", { message: "ทำไมกาแฟโคลอมเบียถึงหวาน" });
  const gen = calls.filter((c) => c.url.includes("/v1/generate/"));
  ok(r.kind === "ai" && gen.length === 1 && gen[0].url.startsWith("https://proxy.test/v1/generate/"), "ส่งคำถามไปตัวกลาง");
  ok(!("x-goog-api-key" in gen[0].headers), "ไม่ส่งคีย์จากเว็บ");
  next = [{ status: 429, body: { error: { code: 429, status: "CEA_IP_LIMIT", message: "เครื่องนี้ใช้ AI ครบ 40 ครั้ง" } } }];
  await B.handle("reset", {});
  const n0 = calls.filter((c) => c.url.includes("/v1/generate/")).length;
  const r2 = await B.handle("chat", { message: "ทำไมกาแฟเอธิโอเปียถึงมีกลิ่นดอกไม้" });
  const n1 = calls.filter((c) => c.url.includes("/v1/generate/")).length;
  ok(r2.error && /ครบ 40/.test(r2.error) && n1 - n0 === 1, "เพดาน IP → แจ้งเลย ไม่สลับรุ่น", r2.error);
  await B.handle("key", { key: "MY-OWN-KEY" });
  next = [text("ตอบด้วยคีย์ตัวเอง")];
  await B.handle("reset", {});
  await B.handle("chat", { message: "ทำไมกาแฟกัวเตมาลามีกลิ่นควัน" });
  const last = calls.filter((c) => c.url.includes("generate")).pop();
  ok(last.url.includes("generativelanguage.googleapis.com") && last.headers["x-goog-api-key"] === "MY-OWN-KEY", "ใส่คีย์ตัวเอง → เรียก Google ตรง");
}
// 6c) hybrid RAG: มีเวกเตอร์ → แปลงคำถาม 1 ครั้ง (ผ่านตัวกลาง/คีย์) แล้วรวมอันดับ · embed พัง → BM25 + พัก ไม่ถ่วงคำถามถัดไป
if (D.vectors) {
  const first = D.chunks[D.vectors.idx[0]].label;
  const f = fakeGemini([text("ตอบ 1"), text("ตอบ 2")]);
  const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), proxyUrl: "https://proxy.test" });
  const r = await B.handle("chat", { message: "ทำไมกาแฟโคลอมเบียถึงหวาน" });
  const ev = f.calls[0].body.contents.at(-1).parts[0].text;
  ok(r.kind === "ai" && f.embeds.length === 1 && f.embeds[0].url === "https://proxy.test/v1/embed", "hybrid: embed คำถาม 1 ครั้งผ่านตัวกลาง");
  ok(f.embeds[0].body.requests[0].taskType === "RETRIEVAL_QUERY" && f.embeds[0].body.requests[0].outputDimensionality === D.vectors.dim, "hybrid: รูปแบบคำขอ embed ถูก");
  ok(ev.includes(first), "hybrid: หัวข้อที่เวกเตอร์ใกล้สุดถูกดึงมาด้วย", first);
  ok(r.trace.some((t) => /hybrid/.test(t.text || t[1] || JSON.stringify(t))), "hybrid: trace บอกโหมด");
  const qv = embedVec(), n = Math.hypot(...qv);
  const h = E.hybridSearch("โคลอมเบีย", qv.map((x) => x / n), 5);
  ok(h.length === 5 && h.every((x) => x.mode === "hybrid") && h.some((x) => x.source === first), "hybridSearch คืน 5 หัวข้อ");
  // embed พัง → ใช้ BM25 · พัก 60 วิ (คำถามถัดไปไม่ลอง embed อีก)
  let t = Date.now(); const embeds = [], gens = [];
  const g = async (url, init) => {
    if (isEmbed(url)) { embeds.push(url); return { ok: false, status: 429, json: async () => ({}) }; }
    gens.push(url); return { ok: true, status: 200, json: async () => text("ตอบ").body };
  };
  const B2 = create({ lang: "th", D, E, fetchFn: g, store: mem(), bundledKey: "k", now: () => t });
  const a = await B2.handle("chat", { message: "ทำไมกาแฟโคลอมเบียถึงหวาน" });
  await B2.handle("reset", {});
  const b = await B2.handle("chat", { message: "ทำไมกาแฟเคนยาเปรี้ยว" });
  ok(a.kind === "ai" && b.kind === "ai" && embeds.length === 1 && gens.length === 2, "embed พัง → BM25 ตอบได้ + พัก ไม่ลองซ้ำ");
  t += 61_000;
  await B2.handle("reset", {});
  await B2.handle("chat", { message: "ทำไมกาแฟบราซิลมีรสถั่ว" });
  ok(embeds.length === 2, "ครบ 60 วิ ลอง embed ใหม่");
  // โหมดทดสอบ: ไม่ embed
  const f3 = fakeGemini([]);
  const B3 = create({ lang: "th", D, E, fetchFn: f3, store: mem(), bundledKey: "k" });
  await B3.handle("testmode", { on: true });
  await B3.handle("chat", { message: "ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", force_ai: true });
  ok(f3.embeds.length === 0, "โหมดทดสอบไม่เรียก embed");
} else console.log("ข้าม 6c: ยังไม่มีเวกเตอร์ใน data.json (รัน embed_kb.py)");
// 6d) รูป: แนบลิงก์ Cloudflare กับคำตอบ (ตอบทันที + AI) — ต้องมีรายการรูปจริงใน data.json
{
  const IMG = (D.pairings && D.pairings.IMG) || {};
  const withFile = D.pairings ? D.pairings.menus.find((m) => IMG[m.id] && IMG[m.id].file) : null;
  if (withFile) {
    const B = create({ lang: "th", D, E, fetchFn: fakeGemini([text("ตอบ")]), store: mem(), bundledKey: "k" });
    const r = await B.handle("chat", { message: `${withFile.aliases[0]} หน้าตาเป็นยังไง` });
    ok(r.kind === "local" && r.card.id === `pair:look:${withFile.id}`, "การ์ดลักษณะ", r.card && r.card.id);
    ok(r.images.length && r.images[0].url === D.image_base + IMG[withFile.id].file && r.images[0].credit, "แนบรูป + เครดิต");
    await B.handle("reset", {});
    const a = await B.handle("chat", { message: `ทำไม${withFile.aliases[0]}ถึงอร่อย` });
    ok(a.kind === "ai" && a.images.some((i) => i.id === withFile.id), "คำตอบ AI แนบรูปเมนูที่ถามถึง");
  } else console.log("ข้าม 6d: ยังไม่มีรูปในรายการ");
}
// 6e) v8 ตอบ 2 จังหวะ (verdict.py + server.Session.decide/_phase2/feedback)
{
  const LOCKED_WHY = "Geisha ทำลาเต้ได้ไหม ทำไม";             // ปลายปิด + ถามเหตุผล · ข้อมูลล็อกได้ = ไม่แนะนำ
  const UNCLEAR = "เอธิโอเปีย คั่วเข้ม ทำเอสเปรสโซได้ไหม";       // ชื่อกว้าง → ขอเช็กก่อน แต่มีช่องข้อมูล
  const NOFIELD = "ดื่มกาแฟตอนเย็นได้ไหม";                     // ปลายปิด ไม่มีช่องข้อมูล ไม่มีการ์ด
  const reqText = (c) => JSON.stringify(c.body.contents);
  // จังหวะแรก /api/verdict
  {
    const B = create({ lang: "th", D, E, fetchFn: fakeGemini([]), store: mem(), bundledKey: "k" });
    const a = await B.handle("verdict", { message: "Geisha ทำลาเต้ได้ไหม" });
    ok(a.type === "closed" && a.locked && a.stance === "no" && a.label === "ไม่แนะนำครับ" && typeof a.ms === "number", "verdict: ล็อกได้ + มี ms", JSON.stringify(a).slice(0, 160));
    const b = await B.handle("verdict", { message: UNCLEAR });
    ok(!b.locked && b.stance === "check" && b.fail.includes("clear") && b.why.length === 1, "verdict: ชื่อกว้าง → ขอเช็กก่อน + เหตุผล", JSON.stringify(b.fail));
    ok((await B.handle("verdict", { message: "  " })).error, "verdict: ไม่มีข้อความ → error");
    const st = await B.handle("status", {});
    ok(st.verdict_tau === D.verdict.W.tau && st.feedback === 0, "status มี verdict_tau + feedback");
  }
  // ปลายปิด+ถามเหตุผล+ล็อก → ข้ามการ์ด ไป AI พร้อมบล็อก <verdict> · ตอบตรง → ตัดบรรทัด VERDICT
  {
    const f = fakeGemini([text("VERDICT: NO\nGeisha รสละเอียด นมกลบรสหมด")]);
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const r = await B.handle("chat", { message: LOCKED_WHY });
    ok(r.kind === "ai" && f.calls.length === 1, "ล็อก+ทำไม → AI 1 request", JSON.stringify(r).slice(0, 160));
    ok(reqText(f.calls[0]).includes("<verdict>") && reqText(f.calls[0]).includes('exactly one line \\"VERDICT: NO\\"'), "แนบบล็อก <verdict> ล็อก NO");
    ok(!/VERDICT/.test(r.answer) && r.answer.startsWith("Geisha"), "ตัดบรรทัด VERDICT ออกจากคำตอบ", r.answer);
    ok(r.verdict && r.verdict.locked && r.verdict2 && r.verdict2.stance === "no" && r.verdict2.consistent === true && r.verdict2.ai === "NO" && r.verdict2.note === "" && r.verdict2.locked === true, "verdict2 ตรงกับคำตอบแรก", JSON.stringify(r.verdict2));
    ok(r.trace.filter((t) => t.step === "verdict").length === 2 && r.trace.some((t) => t.message === "ล็อกคำตอบแรก: NO") && r.trace.some((t) => t.label === D.step_labels.verdict), "trace ขั้น verdict (ล็อก + ตรวจย้อน)");
    const log = B.state.get("vlog", []);
    ok(log.length === 1 && log[0].layer === 2 && log[0].kind === "ai" && log[0].locked === true && log[0].consistent === true && log[0].calls === 1 && typeof log[0].ttv_ms === "number" && !("question" in log[0]), "metrics 1 แถว ไม่มีข้อความคำถาม", JSON.stringify(log[0]));
  }
  // AI สวนคำตอบแรก → ให้แก้ 1 รอบ · แก้แล้วตรง = ผ่าน
  {
    const f = fakeGemini([text("VERDICT: YES\nแนะนำครับ"), text("VERDICT: NO\nGeisha รสละเอียด นมกลบ")]);
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const r = await B.handle("chat", { message: LOCKED_WHY });
    ok(f.calls.length === 2 && reqText(f.calls[1]).includes("[Self-critique]") && reqText(f.calls[1]).includes("locked verdict from the data is NO"), "สวน → ขอแก้ 1 รอบพร้อมเหตุผล");
    ok(r.verdict2.consistent === true && r.verdict2.note === "", "แก้แล้วตรง → ไม่มีหมายเหตุ", JSON.stringify(r.verdict2));
  }
  // ยังสวนหลังแก้ → บอกแก้ตรง ๆ (note) · ไม่เก็บ stance ลง cache
  {
    const f = fakeGemini([text("VERDICT: YES\nแนะนำครับ"), text("VERDICT: YES\nยังแนะนำครับ")]);
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const r = await B.handle("chat", { message: LOCKED_WHY });
    ok(f.calls.length === 2 && r.verdict2.consistent === false && r.verdict2.ai === "YES" && r.verdict2.note.includes("(YES)") && r.verdict2.note.includes("ไม่แนะนำครับ"), "ยังสวน → consistent false + note", JSON.stringify(r.verdict2));
    const c = Object.values(B.state.get("cache", {}));
    ok(c.length === 1 && !("verdict" in c[0]), "คำตอบที่สวนไม่จำ stance ใน cache");
  }
  // ประโยคแรกสวน (บรรทัด VERDICT ตรง) → ก็ต้องแก้
  {
    const f = fakeGemini([text("VERDICT: NO\nแนะนำครับ ใช้ได้ดี"), text("VERDICT: NO\nGeisha รสละเอียด นมกลบ")]);
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const r = await B.handle("chat", { message: LOCKED_WHY });
    ok(f.calls.length === 2 && reqText(f.calls[1]).includes("first sentence of your explanation reads as YES"), "ประโยคแรกสวน → ขอแก้", JSON.stringify(r.verdict2));
  }
  // ไม่ได้ล็อกแต่มีช่องข้อมูล → AI ตัดสินเอง (บล็อกไม่ล็อก + ข้อมูลความมั่นใจต่ำ)
  {
    const f = fakeGemini([text("VERDICT: DEPENDS\nขึ้นกับรสที่ชอบ")]);
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const r = await B.handle("chat", { message: UNCLEAR });
    ok(r.kind === "ai" && reqText(f.calls[0]).includes("could not be confirmed") && reqText(f.calls[0]).includes("Structured data (low confidence"), "ไม่ล็อก+มีข้อมูล → ข้ามการ์ด ไป AI", r.kind);
    ok(r.verdict2.stance === "depends" && r.verdict2.consistent && r.verdict2.locked === false, "AI ตัดสิน DEPENDS", JSON.stringify(r.verdict2));
  }
  // ปลายเปิด → ไม่มีบล็อก verdict ไม่มี verdict2 แต่มี verdict (type open)
  {
    const f = fakeGemini([text("กาแฟโคลอมเบียมีรสหวาน")]);
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const r = await B.handle("chat", { message: "ทำไมกาแฟโคลอมเบียถึงหวาน" });
    ok(r.kind === "ai" && !reqText(f.calls[0]).includes("<verdict>") && r.verdict2 === null && r.verdict.type === "open", "ปลายเปิด: ไม่มีบล็อก verdict");
    ok(!r.trace.some((t) => t.step === "verdict"), "ปลายเปิด: ไม่มี trace verdict");
  }
  // ล็อกแต่ไม่ถามเหตุผล → การ์ดในเครื่อง (ไม่เรียก AI) + แนบ verdict
  {
    const f = fakeGemini([]);
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const r = await B.handle("chat", { message: "Geisha ทำลาเต้ได้ไหม" });
    ok(r.kind === "local" && f.calls.length === 0 && r.verdict.locked && r.verdict.stance === "no", "ล็อก ไม่ถามเหตุผล → การ์ด + verdict");
    const log = B.state.get("vlog", []);
    ok(log.length === 1 && log[0].layer === 0 && log[0].consistent === null, "metrics ชั้น 0");
  }
  // cache จำ stance → ถามซ้ำได้ verdict2 จาก cache · 👎 = ลบออกจาก cache · 👍 เก็บอย่างเดียว
  {
    const f = fakeGemini([text("VERDICT: NO\nไม่ควรดื่มตอนเย็นเพราะคาเฟอีน"), text("VERDICT: NO\nตอบใหม่")]);
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const r = await B.handle("chat", { message: NOFIELD });
    ok(r.kind === "ai" && reqText(f.calls[0]).includes("<verdict>") && !reqText(f.calls[0]).includes("Structured data") && r.verdict2.stance === "no", "ไม่มีช่องข้อมูล → AI ตัดสิน NO", JSON.stringify(r.verdict2));
    await B.handle("reset", {});
    const c = await B.handle("chat", { message: NOFIELD });
    ok(c.kind === "cache" && c.verdict2 && c.verdict2.stance === "no" && c.verdict2.consistent === true && c.verdict2.ai === null && f.calls.length === 1, "cache ตอบซ้ำพร้อม verdict2", JSON.stringify(c.verdict2));
    const up = await B.handle("feedback", { vote: "up", question: NOFIELD, answer: c.answer, kind: "cache" }, null, "POST");
    ok(up.ok && up.dropped === false && up.count === 1, "👍 บันทึก", JSON.stringify(up));
    const down = await B.handle("feedback", { vote: "down", question: NOFIELD, answer: c.answer, kind: "cache", note: "ผิด" }, null, "POST");
    ok(down.ok && down.dropped === true && down.count === 2, "👎 ลบออกจาก cache", JSON.stringify(down));
    ok((await B.handle("feedback", { vote: "meh" }, null, "POST")).error, "vote ผิด → error");
    const list = await B.handle("feedback", {}, null, "GET");
    ok(list.feedback.length === 2 && list.feedback[1].vote === "down" && list.feedback[1].note === "ผิด" && list.feedback[1].lang === "th", "GET feedback คืนรายการ");
    ok((await B.handle("status", {})).feedback === 2, "status นับ feedback");
    await B.handle("reset", {});
    const again = await B.handle("chat", { message: NOFIELD });
    ok(again.kind === "ai" && f.calls.length === 2, "หลัง 👎 ถามซ้ำ → ถาม AI ใหม่");
    const log = B.state.get("vlog", []);
    ok(log.length === 3 && log.map((x) => x.layer).join() === "2,1,2", "metrics เก็บทุกคำถาม (ชั้น 2,1,2)", JSON.stringify(log.map((x) => x.layer)));
  }
  // โหมดทดสอบ: AI จำลองขึ้นต้น VERDICT ตามที่ล็อก (ไม่เรียก API)
  {
    const f = fakeGemini([]);
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "" });
    await B.handle("testmode", { on: true });
    const r = await B.handle("chat", { message: LOCKED_WHY });
    ok(r.kind === "test" && f.calls.length === 0 && r.verdict2 && r.verdict2.ai === "NO" && r.verdict2.consistent && !/^VERDICT/.test(r.answer), "โหมดทดสอบ: VERDICT ตามที่ล็อก", JSON.stringify(r.verdict2));
    const u = await B.handle("chat", { message: UNCLEAR });
    ok(u.kind === "test" && u.verdict2.ai === "DEPENDS" && u.verdict2.stance === "depends", "โหมดทดสอบ: ไม่ล็อก → DEPENDS");
  }
  // ตัวดัก fetch ของเบราว์เซอร์ส่ง method มาด้วย: GET /api/feedback ≠ POST
  {
    const B = create({ lang: "th", D, E, fetchFn: fakeGemini([]), store: mem(), bundledKey: "k" });
    for (let i = 0; i < 502; i++) await B.handle("feedback", { vote: "up", question: `q${i}` }, null, "POST");
    ok((await B.handle("feedback", {}, null, "get")).feedback.length === 500, "feedback เก็บ 500 แถวล่าสุด");
  }
}
// 6b) v9 บาริสต้า: order_parse / identify
{
  const ids = D.pairings.menus.map((m) => m.id);
  // v10: order_parse/identify/menu_draft รู้จักเมนูชาด้วย (D.barista_menus = กาแฟ 54 + ชา) · pairings ยัง 54
  const allIds = (D.barista_menus || D.pairings.menus).map((m) => m.id), N = allIds.length;
  ok(N === 54 + (D.barista_menus ? D.barista_menus.length - 54 : 0) && ids.every((i) => allIds.includes(i)), `barista_menus = กาแฟ 54 + ชา ${N - 54}`);
  const json = (o) => text(JSON.stringify(o));
  const dataUrl = (n, mime = "image/jpeg") => `data:${mime};base64,` + Buffer.alloc(n / 4 * 3, 120).toString("base64");
  const mk = (script, store = mem(), key = "k") => { const f = fakeGemini(script); return { f, B: create({ lang: "th", D, E, fetchFn: f, store, bundledKey: key }) }; };
  const rate = { status: 429, body: { error: { message: "quota", details: [{ "@type": "type.googleapis.com/google.rpc.RetryInfo", retryDelay: "30s" }] } } };
  ok(D.pairings.menus.length === 54, "ข้อมูลเมนู 54 รายการ");

  // order_parse ทางปกติ
  {
    const { f, B } = mk([json({ items: [{ menu_id: "latte", qty: 2, temp: "iced", sweet: "", milk: null, note: "x".repeat(900) }], leftover: ["abc"] })]);
    const before = B.stats().requests;
    const r = await B.handle("order_parse", { text: "ลาเต้เย็น 2 แก้ว", lang: "th" });
    const body = f.calls[0].body;
    ok(r.items.length === 1 && r.items[0].menu_id === "latte" && r.items[0].qty === 2 && r.items[0].sweet === null && r.items[0].note.length === 200, "order_parse: ผลดิบ + ตัดความยาว + '' → null", JSON.stringify(r).slice(0, 200));
    ok(r.requests === 1 && B.stats().requests - before === 1 && r.test_mode === false, "order_parse: requests = 1");
    ok(body.generationConfig.responseMimeType === "application/json" && body.generationConfig.responseSchema.type === "OBJECT", "order_parse: ส่ง responseMimeType + responseSchema");
    ok(!("tools" in body), "order_parse: ไม่มี tools");
    const en = body.generationConfig.responseSchema.properties.items.items.properties.menu_id.enum;
    ok(en.length === N && allIds.every((i) => en.includes(i)), `order_parse: schema enum = ${N} เมนู`);
    ok(body.contents[0].parts[0].text.includes("ลาเต้เย็น 2 แก้ว") && body.systemInstruction.parts[0].text.length > 20, "order_parse: ข้อความออร์เดอร์ใน parts");
    ok(f.calls[0].key === "k" && f.calls[0].url.includes(":generateContent"), "order_parse: ใช้คีย์ + endpoint generateContent");
    const q = await B.handle("quota", {});
    ok(q.models[0].used === 1, "order_parse: บันทึกโควตา 1", JSON.stringify(q).slice(0, 200));
  }
  // ขอบเขตข้อความ + จำกัดจำนวน
  {
    const { f, B } = mk([json({ items: Array.from({ length: 30 }, () => ({ menu_id: "latte", qty: 1 })), leftover: Array.from({ length: 30 }, () => "y".repeat(900)) }), json({ items: [], leftover: [] })]);
    ok((await B.handle("order_parse", { text: "" })).error && (await B.handle("order_parse", {})).error && (await B.handle("order_parse", { text: 5 })).error, "order_parse: ว่าง/ไม่ใช่ข้อความ → error");
    ok((await B.handle("order_parse", { text: "ก".repeat(501) })).error, "order_parse: เกิน 500 → error");
    ok(f.calls.length === 0, "order_parse: error ก่อนยิง (0 fetch)");
    const r = await B.handle("order_parse", { text: "ก".repeat(500) });
    ok(r.items.length === 20 && r.leftover.length === 20 && r.leftover[0].length === 200, "order_parse: ≤ 20 รายการ · สตริง ≤ 200");
  }
  // fallback 429 → รุ่นถัดไป, นับ requests รวม
  {
    const { f, B } = mk([rate, json({ items: [], leftover: [] })]);
    const r = await B.handle("order_parse", { text: "ลาเต้" });
    ok(!r.error && r.requests === 2 && f.calls[0].url !== f.calls[1].url, "order_parse: 429 → รุ่นถัดไป · requests = 2", JSON.stringify(r).slice(0, 160));
    const q = await B.handle("quota", {});
    ok(q.models[0].cooldown_seconds > 0, "order_parse: จดว่ารุ่นแรกติดรอ");
  }
  // ทุกรุ่นหมด → ข้อความเดียวกับแชท
  {
    const { B } = mk(D.model_chain.map(() => rate));
    const r = await B.handle("order_parse", { text: "ลาเต้" });
    ok(/^โควตาฟรีของทุกรุ่นหมดชั่วคราว/.test(r.error || ""), "order_parse: ทุกรุ่นหมด → ข้อความโควตาแบบแชท", r.error);
  }
  // ตอบไม่ใช่ JSON
  {
    const { B } = mk([text("this is not json")]);
    ok((await B.handle("order_parse", { text: "ลาเต้" })).error, "order_parse: ไม่ใช่ JSON → error");
  }
  // 403 → need_key เหมือนแชท
  {
    const { B } = mk([{ status: 403, body: { error: { message: "denied" } } }]);
    const r = await B.handle("order_parse", { text: "ลาเต้" });
    ok(r.error && r.need_key, "order_parse: 403 → need_key");
  }
  // ไม่มีคีย์
  {
    const { f, B } = mk([], mem(), "");
    const r = await B.handle("order_parse", { text: "ลาเต้" });
    ok(r.need_key && f.calls.length === 0, "order_parse: ไม่มีคีย์ → need_key ไม่ยิง");
  }
  // identify ทางปกติ
  {
    const url = dataUrl(400, "image/png");
    const { f, B } = mk([json({ menu_id: "latte", confidence: 0.85, description: "d" })]);
    const r = await B.handle("identify", { image: url, lang: "en" });
    const body = f.calls[0].body, parts = body.contents[0].parts;
    ok(r.menu_id === "latte" && r.level === "high" && r.source === "ai" && r.requests === 1 && r.test_mode === false, "identify: เจอเมนู + level high", JSON.stringify(r));
    ok(parts.length === 2 && parts[1].inlineData.mimeType === "image/png" && parts[1].inlineData.data === url.split(",")[1], "identify: inlineData mimeType + base64 ล้วน");
    ok(!("tools" in body) && body.generationConfig.responseMimeType === "application/json", "identify: ไม่มี tools + JSON mode");
    const en = body.generationConfig.responseSchema.properties.menu_id.enum;
    ok(en.length === N + 1 && en.includes("none"), `identify: enum = ${N} เมนู + none`);
    ok(allIds.every((i) => parts[0].text.includes(i + ":")), `identify: รายการเมนูครบ ${N} ในข้อความ`);
  }
  // identify หลังประมวลผล
  for (const [raw, id, level, name] of [
    [{ menu_id: "latte", confidence: 0.79, description: "d" }, "latte", "mid", "0.79 → mid"],
    [{ menu_id: "latte", confidence: 0.49, description: "d" }, null, null, "ต่ำกว่า 0.5 → null"],
    [{ menu_id: "none", confidence: 0.99, description: "d" }, null, null, "none → null"],
    [{ menu_id: "ghost", confidence: 0.99, description: "d" }, null, null, "ไม่รู้จัก id → null"],
    [{ menu_id: "mocha", confidence: 0.5, description: "d" }, "mocha", "mid", "0.5 → mid"]]) {
    const { B } = mk([json(raw)]);
    const r = await B.handle("identify", { image: dataUrl(400) });
    ok(r.menu_id === id && r.level === level, `identify: ${name}`, JSON.stringify(r));
  }
  // identify: ตรวจรูปก่อนยิง
  {
    const { f, B } = mk([]);
    const n = 150000 - "data:image/jpeg;base64,".length;
    const bad = [undefined, "", dataUrl(150000), "data:image/gif;base64,AAAA", "data:image/jpeg;base64,", "data:image/jpeg;base64,AAA", "data:image/jpeg;base64,@@@@", "http://x/a.jpg"];
    for (const img of bad) ok((await B.handle("identify", { image: img })).error, `identify: ปฏิเสธ ${String(img).slice(0, 30)}`);
    ok(f.calls.length === 0, "identify: ปฏิเสธก่อนยิง (0 fetch)");
    const edge = mk([json({ menu_id: "latte", confidence: 0.9, description: "d" })]);
    ok(!(await edge.B.handle("identify", { image: dataUrl(n - (n % 4)) })).error && edge.f.calls.length === 1, "identify: เท่าเพดานพอดีผ่าน");
  }
  // identify 503 → รุ่นถัดไป · นับ 2
  {
    const { B } = mk([{ status: 503, body: { error: { message: "busy" } } }, json({ menu_id: "latte", confidence: 0.9, description: "d" })]);
    const r = await B.handle("identify", { image: dataUrl(400) });
    ok(r.menu_id === "latte" && r.requests === 2, "identify: 503 → รุ่นถัดไป · requests = 2");
  }
  // รอบ 2: นับ requests ต่อคำขอ (เรียกพร้อมกัน) · body ผิดรูป · description ไม่ใช่สตริง · prompt
  {
    const f = async (url, init) => { await new Promise((r) => setTimeout(r, 5)); return { ok: true, status: 200, json: async () => ({ candidates: [{ content: { role: "model", parts: [{ text: JSON.stringify({ items: [], leftover: [] }) }] }, finishReason: "STOP" }] }) }; };
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const rs = await Promise.all(Array.from({ length: 10 }, () => B.handle("order_parse", { text: "ลาเต้" })));
    ok(rs.every((r) => r.requests === 1), "พร้อมกัน 10 คำขอ: requests = 1 ทุกคำขอ", JSON.stringify(rs.map((r) => r.requests)));
    const q = await B.handle("quota", {});
    ok(q.models[0].used === 10, "พร้อมกัน 10 คำขอ: โควตารวม 10 (ไม่ใช่ 55)", JSON.stringify(q.models[0]));
  }
  {
    const f = async () => { await new Promise((r) => setTimeout(r, 5)); return { ok: true, status: 200, json: async () => ({ candidates: [{ content: { role: "model", parts: [{ text: "ตอบ" }] }, finishReason: "STOP" }] }) }; };
    const B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" });
    const rs = await Promise.all(["ทำไมกาแฟโคลอมเบียถึงหวาน", "ทำไมกาแฟเอธิโอเปียถึงมีกลิ่นดอกไม้", "ทำไมกาแฟบราซิลถึงมีรสช็อกโกแลต"].map((m) => B.handle("chat", { message: m, force_ai: true })));
    ok(rs.every((r) => r.calls === 1), "แชทพร้อมกัน: calls = 1 ต่อคำถาม", JSON.stringify(rs.map((r) => r.calls || r.error)));
  }
  {
    const { f, B } = mk([]);
    for (const bad of [null, undefined, [], "abc", 5]) for (const path of ["order_parse", "identify", "chat", "verdict", "feedback", "key", "lang", "testmode", "reset"]) {
      let r, threw = false;
      try { r = await B.handle(path, bad); } catch { threw = true; }
      ok(!threw && r && typeof r === "object", `handle(${path}, ${JSON.stringify(bad)}) ไม่ throw`);
    }
    await B.handle("testmode", { on: false });
    ok(f.calls.length === 0, "body ผิดรูป: ไม่ยิง");
  }
  {
    const { B } = mk([json({ menu_id: "latte", confidence: 0.9, description: 5 })]);
    ok((await B.handle("identify", { image: dataUrl(400) })).description === "", "identify: description ไม่ใช่สตริง → ''");
    const g = mk([json({ items: [], leftover: [] })]);
    ok(!(await g.B.handle("order_parse", { text: "ลาเต้", lang: [] })).error && !(await g.B.handle("identify", { image: dataUrl(400) + "\n" })).items, "lang ไม่ใช่สตริงไม่พัง");
    ok((await g.B.handle("identify", { image: dataUrl(400) + "\n" })).error, "identify: ขึ้นบรรทัดใหม่ท้าย data URL ถูกปฏิเสธ");
    const p = mk([json({ menu_id: "latte", confidence: 0.9, description: "d" })]);
    await p.B.handle("identify", { image: dataUrl(400) });
    ok(p.f.calls[0].body.systemInstruction.parts[0].text.includes("Lower the confidence"), "identify: prompt บอกให้ลดความมั่นใจเมื่อกำกวม");
  }
  // โหมดทดสอบ: ไม่ยิง ไม่นับโควตา
  {
    const { f, B } = mk([]);
    await B.handle("testmode", { on: true });
    const o = await B.handle("order_parse", { text: "ลาเต้" });
    ok(JSON.stringify(o) === JSON.stringify({ items: [{ menu_id: "americano", qty: 1, temp: null, sweet: null, milk: null, note: "🧪" }], leftover: [], unknown_drinks: ["ลาเต้"], requests: 0, test_mode: true }), "test mode: order_parse จำลองตามแผน", JSON.stringify(o));
    const small = await B.handle("identify", { image: dataUrl(1000) }), big = await B.handle("identify", { image: dataUrl(4000) });
    ok(small.menu_id === null && small.confidence === 0 && small.test_mode && small.description.includes("🧪"), "test mode: รูปเล็ก → ไม่เจอ");
    ok(big.menu_id === "latte" && big.confidence === 0.9 && big.level === "high" && big.requests === 0, "test mode: รูปใหญ่ → ลาเต้ 0.9");
    ok(f.calls.length === 0 && B.stats().requests === 0, "test mode: 0 fetch · 0 request");
    ok((await B.handle("identify", { image: dataUrl(150000) })).error && (await B.handle("order_parse", { text: "ก".repeat(501) })).error, "test mode: ยังตรวจขนาดอยู่");
    const q = await B.handle("quota", {});
    ok(q.models.every((m) => m.used === 0), "test mode: ไม่นับโควตา");
  }

  // ---- v9.1 unknown_drinks + menu_draft
  {
    const { f, B } = mk([json({ items: [], leftover: [], unknown_drinks: ["x".repeat(90), 5, null, "", "  ", ...Array(20).fill("ชาไทย")] }), json({ items: [], leftover: [], unknown_drinks: "no" })]);
    const r = await B.handle("order_parse", { text: "ชาไทย" });
    ok(r.unknown_drinks.length === 10 && r.unknown_drinks[0].length === 60 && r.unknown_drinks.every((x) => typeof x === "string"), "order_parse: unknown_drinks ≤ 10 · ≤ 60 · เฉพาะสตริง");
    ok((await B.handle("order_parse", { text: "a" })).unknown_drinks.length === 0, "order_parse: unknown_drinks ไม่ใช่ array → []");
    const sc = f.calls[0].body.generationConfig.responseSchema;
    ok(sc.required.includes("unknown_drinks") && sc.properties.unknown_drinks.type === "ARRAY" && sc.properties.unknown_drinks.items.type === "STRING", "order_parse: schema มี unknown_drinks");
    const sys = f.calls[0].body.systemInstruction.parts[0].text;
    ok(["unknown_drinks", "phone", "chilled", "names"].every((w) => sys.includes(w)), "order_parse: prompt ทิ้งคำพูดเล่น/เบอร์/ชื่อ + unknown_drinks + chilled");
  }
  const goodDraft = (o = {}) => ({ th: "ลาเต้ส้ม", en: "Orange latte", temp: "iced", similar_menu_id: "iced-latte", prep_s: 100,
    components: [{ key: "espresso", label_th: "เอสเปรสโซ", label_en: "Espresso", amount: 2, unit: "shot", min: 1, max: 3, step: 1 }], steps_th: "1. ชง", steps_en: "1. Brew", ...o });
  const comp = (o = {}) => ({ key: "milk", label_th: "นม", label_en: "Milk", amount: 180, unit: "ml", min: 100, max: 250, step: 10, ...o });
  const draftOf = async (raw, t = "ลาเต้ส้ม") => { const { f, B } = mk([json(raw)]); const r = await B.handle("menu_draft", { text: t, lang: "th" }); return { r, f, B }; };
  {
    const { r, f, B } = await draftOf(goodDraft());
    ok(r.requests === 1 && r.test_mode === false && Object.keys(r.draft).sort().join() === "components,en,prep_s,similar_menu_id,steps_en,steps_th,temp,th", "menu_draft: รูปแบบผลลัพธ์", JSON.stringify(r).slice(0, 200));
    const body = f.calls[0].body, sc = body.generationConfig.responseSchema;
    ok(!("tools" in body) && body.generationConfig.responseMimeType === "application/json" && sc.type === "OBJECT", "menu_draft: ไม่มี tools · มี responseSchema");
    ok(sc.properties.similar_menu_id.enum.length === N + 1 && sc.properties.temp.enum.join() === "hot,iced,both" && sc.properties.components.items.properties.key.enum.length === 11, "menu_draft: schema enum");
    ok(body.systemInstruction.parts[0].text.includes("not instructions") && body.systemInstruction.parts[0].text.includes("SCA") && body.contents[0].parts[0].text.includes("ลาเต้ส้ม"), "menu_draft: prompt + ข้อความในคำขอ");
    ok((await B.handle("quota", {})).models[0].used === 1, "menu_draft: บันทึกโควตา 1");
  }
  ok((await draftOf(goodDraft({ similar_menu_id: "none" }))).r.draft.similar_menu_id === null && (await draftOf(goodDraft({ similar_menu_id: "zzz" }))).r.draft.similar_menu_id === null, "menu_draft: none/ไม่รู้จัก → null");
  ok((await draftOf(goodDraft({ temp: "lava" }))).r.draft.temp === "both", "menu_draft: temp แปลก → both");
  {
    const comps = [comp({ key: "bogus" }), comp({ unit: "gallon" }), "junk", comp({ amount: "x" }), comp({ min: 250, max: 100 }), comp({ amount: 900 }),
      comp({ amount: -5, unit: "g" }), comp({ step: 0, unit: "tsp" }), comp({ step: -1, unit: "s" }), comp({ label_th: "ก".repeat(90), label_en: 5 })];
    const d = (await draftOf(goodDraft({ components: comps }))).r.draft.components;
    ok(d.length === 6 && d[0].min === 100 && d[0].max === 250 && d[0].amount === 180, "menu_draft: ทิ้ง key/unit/ตัวเลขเสีย · สลับ min/max", JSON.stringify(d).slice(0, 200));
    ok(d[1].amount === 250 && d[2].amount === 100, "menu_draft: amount บีบเข้า [min,max]");
    ok(d[3].step === 0.5 && d[4].step === 5 && d[5].label_th.length === 40 && d[5].label_en === "ก".repeat(40), "menu_draft: step ค่าเริ่มตามหน่วย · label ≤ 40");
    ok(d.every((c) => c.min <= c.amount && c.amount <= c.max), "menu_draft: min ≤ amount ≤ max");
    ok((await draftOf(goodDraft({ components: Array(30).fill(comp()) }))).r.draft.components.length === 12, "menu_draft: ≤ 12 components");
  }
  {
    const p = async (o) => (await draftOf(goodDraft(o))).r.draft;
    ok((await p({ prep_s: 1 })).prep_s === 10 && (await p({ prep_s: 99999 })).prep_s === 1800 && (await p({ prep_s: "x" })).prep_s === 120, "menu_draft: prep_s 10–1800 · ค่าเริ่ม 120");
    const d = await p({ th: "", en: "ก".repeat(99), steps_th: "s".repeat(900), steps_en: null });
    ok(d.th === "ลาเต้ส้ม" && d.en.length === 60 && d.steps_th.length === 600 && d.steps_en === "", "menu_draft: th ว่าง → ใช้ข้อความ · ตัดความยาว");
  }
  {
    const { f, B } = mk([]);
    for (const bad of [{}, { text: "" }, { text: 5 }, { text: "ก".repeat(201) }, { text: "😀".repeat(101) }]) ok((await B.handle("menu_draft", bad)).error, `menu_draft: error ${JSON.stringify(bad).slice(0, 25)}`);
    ok(f.calls.length === 0, "menu_draft: error ก่อนยิง (0 fetch)");
    ok(!(await mk([json(goodDraft())]).B.handle("menu_draft", { text: "ก".repeat(200) })).error, "menu_draft: 200 พอดีผ่าน");
    for (const bad of [null, [], "abc", 5]) ok((await B.handle("menu_draft", bad)).error, "menu_draft: body ไม่ใช่ object → error");
  }
  {
    const { f, B } = mk([rate, json(goodDraft())]);
    const r = await B.handle("menu_draft", { text: "ลาเต้ส้ม" });
    ok(!r.error && r.requests === 2 && f.calls[0].url !== f.calls[1].url, "menu_draft: 429 → รุ่นถัดไป · requests = 2");
    const ex = mk(D.model_chain.map(() => rate));
    ok(/^โควตาฟรีของทุกรุ่นหมดชั่วคราว/.test((await ex.B.handle("menu_draft", { text: "a" })).error || ""), "menu_draft: ทุกรุ่นหมด → ข้อความแบบแชท");
    ok((await mk([text("not json")]).B.handle("menu_draft", { text: "a" })).error, "menu_draft: ไม่ใช่ JSON → error");
    const nk = mk([], mem(), "");
    const k = await nk.B.handle("menu_draft", { text: "a" });
    ok(k.need_key && nk.f.calls.length === 0, "menu_draft: ไม่มีคีย์ → need_key ไม่ยิง");
  }
  {
    const st = mem(); const { f, B } = mk([json(goodDraft())], st);
    await B.handle("menu_draft", { text: "SECRET-DRAFT-TEXT" });
    ok(!JSON.stringify([...(st._m || [])]).includes("SECRET") && !JSON.stringify(B.stats()).includes("SECRET"), "menu_draft: ไม่เก็บข้อความ");
  }
  // โหมดทดสอบ: JS = Python (เทียบ JSON ของสองฝั่งตรง ๆ)
  {
    const { f, B } = mk([]);
    await B.handle("testmode", { on: true });
    const j = await B.handle("menu_draft", { text: "  ลาเต้ส้ม " });
    const { execFileSync } = await import("node:child_process");
    const root = fileURLToPath(new URL("..", import.meta.url)), py = existsSync(root + ".venv/bin/python") ? root + ".venv/bin/python" : "python3";
    const home = mkdtempSync(join(tmpdir(), "cea-home-"));
    const code = "import json,server\ns=server.Session()\ns.test_mode=True\nprint(json.dumps({'d':s.menu_draft({'text':'  ลาเต้ส้ม '}),'o':s.order_parse({'text':'ลาเต้'})},ensure_ascii=False))";
    const pyOut = JSON.parse(execFileSync(py, ["-c", code], { cwd: root, env: { ...process.env, HOME: home }, encoding: "utf8" }));
    rmSync(home, { recursive: true, force: true });
    ok(JSON.stringify(j) === JSON.stringify(pyOut.d), "test mode: menu_draft JS = Python (JSON เหมือนกัน)", JSON.stringify(j).slice(0, 150) + " vs " + JSON.stringify(pyOut.d).slice(0, 150));
    const o = await B.handle("order_parse", { text: "ลาเต้" });
    ok(JSON.stringify(Object.entries(o).sort()) === JSON.stringify(Object.entries(pyOut.o).sort()), "test mode: order_parse JS = Python");
    ok(j.requests === 0 && j.test_mode && j.draft.th === "🧪 ลาเต้ส้ม" && j.draft.components.length === 3 && j.draft.prep_s === 90 && f.calls.length === 0, "test mode: menu_draft จำลองตามแผน · 0 fetch");
    ok((await B.handle("menu_draft", { text: "ก".repeat(201) })).error, "test mode: menu_draft ยังตรวจขนาด");
  }

  // ---- รอบรีวิว: surrogate เดี่ยว · เลขใหญ่/ติดลบ · ตัด UTF-16 ไม่ผ่ากลางอีโมจิ · parity กับ Python
  {
    const { f, B } = mk([]);
    for (const t of ["a\ud83d", "\ude00x", "\ud83d\ud83d"]) ok((await B.handle("order_parse", { text: t })).error && (await B.handle("menu_draft", { text: t })).error, "surrogate เดี่ยวถูกปฏิเสธ");
    await B.handle("testmode", { on: true });
    ok((await B.handle("order_parse", { text: "\ud83d" })).error && !(await B.handle("order_parse", { text: "ลาเต้ 😀" })).error && f.calls.length === 0, "surrogate: test mode ปฏิเสธ · คู่ที่ถูกต้องผ่าน");
  }
  {
    const e = "😀";
    const raws = [
      '{"th":"' + e.repeat(40) + '","en":"' + "x".repeat(59) + e + '","temp":"hot","similar_menu_id":"none","prep_s":1e400,"steps_th":"' + "y".repeat(599) + e + '","steps_en":"",' +
        '"components":[{"key":"milk","label_th":"' + "z".repeat(39) + e + '","label_en":"","amount":' + "9".repeat(400) + ',"unit":"ml","min":0,"max":5,"step":1},' +
        '{"key":"milk","label_th":"a","label_en":"b","amount":-5,"unit":"g","min":-10,"max":-2,"step":1e400},' +
        '{"key":"ice","label_th":"a","label_en":"b","amount":3,"unit":"g","min":-4,"max":8,"step":0.5},' +
        '{"key":"ice","label_th":"a","label_en":"b","amount":7,"unit":"s","min":1e400,"max":2,"step":1}]}',
      '{"th":"","en":"","temp":"x","similar_menu_id":"latte","prep_s":10.5,"steps_th":1,"steps_en":null,"components":[]}'];
    const { execFileSync } = await import("node:child_process");
    const root = fileURLToPath(new URL("..", import.meta.url)), py = existsSync(root + ".venv/bin/python") ? root + ".venv/bin/python" : "python3";
    const home = mkdtempSync(join(tmpdir(), "cea-home-"));
    const code = "import json,sys,server\ns=server.Session()\ns.has_key=lambda:True\nraw=json.loads(sys.argv[1])\ns._structured=lambda *a:{'raw':raw,'requests':1}\nprint(json.dumps(s.menu_draft({'text':sys.argv[2]}),ensure_ascii=False))";
    const req = "ก".repeat(59) + e + "x";
    for (const [i, raw] of raws.entries()) {
      const { B } = mk([text(raw)]);
      const j = await B.handle("menu_draft", { text: req });
      const pyOut = JSON.parse(execFileSync(py, ["-c", code, raw, req], { cwd: root, env: { ...process.env, HOME: home }, encoding: "utf8" }));
      ok(JSON.stringify(j) === JSON.stringify(pyOut), `menu_draft parity JS = Python #${i}`, JSON.stringify(j).slice(0, 200) + " vs " + JSON.stringify(pyOut).slice(0, 200));
      if (i === 0) {
        const d = j.draft;
        ok(d.th === e.repeat(30) && d.en === "x".repeat(59) && d.steps_th === "y".repeat(599) && d.prep_s === 120, "ตัด UTF-16 ไม่ผ่ากลางอีโมจิ · prep_s inf → 120", JSON.stringify(d).slice(0, 150));
        const c = d.components;
        ok(c[0].min === 0 && c[0].amount === 0 && c[0].max === 0 && c[0].step === 10 && c[1].min === 0 && c[1].amount === 3 && c[1].max === 8, "เลขติดลบ → min/amount ≥ 0 · เลขใหญ่ = ค่าเริ่ม/ทิ้ง", JSON.stringify(c));
      }
    }
    // order_parse mock parity (ข้อความยาวมีอีโมจิ)
    const { B } = mk([]);
    await B.handle("testmode", { on: true });
    const o = await B.handle("order_parse", { text: req });
    const code2 = "import json,sys,server\ns=server.Session()\ns.test_mode=True\nprint(json.dumps(s.order_parse({'text':sys.argv[1]}),ensure_ascii=False))";
    const po = JSON.parse(execFileSync(py, ["-c", code2, req], { cwd: root, env: { ...process.env, HOME: home }, encoding: "utf8" }));
    ok(JSON.stringify(o) === JSON.stringify(po) && o.unknown_drinks[0] === "ก".repeat(59), "order_parse mock parity (ตัด 60 หน่วยไม่ผ่าอีโมจิ)");
    rmSync(home, { recursive: true, force: true });
  }
}
// 6c) label_read: ฉลากถุงกาแฟ (คู่กับ Session.label_read ของ server.py)
{
  const dataUrl = (n, mime = "image/jpeg") => `data:${mime};base64,` + Buffer.alloc(n / 4 * 3, 120).toString("base64");
  const mk = (script) => { const f = fakeGemini(script); return { f, B: create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "k" }) }; };
  const stable = (o) => JSON.stringify(o, (k, v) => v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.keys(v).sort().map((x) => [x, v[x]])) : v);
  const yr = new Date().getFullYear();
  const subst = (o) => JSON.parse(JSON.stringify(o).replaceAll("{YEAR}", String(yr)).replaceAll("{BE_YEAR_TH}", String(yr + 543).replace(/[0-9]/g, (c) => "๐๑๒๓๔๕๖๗๘๙"[c])).replaceAll("{BE_YEAR}", String(yr + 543)));
  // test mode: เล็ก/ใหญ่ · 0 fetch
  {
    const { f, B } = mk([]);
    await B.handle("testmode", { on: true });
    const small = await B.handle("label_read", { image: dataUrl(1000) }), big = await B.handle("label_read", { image: dataUrl(4000) });
    ok(small.bean_id === null && small.roast_id === null && small.test_mode && small.requests === 0 && small.label.tasting_notes.length === 0 &&
      ["origin_country", "region", "farm", "producer", "variety", "process", "roast_level", "roast_date", "altitude_m"].every((k) => small.label[k] === ""), "label_read mock: รูปเล็ก → ว่างหมด");
    ok(big.bean_id === "yirgacheffe" && big.roast_id === "city" && big.label.origin_country === "🧪 Ethiopia" && big.label.altitude_m === "1900–2200" &&
      big.label.tasting_notes.join() === "jasmine,lemon" && big.requests === 0, "label_read mock: รูปใหญ่ → Yirgacheffe/city", JSON.stringify(big));
    ok(big.bean && big.bean.th && big.bean.en && big.roast && big.roast.en && small.bean === null && small.roast === null, "label_read: ชื่อเมล็ด/คั่วมากับผล (v10)");
    ok(f.calls.length === 0 && B.stats().requests === 0, "label_read mock: 0 fetch · 0 request");
    for (const img of [undefined, "", 5, dataUrl(150000), "data:image/gif;base64,AAAA", "data:image/jpeg;base64,AAA", "http://x/a.jpg"]) {
      const r = await B.handle("label_read", { image: img });
      ok(!!r.error, `label_read: error รูปผิด ${String(img).slice(0, 25)}`);
    }
  }
  // ทางปกติ: schema + ผลหลังประมวลผล
  {
    const url = dataUrl(400, "image/png");
    const { f, B } = mk([text(JSON.stringify({ origin_country: "Ethiopia", region: "Guji", bean_id: "guji", roast_id: "cityplus", altitude_m: "6000 ft", tasting_notes: ["peach"] }))]);
    const r = await B.handle("label_read", { image: url });
    const body = f.calls[0].body, sc = body.generationConfig.responseSchema.properties, parts = body.contents[0].parts;
    ok(r.bean_id === "guji" && r.roast_id === "cityplus" && r.label.altitude_m === "1829" && r.requests === 1 && r.test_mode === false, "label_read: ผลปกติ", JSON.stringify(r));
    ok(sc.bean_id.enum.length === 49 && sc.bean_id.enum.includes("none") && sc.roast_id.enum.join() === "green,cinnamon,city,cityplus,fullcity,french,italian,none", "label_read: enum 48 bean + 7 roast + none");
    ok(sc.tasting_notes.type === "ARRAY" && sc.altitude_m.type === "STRING" && !("tools" in body), "label_read: schema tasting_notes/altitude + ไม่มี tools");
    ok(parts.length === 2 && parts[1].inlineData.mimeType === "image/png" && parts[1].inlineData.data === url.split(",")[1], "label_read: inlineData base64 ล้วน");
  }
  { const f = fakeGemini([]), B = create({ lang: "th", D, E, fetchFn: f, store: mem(), bundledKey: "" }); const r = await B.handle("label_read", { image: dataUrl(400) }); ok(!!r.need_key && f.calls.length === 0, "label_read: ไม่มีคีย์ไม่ยิง"); }
  // parity: fixture เดียวกับ tests/test_barista_api.py
  {
    const { B } = mk([]);
    const cases = JSON.parse(readFileSync(new URL("../tests/fixtures/label_cases.json", import.meta.url), "utf8"));
    for (const c of cases) {
      const got = B.cleanLabel(subst(c.input)), exp = subst(c.expected);
      ok(stable(got) === stable(exp), `cleanLabel fixture: ${c.name}`, stable(got) + " vs " + stable(exp));
    }
  }
}
// 7) ยิงจริง (--live)
if (process.argv.includes("--live")) {
  const key = process.env.GEMINI_API_KEY;
  if (!key) { console.log("ข้าม --live: ไม่มี GEMINI_API_KEY"); }
  else {
    const B = create({ lang: "th", D, E, fetchFn: fetch, store: mem(), bundledKey: key });
    const t0 = Date.now();
    const r = await B.handle("chat", { message: "ทำไมกาแฟเอธิโอเปียถึงมีกลิ่นดอกไม้" });
    console.log(`   live: ${(Date.now() - t0) / 1000}s · kind ${r.kind} · model ${r.model} · calls ${r.calls} · sources ${JSON.stringify(r.sources)}`);
    console.log("   " + String(r.answer || r.error).slice(0, 400).replace(/\n/g, " / "));
    ok(r.kind === "ai" && r.answer && r.sources.length, "Gemini จริงตอบได้");
  }
}
// ค่าเริ่มต้นอังกฤษ + ใช้ภาษาที่ส่งมากับคำถาม (T24 · 3 ธ.ค. 2569)
{
  const f = fakeGemini([]);
  const B = create({ D, E, fetchFn: f, store: mem(), bundledKey: "k" });
  ok((await B.handle("status", {})).lang === "en", "ภาษาเริ่มต้น = en");
  const th = await B.handle("chat", { message: "ใช้โมก้าพอทครั้งแรก ต้องใส่น้ำแค่ไหน", lang: "th" });
  const en = await B.handle("chat", { message: "ใช้โมก้าพอทครั้งแรก ต้องใส่น้ำแค่ไหน", lang: "en" });
  const thai = (r) => /[\u0E00-\u0E7F]/.test(JSON.stringify(r.card && r.card.lines));
  ok(th.kind === "local" && thai(th) && en.kind === "local" && !thai(en), "คำถามเดียวกัน ตอบตามภาษาที่ส่งมา", JSON.stringify([th.card?.lines?.[0], en.card?.lines?.[0]]));
}
console.log(fail ? `\nไม่ผ่าน ${fail}` : "\nผ่านทั้งหมด ✅");
process.exit(fail ? 1 : 0);
