// เทสต์ตัวหาค่าผสม — node web/test_brewcalc.mjs  (ไม่ใช้เน็ต ไม่ใช้ AI)
// ตรวจ: ทุกเครื่อง × strength × acidity × body × roast × ปริมาณ → ค่าไม่หลุดช่วงของเครื่อง · ไม่ throw · < 1 ms/ครั้ง
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const C = require("../ui/brewcalc.js");
const D = require("../ui/machines_data.js");

let fail = 0, pass = 0;
const ok = (cond, name, extra = "") => { if (cond) pass++; else { fail++; if (fail <= 40) console.log(`✗ ${name} ${extra}`); } };
const eq = (a, b, name) => { const x = JSON.stringify(a), y = JSON.stringify(b); ok(x === y, name, `\n   got ${x}\n   exp ${y}`); };
const within = (v, r) => v >= r[0] - 1e-9 && v <= r[1] + 1e-9;
const sub = (a, r) => a === null ? r === null : (r !== null && within(a[0], r) && within(a[1], r) && a[0] <= a[1]);
const hasTh = (list) => list.every((w) => typeof w.th === "string" && w.th && typeof w.en === "string" && w.en);

// ---------------------------------------------------------------- ข้อมูล
eq(D.machines.map((m) => m.id), ["moka", "espresso", "drip", "frenchpress", "aeropress"], "data: 5 เครื่องตามลำดับ");

// ---------------------------------------------------------------- ทุกชุดค่า ไม่หลุดช่วง
const LV = [-1, 0, 1];
const AMOUNTS = [{}, { water_ml: 30 }, { water_ml: 250 }, { water_ml: 1200 }, { water_ml: 99999 }, { cups: 1 }, { cups: 3 }, { cups: 18 }, { cups: 40 }];
let n = 0;
const t0 = performance.now();
for (const m of D.machines) {
  for (const strength of LV) for (const acidity of LV) for (const body of LV) for (const roast of C.ROASTS) for (const amt of AMOUNTS) {
    const r = C.recommend(D, { machine: m.id, strength, acidity, body, roast, ...amt });
    n++;
    const tag = `${m.id} s${strength} a${acidity} b${body} ${roast} ${JSON.stringify(amt)}`;
    if (r.error) { ok(false, "ไม่ควร error", tag); continue; }
    ok(within(r.ratio, m.ratio), "ratio ในช่วง", tag + ` ${r.ratio}`);
    ok(within(r.dose_g, [m.dose_g.min, m.dose_g.max]), "dose ในช่วง", tag + ` ${r.dose_g}`);
    ok(r.water_ml > 0 && Number.isFinite(r.water_ml), "water > 0", tag);
    ok(Math.abs(r.water_ml / r.ratio - r.dose_g) <= 0.5 || Math.abs(r.dose_g * r.ratio - r.water_ml) <= 0.5 + 1e-9, "dose × ratio ≈ water", tag + ` ${r.dose_g}×${r.ratio}=${r.water_ml}`);
    ok(sub(r.temp_c, m.temp_c), "temp ในช่วง", tag + ` ${JSON.stringify(r.temp_c)}`);
    ok(sub(r.time_s, m.time_s), "time ในช่วง", tag + ` ${JSON.stringify(r.time_s)}`);
    eq(r.pressure_bar, m.pressure_bar, "pressure = ของเครื่อง " + tag);
    eq(r.grind_rank, m.grind_rank, "grind_rank " + tag);
    ok(hasTh(r.why) && hasTh(r.warnings) && r.why.length >= 1, "why/warnings มี th/en", tag);
  }
}
const ms = (performance.now() - t0) / n;
ok(ms < 1, `เวลาเฉลี่ย < 1 ms (${ms.toFixed(4)} ms × ${n})`);
console.log(`ลอง ${n} ชุดค่า · เฉลี่ย ${ms.toFixed(4)} ms/ครั้ง`);

// ---------------------------------------------------------------- ทิศทางถูก
const R = (o) => C.recommend(D, o);
ok(R({ machine: "drip", strength: 1 }).ratio < R({ machine: "drip" }).ratio, "drip: เข้มขึ้น → ratio ต่ำลง");
ok(R({ machine: "drip", strength: -1 }).ratio > R({ machine: "drip" }).ratio, "drip: อ่อนลง → ratio สูงขึ้น");
eq(R({ machine: "drip" }).ratio, 16, "drip: กลางช่วง 1:16");
eq([R({ machine: "espresso", strength: 1 }).ratio, R({ machine: "espresso" }).ratio, R({ machine: "espresso", strength: -1 }).ratio], [1.5, 2, 2.5], "espresso: 1.5 / 2 / 2.5");
eq(R({ machine: "espresso" }).dose_g, 18, "espresso: ค่าเริ่มต้น 18 g");
eq(R({ machine: "espresso" }).water_ml, 36, "espresso: 18 g → 36 g (1:2)");
ok(R({ machine: "espresso" }).yield === true && R({ machine: "drip" }).yield === false, "espresso: water = yield");
eq(R({ machine: "drip", roast: "light" }).temp_c, [94, 96], "drip คั่วอ่อน → ครึ่งบน 94–96");
eq(R({ machine: "drip", roast: "dark" }).temp_c, [92, 94], "drip คั่วเข้ม → ครึ่งล่าง 92–94");
eq(R({ machine: "drip", roast: "medium" }).temp_c, [92, 96], "drip คั่วกลาง → ทั้งช่วง");
eq(R({ machine: "drip", roast: "medium", acidity: -1 }).temp_c, [94, 96], "เปรี้ยวน้อยลง → ร้อนขึ้น");
eq(R({ machine: "drip", roast: "light", acidity: 1 }).temp_c, [92, 96], "คั่วอ่อน + อยากสดใส → หักล้าง = ทั้งช่วง");
eq(R({ machine: "espresso", body: 1 }).time_s, [28, 30], "espresso บอดี้หนา → เวลาช่วงบน");
eq(R({ machine: "espresso", acidity: 1 }).time_s, [25, 28], "espresso อยากสดใส → เวลาช่วงล่าง");
eq(R({ machine: "drip", water_ml: 320 }).dose_g, 20, "drip: น้ำ 320 ml → กาแฟ 20 g");
eq(R({ machine: "frenchpress", water_ml: 300 }).dose_g, 20, "frenchpress: 300 ml → 20 g (1:15)");
eq(R({ machine: "aeropress", water_ml: 220 }).dose_g, 16.5, "aeropress: 220 ml / 1:13.5 = 16.3 → ปัด 0.5 = 16.5 g");

// ---------------------------------------------------------------- moka
{
  const r = R({ machine: "moka", cups: 3 });
  eq([r.water_ml, r.dose_g, r.ratio], [150, 15, 10], "moka 3 ถ้วย = น้ำ 150 ml กาแฟ 15 g (ตรงขั้น 4 ของ 3D)");
  eq(r.temp_c, null, "moka: ไม่มีตัวเลขอุณหภูมิ");
  eq(r.time_s, null, "moka: ไม่จับเวลา");
  ok(R({ machine: "moka", strength: 1 }).warnings.some((w) => w.en.includes("single ratio")), "moka: เข้มขึ้น → เตือนว่ามี ratio เดียว");
  ok(R({ machine: "moka", body: 1 }).warnings.some((w) => w.en.includes("not timed")), "moka: บอดี้ → เตือนว่าไม่จับเวลา");
  eq(R({ machine: "moka", cups: 18 }).dose_g, 90, "moka 18 ถ้วย = 90 g (ขอบบน)");
  ok(R({ machine: "moka", cups: 40 }).warnings.length > 0 && R({ machine: "moka", cups: 40 }).dose_g === 90, "moka 40 ถ้วย → clamp + เตือน");
}
ok(R({ machine: "drip", cups: 2 }).warnings.some((w) => w.en.includes("moka")), "cups กับเครื่องอื่น → เตือน");
ok(R({ machine: "espresso", water_ml: 500 }).warnings.length > 0 && R({ machine: "espresso", water_ml: 500 }).dose_g === 21, "espresso yield 500 → clamp 21 g");
ok(R({ machine: "drip", roast: "dark" }).warnings.some((w) => w.en.includes("outside the recommended")), "drip คั่วเข้ม → เตือนนอกช่วงแนะนำ");
ok(R({ machine: "aeropress", roast: "light" }).warnings.length === 0, "aeropress คั่วอ่อน → ไม่เตือน");

// ---------------------------------------------------------------- input แปลก ไม่ throw
const WEIRD = [undefined, null, {}, { machine: "x" }, { machine: "drip", strength: "abc" }, { machine: "drip", strength: 5 }, { machine: "drip", strength: 0.6 },
  { machine: "drip", roast: "burnt" }, { machine: "drip", water_ml: -5 }, { machine: "drip", water_ml: "200" }, { machine: "drip", water_ml: NaN },
  { machine: "moka", cups: "abc" }, { machine: "moka", cups: 0 }, { machine: "drip", acidity: Infinity }, { machine: "espresso", body: [] }];
for (const w of WEIRD) {
  let r, err = null;
  try { r = C.recommend(D, w); } catch (e) { err = e; }
  ok(!err, "ไม่ throw " + JSON.stringify(w), String(err));
}
eq(C.recommend(D, { machine: "x" }), { error: "unknown_machine" }, "machine ไม่มี → error");
eq(C.recommend(null, { machine: "drip" }), { error: "unknown_machine" }, "data null → error");
eq(R({ machine: "drip", strength: 5 }).ratio, R({ machine: "drip", strength: 1 }).ratio, "strength 5 → ปัดเป็น 1");
ok(R({ machine: "drip", strength: 5 }).warnings.length === 1, "strength 5 → เตือน 1 ข้อ");
eq(R({ machine: "drip", water_ml: "200" }).water_ml, 200, "water_ml เป็น string ตัวเลขใช้ได้");
eq(R({ machine: "drip", roast: "burnt" }).roast, "medium", "roast ไม่รู้จัก → medium");

// ---------------------------------------------------------------- fix
const F = (m, s) => C.fix(D, m, s);
eq(F("espresso", "sour").map((a) => a.param + a.dir), ["grind-1", "temp1", "time1"], "fix espresso sour");
eq(F("drip", "bitter").map((a) => a.param + a.dir), ["grind1", "temp-1", "time-1"], "fix drip bitter");
eq(F("frenchpress", "weak").map((a) => a.param + a.dir), ["dose1", "ratio-1"], "fix weak");
eq(F("aeropress", "strong").map((a) => a.param + a.dir), ["dose-1", "ratio1"], "fix strong");
{
  const b = F("moka", "bitter");
  ok(!b.some((a) => a.param === "temp" || a.param === "time"), "moka: ตัด temp/time ออก");
  ok(b.some((a) => a.param === "tip" && a.th.includes("เสียงเดือดฟู่")), "moka bitter: เติมคำแนะนำยกลงเมื่อได้ยินเสียงฟู่");
}
eq(C.fix(D, "x", "sour"), { error: "unknown_machine" }, "fix: เครื่องไม่มี");
eq(C.fix(D, "drip", "salty"), { error: "unknown_symptom" }, "fix: อาการไม่มี");
for (const m of D.machines) for (const s of ["sour", "bitter", "weak", "strong"]) {
  const a = F(m.id, s);
  ok(Array.isArray(a) && a.length >= 1 && hasTh(a), `fix ${m.id} ${s} มีอย่างน้อย 1 ข้อ`);
}

// ---------------------------------------------------------------- v11.1 เส้นชี้ (calloutValue)
const CV = (m, v, c) => C.calloutValue(D, m, v, c);
eq(CV("espresso", { ref: "pressure_bar", unit: "bar" }), "8–10 bar", "espresso pressure มาตรฐาน");
eq(CV("espresso", { ref: "yield_g", unit: "g" }), "36 g", "espresso yield มาตรฐาน = dose × ratio กลาง (ตรงกับขั้นตอน 18 g → 36 g)");
eq(CV("moka", { ref: "ratio", unit: "" }), "1:10", "moka ratio ค่าเดียว");
eq(CV("moka", { ref: "time_s", unit: "s" }), null, "moka ไม่มีเวลา → null");
eq(CV("drip", { ref: "pressure_bar", unit: "bar" }), null, "drip แรงดัน [0,0] → null");
eq(CV("drip", { ref: "temp_c", unit: "°C" }), "92–96 °C", "drip temp มีวรรคก่อน °C");
eq(CV("aeropress", { ref: "pressure_bar", unit: "bar" }), "0.25–0.75 bar", "aeropress ทศนิยม");
eq(CV("espresso", { ref: "water_ml", unit: "ml" }), null, "espresso ห้าม water_ml");
eq(CV("drip", { ref: "yield_g", unit: "g" }), null, "drip ห้าม yield_g");
eq(CV("x", { ref: "dose_g", unit: "g" }), null, "เครื่องไม่มี → null");
eq(CV("drip", { ref: "nope", unit: "" }), null, "ref ไม่มี → null");
eq(CV("drip", null), null, "value null → null");
{
  const e1 = R({ machine: "espresso", strength: 1 });
  ok(CV("espresso", { ref: "ratio", unit: "" }, e1) !== CV("espresso", { ref: "ratio", unit: "" }), "calc espresso strength +1 → ratio ≠ มาตรฐาน", CV("espresso", { ref: "ratio", unit: "" }, e1));
  eq(CV("espresso", { ref: "yield_g", unit: "g" }, e1), String(Math.round(e1.dose_g * e1.ratio * 100) / 100) + " g", "calc yield = dose × ratio ของผู้ใช้");
  eq(CV("drip", { ref: "dose_g", unit: "g" }, e1), "20 g", "calc ของเครื่องอื่น → ใช้มาตรฐาน");
  const d1 = R({ machine: "drip", water_ml: 500 });
  eq(CV("drip", { ref: "water_ml", unit: "ml" }, d1), d1.water_ml + " ml", "calc drip water_ml");
  eq(CV("drip", { ref: "dose_g", unit: "g" }, { error: "unknown_machine" }), "20 g", "calc error → มาตรฐาน");
}
eq(C.fillCallout("หยุดที่ {v}", "36 g"), "หยุดที่ 36 g", "fillCallout แทน {v}");
eq(C.fillCallout("x", null), "x", "fillCallout ไม่มี {v}");
for (const m of D.machines) for (const [i, s] of m.steps.entries()) for (const c of s.callouts || []) {
  if (!c.value) continue;
  ok(CV(m.id, c.value) !== null, `${m.id} ขั้น ${i} ${c.part}: ค่ามาตรฐานไม่ null`);
  for (const w of [{}, { strength: 1, body: -1 }, { water_ml: 500, acidity: 1 }]) {
    const r = R({ machine: m.id, ...w });
    const v = CV(m.id, c.value, r);
    ok(v !== null && !/NaN|undefined/.test(v), `${m.id} ขั้น ${i} ${c.part}: ค่าจาก calc ใช้ได้ ${JSON.stringify(w)}`, v);
  }
}

// เวลาเดียว (french press 240 s) + ปรับ body/acidity → เตือน ไม่ใช่ "ช่วงบนของ 240–240" (เจอโดยชุดซ่อน T24)
for (const o of [{ body: 1 }, { acidity: -1 }, { body: -1 }]) {
  const r = R({ machine: "frenchpress", ...o });
  ok(!r.why.some((w) => /240–240/.test(w.th + w.en)) && r.warnings.some((w) => /240/.test(w.en)), "เวลาเดียวไม่เขียนช่วงซ้ำ", JSON.stringify(o));
}
console.log(`\n${fail ? "✗" : "✓"} ${pass} ผ่าน · ${fail} ไม่ผ่าน`);
process.exit(fail ? 1 : 0);
