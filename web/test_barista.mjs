// เทสต์ตัวแยกออร์เดอร์ + คิวบาริสต้า — node web/test_barista.mjs  (ไม่ใช้เน็ต ไม่ใช้ AI · นาฬิกาปลอม)
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import vm from "node:vm";
const require = createRequire(import.meta.url);
const B = require("../ui/barista.js");

const win = {};
vm.runInNewContext(readFileSync(new URL("../ui/barista_data.js", import.meta.url), "utf8"), { window: win });
const DATA = win.BARISTA_DATA;
const M = DATA.menus;

let fail = 0, pass = 0;
const ok = (cond, name, extra = "") => { if (cond) pass++; else { fail++; console.log(`✗ ${name} ${extra}`); } };
const eq = (a, b, name) => { const x = JSON.stringify(a), y = JSON.stringify(b); ok(x === y, name, `\n   got ${x}\n   exp ${y}`); };

// ---------------------------------------------------------------- ข้อมูล
const COFFEE_N = DATA.menus.filter((m) => m.group !== "tea").length;
ok(COFFEE_N === 54 && DATA.menus.every((m) => m.prep_s > 0), "data: กาแฟ 54 เมนู prep_s ครบ", String(COFFEE_N));
ok(DATA.menus.filter((m) => m.group === "tea").every((m) => m.image === null && m.prep_s >= 10 && m.prep_s <= 1800), "data: เมนูชา image null + prep_s 10–1800");
ok(DATA.menus.every((m) => m.image === null || (m.image.file && "credit" in m.image && "license" in m.image)), "data: image รูปแบบถูก");
ok(typeof DATA.image_base === "string" && DATA.image_base.startsWith("http"), "data: image_base");

// ---------------------------------------------------------------- parseOrder
const f = (r) => r.items.map((i) => `${i.menu_id}x${i.qty}${i.temp ? "/" + i.temp : ""}${i.sweet ? "/" + i.sweet : ""}${i.milk ? "/" + i.milk : ""}${i.note ? "/" + i.note : ""}`).join("|");
const P = (s) => B.parseOrder(s, M);
const cases = [
  // จำนวน: ก่อน/หลัง/ไทย/อารบิก/คำ/ตัวคูณ
  ["ลาเต้2", "latte" + "x2"],
  ["เอสเปรสโซ×3", "espressox3"],
  ["สามลาเต้", "lattex3"],
  ["๒ ลาเต้", "lattex2"],
  ["ลาเต้ x2", "lattex2"],
  ["2x latte", "lattex2"],
  ["3 cappuccinos", "cappuccinox3"],
  ["ลาเต้ 2 แก้ว", "lattex2"],
  ["cappuccino 2 cups", "cappuccinox2"],
  ["two espresso, one latte", "espressox2|lattex1"],
  ["ten lattes", "lattex10"],
  ["สิบสองลาเต้", "lattex12"],
  ["latte", "lattex1"],
  // กฎผูกเลข (RV-1-01)
  ["2 ลาเต้ 3 มอคค่า", "lattex2|mochax3"],
  ["ลาเต้ 2 มอคค่า 3", "lattex2|mochax3"],
  ["latte 2 และ mocha 3", "lattex2|mochax3"],
  ["latte 2 3 mocha", "lattex2|mochax3"],
  ["ลาเต้ มอคค่า 3", "lattex1|mochax3"],
  ["latte 1 latte 2", "lattex1|lattex2"],
  // อุณหภูมิ / alias ที่มีอุณหภูมิในตัว
  ["ลาเต้เย็น 2", "iced-lattex2/iced"],
  ["iced americano 2", "americanox2/iced"],
  ["อเมริกาโน่ร้อน", "americanox1/hot"],
  ["อเมริกาโน่ เย็น", "americanox1/iced"],
  ["iced mocha", "mochax1/iced"],
  ["mocha hot", "mochax1/hot"],
  ["เอสเปรสโซเย็น", "espressox1/iced"],          // ขัดกับเมนู = เก็บตามที่สั่ง
  ["ลาเต้ปั่น", "iced-lattex1/iced"],            // alias ชี้เมนู iced อยู่แล้ว → ไม่มี note
  ["ลาเต้ ปั่น", "iced-lattex1/iced/ปั่น"],
  ["americano ปั่น", "americanox1/iced/ปั่น"],
  // ตัวปรับ
  ["มอคค่าเย็น หวานน้อย", "mochax1/iced/less"],
  ["ลาเต้ ไม่หวาน นมถั่วเหลือง", "lattex1/none/soy"],
  ["latte no sugar oat", "lattex1/none/oat"],
  ["latte normal sweet", "lattex1/normal"],
  ["latte extra sweet 2", "lattex2/more"],
  ["ลาเต้ lactose free", "lattex1/lactose-free"],
  ["oat latte", "lattex1/oat"],
  ["ลาเต้ นมอัลมอนด์ มอคค่า นมวัว", "lattex1/almond|mochax1/dairy"],
  ["latte, oat mocha", "lattex1|mochax1/oat"],
  ["oat latte and iced mocha", "lattex1/oat|mochax1/iced"],
  ["2 lattes with soy milk", "lattex2/soy"],
  // all / ทั้งหมด
  ["ลาเต้ 2 มอคค่า ทั้งหมด หวานมาก", "lattex2/more|mochax1/more"],
  ["latte 2 mocha 3 all iced", "iced-lattex2/iced|mochax3/iced"],
  ["all oat latte mocha", "lattex1/oat|mochax1/oat"],
  // ตัวคั่น
  ["ลาเต้ + มอคค่า กับ เอสเปรสโซ", "lattex1|mochax1|espressox1"],
  ["ลาเต้\nมอคค่า\nespresso", "lattex1|mochax1|espressox1"],
  ["ลาเต้ ,, ,มอคค่า", "lattex1|mochax1"],
  ["ขอ ลาเต้ ร้อน 2 แก้ว และ อเมริกาโน่ เย็น 1 ที่ ด้วยค่ะ", "lattex2/hot|americanox1/iced"],
  ["ขอลาเต้ร้อนสองแก้วครับ", "lattex2/hot"],
  // ชื่อซ้อน: เลือกยาวสุด
  ["มอคค่าพอท", "moka-potx1"],
  ["เดอร์ตี้มัทฉะ", "matcha-espressox1"],
  ["latte macchiato", "latte-macchiatox1"],
  ["caramel macchiato 2", "latte-macchiatox2"],
  ["ลาเต้มัคคิอาโต้ 2", "latte-macchiatox2"],
  ["dirty coffee, dirty matcha", "dirty-coffeex1|matcha-espressox1"],
  ["doppio (double shot)", "doppiox1"],
  ["เอสเปรสโซ่ 1 ช็อต", "espressox1"],
  ["2 espresso shots", "espressox2"],
  ["ช็อตกาแฟ 2", "espressox2"],
  ["ช็อตคู่", "doppiox1"],
  ["v60 2", "pour-overx2"],
  // พิมพ์ผิด (เฉพาะลาติน ≥ 5)
  ["cappucino 2, amerciano", "cappuccinox2|americanox1"],
  ["expresso 2", "espressox2"],
];
for (const [s, exp] of cases) { const r = P(s); ok(f(r) === exp && r.ok, `parse ${JSON.stringify(s)}`, `got ${f(r)} left=${r.leftover} exp ${exp}`); }
ok(cases.length >= 40, "จำนวนประโยคทดสอบ ≥ 40", String(cases.length));

// ลบ: ไม่เดา → leftover
const neg = [
  ["ซุปไก่ 1 แก้ว", "", ["ซุปไก่ 1"]],
  ["pizza", "", ["pizza"]],
  ["ข้าวผัด ลาเต้", "lattex1", ["ข้าวผัด"]],
  ["latte pizza mocha", "lattex1|mochax1", ["pizza"]],
  ["สวัสดีครับ ลาเต้", "lattex1", ["สวัสดี"]],
  ["hello", "", ["hello"]],
  ["espresso lemon", "espressox1", ["lemon"]],
  ["ลาเต้ 25", "", ["ลาเต้ 25"]],
  ["ลาเต้ 0", "", ["ลาเต้ 0"]],
  ["ลาเต้ 21 มอคค่า", "mochax1", ["ลาเต้ 21"]],
  ["pizza 2 lattes", "lattex2", ["pizza"]],
  ["ลาเต้ ข้าวผัด 2", "lattex1", ["ข้าวผัด 2"]],
  ["โต๊ะ 5 ลาเต้ 2", "lattex2", ["โต๊ะ 5"]],
  ["ลาเต้ 2 โต๊ะ 5", "lattex2", ["โต๊ะ 5"]],
];
for (const [s, exp, left] of neg) { const r = P(s); ok(f(r) === exp && JSON.stringify(r.leftover) === JSON.stringify(left) && !r.ok, `leftover ${JSON.stringify(s)}`, `got ${f(r)} left=${JSON.stringify(r.leftover)}`); }
for (const s of ["", "   ", null, undefined]) { const r = P(s); ok(r.items.length === 0 && !r.ok && Array.isArray(r.leftover), `ว่าง ${JSON.stringify(s)}`); }
ok(B.parseOrder("latte", null).ok === false, "menus ว่าง/null ไม่ throw");
ok(P("matcha").items.length === 0 && P("matcha").leftover[0] === "matcha", "matcha ไม่ใช่เมนู → ไม่เดา");

// ประสิทธิภาพ
{
  const sample = cases.map((c) => c[0]).concat(neg.map((c) => c[0]));
  for (let i = 0; i < 50; i++) P(sample[i % sample.length]);   // อุ่น cache
  const t0 = process.hrtime.bigint();
  for (let i = 0; i < 1000; i++) P(sample[i % sample.length]);
  const ms = Number(process.hrtime.bigint() - t0) / 1e6 / 1000;
  console.log(`perf parseOrder: ${ms.toFixed(4)} ms/ประโยค (1000 ครั้ง)`);
  ok(ms < 5, "perf < 5 ms/ประโยค", String(ms));
}

// ---------------------------------------------------------------- validateAiItems
{
  const r = B.validateAiItems({
    items: [
      { menu_id: "latte", qty: 2, temp: "hot", sweet: "less", milk: "oat", note: "x" },
      { menu_id: "pizza", qty: 1 },
      { menu_id: "mocha", qty: 99 },
      { menu_id: "mocha", qty: 0 },
      { menu_id: "mocha", qty: "abc" },
      { menu_id: "espresso", qty: 3, temp: "lava", sweet: "super", milk: "goat", note: 5 },
      { menu_id: "americano", qty: "2" },
      { menu_id: "cappuccino", qty: 1.4 },
      null, "junk",
    ],
    leftover: ["ชาไทย"],
  }, M);
  eq(r.items.map((i) => i.menu_id), ["latte", "espresso", "americano", "cappuccino"], "validate: เหลือเฉพาะรายการถูก");
  eq(r.items[0], { menu_id: "latte", qty: 2, temp: "hot", sweet: "less", milk: "oat", note: "x" }, "validate: ค่าถูกคงเดิม");
  eq([r.items[1].temp, r.items[1].sweet, r.items[1].milk, r.items[1].note], [null, null, null, ""], "validate: enum นอกรายการ → null");
  eq(r.items[2].qty, 2, "validate: qty เลขเป็นสตริง");
  ok(r.leftover.includes("ชาไทย") && r.leftover.includes("pizza") && r.leftover.filter((x) => x === "mocha").length === 3, "validate: id ไม่รู้จัก/qty ผิด → leftover", JSON.stringify(r.leftover));
  eq(B.validateAiItems(null, M), { items: [], leftover: [], unknown_drinks: [] }, "validate: null");
  eq(B.validateAiItems([{ menu_id: "latte" }], M).items[0].qty, 1, "validate: ไม่มี qty = 1");
}
// stripPhones
eq(B.stripPhones("ลาเต้ 2 โทร 081-234-5678"), "ลาเต้ 2 โทร", "phone: 081-234-5678");
eq(B.stripPhones("0812345678 ลาเต้"), "ลาเต้", "phone: 0812345678");
eq(B.stripPhones("ลาเต้ +66 81 234 5678 ด้วย"), "ลาเต้ ด้วย", "phone: +66 81 234 5678");
eq(B.stripPhones("ติดต่อ 02-123-4567 นะ"), "ติดต่อ นะ", "phone: landline 9 หลัก");
eq(B.stripPhones("ลาเต้ 2"), "ลาเต้ 2", "phone: เก็บ 'ลาเต้ 2'");
eq(B.stripPhones("ลาเต้ 2 มอคค่า 3 เอสเปรสโซ 12"), "ลาเต้ 2 มอคค่า 3 เอสเปรสโซ 12", "phone: ตัวเลขสั่งไม่โดนลบ");
eq(B.stripPhones(null), "", "phone: null");

// ---------------------------------------------------------------- คิว
const T0 = new Date(2026, 10, 26, 10, 0, 0).getTime();
const mkStore = (opts = {}) => {
  const m = new Map();
  const s = { m, getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => { m.set(k, String(v)); } };
  if (!opts.noRemove) s.removeItem = (k) => { m.delete(k); };
  return s;
};
const clk = (t = T0) => { const c = { t, now: () => c.t, adv: (s) => { c.t += s * 1000; }, set: (x) => { c.t = x; } }; return c; };
const mk = (store = mkStore(), c = clk()) => ({ q: B.create({ data: DATA, store, now: c.now }), store, c });
const it = (menu_id, qty = 1, extra = {}) => ({ menu_id, qty, temp: null, sweet: null, milk: null, note: "", ...extra });
const PREP = { latte: 100, espresso: 40, americano: 60, mocha: 120 };
const mkq = (store, c) => { const x = mk(store, c); x.q.setSettings({ prep_override: PREP, sla_s: 300, soon_s: 60 }); return x; };

// --- prep(): override > data > 120
{
  const { q } = mk();
  const dataLatte = M.find((m) => m.id === "latte").prep_s;
  ok(q.prep("latte") === dataLatte, "prep: data");
  q.setSettings({ prep_override: { latte: 77 } });
  ok(q.prep("latte") === 77, "prep: override ชนะ data");
  ok(q.prep("nope") === 120 && B.DEFAULT_PREP_S === 120, "prep: ไม่รู้จัก = 120");
  q.setSettings({ prep_override: { latte: -5 } });
  ok(q.prep("latte") === dataLatte, "prep: override ผิด → ใช้ data");
}

// --- add / update / cancel / complete / reopen
{
  const { q, c } = mkq();
  const a = q.add([it("latte", 2), it("espresso", 1)], "โต๊ะ 1");
  ok(a && a.no === 1 && a.status === "open" && a.pin === null && a.created === T0, "add: ฟิลด์เริ่มต้น");
  eq(a.items.map((i) => i.cups.length), [2, 1], "add: cups ตาม qty");
  eq(a.items[0].cups[0], { start: null, done: null }, "add: cup ว่าง");
  c.adv(5);
  const b = q.add([it("mocha")]);
  ok(b.no === 2 && b.id !== a.id, "add: เลขคิวเพิ่ม id ไม่ซ้ำ");
  ok(q.add([]) === null && q.add(null) === null && q.add([it("nope")]) === null && q.add([it("latte", 0)]) === null && q.add([it("latte", 21)]) === null, "add: ผิด → null");
  // update: qty เปลี่ยน เก็บแก้วที่เริ่มแล้ว
  q.startCup(a.id, 0, 0);
  c.adv(10);
  const u = q.update(a.id, { note: "ใหม่", items: [it("latte", 3), it("espresso", 1)] });
  ok(u.note === "ใหม่" && u.items[0].cups.length === 3 && u.items[0].cups[0].start === T0 + 5000, "update: qty เพิ่ม เก็บแก้วที่เริ่ม");
  const u2 = q.update(a.id, { items: [it("latte", 1), it("espresso", 1)] });
  ok(u2.items[0].cups.length === 1 && u2.items[0].cups[0].start === T0 + 5000, "update: qty ลด ทิ้งแก้วที่ยังไม่เริ่มก่อน");
  ok(q.update(a.id, { items: [it("nope")] }) === null && q.update("zzz", { note: "x" }) === null && q.update(a.id, null) === null, "update: ผิด → null");
  const u3 = q.update(a.id, { items: [it("mocha", 2), it("espresso", 1)] });
  ok(u3.items[0].cups.every((x) => x.start === null), "update: เปลี่ยนเมนู → cups ใหม่");
  // cancel / complete / reopen
  const cx = q.cancel(b.id);
  ok(cx.status === "cancelled" && q.list().length === 1 && q.cancel(b.id) === null, "cancel");
  const re = q.reopen(b.id);
  ok(re.status === "open" && re.pin === null && re.done_at === null && q.list().length === 2, "reopen หลัง cancel");
  c.adv(20);
  q.startCup(b.id, 0, 0);
  const cm = q.complete(b.id);
  ok(cm.status === "done" && cm.done_at === c.t && cm.items[0].cups[0].done === c.t && cm.pin === null, "complete: แก้วที่ยังไม่ stop = done ตอนนี้");
  ok(q.complete(b.id) === null, "complete ซ้ำ → null");
  const ro = q.reopen(b.id);
  ok(ro.status === "open" && ro.items[0].cups[0].done === null && ro.items[0].cups[0].start === T0 + 35000, "reopen: เก็บ start ล้าง done ทุกแก้ว");
}

// --- cups: start/stop/undo + complete อัตโนมัติ
{
  const { q, c } = mkq();
  const a = q.add([it("latte", 2)]);
  ok(q.startCup(a.id, 0, 0) && q.cupState(a.id, 0, 0).level === "ok", "startCup");
  c.adv(30);
  const t1 = c.t;
  q.stopCup(a.id, 0, 0);
  eq(q.cupState(a.id, 0, 0), { elapsed_s: 30, target_s: 100, level: "done" }, "cupState: done");
  ok(q.list().length === 1, "ยังเหลือแก้วที่ 2 → ยัง open");
  q.stopCup(a.id, 0, 1);
  ok(q.list().length === 0, "ครบทุกแก้ว → complete อัตโนมัติ");
  ok(q.history().done_today === 1, "history: done_today");
  const un = q.undoCup(a.id, 0, 1);
  ok(un.status === "open" && un.items[0].cups[1].done === null && un.items[0].cups[0].done === t1, "undoCup: ล้าง done + เปิดออร์เดอร์กลับ");
  ok(q.stopCup(a.id, 0, 0) === null && q.startCup(a.id, 0, 0) === null, "แก้วที่ done แล้ว stop/start ซ้ำ → null");
}

// --- cupState ขอบเขต
{
  const { q, c } = mkq();
  const a = q.add([it("latte", 1)]);   // target 100
  eq(q.cupState(a.id, 0, 0).level, "idle", "cupState idle");
  q.startCup(a.id, 0, 0);
  const lv = (s) => { c.set(T0 + s * 1000); return q.cupState(a.id, 0, 0).level; };
  eq([lv(0), lv(100), lv(100.001), lv(150), lv(150.001), lv(1000)], ["ok", "ok", "warn", "warn", "over", "over"], "cupState: ขอบ ok/warn/over (≤1×, ≤1.5×)");
}

// --- list(): slack, remaining, eta, late, reason, ลำดับ
{
  const { q, c } = mkq();
  const a = q.add([it("latte", 1)]);      // prep 100
  c.adv(10);
  const b = q.add([it("espresso", 2)]);   // prep 40 × 2 = 80, สร้าง +10s
  c.adv(10);                               // now = T0+20s
  let l = q.list();
  // slack a = 300-20-100 = 180 ; b = (10+300)-20-80 = 210 → a ก่อน
  eq(l.map((x) => x.id), [a.id, b.id], "list: เรียง slack น้อยก่อน");
  eq([l[0].slack_s, l[0].remaining_s, l[0].eta_s, l[0].late], [180, 100, 100, false], "list: a slack/remaining/eta/late");
  eq([l[1].slack_s, l[1].remaining_s, l[1].eta_s], [210, 80, 180], "list: b eta สะสม (ทีละออร์เดอร์)");
  eq([l[0].reason.code, l[0].reason.minutes], ["ok", 0], "reason ok");
  // เริ่มทำแก้วของ a 30s → remaining ลด
  q.startCup(a.id, 0, 0); c.adv(30);
  l = q.list();
  eq([l[0].remaining_s, l[0].eta_s], [70, 70], "remaining ลดตามเวลาที่ทำไป");
  // ไกลเดดไลน์: now = T0+250 → a: deadline T0+300, eta จาก now: a remaining max(0,100-(250-20 started at T0+20 → 230))=0 → ok
  c.set(T0 + 250 * 1000); l = q.list();
  ok(l.find((x) => x.id === b.id).late === true && l.find((x) => x.id === b.id).reason.code === "late", "late: now+eta > created+sla");
  eq(l.find((x) => x.id === b.id).reason.minutes, 4, "minutes = นาทีที่รอ (ปัดลง)");
  // soon: ก่อน late แต่เหลือ < soon_s  (b: created T0+10 → deadline T0+310)
  c.set(T0 + 160 * 1000); l = q.list();       // a started T0+20: remaining 0 ; b remaining 80 ; eta_b=80 → margin = 310-160-80 = 70 → ok
  eq(l.find((x) => x.id === b.id).reason.code, "ok", "ขอบ soon: margin 70 ≥ 60 → ok");
  c.set(T0 + 171 * 1000); l = q.list();       // margin = 310-171-80 = 59 → soon
  eq(l.find((x) => x.id === b.id).reason.code, "soon", "soon: margin 59 < 60");
  c.set(T0 + 170 * 1000); l = q.list();       // margin = 60 → ไม่ใช่ soon (ต้อง < soon_s)
  eq(l.find((x) => x.id === b.id).reason.code, "ok", "ขอบ soon: margin = 60 → ok");
}

// --- reminders
{
  const { q, c } = mkq();
  const a = q.add([it("latte", 1)]);
  q.setSettings({ restock: [{ id: "ice", label: "น้ำแข็ง", every_min: 30 }] });
  q.startCup(a.id, 0, 0);
  eq(q.reminders(), [], "reminders: ยังไม่มี");
  c.set(T0 + 170 * 1000);                   // cup elapsed 170 > 150 → over ; deadline T0+300, remaining 0 → margin 130
  let r = q.reminders();
  eq(r.map((x) => x.kind), ["cup-over"], "reminders: cup-over");
  eq([r[0].id, r[0].itemIdx, r[0].cupIdx], [a.id, 0, 0], "cup-over ชี้แก้ว");
  c.set(T0 + 1800 * 1000);                  // 30 นาที → restock + late (a เกิน sla แต่ remaining 0 → now > deadline)
  r = q.reminders();
  ok(r.some((x) => x.kind === "overdue" && x.id === a.id) && !r.some((x) => x.kind === "late"), "reminders: overdue (เลยเวลาจริง)");
  ok(r.some((x) => x.kind === "restock" && x.restock_id === "ice" && x.seconds === 0), "reminders: restock ครบรอบ");
  ok(q.restockDone("ice") && !q.reminders().some((x) => x.kind === "restock"), "restockDone ล้างเตือน");
  ok(q.restockDone("zzz") === false, "restockDone id ผิด → false");
  // soon
  const { q: q2, c: c2 } = mkq();
  q2.add([it("latte", 1)]);
  c2.set(T0 + 150 * 1000);                  // margin = 300-150-100 = 50 < 60
  eq(q2.reminders().map((x) => x.kind), ["soon"], "reminders: soon");
}

// --- pin / move / unpin
{
  const { q, c } = mkq();
  const ids = [];
  for (let i = 0; i < 4; i++) { ids.push(q.add([it("latte")]).id); c.adv(1); }
  const order = () => q.list().map((x) => ids.indexOf(x.id));
  const pins = () => q.list().map((x) => x.pin);
  eq(order(), [0, 1, 2, 3], "move: ลำดับเริ่มต้น (created เก่าก่อน)");
  ok(q.add([it("latte")]) && q.list().every((x) => x.pin === null), "ออร์เดอร์ใหม่ unpinned");
  q.move(ids[2], -1);   // [0,2,1,3,..] → ตำแหน่ง 0..1 pinned
  eq(order().slice(0, 4), [0, 2, 1, 3], "move up: ลำดับ");
  eq(pins(), [1, 2, null, null, null], "move up: ตั้งแต่บนสุดถึงตำแหน่งใหม่ = pin 1..k");
  eq(q.list()[0].reason.code, "pinned", "reason pinned");
  q.move(ids[3], -1);   // list [0,2,1,3] → 3 ขึ้นเป็นตำแหน่ง 2 → [0,2,3,1]
  eq(order().slice(0, 4), [0, 2, 3, 1], "move up อีกครั้ง");
  eq(pins(), [1, 2, 3, null, null], "pin ต่อเนื่อง 1..3");
  q.move(ids[0], 1);    // 0 ลง → [2,0,3,1] ; ตำแหน่ง 0..1 pinned , ตัวที่ pin อยู่ต่ำกว่า (3) คง pin ต่อเลข
  eq(order().slice(0, 4), [2, 0, 3, 1], "move down: ลำดับ");
  eq(pins(), [1, 2, 3, null, null], "move down: pin เดิมที่อยู่ต่ำกว่าคงไว้ต่อเลข");
  q.unpin(ids[0]);
  eq(pins(), [1, 2, null, null, null], "unpin: renumber เหลือ 1..2");
  eq(order().slice(0, 3), [2, 3, 0], "unpin: ตัวที่หลุดกลับไปเรียงอัตโนมัติ");
  ok(q.move(ids[2], -1) === false, "move บนสุดขึ้นอีก → false");
  ok(q.move(q.list().at(-1).id, 1) === false, "move ล่างสุดลงอีก → false");
  ok(q.move(ids[1], 0) === false && q.move("zzz", 1) === false && q.move(ids[1], 2) === false, "move dir/id ผิด → false");
  ok(q.unpin("zzz") === false && q.unpin(ids[0]) === false, "unpin ผิด → false");
  q.complete(ids[2]);
  eq(pins().slice(0, 2), [1, null].map((x) => x), "complete: pin หลุด + renumber");
  q.cancel(ids[3]);
  ok(q.list().every((x) => x.pin === null), "cancel: pin หลุด");
}

// --- การตั้งค่าคงอยู่
{
  const { q, store, c } = mk();
  const s = q.setSettings({ sla_s: 240, soon_s: 30, sound: true, prep_override: { latte: 90 }, restock: [{ id: "milk", label: "นม", every_min: 45 }], bogus: 1 });
  ok(s.sla_s === 240 && s.soon_s === 30 && s.sound === true && s.restock[0].last === T0 && !("bogus" in s), "settings: ตั้งค่า + restock.last = now");
  const q2 = B.create({ data: DATA, store, now: c.now });
  eq(q2.settings(), s, "settings: คงอยู่หลังสร้างใหม่");
  q2.setSettings({ sla_s: "abc", soon_s: -5 });
  eq([q2.settings().sla_s, q2.settings().soon_s], [240, 30], "settings: ค่าผิด ไม่เปลี่ยน");
  ok(q.settings().sla_s === 240, "settings: อีกอินสแตนซ์เห็นค่าใหม่ (sync)");
}

// --- วันทำการ 04:00 + stats
{
  const store = mkStore();
  const c = clk(new Date(2026, 10, 26, 23, 0, 0).getTime());
  const { q } = mkq(store, c);
  const a = q.add([it("latte", 1)]);
  const b = q.add([it("espresso", 1)]);
  const d = q.add([it("americano", 1)]);   // จะค้าง open ข้ามวัน
  q.startCup(a.id, 0, 0); c.adv(90); q.stopCup(a.id, 0, 0);
  q.cancel(b.id);
  c.set(new Date(2026, 10, 27, 2, 0, 0).getTime());      // เลยเที่ยงคืน ยังไม่ถึง 04:00 → วันเดิม
  ok(q.list().length === 1 && q.history().done_today === 1, "ก่อน 04:00 ยังเป็นวันทำการเดิม");
  const e0 = q.add([it("mocha")]);
  eq(e0.no, 4, "ก่อน 04:00 เลขคิวต่อเนื่อง");
  c.set(new Date(2026, 10, 27, 4, 0, 0).getTime());      // 04:00 ตรง → วันใหม่
  const e = q.add([it("mocha")]);
  eq(e.no, 1, "04:00 เลขคิวเริ่ม 1 ใหม่");
  ok(q.list().length === 3 && q.list().some((x) => x.id === d.id), "open ข้ามวันไม่ถูกลบ");
  const h = q.history();
  eq([h.done_today, h.cancelled_today, h.days.length], [0, 0, 1], "history: วันใหม่ว่าง + days 1 วัน");
  eq([h.days[0].day, h.days[0].done, h.days[0].cancelled], ["2026-11-26", 1, 1], "stats: สรุปวันเก่า");
  ok(h.days[0].avg_wait_s >= 90 && JSON.stringify(h.days[0].cup_s) === JSON.stringify({ latte: { sum: 90, n: 1, recent: [90] } }), "stats: avg_wait + cup_s");
  // 30 วัน
  for (let i = 1; i <= 35; i++) {
    c.set(new Date(2026, 11, i, 12, 0, 0).getTime());
    const x = q.add([it("espresso")]); q.complete(x.id);
  }
  c.set(new Date(2027, 0, 20, 12, 0, 0).getTime());
  const h2 = q.history();
  ok(h2.days.length === 30 && h2.days.at(-1).day === "2027-01-04", "stats: เก็บ ≤ 30 วัน", String(h2.days.length));
  ok(q.list().length === 3, "open ยังอยู่หลายสัปดาห์");
  ok(B.dayKey(new Date(2026, 10, 27, 3, 59, 59).getTime()) === "2026-11-26" && B.dayKey(new Date(2026, 10, 27, 4, 0, 0).getTime()) === "2026-11-27", "dayKey ตัด 04:00");
}

// --- ข้อมูลเสียทีละ key: ย้ายไป .bad.<ms> เก็บ 3 อัน เริ่มใหม่เฉพาะ key นั้น
{
  for (const noRemove of [false, true]) {
    const store = mkStore({ noRemove });
    const c = clk();
    const { q } = mkq(store, c);
    q.add([it("latte")]);
    q.setSettings({ sla_s: 111 });
    store.setItem("cea.barista.stats", JSON.stringify({ v: 1, days: [{ day: "2026-01-01", done: 2, cancelled: 0, avg_wait_s: 10, cup_s: {} }] }));
    // เสียเฉพาะ queue
    store.setItem("cea.barista.queue", "{not json");
    c.adv(1);
    eq(q.list(), [], `corrupt queue → เริ่มใหม่ (noRemove=${noRemove})`);
    ok(q.settings().sla_s === 111 && q.history().days.length === 1, "corrupt queue: settings/stats รอด");
    const bads = () => [...store.m.keys()].filter((k) => k.startsWith("cea.barista.queue.bad.") && store.m.get(k));
    eq(bads().length, 1, "เก็บของเสียไว้ใน .bad.<ms>");
    ok(store.m.get(bads()[0]) === "{not json", ".bad เก็บข้อความเดิม");
    // รูปแบบผิด (JSON ถูกแต่ schema ผิด) + เสียซ้ำหลายครั้ง → เหลือ 3
    for (let i = 0; i < 5; i++) { c.adv(1); store.setItem("cea.barista.queue", JSON.stringify({ v: 1, day: 5, orders: "x" + i })); q.list(); }
    eq(bads().length, 3, "เก็บ .bad ไม่เกิน 3 อัน");
    store.setItem("cea.barista.settings", "###");
    c.adv(1);
    ok(q.settings().sla_s === 300, "corrupt settings → ค่าเริ่มต้น");
    ok([...store.m.keys()].some((k) => k.startsWith("cea.barista.settings.bad.")), "settings → .bad");
    store.setItem("cea.barista.stats", JSON.stringify({ v: 3, days: [] }));
    c.adv(1);
    eq(q.history().days, [], "stats เวอร์ชันไม่รู้จัก → เริ่มใหม่");
    ok([...store.m.keys()].some((k) => k.startsWith("cea.barista.stats.bad.")), "stats → .bad");
    // สร้างใหม่จากที่เก็บที่เสียก็ไม่ throw
    store.setItem("cea.barista.queue", "[]"); store.setItem("cea.barista.settings", "null"); store.setItem("cea.barista.stats", "42");
    let threw = false;
    try { const z = B.create({ data: DATA, store, now: c.now }); z.list(); z.settings(); z.history(); } catch { threw = true; }
    ok(!threw, "create บนที่เก็บเสียทุก key ไม่ throw");
  }
}

// --- migrate
{
  const q = mk().q;
  ok(q.migrate({ v: 1, a: 1 }).a === 1 && q.migrate({ v: 2 }) === null && q.migrate(null) === null && q.migrate("x") === null && q.migrate([]) === null, "migrate: v1→v1, อื่น → null");
  ok(B.migrate({ v: 1, day: "2026-01-01", n: 0, orders: [] }, "queue").orders.length === 0 && B.migrate({ v: 1, day: 1 }, "queue") === null, "migrate queue");
}

// --- export / import
{
  const { q, c } = mkq();
  const a = q.add([it("latte", 2, { temp: "iced", milk: "oat" })], "n1");
  q.startCup(a.id, 0, 0);
  q.setSettings({ sla_s: 200 });
  const text = q.exportJSON();
  const { q: q2 } = mk(mkStore(), c);
  eq(q2.importJSON(text), { ok: true }, "import ok");
  eq(q2.list().map((x) => [x.id, x.note, x.items[0].milk, x.items[0].cups[0].start]), [[a.id, "n1", "oat", T0]], "import: round-trip คิว");
  ok(q2.settings().sla_s === 200, "import: settings");
  eq(q2.exportJSON(), text, "export → import → export เหมือนเดิม");
  for (const bad of ["", "{", "[]", "null", '{"app":"x"}', JSON.stringify({ app: "cea-barista", v: 1, queue: { v: 1, day: "x", n: 1, orders: [{ id: 1 }] } }), JSON.stringify({ app: "cea-barista", v: 9, queue: {} })]) {
    const r = q2.importJSON(bad);
    ok(r.ok === false && typeof r.error === "string", `import ปฏิเสธ ${bad.slice(0, 30)}`);
  }
  eq(q2.list().length, 1, "import ผิด ไม่ทำให้ข้อมูลเดิมเสีย");
  q2.clearAll();
  eq([q2.list().length, q2.settings().sla_s], [0, 200], "clearAll: ล้างคิวอย่างเดียว");
}

// --- reload() / หลายแท็บ
{
  const store = mkStore(), c = clk();
  const { q: tab1 } = mkq(store, c);
  const tab2 = B.create({ data: DATA, store, now: c.now });
  const a = tab1.add([it("latte")]);
  tab2.reload();
  eq(tab2.list().map((x) => x.id), [a.id], "reload: เห็นของแท็บอื่น");
  const b = tab2.add([it("mocha")]);
  ok(b.no === 2 && b.id !== a.id, "แท็บสองต่อเลขคิวจากแท็บแรก ไม่ชน id");
  eq(tab1.list().length, 2, "แท็บแรกเห็นของแท็บสองโดยไม่ต้อง reload");
}

// --- storage ใช้ไม่ได้ / ไม่มี store
{
  const noStore = B.create({ data: DATA, store: null, now: clk().now });
  ok(noStore.add([it("latte")]) && noStore.list().length === 1, "ไม่มี store → ใช้ในหน่วยความจำ");
  const throwing = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("quota"); } };
  const t = B.create({ data: DATA, store: throwing, now: clk().now });
  ok(t.add([it("latte")]) === null && t.lastError === "storage" && t.list().length === 0 && t.history().done_today === 0, "store ที่ throw → ไม่ล้ม add คืน null");
}

// --- ไม่ throw ทุก API เมื่อ id/ดัชนีผิด
{
  const { q } = mkq();
  const a = q.add([it("latte", 1)]);
  const bad = [undefined, null, "zzz", -1, 99, 1.5, NaN, {}, []];
  let threw = null;
  try {
    for (const id of bad) {
      for (const fn of ["update", "move", "unpin", "cancel", "complete", "reopen"]) q[fn](id, 1);
      for (const i of bad) for (const j of bad) for (const fn of ["startCup", "stopCup", "undoCup", "cupState"]) {
        const r = q[fn](id, i, j);
        if (r !== null && r !== false) throw new Error(`${fn}(${id},${i},${j}) = ${JSON.stringify(r)}`);
      }
    }
    for (const i of bad) for (const j of bad) for (const fn of ["startCup", "stopCup", "undoCup", "cupState"]) {
      const r = q[fn](a.id, i, j);
      if (r !== null) throw new Error(`${fn}(a,${i},${j}) = ${JSON.stringify(r)}`);
    }
    q.restockDone(undefined); q.prep(undefined); q.setSettings(null); q.setSettings("x"); q.importJSON(undefined); q.add("x"); q.update(a.id, { items: "x" });
  } catch (e) { threw = e; }
  ok(!threw, "API ทุกตัว: id/ดัชนีผิด → null/false ไม่ throw", String(threw));
  ok(q.list().length === 1, "ข้อมูลไม่เสียหลังเรียกผิด");
  ok(B.parseOrder(123, M).ok === false && B.validateAiItems("x", M).items.length === 0 && B.stripPhones(123) === "123", "parse/validate/strip รับค่าแปลก ๆ ไม่ throw");
}

// ================================================================ รอบ 2
const D2 = (s) => B.parseOrder(s, M);
const lf = (r) => JSON.stringify(r.leftover);
// 6: เลขแปลก ๆ
{
  let r = D2("-2 latte"); ok(r.items.length === 0 && !r.ok && r.leftover.length === 1 && r.leftover[0].includes("-2"), "num: -2 latte → leftover ไม่มี item", lf(r));
  r = D2("ลาเต้ -1"); ok(r.items.length === 0 && r.leftover.length === 1, "num: ลาเต้ -1", lf(r));
  r = D2("latte +2"); ok(r.items.length === 0 && r.leftover.length === 1, "num: +2 มีเครื่องหมาย → leftover", lf(r));
  r = D2("latte 1.5"); ok(r.items.length === 0 && r.leftover.length === 1 && r.leftover[0].includes("1.5"), "num: 1.5 → leftover", lf(r));
  r = D2("ลาเต้ ๑.๕ มอคค่า"); ok(f(r) === "mochax1" && r.leftover.length === 1, "num: เลขไทยทศนิยม", f(r) + lf(r));
  r = D2("２ ลาเต้"); ok(f(r) === "lattex2" && r.ok, "num: เลขเต็มความกว้าง ２");
  r = D2("ลาเต้２ มอคค่า３"); ok(f(r) === "lattex2|mochax3", "num: ลาเต้２ มอคค่า３");
  r = D2("latte + mocha"); ok(f(r) === "lattex1|mochax1" && r.ok, "num: '+' มีช่องว่าง ยังเป็นตัวคั่น");
  r = D2("latte+mocha"); ok(f(r) === "lattex1|mochax1", "num: latte+mocha");
  r = D2("latte 2, mocha -3 espresso"); ok(f(r) === "lattex2|espressox1" && r.leftover.length === 1, "num: เฉพาะชิ้นที่ติดลบหลุด", f(r) + lf(r));
  r = D2("hot iced mocha"); ok(f(r) === "mochax1" && r.items[0].temp === null && r.leftover.length === 1 && !r.ok, "conflict: hot iced", f(r) + lf(r));
  r = D2("ลาเต้ ปั่น ร้อน"); ok(r.items[0].temp === null && r.items[0].note === "" && r.leftover.length === 1, "conflict: ปั่น ร้อน", JSON.stringify(r));
  r = D2("ลาเต้เย็น ร้อน"); ok(r.items[0].temp === null && r.leftover.length === 1, "conflict: alias เย็น + ร้อน");
  r = D2("iced latte iced"); ok(r.items[0].temp === "iced" && r.ok, "ไม่ conflict เมื่ออุณหภูมิเดียวกัน");
}
// 7: คำไม่รู้จักติดหน้าชื่อเมนู
{
  let r = D2("ซุปไก่ลาเต้ ไม่หวาน"); ok(r.items.length === 0 && !r.ok && r.leftover[0] === "ซุปไก่ลาเต้", "glue: ซุปไก่ลาเต้ ไม่ใช่ latte", f(r) + lf(r));
  r = D2("pizzaลาเต้"); ok(r.items.length === 0 && !r.ok, "glue: pizzaลาเต้");
  r = D2("ข้าวผัดลาเต้ 2, มอคค่า 1"); ok(f(r) === "mochax1" && !r.ok, "glue: เฉพาะชิ้นที่ติดกันหลุด", f(r));
  for (const [x, e] of [["ขอลาเต้", "lattex1"], ["เอาลาเต้", "lattex1"], ["ลาเต้เย็นๆ", "iced-lattex1/iced"], ["ขอลาเต้เย็นๆครับ", "iced-lattex1/iced"], ["สองแก้วลาเต้", "lattex2"], ["ผมขอลาเต้ค่ะ", "lattex1"]]) {
    r = D2(x); ok(f(r) === e && r.ok, `glue: ${x} ยังใช้ได้`, f(r) + lf(r));
  }
}
// 8: คำเรียกเพิ่ม + ตัวปรับ + โน้ต
{
  const chk = (s, e) => { const r = D2(s); ok(f(r) === e && r.ok, `vocab ${s}`, f(r) + lf(r)); };
  chk("ลาเต้เยน2 อเมกาโน่1 หวานน้อย", "iced-lattex2/iced|americanox1/less");
  chk("คาปูร้อนนมจืด 2 หวาน 50%", "cappuccinox2/hot/less/dairy");
  chk("ลาเต้เย็น 1 ไม่ใส่น้ำแข็ง", "iced-lattex1/iced/ไม่ใส่น้ำแข็ง");
  chk("กาแฟดำ", "americanox1"); chk("black coffee 2", "americanox2"); chk("อเมริกาโน้ อเมร", "americanox1|americanox1");
  chk("อเมฯ", "americanox1");
  chk("ดับเบิ้ลเอสเปรสโซ่", "doppiox1"); chk("ดับเบิ้ล เอสเปรสโซ่ 2", "doppiox2"); chk("ดับเบิ้ลช็อต", "doppiox1");
  chk("ละเต้", "lattex1"); chk("ละเต้เย็น", "iced-lattex1/iced"); chk("คาปูเยน", "iced-cappuccinox1/iced"); chk("คาปูชิโน่ร้อน", "cappuccinox1/hot");
  chk("ลาเต้ เยน", "iced-lattex1/iced");
  chk("latte หวาน 0%", "lattex1/none"); chk("latte หวาน 25%", "lattex1/less"); chk("latte หวาน 100%", "lattex1/normal");
  chk("latte หวาน 120%", "lattex1/more"); chk("latte 2 หวาน 50%", "lattex2/less"); chk("ลาเต้ หวานครึ่ง", "lattex1/less"); chk("ลาเต้ หวานพิเศษ", "lattex1/more");
  chk("latte 50% sweet", "lattex1/less");
  chk("ลาเต้ นมจืด", "lattex1/dairy"); chk("ลาเต้ นมสด", "lattex1/dairy");
  chk("ลาเต้ เพิ่มช็อต", "lattex1/เพิ่มช็อต"); chk("ลาเต้ extra shot", "lattex1/เพิ่มช็อต"); chk("ลาเต้ ช็อตเพิ่ม", "lattex1/เพิ่มช็อต");
  chk("iced latte no ice", "iced-lattex1/iced/ไม่ใส่น้ำแข็ง"); chk("ลาเต้เย็น น้ำแข็งน้อย", "iced-lattex1/iced/น้ำแข็งน้อย"); chk("ลาเต้เย็น less ice", "iced-lattex1/iced/น้ำแข็งน้อย");
  chk("ลาเต้เย็น แยกน้ำแข็ง", "iced-lattex1/iced/แยกน้ำแข็ง"); chk("ลาเต้ ร้อนมาก", "lattex1/hot/ร้อนมาก"); chk("latte extra hot", "lattex1/hot/ร้อนมาก");
  chk("ลาเต้เย็น เพิ่มช็อต ไม่ใส่น้ำแข็ง", "iced-lattex1/iced/เพิ่มช็อต, ไม่ใส่น้ำแข็ง");
  chk("ลาเต้ มอคค่า ทั้งหมด เพิ่มช็อต", "lattex1/เพิ่มช็อต|mochax1/เพิ่มช็อต");
  chk("ลาเต้ ปั่น เพิ่มช็อต", "iced-lattex1/iced/ปั่น, เพิ่มช็อต");
  chk("เอสเปรสโซ่ 2 ช็อตกาแฟ", "espressox2|espressox1");   // alias ยาวสุดชนะ (ช็อตกาแฟ = espresso)
  const r = D2("latte หวาน 50%"); ok(r.items[0].qty === 1, "50% ไม่ถูกอ่านเป็น qty");
  ok(D2("ลาเต้ 3 หวาน 100%").items[0].qty === 3, "100% ไม่ใช่ qty");
}
// รอบ 3: กาแฟ/coffee นำหน้า + ร้อนมาก/เย็นมาก ติดชื่อ
{
  const chk = (s, e) => { const r = D2(s); ok(f(r) === e && r.ok, `r3 ${s}`, f(r) + lf(r)); };
  chk("กาแฟลาเต้ 2", "lattex2"); chk("กาแฟ ลาเต้", "lattex1"); chk("coffee latte", "lattex1"); chk("กาแฟอเมริกาโน่เย็น 1", "americanox1/iced");
  chk("กาแฟโบราณ", "oliangx1"); chk("กาแฟไข่", "egg-coffeex1"); chk("กาแฟเวียดนาม 2", "ca-phe-sua-dax2"); chk("กาแฟดำ", "americanox1");
  chk("กาแฟเย็นแบบญี่ปุ่น", "japanese-icedx1/iced"); chk("black coffee", "americanox1"); chk("dirty coffee", "dirty-coffeex1");
  let r = D2("กาแฟ"); ok(r.items.length === 0 && !r.ok && r.leftover[0] === "กาแฟ", "กาแฟ เดี่ยว → leftover");
  r = D2("กาแฟ ซุปไก่"); ok(r.items.length === 0 && r.leftover.join() === "กาแฟ,ซุปไก่", "กาแฟ ก่อนคำไม่รู้จัก → leftover", lf(r));
  r = D2("coffee"); ok(!r.ok && r.leftover[0] === "coffee", "coffee เดี่ยว → leftover");
  r = D2("ลาเต้ กาแฟ"); ok(f(r) === "lattex1" && r.leftover[0] === "กาแฟ", "กาแฟ ท้ายประโยค → leftover");
  chk("ลาเต้ร้อนมาก 1", "lattex1/hot/ร้อนมาก"); chk("ลาเต้ร้อนมาก", "lattex1/hot/ร้อนมาก"); chk("ลาเต้เย็นมาก 2", "iced-lattex2/iced/เย็นมาก");
  chk("คาปูชิโน่ร้อนมาก หวานน้อย", "cappuccinox1/hot/less/ร้อนมาก"); chk("ลาเต้ร้อนมาก มอคค่า", "lattex1/hot/ร้อนมาก|mochax1");
  chk("ลาเต้ร้อน 1", "lattex1/hot");
  r = D2("ลาเต้ร้อนมาก 1"); ok(r.leftover.length === 0, "ไม่มี leftover 'มาก'");
}
// ข้อมูล: extra_aliases รวมแล้ว
ok(M.find((m) => m.id === "americano").aliases.includes("กาแฟดำ") && M.find((m) => m.id === "iced-cappuccino").aliases.includes("คาปูเยน"), "data: extra_aliases ถูกรวมใน barista_data.js");

// 1: เขียนที่เก็บไม่สำเร็จ
{
  const mkFail = () => { const s = mkStore(); s.fail = false; const orig = s.setItem; s.setItem = (k, v) => { if (s.fail) throw new Error("QuotaExceeded"); orig(k, v); }; return s; };
  const store = mkFail();
  const { q, c } = mkq(store, clk());
  const a = q.add([it("latte", 2)]);
  ok(q.lastError === null, "lastError เริ่มต้น null");
  store.fail = true;
  eq([q.add([it("espresso")]), q.lastError], [null, "storage"], "add เมื่อเขียนไม่ได้ → null + lastError");
  eq(q.list().length, 1, "add ล้มเหลว → ไม่มีออร์เดอร์ค้างในหน่วยความจำ");
  ok(q.startCup(a.id, 0, 0) === null && q.cupState(a.id, 0, 0).level === "idle", "startCup ล้มเหลว → ย้อนกลับ");
  ok(q.cancel(a.id) === null && q.complete(a.id) === null && q.update(a.id, { note: "x" }) === null && q.stopCup(a.id, 0, 0) === null, "cancel/complete/update/stopCup ล้มเหลว → null");
  ok(q.move(a.id, 1) === false && q.unpin(a.id) === false && q.restockDone("x") === false && q.clearAll() === false, "move/unpin/restockDone/clearAll → false");
  ok(q.setSettings({ sla_s: 99 }) === null && q.settings().sla_s === 300, "setSettings ล้มเหลว → null + ค่าเดิม");
  eq(q.importJSON(JSON.stringify({ app: "cea-barista", v: 1, queue: { v: 1, day: "2026-11-26", n: 0, orders: [] } })), { ok: false, error: "storage" }, "importJSON เขียนไม่ได้");
  eq(q.list().length, 1, "import ล้มเหลว ข้อมูลเดิมอยู่");
  const fresh = B.create({ data: DATA, store, now: c.now });
  eq(fresh.list().map((x) => x.id), [a.id], "โหลดใหม่เห็นเฉพาะที่เขียนสำเร็จ");
  store.fail = false;
  const b = q.add([it("espresso")]);
  ok(b && q.lastError === null && q.list().length === 2, "สำเร็จครั้งถัดไป → lastError กลับเป็น null");
  // store ที่กลืนการเขียนเงียบ ๆ
  const silent = { getItem: () => null, setItem: () => {} };
  const z = B.create({ data: DATA, store: silent, now: clk().now });
  ok(z.add([it("latte")]) === null && z.lastError === "storage", "setItem ไม่ทำอะไร (อ่านกลับไม่ตรง) → ถือว่าล้มเหลว");
}
// 2: prototype pollution / id ปลอม
{
  const { q } = mkq();
  for (const bad of ["__proto__", "constructor", "toString", "hasOwnProperty", "valueOf"]) {
    ok(q.add([it(bad)]) === null, `add menu_id ${bad} → null`);
    ok(q.prep(bad) === 120, `prep ${bad} = 120`);
  }
  const a = q.add([it("latte")]);
  ok(q.update(a.id, { items: [it("__proto__")] }) === null, "update menu_id __proto__ → null");
  const evil = `{"app":"cea-barista","v":1,"queue":{"v":1,"day":"2026-11-26","n":2,"orders":[
    {"id":"x1","no":1,"created":${T0},"pin":null,"status":"done","done_at":${T0 + 1000},"note":"","items":[{"menu_id":"__proto__","qty":1,"cups":[{"start":${T0},"done":${T0 + 1000}}]},{"menu_id":"latte","qty":1,"cups":[]}]},
    {"id":"x2","no":2,"created":${T0},"pin":null,"status":"open","done_at":null,"note":"","items":[{"menu_id":"constructor","qty":1}]}]},
    "settings":{"v":1,"prep_override":{"__proto__":{"polluted":1},"constructor":5,"latte":50}},
    "stats":{"v":1,"days":[{"day":"2026-11-25","done":1,"cancelled":0,"avg_wait_s":1,"cup_s":{"__proto__":[1,1],"toString":[2,2],"latte":[3,1]}}]}}`;
  eq(q.importJSON(evil), { ok: true }, "import ที่มี id ปลอม ผ่านแต่กรองทิ้ง");
  eq(q.exportJSON().includes("polluted"), false, "ไม่มี polluted ใน export");
  ok(({}).polluted === undefined && Object.prototype.polluted === undefined && ({}).cup_s === undefined, "Object.prototype ไม่ถูกแก้");
  const h = q.history();
  eq(Object.keys(h.days[0].cup_s), ["latte"], "stats cup_s เหลือเฉพาะเมนูจริง");
  const l = JSON.parse(q.exportJSON()).queue.orders;
  eq([l.length, l[0] && l[0].items.map((x) => x.menu_id)], [1, ["latte"]], "orders: x1 เหลือแต่ latte, x2 (id ปลอมล้วน) ถูกทิ้ง");
  eq(q.settings().prep_override, { latte: 50 }, "prep_override กรอง __proto__/constructor");
  ok(q.prep("latte") === 50 && q.prep("constructor") === 120, "prep หลัง import");
  // โหลดจากที่เก็บตรง ๆ
  const store = mkStore();
  store.setItem("cea.barista.queue", JSON.stringify({ v: 1, day: "2026-11-26", n: 1, orders: [{ id: "a", no: 1, created: T0, pin: null, status: "open", done_at: null, note: "", items: [{ menu_id: "__proto__", qty: 1 }] }] }));
  const z = B.create({ data: DATA, store, now: clk().now });
  eq([z.list().length, [...store.m.keys()].some((k) => k.includes(".bad."))], [0, false], "โหลด: ออร์เดอร์ id ปลอมถูกทิ้ง ไม่ถือว่าเสียทั้ง key");
}
// 3: id ไม่ซ้ำ / วันไม่ย้อนกลับ / n ผิด / เวลาเพี้ยน
{
  const { q, c } = mkq();
  const ids = new Set();
  const a = q.add([it("latte")]); ids.add(a.id);
  c.set(T0 - 3 * 86400000);                          // นาฬิกาย้อนไป 3 วัน
  const b = q.add([it("latte")]); ids.add(b.id);
  c.set(T0 + 2 * 86400000); c.set(T0);               // ไปข้างหน้าแล้วกลับ
  const d = q.add([it("latte")]); ids.add(d.id);
  eq([ids.size, q.list().length], [3, 3], "id ไม่ซ้ำแม้นาฬิกาย้อน/กลับ");
  ok(a.id !== b.id && b.no === 2 && d.no === 3, "เลขคิวไม่ซ้ำ ไม่รีเซ็ตเมื่อนาฬิกาย้อน");
  const ex = JSON.parse(q.exportJSON());
  eq(ex.queue.day, B.dayKey(T0), "วันทำการไม่ย้อนกลับ");
  c.set(T0 - 10 * 86400000);
  eq(q.list().length, 3, "นาฬิกาย้อนมาก ๆ ไม่ล้างคิว");
  // id ซ้ำในที่เก็บ → ตั้ง id ใหม่ และ n ผิด
  const store = mkStore();
  const o = (id, no) => ({ id, no, created: T0, pin: null, status: "open", done_at: null, note: "", items: [{ menu_id: "latte", qty: 1 }] });
  const day = B.dayKey(T0);
  store.setItem("cea.barista.queue", JSON.stringify({ v: 1, day, n: "x", orders: [o("dup", 1), o("dup", 2), o("dup", 3)] }));
  const z = B.create({ data: DATA, store, now: clk().now });
  eq(new Set(z.list().map((x) => x.id)).size, 3, "โหลด: id ซ้ำถูกตั้งใหม่ ไม่ซ้ำ");
  eq(z.add([it("latte")]).no, 4, "n ผิดรูปแบบ → คำนวณจากออร์เดอร์ (ต่อที่ 4)");
  for (const badN of [-1, 1.5, null, "3", NaN]) {
    const st2 = mkStore();
    st2.setItem("cea.barista.queue", JSON.stringify({ v: 1, day, n: badN, orders: [o("p", 7)] }));
    ok(B.create({ data: DATA, store: st2, now: clk().now }).add([it("latte")]).no === 8, `n=${JSON.stringify(badN)} → คำนวณใหม่`);
  }
  // เวลาเพี้ยน
  let t = T0; const weird = { now: () => t };
  const w = B.create({ data: DATA, store: mkStore(), now: weird.now });
  const w1 = w.add([it("latte")]);
  for (const bad of [NaN, undefined, "x", null, Infinity, -5]) { t = bad; const x = w.add([it("latte")]); ok(x && Number.isFinite(x.created) && x.created >= T0, `เวลา ${String(bad)} → ใช้เวลาที่ใช้ได้ล่าสุด`); }
  t = NaN; ok(w.list().every((x) => Number.isFinite(x.slack_s) && Number.isFinite(x.eta_s)), "list ตอนเวลาเพี้ยนไม่มี NaN");
  ok(w1 && new Set(w.list().map((x) => x.id)).size === 7, "id ไม่ซ้ำหลังเวลาเพี้ยน");
}
// 4: update ออร์เดอร์ที่ปิดแล้ว + จับคู่ตาม key
{
  const { q, c } = mkq();
  const a = q.add([it("latte", 1), it("espresso", 1)]);
  ok(a.items.every((x) => typeof x.key === "string" && x.key) && a.items[0].key !== a.items[1].key, "item มี key ไม่ซ้ำ");
  q.startCup(a.id, 1, 0); c.adv(5);
  const t1 = a.created + 0;
  // ลบรายการแรก: แก้วของรายการที่สองต้องอยู่
  const u = q.update(a.id, { items: [{ ...it("espresso", 1), key: a.items[1].key }] });
  ok(u.items.length === 1 && u.items[0].key === a.items[1].key && u.items[0].cups[0].start === T0, "ลบรายการ 0 → แก้วของรายการ 1 ยังอยู่ (ตาม key)");
  // สลับลำดับ
  const b = q.add([it("latte", 1), it("mocha", 2)]);
  q.startCup(b.id, 1, 1);
  const ub = q.update(b.id, { items: [{ ...it("mocha", 2), key: b.items[1].key }, { ...it("latte", 1), key: b.items[0].key }] });
  ok(ub.items[0].menu_id === "mocha" && ub.items[0].cups[1].start === T0 + 5000 && ub.items[1].cups[0].start === null, "สลับลำดับ: cups ตาม key");
  // ไม่มี key + ลบรายการแรก (ส่งแค่รายการที่ 2 โดยไม่ใส่ key) → ไม่เอา cups ผิดเมนูมา
  const ub2 = q.update(b.id, { items: [it("latte", 1)] });
  ok(ub2.items[0].cups[0].start === null, "ไม่มี key ต่างเมนู → cups ใหม่");
  // ออร์เดอร์ done: เพิ่มแก้วที่ยังไม่เสร็จ → เปิดใหม่
  const d = q.add([it("latte", 1)]);
  q.complete(d.id);
  ok(q.list().every((x) => x.id !== d.id), "done ไม่อยู่ใน list");
  const ud = q.update(d.id, { items: [{ ...it("latte", 2), key: d.items[0].key }] });
  ok(ud.status === "open" && ud.done_at === null && q.list().some((x) => x.id === d.id), "update ที่เพิ่มแก้ว → done กลับเป็น open");
  eq([ud.items[0].cups[0].done !== null, ud.items[0].cups[1].done], [true, null], "แก้วเดิมคง done แก้วใหม่ว่าง");
  const e = q.add([it("latte", 1)]); q.cancel(e.id);
  eq(q.update(e.id, { note: "แค่โน้ต" }).status, "cancelled", "update โน้ตอย่างเดียว ไม่เปิดออร์เดอร์ที่ยกเลิก");
  eq(q.update(e.id, { items: [{ ...it("latte", 3), key: e.items[0].key }] }).status, "open", "cancelled + แก้วใหม่ที่ยังไม่เสร็จ → open");
  const g = q.add([it("latte", 2)]); q.complete(g.id);
  eq(q.update(g.id, { items: [{ ...it("latte", 1), key: g.items[0].key }] }).status, "done", "done + ลดแก้ว → ยัง done");
}
// 5: reopen เคลียร์ done ทุกแก้ว
{
  const { q, c } = mkq();
  const a = q.add([it("latte", 2)]);
  q.startCup(a.id, 0, 0); c.adv(10); q.stopCup(a.id, 0, 0); q.stopCup(a.id, 0, 1);
  eq(q.list().length, 0, "ครบทุกแก้ว → done");
  const r = q.reopen(a.id);
  ok(r.status === "open" && r.items[0].cups.every((x) => x.done === null) && r.items[0].cups[0].start === T0, "reopen: ทุกแก้ว done=null, start เดิมคงอยู่");
  ok(q.stopCup(a.id, 0, 1) && q.stopCup(a.id, 0, 0) && q.list().length === 0, "หลัง reopen ทำต่อ/ปิดได้จริง");
  ok(q.cancel(q.reopen(a.id).id).status === "cancelled" && q.reopen(a.id).items[0].cups.every((x) => x.done === null), "reopen หลัง cancel ก็ล้าง done");
}
// 8: overdue / late / ลำดับ reminders
{
  const { q, c } = mkq();
  q.setSettings({ prep_override: { latte: 100 }, sla_s: 300, soon_s: 60, restock: [{ id: "ice", label: "น้ำแข็ง", every_min: 1 }] });
  const a = q.add([it("latte", 4)]);                 // เวลาทำ 400s > sla 300s → late ทันที แต่ยังไม่ overdue
  let l = q.list();
  eq([l[0].late, l[0].overdue, l[0].items[0].overdue], [true, false, false], "late (คาดการณ์) แต่ยังไม่ overdue");
  let r = q.reminders();
  eq(r.map((x) => x.kind), ["late"], "reminders: late อย่างเดียว");
  c.adv(301);
  l = q.list();
  eq([l[0].late, l[0].overdue, l[0].items[0].overdue], [true, true, true], "เลย sla → overdue + item.overdue");
  const b = q.add([it("latte", 1)]);
  q.startCup(a.id, 0, 0); c.adv(200);                // cup over: 200 > 150
  r = q.reminders();
  const kinds = r.map((x) => x.kind);
  const rank = { overdue: 0, restock: 1, "cup-over": 2, late: 3, soon: 4 };
  ok(kinds.every((k, i) => i === 0 || rank[kinds[i - 1]] <= rank[k]), "reminders เรียง overdue, restock, cup-over, late, soon", kinds.join());
  ok(kinds.includes("overdue") && kinds.includes("restock") && kinds.includes("cup-over"), "มีครบ overdue/restock/cup-over", kinds.join());
  ok(r.filter((x) => x.kind === "overdue").every((x) => x.seconds > 0) && !r.some((x) => x.kind === "late" && x.id === a.id), "overdue ไม่ซ้ำเป็น late");
  // item.overdue เฉพาะรายการที่ยังมีแก้วค้าง
  q.stopCup(b.id, 0, 0);
  const lb = q.list();
  ok(lb.length === 1 && lb[0].id === a.id, "b จบแล้ว");
  const o2 = q.add([it("latte", 1), it("espresso", 1)]);
  q.stopCup(o2.id, 0, 0); c.adv(400);
  const lo = q.list().find((x) => x.id === o2.id);
  eq([lo.overdue, lo.items[0].overdue, lo.items[1].overdue], [true, false, true], "item.overdue เฉพาะรายการที่ยังไม่เสร็จ");
}

// ================================================================ v9.1 (plan §4.7 A)
{
  const lf = (r) => (r.leftover.length ? " left=" + JSON.stringify(r.leftover) : "");
  const chk = (s, e, opts) => { const r = B.parseOrder(s, M, opts); ok(f(r) === e && r.ok && r.leftover.length === 0, `v91 "${s}"`, f(r) + lf(r)); };
  // บั๊กที่ผู้ใช้รายงาน
  chk("cold cafe latte medium sweet", "iced-lattex1/iced/normal");
  // 7 ประโยคจากรายงาน
  chk("ลาเต้ เย็น 2", "iced-lattex2/iced");
  chk("chilled americano", "americanox1/iced");
  chk("warm latte", "lattex1/hot");
  chk("cappuccino cold 2", "iced-cappuccinox2/iced");
  chk("can I get a cold mocha please", "mochax1/iced");
  chk("mocha frappe 2", "mochax2/iced/ปั่น");
  chk("iced caramel latte", "iced-lattex1/iced/+คาราเมล");
  // คำอุณหภูมิ
  chk("latte on ice", "iced-lattex1/iced"); chk("ลาเต้ ใส่น้ำแข็ง", "iced-lattex1/iced"); chk("ลาเต้ อุ่น", "lattex1/hot");
  chk("americano cold", "americanox1/iced"); chk("americano chilled", "americanox1/iced"); chk("mocha blended", "mochax1/iced/ปั่น");
  chk("mocha frappé", "mochax1/iced/ปั่น"); chk("mocha smoothie", "mochax1/iced/ปั่น"); chk("americano warm", "americanox1/hot");
  chk("iced latte", "iced-lattex1/iced");
  chk("cold brew", "cold-brewx1");                                   // ชื่อเมนูยาวกว่า "cold"
  chk("cold brew cold", "cold-brewx1/iced");
  // variants (คง temp ไว้)
  chk("ลาเต้ เย็น", "iced-lattex1/iced"); chk("ลาเต้เย็น", "iced-lattex1/iced");
  chk("cappuccino iced", "iced-cappuccinox1/iced"); chk("คาปูชิโน่ เย็น", "iced-cappuccinox1/iced");
  { const r = B.parseOrder("hot iced latte", M); ok(r.leftover.length > 0 && r.items[0].temp === null, "v91 temp ขัดกัน → leftover เหมือนเดิม ไม่เปลี่ยนเมนู", f(r) + lf(r)); }
  { const r = B.parseOrder("latte iced", M, { variants: {} }); eq(r.items[0].menu_id, "latte", "v91 opts.variants ว่าง = ไม่แปลง"); }
  { const r = B.parseOrder("latte iced", M, { variants: { latte: { iced: "nope" } } }); eq(r.items[0].menu_id, "latte", "v91 variant ชี้ไป id ไม่มีจริง = ไม่แปลง"); }
  { const r = B.parseOrder("latte iced", M, { variants: JSON.parse('{"__proto__":{"iced":"mocha"}}') }); eq(r.items[0].menu_id, "latte", "v91 variants ปลอด prototype"); }
  // ความหวาน
  chk("latte medium sweet", "lattex1/normal"); chk("latte regular sweet", "lattex1/normal"); chk("latte sweet", "lattex1/normal");
  chk("latte standard", "lattex1/normal"); chk("ลาเต้ หวานกลาง", "lattex1/normal"); chk("ลาเต้ หวานปกติ", "lattex1/normal");
  chk("latte without sugar", "lattex1/none"); chk("latte unsweetened", "lattex1/none"); chk("latte sugar free", "lattex1/none"); chk("ลาเต้ ไม่ใส่น้ำตาล", "lattex1/none");
  chk("latte less sweet", "lattex1/less"); chk("ลาเต้ หวานมาก", "lattex1/more");
  // defaultSweet
  chk("latte", "lattex1", undefined); chk("latte", "lattex1/none", { defaultSweet: "none" });
  chk("latte, mocha less sweet", "lattex1/more|mochax1/less", { defaultSweet: "more" });
  chk("latte medium sweet", "lattex1/normal", { defaultSweet: "none" });
  chk("latte no sugar", "lattex1/none", { defaultSweet: "more" });
  chk("latte ทั้งหมด หวานน้อย", "lattex1/less", { defaultSweet: "more" });
  chk("latte", "lattex1", { defaultSweet: "bogus" }); chk("latte", "lattex1", {});
  // ไซรัป → note
  chk("latte caramel", "lattex1/+คาราเมล"); chk("ลาเต้ คาราเมล", "lattex1/+คาราเมล");
  chk("latte vanilla", "lattex1/+วานิลลา"); chk("ลาเต้ วานิลลา", "lattex1/+วานิลลา");
  chk("latte hazelnut", "lattex1/+เฮเซลนัท"); chk("ลาเต้ เฮเซลนัท", "lattex1/+เฮเซลนัท");
  chk("caramel macchiato", "latte-macchiatox1");                     // ชื่อเมนูยาวกว่าไซรัป
  // คำพูดเล่น
  chk("I'd like a latte please", "lattex1"); chk("could you give me an espresso for me", "espressox1");
  chk("ขอ ลาเต้ เย็น หน่อยครับ ด้วย", "iced-lattex1/iced"); chk("ลาเต้ ครับ ค่ะ ด้วย นะ", "lattex1");
  chk("can I get some latte for me please", "lattex1");
  { const r = B.parseOrder("hello latte", M); ok(!r.ok && r.leftover.includes("hello"), "v91 hello ยังเป็น leftover"); }
  { const r = B.parseOrder("latte zzzqq", M); ok(!r.ok && r.leftover.includes("zzzqq"), "v91 คำไม่รู้จัก ยัง leftover"); }
}

// validateAiItems unknown_drinks
{
  const r = B.validateAiItems({ items: [], unknown_drinks: ["  matcha latte ", "matcha latte", "", "x".repeat(61), 5, null, "ชาเขียว", ...Array.from({ length: 20 }, (_, i) => "d" + i)] }, M);
  eq(r.unknown_drinks.slice(0, 2), ["matcha latte", "ชาเขียว"], "unknown_drinks: trim/dedupe/กรองยาวเกิน");
  ok(r.unknown_drinks.length === 10 && r.unknown_drinks.every((x) => x.length <= 60), "unknown_drinks: ≤ 10");
  eq(B.validateAiItems({ items: [] }, M).unknown_drinks, [], "unknown_drinks: ไม่มี = []");
  eq(B.validateAiItems({ items: [], unknown_drinks: "x" }, M).unknown_drinks, [], "unknown_drinks: ไม่ใช่ array = []");
  eq(B.validateAiItems([{ menu_id: "latte" }], M).unknown_drinks, [], "unknown_drinks: array ตรง ๆ = []");
}

// Settings.default_sweet
{
  const st = mkStore();
  const { q } = mk(st);
  eq(q.settings().default_sweet, "none", "default_sweet: ค่าเริ่ม none");
  eq(q.setSettings({ default_sweet: "less" }).default_sweet, "less", "default_sweet: ตั้ง less");
  eq(q.setSettings({ default_sweet: "bogus" }).default_sweet, "less", "default_sweet: ค่าผิดไม่เปลี่ยน");
  eq(q.setSettings({ default_sweet: null }).default_sweet, "less", "default_sweet: null ไม่เปลี่ยน");
  eq(mk(st).q.settings().default_sweet, "less", "default_sweet: คงอยู่หลังสร้างใหม่");
  st.setItem("cea.barista.settings", JSON.stringify({ v: 1, sla_s: 300, default_sweet: "zzz" }));
  eq(mk(st).q.settings().default_sweet, "none", "default_sweet: ค่าเสียในที่เก็บ → none");
  for (const v of ["none", "less", "normal", "more"]) eq(q.setSettings({ default_sweet: v }).default_sweet, v, `default_sweet: ${v}`);
}

// ---------------------------------------------------------------- เมนูของร้าน (custom)
const CM = (over = {}) => ({
  th: "มัทฉะลาเต้", en: "Matcha Latte", temp: "iced", prep_s: 90, source: "ai", steps_th: "ผสม", steps_en: "Mix",
  components: [
    { key: "tea", label_th: "ผงมัทฉะ", label_en: "Matcha", amount: 3, unit: "g", min: 2, max: 6, step: 1 },
    { key: "milk", label_th: "นม", label_en: "Milk", amount: 180, unit: "ml", min: 100, max: 250, step: 10 },
    { key: "ice", label_th: "น้ำแข็ง", label_en: "Ice", amount: 120, unit: "g", min: 0, max: 200, step: 10 },
  ], ...over,
});
{
  const st = mkStore();
  const { q } = mk(st);
  ok(q.menus().length === DATA.menus.length && q.customMenus().length === 0, "custom: เริ่มต้น 54 เมนู ไม่มี custom");
  const m = q.saveCustomMenu(CM());
  ok(m && /^c-matcha-latte-[a-z0-9]{4}$/.test(m.id), "custom: id c-<slug>-<4>", m && m.id);
  ok(m.group === "custom" && m.temp === "iced" && m.prep_s === 90 && m.source === "ai" && m.batch === false && m.image === null && Array.isArray(m.mix), "custom: ฟิลด์เมนู");
  eq(m.aliases, ["มัทฉะลาเต้", "matcha latte"], "custom: aliases จาก th/en ตัวเล็ก");
  eq(m.recipe_th, "ผงมัทฉะ 3 ก. + นม 180 มล. + น้ำแข็ง 120 ก.", "custom: recipe_th สร้างจาก components");
  eq(m.recipe_en, "Matcha 3 g + Milk 180 ml + Ice 120 g", "custom: recipe_en");
  ok(typeof m.created === "number" && m.created > 0, "custom: created");
  ok(q.menus().length === DATA.menus.length + 1 && q.menus().some((x) => x.id === m.id) && q.customMenus().length === 1, "custom: menus() = ฐาน + custom");
  eq(q.prep(m.id), 90, "custom: prep ใช้ prep_s");
  // parseOrder รู้จักชื่อ custom (ผ่าน Queue.menus())
  let r = B.parseOrder("2 matcha latte, latte", q.menus());
  eq(r.items.map((i) => i.menu_id + "x" + i.qty), [m.id + "x2", "lattex1"], "custom: parse ชื่ออังกฤษ (longest match ชนะ latte)");
  r = B.parseOrder("มัทฉะลาเต้ 3 หวานน้อย", q.menus());
  ok(r.ok && r.items[0].menu_id === m.id && r.items[0].qty === 3 && r.items[0].sweet === "less", "custom: parse ชื่อไทย");
  r = B.parseOrder("iced latte", q.menus());
  eq(r.items[0].menu_id, "iced-latte", "custom: ไม่ทับเมนูฐาน");
  r = B.parseOrder("matcha latte cold", q.menus());
  ok(r.ok && r.items[0].menu_id === m.id && r.items[0].temp === "iced", "custom: temp ตัวปรับ");
  ok(B.parseOrder("latte iced", q.menus()).items[0].menu_id === "iced-latte", "custom: variants ผ่าน Queue.menus()");
  // ใช้ในคิว
  const o = q.add([it(m.id, 2, { sweet: "none" })]);
  ok(o && o.items[0].menu_id === m.id && o.items[0].cups.length === 2, "custom: add รับ custom id");
  eq(o.items[0].label, { th: "มัทฉะลาเต้", en: "Matcha Latte" }, "custom: item เก็บ label snapshot");
  ok(q.add([it("latte")]).items[0].label === undefined, "custom: เมนูฐานไม่มี label");
  q.startCup(o.id, 0, 0); q.stopCup(o.id, 0, 0);
  ok(q.cupState(o.id, 0, 0).target_s === 90, "custom: cupState ใช้ prep ของ custom");
  // แก้ไข: id เดิม · created เดิม
  const m2 = q.saveCustomMenu(CM({ id: m.id, th: "มัทฉะ", en: "Matcha Latte XL", prep_s: 120 }));
  ok(m2.id === m.id && m2.created === m.created && m2.prep_s === 120 && q.customMenus().length === 1, "custom: แก้ไขคง id/created");
  eq(m2.aliases, ["มัทฉะ", "matcha latte xl"], "custom: แก้ชื่อ → aliases ใหม่");
  // update ออร์เดอร์ด้วย custom id (label รีเฟรชตามชื่อปัจจุบัน)
  const u = q.update(o.id, { items: [it(m.id, 3)] });
  ok(u && u.items[0].label.en === "Matcha Latte XL", "custom: update รับ custom id + label ใหม่");
  // หลายแท็บเห็นตรงกัน
  ok(mk(st).q.menus().some((x) => x.id === m.id), "custom: อีกอินสแตนซ์เห็น (persist)");
  const { q: q2 } = mk(st); q.saveCustomMenu(CM({ en: "Second" }));
  ok(q2.customMenus().length === 2, "custom: sync ข้ามอินสแตนซ์");
  // ลบ
  ok(q.deleteCustomMenu("nope") === false && q.deleteCustomMenu(null) === false && q.deleteCustomMenu("latte") === false, "custom: ลบ id ไม่มี/เมนูฐาน = false");
  q.setSettings({ prep_override: { [m.id]: 33 } });
  eq(q.prep(m.id), 33, "custom: prep_override ใช้กับ custom ได้");
  ok(q.deleteCustomMenu(m.id) === true && q.customMenus().length === 1 && !q.menus().some((x) => x.id === m.id), "custom: ลบสำเร็จ");
  ok(!("prep_override" in q.settings()) || q.settings().prep_override[m.id] === undefined, "custom: ลบแล้ว prep_override หาย");
  const l = q.list().find((x) => x.id === o.id);
  ok(l && l.items[0].menu_id === m.id && l.items[0].label.th === "มัทฉะ", "custom: ลบแล้ว ออร์เดอร์ยังอยู่พร้อม label", JSON.stringify(l && l.items[0].label));
  ok(l.items[0].label && l.items[0].label.en === "Matcha Latte XL", "custom: label = ชื่อตอนสั่งล่าสุด");
  eq(q.prep(m.id), B.DEFAULT_PREP_S, "custom: เมนูที่ลบ prep = 120");
  // โหลดใหม่หลังลบ: ออร์เดอร์ที่มี label ไม่ถูกทิ้ง
  const z = mk(st).q;
  ok(z.list().some((x) => x.id === o.id), "custom: reload หลังลบ ออร์เดอร์ที่มี label ยังอยู่");
  // แก้ออร์เดอร์ที่มีเมนูที่ลบแล้ว (ส่ง item เดิมกลับ)
  const u2 = z.update(o.id, { note: "x", items: [it(m.id, 4)] });
  ok(u2 && u2.items[0].qty === 4 && u2.items[0].label && u2.items[0].label.en === "Matcha Latte XL", "custom: update item ของเมนูที่ลบแล้ว (ยืม label เดิม)");
  ok(z.update(o.id, { items: [it("c-ghost-abcd", 1)] }) === null, "custom: update ด้วย custom id ที่ไม่เคยมี = null");
  ok(z.add([it(m.id)]) === null, "custom: add เมนูที่ลบแล้ว = null");
  ok(z.add([it("c-ghost-abcd", 1, { label: { th: "ผี", en: "ghost" } })]) === null, "custom: add id ปลอมพร้อม label = null");
}
// validation
{
  const { q } = mk();
  const bad = (name, def) => ok(q.saveCustomMenu(def) === null, `custom invalid: ${name}`);
  bad("not object", null); bad("array", []); bad("ไม่มีชื่อ", CM({ th: "", en: "" })); bad("ชื่อว่าง", CM({ th: "  ", en: " " }));
  bad("ชื่อ 61", CM({ th: "x".repeat(61) })); bad("temp ผิด", CM({ temp: "warm" })); bad("components ว่าง", CM({ components: [] }));
  bad("components 13", CM({ components: Array.from({ length: 13 }, () => CM().components[0]) }));
  bad("key ผิด", CM({ components: [{ ...CM().components[0], key: "bogus" }] }));
  bad("key __proto__", CM({ components: [{ ...CM().components[0], key: "__proto__" }] }));
  bad("unit ผิด", CM({ components: [{ ...CM().components[0], unit: "oz" }] }));
  bad("step 0", CM({ components: [{ ...CM().components[0], step: 0 }] })); bad("step ติดลบ", CM({ components: [{ ...CM().components[0], step: -1 }] }));
  bad("amount ไม่ใช่เลข", CM({ components: [{ ...CM().components[0], amount: "3" }] })); bad("prep_s ไม่ใช่เลข", CM({ prep_s: "90" }));
  ok(q.customMenus().length === 0, "custom invalid: ไม่มีอะไรถูกบันทึก");
  eq(q.saveCustomMenu(CM({ th: "x".repeat(60), en: "" })).en, "x".repeat(60), "custom: ชื่อ 60 ผ่าน · en ว่าง → ใช้ th");
  const c12 = q.saveCustomMenu(CM({ components: Array.from({ length: 12 }, () => CM().components[0]) }));
  ok(c12 && c12.components.length === 12, "custom: components 12 ผ่าน");
  eq(q.saveCustomMenu(CM({ prep_s: 5 })).prep_s, 10, "custom: prep_s ต่ำ → 10");
  eq(q.saveCustomMenu(CM({ prep_s: 99999 })).prep_s, 1800, "custom: prep_s สูง → 1800");
  const cl = q.saveCustomMenu(CM({ components: [
    { key: "milk", label_th: "นม", label_en: "Milk", amount: 500, unit: "ml", min: 100, max: 250, step: 10 },
    { key: "espresso", label_th: "เอส", label_en: "Esp", amount: 0, unit: "shot", min: 1, max: 3, step: 1 },
    { key: "ice", label_th: "น้ำแข็ง", label_en: "Ice", amount: 50, unit: "g", min: 200, max: 0, step: 5 }] }));
  eq(cl.components.map((c) => [c.amount, c.min, c.max]), [[250, 100, 250], [1, 1, 3], [50, 50, 200]], "custom: amount บีบเข้า [min,max] · min>max สลับ");
  const nostep = q.saveCustomMenu(CM({ components: [{ key: "water", label_th: "น้ำ", label_en: "Water", amount: 1, unit: "cm" }] }));
  ok(nostep && nostep.components[0].step === 1 && nostep.components[0].min === 0 && nostep.components[0].max === 2, "custom: min/max/step ที่ไม่ได้ให้ → ค่าเริ่ม");
  eq(q.saveCustomMenu(CM({ source: "zzz" })).source, "manual", "custom: source ผิด → manual");
  // slug
  const th = q.saveCustomMenu(CM({ th: "ชาไทย", en: "" }));
  ok(/^c-menu-[a-z0-9]{4}$/.test(th.id), "custom: ชื่อไทยล้วน → slug menu", th.id);
  const sl = q.saveCustomMenu(CM({ en: "  Hello!! World & Co. 2  " }));
  ok(/^c-hello-world-co-2-[a-z0-9]{4}$/.test(sl.id), "custom: slug ascii", sl.id);
  const emo = q.saveCustomMenu(CM({ th: "🧪 ทดลอง", en: "🧪 trial" }));
  eq(emo.aliases, ["ทดลอง", "trial"], "custom: alias ตัดสัญลักษณ์นำหน้า");
  ok(B.parseOrder("trial", q.menus()).items[0].menu_id === emo.id, "custom: parse ชื่อที่มี emoji นำหน้า");
  const ids = new Set(q.customMenus().map((x) => x.id));
  ok(ids.size === q.customMenus().length, "custom: id ไม่ซ้ำ");
  // ใส่ id ของเมนูฐาน/ไม่มีอยู่ → สร้างใหม่ ไม่ทับ
  const x = q.saveCustomMenu(CM({ id: "latte" })); ok(x && x.id !== "latte" && q.menus().find((m) => m.id === "latte").group !== "custom", "custom: id ฐานถูกเมิน สร้างใหม่");
  const y = q.saveCustomMenu(CM({ id: "c-ghost-abcd" })); ok(y && y.id !== "c-ghost-abcd", "custom: id ที่ไม่มี → id ใหม่");
  // ไม่แก้ object ที่ส่งเข้า / ไม่ผูก reference
  const def = CM(); const sv = q.saveCustomMenu(def); sv.components[0].amount = 99; sv.aliases.push("zz");
  ok(q.customMenus().find((m) => m.id === sv.id).components[0].amount === 3 && !q.customMenus().find((m) => m.id === sv.id).aliases.includes("zz"), "custom: ค่าที่คืนเป็นสำเนา");
  // ขีดจำกัด 200
  const { q: qq } = mk();
  let n = 0; while (qq.saveCustomMenu(CM({ en: "m" + n })) && n < 300) n++;
  eq(n, 200, "custom: สูงสุด 200 เมนู");
}
// ที่เก็บ: migrate / .bad / storage failure / export-import
{
  const st = mkStore();
  const { q } = mk(st);
  const m = q.saveCustomMenu(CM());
  const raw = st.getItem("cea.barista.custom");
  ok(raw && JSON.parse(raw).v === 1 && JSON.parse(raw).menus[0].id === m.id, "custom store: key cea.barista.custom");
  // ไม่ใช่ JSON → .bad เริ่มใหม่เฉพาะ key นั้น
  st.setItem("cea.barista.custom", "{oops");
  const r1 = mk(st).q;
  ok(r1.customMenus().length === 0 && [...st.m.keys()].some((k) => k.startsWith("cea.barista.custom.bad.")), "custom store: เสีย → .bad + เริ่มใหม่");
  ok(r1.settings().sla_s === 300 && r1.list().length === 0, "custom store: key อื่นไม่กระทบ");
  st.setItem("cea.barista.custom", JSON.stringify({ v: 2, menus: [] }));
  ok(mk(st).q.customMenus().length === 0 && [...st.m.keys()].filter((k) => k.startsWith("cea.barista.custom.bad.")).length >= 2, "custom store: v ผิด → .bad");
  // รายการเสียบางตัวถูกทิ้ง ที่เหลืออยู่
  st.setItem("cea.barista.custom", JSON.stringify({ v: 1, menus: [{ ...CM(), id: "c-ok-abcd", created: 5, recipe_th: "แก้ไม่ได้", aliases: ["hack"] }, { ...CM({ temp: "x" }), id: "c-bad-abcd" }, { ...CM(), id: "latte" }, { ...CM(), id: "__proto__" }, { ...CM(), id: "c-ok-abcd" }, null, 5] }));
  const r2 = mk(st).q;
  eq(r2.customMenus().map((x) => x.id), ["c-ok-abcd"], "custom store: เก็บเฉพาะรายการถูกต้อง (id ฐาน/__proto__/ซ้ำ ถูกทิ้ง)");
  eq(r2.customMenus()[0].aliases, ["มัทฉะลาเต้", "matcha latte"], "custom store: aliases/recipe คำนวณใหม่ ไม่เชื่อค่าในที่เก็บ");
  // export / import
  const a = mk(mkStore()); const cm = a.q.saveCustomMenu(CM());
  const ord = a.q.add([it(cm.id, 2), it("latte")]);
  const text = a.q.exportJSON();
  ok(JSON.parse(text).custom.menus.length === 1, "export: มี custom");
  const b = mk(mkStore());
  ok(b.q.importJSON(text).ok, "import: ผ่าน");
  ok(b.q.customMenus().length === 1 && b.q.list().length === 1 && b.q.list()[0].items[0].menu_id === cm.id, "import: custom + ออร์เดอร์ของ custom ครบ");
  eq(b.q.exportJSON(), text, "export → import → export เหมือนเดิม (มี custom)");
  eq(mk(b.store).q.customMenus().length, 1, "import: persist custom");
  ok(B.parseOrder("matcha latte", b.q.menus()).items[0].menu_id === cm.id, "import: parse รู้จัก custom ที่นำเข้า");
  // export เก่า (ไม่มี custom) → ไม่แตะ custom ที่มี
  const old = JSON.parse(text); delete old.custom;
  const b2 = mk(mkStore()); b2.q.saveCustomMenu(CM({ en: "Keep" }));
  ok(b2.q.importJSON(JSON.stringify(old)).ok && b2.q.customMenus().length === 1 && b2.q.customMenus()[0].en === "Keep", "import: export เก่าไม่มี custom → คง custom เดิม");
  ok(b2.q.list().length === 1 && b2.q.list()[0].items[0].label && b2.q.list()[0].items[0].label.en === "Matcha Latte", "import: ออร์เดอร์ของ custom ที่ไม่มีเมนู แต่มี label → เก็บไว้");
  // custom เสีย → ปฏิเสธ ไม่แตะอะไร
  const badImp = JSON.parse(text); badImp.custom = { v: 9 };
  const b3 = mk(mkStore());
  eq(b3.q.importJSON(JSON.stringify(badImp)), { ok: false, error: "bad custom" }, "import: custom เสีย → error");
  ok(b3.q.list().length === 0, "import: custom เสีย ไม่แตะคิว");
  // ออร์เดอร์ custom ไม่มี label + ไม่มีเมนู → ทิ้ง (ไม่ crash)
  const nol = JSON.parse(text); delete nol.custom; nol.queue.orders[0].items.forEach((i) => delete i.label);
  const b4 = mk(mkStore());
  ok(b4.q.importJSON(JSON.stringify(nol)).ok && b4.q.list().length === 1 && b4.q.list()[0].items.length === 1 && b4.q.list()[0].items[0].menu_id === "latte", "import: item ของเมนูที่ไม่มีและไม่มี label ถูกทิ้ง");
  // stats ของ custom
  const sc = mkq(mkStore(), clk());
  const sm = sc.q.saveCustomMenu(CM());
  const so = sc.q.add([it(sm.id)]); sc.q.startCup(so.id, 0, 0); sc.c.adv(30); sc.q.stopCup(so.id, 0, 0);
  sc.c.adv(60 * 60 * 24);
  const sh = sc.q.history();
  ok(sh.days.length === 1 && sh.days[0].cup_s[sm.id] && sh.days[0].cup_s[sm.id].n === 1, "custom: stats cup_s นับเมนู custom");
}
// storage failure → rollback + lastError
{
  const st = mkStore();
  const { q } = mk(st);
  q.saveCustomMenu(CM({ en: "Keep" }));
  const real = st.setItem;
  st.setItem = () => { throw new Error("quota"); };
  eq(q.saveCustomMenu(CM({ en: "Fail" })), null, "custom: เขียนไม่ได้ → null");
  eq(q.lastError, "storage", "custom: lastError = storage");
  eq(q.customMenus().map((x) => x.en), ["Keep"], "custom: เขียนไม่ได้ → ย้อนกลับ");
  const id = q.customMenus()[0].id;
  eq(q.deleteCustomMenu(id), false, "custom: ลบไม่ได้ → false");
  eq(q.customMenus().length, 1, "custom: ลบไม่ได้ → ยังอยู่");
  ok(q.menus().some((x) => x.id === id), "custom: ย้อนกลับแล้ว menus() ยังมี");
  st.setItem = real;
  ok(q.saveCustomMenu(CM({ en: "Fine" })) && q.lastError === null, "custom: กลับมาเขียนได้ lastError ล้าง");
}

// ================================================================ v9.1 review round
{
  const { q } = mk();
  const lf = (r) => (r.leftover.length ? " left=" + JSON.stringify(r.leftover) : "");
  const chk = (s, menus, e, opts) => { const r = B.parseOrder(s, menus, opts); ok(f(r) === e && r.ok, `rr "${s}"`, f(r) + lf(r)); };
  // 1) custom ชนะชื่อซ้ำ · ชื่อสงวน
  const shop = q.saveCustomMenu(CM({ th: "ลาเต้", en: "Latte", temp: "both" }));
  ok(shop && B.parseOrder("latte", q.menus()).items[0].menu_id === shop.id && B.parseOrder("ลาเต้", q.menus()).items[0].menu_id === shop.id, "rr: ชื่อซ้ำเมนูฐาน → custom ชนะ");
  ok(B.parseOrder("latte", M).items[0].menu_id === "latte", "rr: ไม่มี custom → เมนูฐานเหมือนเดิม");
  for (const n of ["hot", "ร้อน", "sweet", "oat", "two", "สอง", "กาแฟ", "coffee", "caramel", "please", "ครับ", "hot sweet", "5", "no sugar", "นมโอ๊ต"]) {
    q.lastError = null;
    ok(q.saveCustomMenu(CM({ th: n, en: n })) === null && q.lastError === "reserved-name", `rr: ชื่อสงวน "${n}"`, String(q.lastError));
  }
  ok(q.saveCustomMenu(CM({ th: "hot cocoa", en: "hot cocoa" })) !== null && q.lastError === null, "rr: ชื่อที่มีคำอื่นผสม ผ่าน");
  ok(q.saveCustomMenu(CM({ th: "ชาเย็นพิเศษ", en: "m1" })) !== null, "rr: m1 ผ่าน");
  // 2) ชื่อขึ้นต้นด้วยเลข + ตัดเครื่องหมายกำกับ
  const a = q.saveCustomMenu(CM({ th: "3in1", en: "3in1 coffee" })), b = q.saveCustomMenu(CM({ th: "เซเว่น", en: "7 Up Coffee" })), c2 = q.saveCustomMenu(CM({ th: "คาเฟ่พิเศษ", en: "Café Crème Spécial" }));
  const MM = q.menus();
  chk("3in1 coffee", MM, a.id + "x1"); chk("2 3in1 coffee", MM, a.id + "x2"); chk("3in1 coffee 2", MM, a.id + "x2"); chk("7 up coffee 3", MM, b.id + "x3");
  chk("3 latte", MM, shop.id + "x3"); chk("2 espresso", MM, "espressox2");
  chk("cafe creme special", MM, c2.id + "x1"); chk("CAFÉ CRÈME SPÉCIAL", MM, c2.id + "x1"); chk("caffè latte", MM, "lattex1"); chk("CAFE LATTE", MM, "lattex1");
  ok(!B.parseOrder("3in1 coffeex", MM).ok, "rr: ชื่อต่อด้วยตัวอักษรไม่นับ");
  eq(B.parseOrder("ลาเต้ เย็น", M).items[0].menu_id, "iced-latte", "rr: ภาษาไทยไม่โดน normalize เพี้ยน");
  // 3) component clamp
  const cc = q.saveCustomMenu(CM({ components: [{ key: "milk", amount: -5, unit: "ml", min: -10, max: 50, step: 1 }, { key: "ice", amount: 5, unit: "g", min: 0, max: 0, step: 1 }] }));
  eq(cc.components.map((x) => [x.amount, x.min, x.max]), [[0, 0, 50], [5, 0, 5]], "rr: ค่าติดลบบีบเป็น 0 · max 0 + amount 5 → max = amount");
  // 4) input ยาว
  { const t0 = Date.now(); const r = B.parseOrder("latte " + "9".repeat(200000), M); ok(Date.now() - t0 < 200 && !r.ok && r.leftover.includes("…"), "rr: เลข 200,000 หลัก < 200 ms + leftover …", String(Date.now() - t0)); }
  { const t0 = Date.now(); B.parseOrder("1".repeat(1900) + "% sweet", M); B.parseOrder("1".repeat(2000), M); ok(Date.now() - t0 < 100, "rr: เลขยาว 2000 หลักเร็ว"); }
  { const r = B.parseOrder("latte " + "x ".repeat(1500), M); ok(r.leftover.includes("…") && !r.ok, "rr: ข้อความ > 2000 ตัด → …"); }
  { const r = B.parseOrder("latte".padEnd(2000, " "), M); ok(r.ok && !r.leftover.includes("…"), "rr: 2000 ตัวพอดีไม่ตัด"); }
  // 5) prep snapshot
  const st = mkStore(); const mq = mkq(st); const sm = mq.q.saveCustomMenu(CM({ prep_s: 200 }));
  mq.q.setSettings({ prep_override: {} });
  const so = mq.q.add([it(sm.id, 2)]);
  eq(so.items[0].prep_s, 200, "rr: item เก็บ prep_s snapshot");
  const eta1 = mq.q.list()[0].eta_s;
  mq.q.deleteCustomMenu(sm.id);
  const l = mq.q.list()[0];
  eq([l.eta_s, eta1], [400, 400], "rr: ลบเมนูแล้ว ETA ยังใช้ prep_s ที่เก็บ");
  eq([mq.q.prep(sm.id), mq.q.prep(sm.id, l.items[0])], [B.DEFAULT_PREP_S, 200], "rr: prep(id, item) ใช้ snapshot เมื่อเมนูหาย");
  eq(mk(st).q.list()[0].items[0].prep_s, 200, "rr: prep_s รอดการโหลดใหม่");
  mq.q.startCup(so.id, 0, 0); eq(mq.q.cupState(so.id, 0, 0).target_s, 200, "rr: cupState ใช้ snapshot");
  ok(mq.q.add([it("latte")]).items[0].prep_s === undefined, "rr: เมนูฐานไม่มี prep_s");
  // 6) sugar
  chk("latte 2 sugars", M, "lattex1/น้ำตาล 2"); chk("latte 1 sugar", M, "lattex1/น้ำตาล 1"); chk("2 latte 2 sugar", M, "lattex2/น้ำตาล 2");
  chk("ลาเต้ น้ำตาล 2", M, "lattex1/น้ำตาล 2"); chk("latte sugar 3", M, "lattex1/น้ำตาล 3"); chk("latte sugar", M, "lattex1/normal"); chk("latte no sugar", M, "lattex1/none");
  chk("latte less sugar", M, "lattex1/less"); chk("latte sugar 50%", M, "lattex1/less"); chk("ลาเต้ ไม่ใส่น้ำตาล", M, "lattex1/none"); chk("latte 2 sugars, mocha", M, "lattex1/น้ำตาล 2|mochax1");
  { const r = B.parseOrder("ลาเต้ น้ำตาล", M); ok(!r.ok, "rr: น้ำตาล เดี่ยว (ไทย) ไม่เดา"); }
  // 7) defaultSweet vs mix none
  chk("americano, latte, mocha", M, "americanox1/none|lattex1/more|mochax1/more", { defaultSweet: "more" });
  chk("espresso, latte", M, "espressox1/none|lattex1/less", { defaultSweet: "less" });
  chk("cold brew, latte", M, "cold-brewx1/none|lattex1/none", { defaultSweet: "none" });
  chk("americano medium sweet", M, "americanox1/normal", { defaultSweet: "none" });
  chk("americano, latte", M, "americanox1|lattex1");
  // 8) NOTE_KEYS
  eq(Object.keys(B.NOTE_KEYS).length, 10, "rr: NOTE_KEYS ครบ 10");
  for (const t of ["mocha frappe", "latte caramel", "latte vanilla", "latte hazelnut", "latte extra shot", "latte no ice", "latte less ice", "latte แยกน้ำแข็ง", "latte extra hot", "latte extra cold"]) {
    const r = B.parseOrder(t, M); ok(r.items[0].note && r.items[0].note.split(", ").every((n) => B.NOTE_KEYS[n]), `rr: note ของ "${t}" มีรหัสใน NOTE_KEYS`, r.items[0].note);
  }
}

// ================================================================ v10: stats v2 + learned prep + เมนูชา
{
  const KS = "cea.barista.stats";
  const seedQ = (store, day = "2026-11-26") => store.setItem("cea.barista.queue", JSON.stringify({ v: 1, day, n: 0, orders: [] }));
  const mk2 = (stats, c = clk()) => { const store = mkStore(); if (stats !== undefined) store.setItem(KS, typeof stats === "string" ? stats : JSON.stringify(stats)); const q = B.create({ data: DATA, store, now: c.now }); return { q, store, c }; };
  const day = (d, latte) => ({ day: d, done: 1, cancelled: 0, avg_wait_s: 0, cup_s: { latte } });
  const rec = (a) => ({ sum: a.reduce((x, y) => x + y, 0), n: a.length, recent: a });
  // migrate v1 → v2
  {
    const { q, store } = mk2({ v: 1, days: [day("2026-11-01", [90, 3]), { day: "2026-11-02", done: 0, cancelled: 0, avg_wait_s: 0, cup_s: { latte: ["x", 1], mocha: [10, 1] } }] });
    const h = q.history();
    eq(h.days[0].cup_s.latte, { sum: 90, n: 3, recent: [] }, "v10: stats v1 [sum,n] → {sum,n,recent:[]}");
    eq(Object.keys(h.days[1].cup_s), ["mocha"], "v10: v1 รายการเสีย (ไม่ใช่ตัวเลข) ถูกทิ้ง ไม่ throw");
    ok(![...store.m.keys()].some((k) => k.startsWith(KS + ".bad.")), "v10: migrate v1 ไม่ย้ายไป .bad");
    eq(q.learnedPrep("latte"), null, "v10: v1 ไม่มี recent → learnedPrep null");
    q.add([it("latte")]);           // เขียน queue ไม่แตะ stats; export ต้องเป็น v2
    eq(JSON.parse(q.exportJSON()).stats.v, 2, "v10: stats v: 2");
  }
  // v2 ผ่าน fixStats · recent ที่เสีย/นอกช่วงถูกกรอง · ข้อมูลพังไม่ throw
  {
    const { q, store } = mk2({ v: 2, days: [day("2026-11-01", { sum: 100, n: 4, recent: [5, 20, "a", 700, 30, null, 40] })] });
    eq(q.history().days[0].cup_s.latte.recent, [20, 30, 40], "v10: recent กรองให้เหลือ 10–600 ที่เป็นตัวเลข");
    const m1 = mk2("{{{"); ok(m1.q.history().days.length === 0 && [...m1.store.m.keys()].some((k) => k.startsWith(KS + ".bad.")), "v10: stats พัง → .bad เริ่มใหม่");
    const m2 = mk2({ v: 2, days: [{ day: "2026-11-01", cup_s: { latte: { sum: "x", n: 1, recent: [20] }, mocha: 5, americano: [] } }] });
    eq(m2.q.history().days[0].cup_s, {}, "v10: cup_s รายการเสียทุกแบบถูกทิ้ง ไม่ throw");
  }
  // ตัวกรอง 10–600 ตอนบันทึก (sum/n นับทุกค่า, recent เฉพาะ 10–600) — ผ่าน rollover
  {
    const c = clk();
    const { q } = mk2(undefined, c);
    const secs = [5, 10, 600, 601, 45];
    for (const sx of secs) { const o = q.add([it("latte")]); q.startCup(o.id, 0, 0); c.adv(sx); q.stopCup(o.id, 0, 0); }
    c.adv(60 * 60 * 24);
    const e = q.history().days[0].cup_s.latte;
    eq([e.n, e.sum, e.recent.slice().sort((a, b) => a - b)], [5, 1261, [10, 45, 600]], "v10: sum/n นับทุกค่า, recent เฉพาะ 10–600 (ขอบรวม)");
  }
  // median คี่/คู่ · < 5 → null · cap 50 · หน้าต่าง 20 ล่าสุด · ปัดเป็นวินาทีเต็ม
  {
    const lp = (arr) => mk2({ v: 2, days: [day("2026-11-01", rec(arr))] }).q.learnedPrep("latte");
    eq(lp([20, 30, 40, 50]), null, "v10: < 5 ค่า → null");
    eq(lp([60, 20, 40, 30, 50]), { s: 40, n: 5 }, "v10: median คี่");
    eq(lp([20, 30, 40, 50, 60, 100]), { s: 45, n: 6 }, "v10: median คู่ = เฉลี่ยสองตัวกลาง");
    eq(lp([20, 31, 40, 51, 60, 100]), { s: 46, n: 6 }, "v10: median ปัดเป็นวินาทีเต็ม (45.5 → 46)");
    const big = Array.from({ length: 60 }, (_, i) => 100 + i);          // 60 ค่า → เก็บ 50 ล่าสุด
    const m = mk2({ v: 2, days: [day("2026-11-01", rec(big))] });
    eq(m.q.history().days[0].cup_s.latte.recent.length, 50, "v10: import/โหลด recent cap 50");
    eq(m.q.history().days[0].cup_s.latte.recent[0], 110, "v10: cap เก็บ 50 ตัวท้าย (ใหม่สุด)");
    // 20 ล่าสุดข้ามวัน ใหม่ก่อน: วันใหม่ 12 ค่า=30 + วันเก่า 8 ค่า=300 → ตัวกลางที่ 10,11 = 30,30
    const m2 = mk2({ v: 2, days: [day("2026-10-01", rec(Array(30).fill(300))), day("2026-11-01", rec(Array(12).fill(30)))] });
    eq(m2.q.learnedPrep("latte"), { s: 30, n: 20 }, "v10: หน้าต่าง 20 ล่าสุดข้ามวัน (ใหม่ก่อน)");
    const m3 = mk2({ v: 2, days: [day("2026-10-01", rec(Array(30).fill(300))), day("2026-11-01", rec(Array(10).fill(30)))] });
    eq(m3.q.learnedPrep("latte"), { s: 165, n: 20 }, "v10: 10 ใหม่ + 10 เก่า → median = (30+300)/2");
    eq(lp([20, 30, 40, 50, 60]) && mk2({ v: 2, days: [day("2026-11-01", rec([20, 30, 40, 50, 60]))] }).q.learnedPrep("nope"), null, "v10: เมนูไม่รู้จัก → null");
  }
  // learn_prep + ลำดับ prep: override > learned > data > 120
  {
    const stats = { v: 2, days: [day("2026-11-01", rec([50, 50, 50, 50, 50]))] };
    const m = mk2(stats);
    eq(m.q.settings().learn_prep, true, "v10: learn_prep ค่าเริ่มต้น true");
    eq(m.q.prep("latte"), 50, "v10: prep ใช้ learned");
    m.q.setSettings({ prep_override: { latte: 77 } });
    eq(m.q.prep("latte"), 77, "v10: override ชนะ learned");
    m.q.setSettings({ prep_override: {} });
    eq(m.q.setSettings({ learn_prep: false }).learn_prep, false, "v10: setSettings learn_prep false");
    eq(m.q.prep("latte"), M.find((x) => x.id === "latte").prep_s, "v10: learn_prep ปิด → ใช้ค่าจากข้อมูล");
    eq(m.q.prep("zzz-unknown"), 120, "v10: ไม่มีอะไรเลย → 120");
    eq(m.q.learnedPrep("latte"), { s: 50, n: 5 }, "v10: learnedPrep ยังคำนวณได้แม้ปิด learn_prep");
    m.q.setSettings({ learn_prep: "no" });
    eq(m.q.settings().learn_prep, false, "v10: learn_prep ที่ไม่ใช่ boolean ไม่เปลี่ยนค่า");
    const bad = mk2(); bad.store.setItem("cea.barista.settings", JSON.stringify({ v: 1, learn_prep: 7 }));
    eq(bad.q.settings().learn_prep, true, "v10: learn_prep เสีย → true");
    const old = mk2(); old.store.setItem("cea.barista.settings", JSON.stringify({ v: 1, sla_s: 200 }));
    eq(old.q.settings().learn_prep, true, "v10: settings เก่าไม่มี learn_prep → true");
  }
  // แก้วที่เสร็จวันนี้นับสด ๆ ก่อนข้ามวัน
  {
    const c = clk();
    const { q } = mk2(undefined, c);
    const done = (id, sx) => { const o = q.add([it(id)]); q.startCup(o.id, 0, 0); c.adv(sx); q.stopCup(o.id, 0, 0); return o; };
    for (let i = 0; i < 4; i++) done("latte", 40);
    eq(q.learnedPrep("latte"), null, "v10: วันนี้ 4 แก้ว → ยัง null");
    const o5 = q.add([it("latte", 2)]); q.startCup(o5.id, 0, 0); c.adv(40); q.stopCup(o5.id, 0, 0);       // แก้วแรกของออร์เดอร์ที่ยังเปิด
    eq(q.learnedPrep("latte"), { s: 40, n: 5 }, "v10: แก้วที่เสร็จวันนี้ (แม้ออร์เดอร์ยังเปิด) นับสดก่อน rollover");
    eq(q.prep("latte"), 40, "v10: prep ใช้ค่าของวันนี้ทันที");
    c.adv(60 * 60 * 24);       // ข้ามวัน: 4 แก้วของออร์เดอร์ที่ปิดไปลง stats, แก้วใน order เปิดยังนับสด → ไม่ซ้ำ
    eq(q.learnedPrep("latte"), { s: 40, n: 5 }, "v10: หลัง rollover ไม่นับซ้ำ (stats 4 + live 1)");
  }
  // fake clock: ข้ามวันแล้วตัวอย่างวันนี้ใหม่ก่อน
  {
    const c = clk();
    const { q } = mk2(undefined, c);
    const done = (sx) => { const o = q.add([it("mocha")]); q.startCup(o.id, 0, 0); c.adv(sx); q.stopCup(o.id, 0, 0); };
    for (let i = 0; i < 5; i++) done(200);
    c.adv(60 * 60 * 24);
    for (let i = 0; i < 3; i++) done(20);
    eq(q.learnedPrep("mocha"), { s: 200, n: 8 }, "v10: ข้ามวัน 5 เก่า + 3 สด → median 8 ค่า = 200");
    for (let i = 0; i < 4; i++) done(20);
    eq(q.learnedPrep("mocha"), { s: 20, n: 12 }, "v10: ใหม่ 7 + เก่า 5 → median (20+20)/2");
  }
  // เมนูชา
  const TEA = M.filter((m) => m.group === "tea");
  if (TEA.length) {
    const has = (id) => M.some((m) => m.id === id);
    const first = (s) => { const r = B.parseOrder(s, M); return r.items.length ? r.items.map((x) => `${x.menu_id}x${x.qty}`).join("|") : "-"; };
    eq(first("มัทฉะลาเต้ 2"), "matcha-lattex2", "v10 tea: มัทฉะลาเต้ 2");
    eq(first("matcha latte"), "matcha-lattex1", "v10 tea: matcha latte");
    eq(first("iced matcha latte"), "iced-matcha-lattex1", "v10 tea: iced matcha latte");
    eq(first("ชาเย็น 2"), "thai-teax2", "v10 tea: ชาเย็น 2");
    eq(first("dirty matcha"), "matcha-espressox1", "v10 tea: dirty matcha ยังเป็น matcha-espresso");
    eq(first("มัทฉะเอสเปรสโซ"), "matcha-espressox1", "v10 tea: มัทฉะเอสเปรสโซ ยังเป็น matcha-espresso");
    ok(["matcha-latte", "iced-matcha-latte", "thai-tea", "thai-tea-hot"].every(has), "v10 tea: ids ครบ");
    eq(DATA.variants["matcha-latte"], { iced: "iced-matcha-latte" }, "v10 tea: variant matcha-latte→iced");
    eq(DATA.variants["iced-matcha-latte"], { hot: "matcha-latte" }, "v10 tea: variant iced→hot");
    eq(DATA.variants["thai-tea-hot"], { iced: "thai-tea" }, "v10 tea: variant thai-tea-hot→iced");
    ok(TEA.every((m) => !M.some((x) => x !== m && x.id === m.id)), "v10 tea: id ไม่ซ้ำ");
    const low = new Map();
    let clash = 0;
    for (const m of M) for (const n of new Set([...(m.aliases || []), m.th, m.en].map((x) => String(x).trim().toLowerCase()))) { if (low.has(n) && low.get(n) !== m.id) clash++; low.set(n, m.id); }
    eq(clash, 0, "v10 tea: ไม่มี alias/th/en ชนกันข้ามเมนู");
  }
  // alias สั้น (< 4 ตัวอักษร) ไม่เข้า fuzzy · exact ยังได้
  {
    const MM = [{ id: "tx", th: "ทีเอ็กซ์", en: "Tex", group: "tea", temp: "hot", aliases: ["abc", "abcde"], prep_s: 60 }];
    const fz = (s) => { const r = B.parseOrder(s, MM); return r.items.map((x) => x.menu_id).join() || "-"; };
    eq(fz("abc"), "tx", "v10 alias: exact alias สั้นยังได้");
    eq(fz("abd"), "-", "v10 alias: พิมพ์ผิด alias สั้นไม่ fuzzy");
    eq(fz("abcdf"), "tx", "v10 alias: alias ยาว ≥ 5 ยัง fuzzy ได้");
    const M2 = [{ id: "ty", th: "ทีวาย", en: "Tea", group: "tea", temp: "hot", aliases: ["chai", "chaix"], prep_s: 60 }];
    eq(B.parseOrder("chaj", M2).items.length, 0, "v10 alias: 4 ตัวอักษรไม่เข้า fuzzy (ต้อง ≥ 5)");
  }
}

console.log(`\n${fail ? "✗" : "✓"} ${pass} ผ่าน · ${fail} ไม่ผ่าน`);
process.exit(fail ? 1 : 0);
