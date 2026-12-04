// เทสต์วางป้ายเส้นชี้ (v11.1 · plan §4.11.2) — node web/test_labels.mjs
import { layout, issues, leader } from "../ui/brew3d/labels.js";

let pass = 0, fail = 0;
const ok = (c, name, info = "") => { if (c) pass++; else { fail++; console.log("✗", name, info); } };

// สุ่มแบบกำหนด seed → ผลเหมือนเดิมทุกครั้ง
let seed = 12345;
const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
const R = (a, b) => a + rnd() * (b - a);

const SCREENS = [[390, 520], [390, 300], [1280, 600], [800, 420], [460, 700]];
let labels = 0, badges = 0;
for (let k = 0; k < 600; k++) {
  const [W, H] = SCREENS[k % SCREENS.length];
  const box = { x0: 0, y0: 0, x1: W, y1: H };
  const obs = rnd() < 0.4 ? [{ x0: W - 80, y0: H - 80, x1: W - 16, y1: H - 16 }] : [];
  const n = 1 + Math.floor(rnd() * (k % 7 === 0 ? 16 : 4));   // บางชุด = โหมด "ทุกชิ้น" 16 ป้าย
  const items = Array.from({ length: n }, (_, i) => ({
    id: "p" + i, ax: R(-40, W + 40), ay: R(-40, H + 40), w: R(50, 260), h: rnd() < 0.2 ? 38 : 22,
  }));
  if (k % 11 === 0) for (const it of items) { it.ax = W / 2; it.ay = H / 2; }    // จุดยึดซ้อนจุดเดียว
  const compact = k % 5 === 1;
  const res = layout(items, box, obs, { compact });
  ok(res.length === items.length && res.every((r, i) => r.id === items[i].id), "คืนครบตามลำดับ", k);
  ok(issues(res, box, obs) === 0, "ไม่ทับกัน/ไม่ทับสิ่งกีดขวาง/ไม่ออกนอกกล่อง", JSON.stringify({ k, res }).slice(0, 300));
  for (const [i, r] of res.entries()) {
    const it = items[i], inside = it.ax >= 0 && it.ax <= W && it.ay >= 0 && it.ay <= H;
    ok(inside ? r.mode !== "hidden" : r.mode === "hidden", "นอกจอ = hidden เท่านั้น", JSON.stringify({ it, r }));
    if (compact && inside) ok(r.mode === "badge", "compact = badge ทั้งหมด");
    if (r.mode === "label") {
      labels++;
      ok(r.side === "left" ? r.x + r.w <= it.ax + 0.5 || r.x <= 2.5 : r.x >= it.ax - 0.5 || r.x + r.w >= W - 2.5, "ป้ายอยู่ฝั่งของตัวเอง", JSON.stringify({ it, r }));
      ok(/^M[\d.-]+,[\d.-]+L/.test(leader(r, it.ax, it.ay)), "มีเส้นชี้");
    }
    if (r.mode === "badge") { badges++; ok(leader(r, it.ax, it.ay) === null, "badge ไม่มีเส้น"); }
  }
}
ok(labels > 600 && badges > 100, `ใช้ทั้งป้ายและ badge (ป้าย ${labels} · badge ${badges})`);

{
  // badge ที่จุดยึดซ้อนกัน → ไม่ทับกัน
  const r = layout([1, 2, 3].map((i) => ({ id: i, ax: 100, ay: 100, w: 80, h: 22 })), { x0: 0, y0: 0, x1: 390, y1: 400 }, [], { compact: true });
  const R2 = r.map((x) => ({ x0: x.x, x1: x.x + x.w, y0: x.y, y1: x.y + x.h }));
  ok(!R2.some((a, i) => R2.some((b, j) => j < i && a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1)), "badge ซ้อนจุดเดียวถูกเลื่อนไม่ทับกัน", JSON.stringify(r));
}
// กรณีขอบ
ok(layout([], { x0: 0, y0: 0, x1: 100, y1: 100 }).length === 0, "0 ป้าย");
{
  const r = layout([{ id: "a", ax: NaN, ay: 10, w: 50, h: 20 }], { x0: 0, y0: 0, x1: 100, y1: 100 });
  ok(r[0].mode === "hidden", "จุดยึด NaN = hidden");
}
{
  // 4 ป้ายของขั้นเอสเปรสโซบนมือถือ (ไม่ compact) — ต้องไม่ทับกัน
  const box = { x0: 0, y0: 0, x1: 390, y1: 420 };
  const items = [["power", 120, 180], ["gauge", 160, 150], ["group", 200, 200], ["wand", 260, 230]].map(([id, ax, ay]) => ({ id, ax, ay, w: 170, h: 22 }));
  const r = layout(items, box);
  ok(issues(r, box) === 0 && r.every((x) => x.mode !== "hidden"), "ตัวอย่างเอสเปรสโซ 390 px");
}
{
  // ข้อความยาวกว่ากล่อง → ถูกบีบให้พอดีกล่อง ไม่ล้น
  const box = { x0: 0, y0: 0, x1: 200, y1: 200 };
  const r = layout([{ id: "x", ax: 100, ay: 100, w: 500, h: 22 }], box);
  ok(issues(r, box) === 0, "ข้อความยาวไม่ล้นกล่อง");
}

console.log(`\n${fail ? "✗" : "✓"} labels ${pass} ผ่าน · ${fail} ไม่ผ่าน`);
process.exit(fail ? 1 : 0);
