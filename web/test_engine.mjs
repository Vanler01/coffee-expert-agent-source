// เทสต์ว่าเอนจิน JS ให้ผลตรงกับ Python ทุกข้อ — node web/test_engine.mjs (ต้องรัน web/export_data.py ก่อน)
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { create } = require("./engine.js");

const dir = new URL("./build/", import.meta.url);
const D = JSON.parse(readFileSync(new URL("data.json", dir), "utf8"));
const X = JSON.parse(readFileSync(new URL("expected.json", dir), "utf8"));
const E = create(D);

let fail = 0, n = 0;
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
function check(name, got, want) {
  n++;
  if (!same(got, want)) {
    fail++;
    if (fail <= 15) console.log(`✗ ${name}\n   ต้องได้ ${JSON.stringify(want)}\n   JS ได้  ${JSON.stringify(got)}`);
  }
}

for (const a of X.answers) check(`answer [${a.lang}] ${a.q}`, E.answer(a.q, a.lang), a.out);
for (const i of X.images || []) {
  check(`images ${i.q}`, E.imagesFor(i.q, i.card, i.sources), i.out);
  check(`photo_links ${i.q}`, E.photoLinks(E.answerIds(i.q, i.card, i.sources)), i.links);
}
for (const s of X.searches) {
  check(`expand ${s.q}`, E.expandQuery(s.q), s.expanded);
  check(`search ${s.q}`, E.search(s.expanded).map((h) => [h.source, h.score]), s.hits);
}
for (const p of X.sims) {
  n++;
  if (Math.abs(E.similarity(p.a, p.b) - p.sim) > 1e-9) { fail++; console.log(`✗ similarity ${p.a} | ${p.b}: ${E.similarity(p.a, p.b)} ≠ ${p.sim}`); }
  check(`normalize ${p.a}`, E.normalize(p.a), p.na);
  check(`anchors ${p.a}`, E.anchors(p.a), p.anchors_a);
  check(`anchors ${p.b}`, E.anchors(p.b), p.anchors_b);
}
for (const c of X.local_checks) check(`local_check ${c.args[1]}`, E.localCheck(...c.args), c.out);
check("local_plan", E.localPlan(...X.plan.args), X.plan.out);
check("format_plan", E.formatPlan(X.plan.out), X.plan.formatted);

// v8 ตอบ 2 จังหวะ (verdict.py) — ลำดับ key ต้องตรงกับ dict ของ Python ด้วย (เทียบด้วย JSON.stringify)
const V = X.verdict;
if (V) {
  const knownAll = D.chunks.map((c) => c.label);
  for (const d of V.decide) {
    const known = d.known === true ? knownAll : d.known;
    const v = E.decide(d.q, d.lang, known);
    check(`decide [${d.lang}${d.known === true ? "" : d.known === null ? " no-known" : " less-known"}] ${d.q}`, v, d.out);
    if (d.block !== undefined) check(`prompt_block ${d.q}`, E.promptBlock(d.out), d.block);
    if (d.classify) check(`classify ${d.q}`, E.classify(d.q), d.classify);
  }
  for (const c of V.cases) {
    check(`split_answer ${JSON.stringify(c.answer).slice(0, 60)}`, E.splitAnswer(c.answer), c.split);
    check(`text_stance ${JSON.stringify(c.answer).slice(0, 60)}`, E.textStance(c.split[1]), c.stance);
    for (const [name, want] of Object.entries(c.cons))
      check(`consistent ${name} ${JSON.stringify(c.answer).slice(0, 60)}`, E.consistent(V.vs[name], c.answer), want);
  }
  for (const [w, s] of Object.entries(V.stance_of)) check(`stance_of ${w}`, E.stanceOf(w), s);
}

console.log(`\n${n - fail}/${n} ตรงกับ Python` + (fail ? ` · ไม่ตรง ${fail}` : " ✅"));
process.exit(fail ? 1 : 0);
