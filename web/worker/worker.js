// ตัวกลางระหว่างเว็บ Coffee Expert Agent กับ Gemini — Cloudflare Worker
// ทำไมต้องมี: คีย์ที่ฝังในเว็บสาธารณะถูก Google ลบอัตโนมัติ (3 ต.ค. 2569 สร้าง 23:41 → ถูกลบ 23:48 หลัง push ขึ้น GitHub)
// ตัวนี้เก็บคีย์ไว้ใน Cloudflare (secret GEMINI_API_KEY) — คีย์ไม่ขึ้น GitHub และไม่ถึงเบราว์เซอร์เลย
//
//   POST /v1/generate/<model>   ส่งต่อ body ไป Gemini generateContent (เฉพาะรุ่นใน MODELS) → คืนผลตามจริง
//   POST /v1/embed              ส่งต่อ body ไป Gemini batchEmbedContents (เฉพาะรุ่นใน EMBED_MODELS, 1–4 ข้อความ) — ใช้ค้นแบบเวกเตอร์
//   GET  /v1/quota              ตัวนับโควตารวมของทุกคนที่ใช้เว็บวันนี้ (แบบ realtime ใกล้เคียง — KV อัปเดตภายในไม่กี่วินาที)
//
// กันใช้ผิดทาง: รับเฉพาะ Origin ใน ALLOWED_ORIGINS · จำกัดครั้งต่อ IP ต่อวัน (IP_DAILY_LIMIT) · body ≤ 200 KB
// (Origin ปลอมได้ถ้าไม่ใช้เบราว์เซอร์ จึงต้องมีเพดานต่อ IP อีกชั้น)
const GOOGLE = "https://generativelanguage.googleapis.com/v1beta/models/";
const MAX_BODY = 200_000;
const MAX_EMBED_BODY = 20_000;   // embed ส่งแค่คำถามสั้น ๆ ไม่กี่ข้อ
const MAX_EMBED_REQS = 4;

// วันของโควตา Google = เที่ยงคืนเวลาแปซิฟิก (ประมาณ UTC-8 เหมือน quota.py)
const quotaDay = () => new Date(Date.now() - 8 * 3600_000).toISOString().slice(0, 10);

function json(obj, status, headers) {
  return new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json", ...headers } });
}
function err(status, code, message, headers) {
  return json({ error: { code: status, status: code, message } }, status, headers);
}

function corsFor(origin, env) {
  const allowed = String(env.ALLOWED_ORIGINS || "").split(",").map((s) => s.trim()).filter(Boolean);
  const ok = allowed.some((a) => a === origin || (a.endsWith("*") && origin.startsWith(a.slice(0, -1))));
  return { ok, headers: ok ? { "Access-Control-Allow-Origin": origin, Vary: "Origin",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400" } : {} };
}

async function readQuota(env, day) {
  const q = await env.QUOTA.get(`q:${day}`, "json");
  return q || { day, used: {}, limit: {}, cool: {} };
}

async function recordUpstream(env, day, model, status, body) {
  const q = await readQuota(env, day);
  q.used[model] = (q.used[model] || 0) + 1;
  if (status === 429) {                                  // เก็บค่าจริงที่ Google บอกมา (เหมือน quota.record_rate_limit)
    for (const d of (body && body.error && body.error.details) || []) {
      const t = String(d["@type"] || "");
      if (t.endsWith("RetryInfo") && d.retryDelay) q.cool[model] = Date.now() + parseFloat(d.retryDelay) * 1000;
      if (t.endsWith("QuotaFailure")) for (const v of d.violations || []) {
        if (v.quotaValue) q.limit[model] = parseInt(v.quotaValue, 10);
        if (String(v.quotaId || "").includes("PerDay") && v.quotaValue) q.used[model] = Math.max(q.used[model], parseInt(v.quotaValue, 10));
      }
    }
  } else if ([500, 502, 503, 504].includes(status)) {
    q.cool[model] = Date.now() + 90_000;                 // คนแน่น → พักรุ่นนี้ 90 วิ (OVERLOAD_PAUSE)
  }
  await env.QUOTA.put(`q:${day}`, JSON.stringify(q), { expirationTtl: 3 * 86400 });
}

// เพดานต่อ IP ต่อวัน — คืน Response 429 ถ้าเกิน ไม่งั้นนับเพิ่มแล้วคืน null
async function ipCap(env, key, cap, message, headers) {
  const used = parseInt((await env.QUOTA.get(key)) || "0", 10);
  if (used >= cap) return err(429, "CEA_IP_LIMIT", message, headers);
  await env.QUOTA.put(key, String(used + 1), { expirationTtl: 2 * 86400 });
  return null;
}

// POST /v1/embed — แยกโควตาจาก generate (Google นับ embedding แยกกัน จึงไม่บันทึกลง q:${day})
async function handleEmbed(req, env, day, cors) {
  const bad = (msg) => err(400, "CEA_EMBED_BAD", msg, cors.headers);
  if (!env.GEMINI_API_KEY) return err(500, "CEA_NO_KEY", "ตัวกลางยังไม่ได้ตั้งคีย์ Gemini", cors.headers);
  const body = await req.text();
  if (new TextEncoder().encode(body).length > MAX_EMBED_BODY) return bad("คำขอ embed ใหญ่เกินไป");
  let parsed;
  try { parsed = JSON.parse(body); } catch { return bad("body ไม่ใช่ JSON"); }
  const reqs = parsed && Array.isArray(parsed.requests) ? parsed.requests : null;
  if (!reqs || reqs.length < 1 || reqs.length > MAX_EMBED_REQS) return bad(`requests ต้องมี 1–${MAX_EMBED_REQS} รายการ`);
  const allowed = String(env.EMBED_MODELS || "").split(",").map((s) => s.trim()).filter(Boolean);
  const first = reqs[0] && reqs[0].model;
  // ทุกข้อต้องเป็นรุ่นเดียวกัน และอยู่ใน EMBED_MODELS (Google บังคับให้ตรงกับรุ่นใน URL)
  if (typeof first !== "string" || !first.startsWith("models/") || !allowed.includes(first.slice(7))) return bad("ใช้รุ่น embed นี้ไม่ได้");
  if (!reqs.every((r) => r && r.model === first)) return bad("ทุกข้อต้องใช้รุ่น embed เดียวกัน");
  const model = first.slice(7);

  const ip = req.headers.get("CF-Connecting-IP") || "unknown";
  const cap = parseInt(env.IP_DAILY_EMBED_LIMIT || "80", 10);
  const over = await ipCap(env, `ipe:${day}:${ip}`, cap,
    `เครื่องนี้ใช้ค้นแบบเวกเตอร์ครบ ${cap} ครั้งของวันนี้แล้ว — ยังค้นแบบคำปกติในเครื่องได้ หรือใส่คีย์ของตัวเองที่ ตั้งค่า ⚙️`, cors.headers);
  if (over) return over;

  const upstream = await fetch(`${env.UPSTREAM_EMBED || env.UPSTREAM || GOOGLE}${encodeURIComponent(model)}:batchEmbedContents`, {
    method: "POST", headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY }, body,
  });
  const text = await upstream.text();
  const qe = (await env.QUOTA.get(`qe:${day}`, "json")) || { day, used: 0 };   // นับครั้งที่เรียก embed วันนี้ (แค่ดูเล่น)
  qe.used += 1;
  await env.QUOTA.put(`qe:${day}`, JSON.stringify(qe), { expirationTtl: 3 * 86400 });
  return new Response(text, { status: upstream.status, headers: { "Content-Type": "application/json", ...cors.headers } });
}

export default {
  async fetch(req, env) {
    const origin = req.headers.get("Origin") || "";
    const cors = corsFor(origin, env);
    if (req.method === "OPTIONS") return new Response(null, { status: cors.ok ? 204 : 403, headers: cors.headers });
    if (!cors.ok) return err(403, "CEA_ORIGIN", "เรียกได้เฉพาะจากเว็บ Coffee Expert Agent", {});
    const url = new URL(req.url);
    const day = quotaDay();

    if (req.method === "GET" && url.pathname === "/v1/quota") {
      const q = await readQuota(env, day);
      const qe = await env.QUOTA.get(`qe:${day}`, "json");
      return json({ ...q, now: Date.now(), ip_daily_limit: parseInt(env.IP_DAILY_LIMIT || "40", 10),
        embed_used: (qe && qe.used) || 0 }, 200, cors.headers);
    }
    if (req.method === "POST" && url.pathname === "/v1/embed") return handleEmbed(req, env, day, cors);

    const m = url.pathname.match(/^\/v1\/generate\/([A-Za-z0-9.\-]+)$/);
    if (req.method !== "POST" || !m) return err(404, "NOT_FOUND", "not found", cors.headers);
    const model = m[1];
    const models = String(env.MODELS || "").split(",").map((s) => s.trim());
    if (!models.includes(model)) return err(400, "CEA_MODEL", `ใช้รุ่น ${model} ไม่ได้`, cors.headers);
    if (!env.GEMINI_API_KEY) return err(500, "CEA_NO_KEY", "ตัวกลางยังไม่ได้ตั้งคีย์ Gemini", cors.headers);

    const body = await req.text();
    if (body.length > MAX_BODY) return err(413, "CEA_TOO_LARGE", "คำขอใหญ่เกินไป", cors.headers);

    // เพดานต่อ IP ต่อวัน — กันคนเดียวใช้โควตาฟรีหมดทั้งวัน
    const ip = req.headers.get("CF-Connecting-IP") || "unknown";
    const ipKey = `ip:${day}:${ip}`;
    const used = parseInt((await env.QUOTA.get(ipKey)) || "0", 10);
    const cap = parseInt(env.IP_DAILY_LIMIT || "40", 10);
    if (used >= cap) return err(429, "CEA_IP_LIMIT", `เครื่องนี้ใช้ AI ครบ ${cap} ครั้งของวันนี้แล้ว — คำถามที่ตอบในเครื่องยังใช้ได้ หรือใส่คีย์ของตัวเองที่ ตั้งค่า ⚙️`, cors.headers);
    await env.QUOTA.put(ipKey, String(used + 1), { expirationTtl: 2 * 86400 });

    const upstream = await fetch(`${env.UPSTREAM || GOOGLE}${encodeURIComponent(model)}:generateContent`, {
      method: "POST", headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_API_KEY }, body,
    });
    const text = await upstream.text();
    let parsed = null;
    try { parsed = JSON.parse(text); } catch { /* ส่งต่อแบบข้อความ */ }
    await recordUpstream(env, day, model, upstream.status, parsed);
    return new Response(text, { status: upstream.status, headers: { "Content-Type": "application/json", ...cors.headers } });
  },
};
