"""ตอบทันทีจากฐานความรู้ในเครื่อง — ไม่เรียก AI · ไม่ใช้โควตา · ใช้ได้แม้ไม่มีเน็ต

แนวเดียวกับ KitchenFlow (tips.js + knowledge.js): คำถามที่ตรงหัวข้อชัด ๆ ตอบเป็นการ์ดสั้นพร้อมที่มา
ส่วนคำถามที่ต้องคิด (ทำไม / เทียบ / แนะนำ / หลายเรื่องในข้อเดียว) ส่งให้ agent ตามเดิม

    answer(text, lang) -> dict | None
        dict = {"kind": "local"|"calc", "id", "title", "lines", "sources", "related"}
        None = ไม่ตอบเอง ให้ agent ตอบ

กติกาเวลาเพิ่มหัวข้อ
- ตัวเลขทุกตัวใน lines ต้องมีอยู่ในหัวข้อที่อ้างใน sources (tests/test_quick.py ตรวจให้)
- match เขียนทั้งไทย อังกฤษ และคำทับศัพท์ · ภาษาไทยไม่มีเว้นวรรค ระวังคำสั้นไปซ้อนในคำอื่น
- ตอบเฉพาะภาษาไทย/อังกฤษ ภาษาอื่นให้ agent แปลจากฐานความรู้เอง
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pairings

LANGS = ("th", "en")

# คำที่บอกว่าเป็นคำถามต้องคิด/อธิบาย → ให้ agent ตอบ (เว้นหัวข้อที่ตั้ง allow_compare)
COMPLEX = re.compile(
    r"ทำไม|เพราะอะไร|อธิบาย|ประวัติ|แนะนำ|ช่วยเลือก|ดีไหม|ดีมั้ย|ดีกว่า|ควรเลือก|ต่างกัน|ต่างจาก|แตกต่าง|เทียบ|เปรียบ"
    r"|ยี่ห้อ|ซื้อ|ราคา|ร้าน|ธุรกิจ|ต้นทุน|สุขภาพ|ลดน้ำหนัก|ท้อง|โรค"
    r"|\bwhy\b|explain|history|recommend|suggest|better|differen|compar|\bvs\.?\b|versus"
    r"|brand|\bbuy\b|price|shop|business|health",
    re.I)
# คำที่บอกว่าเป็นคำถาม (ถ้าไม่มีเลย และข้อความยาว แปลว่าเล่าเรื่อง/สั่งงาน ไม่ใช่ถามข้อมูล)
QUESTION = re.compile(
    r"เท่าไหร่|เท่าไร|กี่|ยังไง|อย่างไร|ไหม|มั้ย|อะไร|ไหน|หรือเปล่า|วิธี|สูตร|อัตราส่วน|\?"
    r"|\bhow\b|\bwhat\b|\bwhich\b|\bwhere\b|\bwhen\b|ratio|recipe|temp",
    re.I)
# v10: คำถามชา/การเสิร์ฟ (tea.md, serving.md) — ตอบทันทีของกาแฟไม่ครอบคลุม → ส่ง agent (RAG) · ยกเว้นมีคำกาแฟด้วย (dirty matcha)
NOT_LOCAL = re.compile(
    r"(?:ใบ|ชง|ดื่ม|น้ำ|ทำ|แช่|ต้ม|กิน|เมนู)ชา|ชา(?:เขียว|ดำ|ไทย|เย็น|ร้อน|มะนาว|นม|แดง|ขาว|อู่หลง|จีน|ญี่ปุ่น|ผง|ชัก|อัสสัม|ซีลอน)|(?<![ก-๙])ชา(?![ก-๙])|(?<![ก-๙])ชา(?=มีคาเฟ|กับ|คือ|ต่าง|ชนิด|ประเภท|แต่ละ)|มัทฉะ|มัจฉะ|มัชฉะ|เซ็นฉะ|เกียวกุโระ|โฮจิฉะ|ลาเต้อาร์ต|ลาเต้ อาร์ต|สตีมนม|นึ่งนม|ฟองนม|ไมโครโฟม"
    r"|\btea\b|matcha|sencha|gyokuro|hojicha|genmaicha|\bchai\b|chasen|usucha|koicha|earl grey|oolong"
    r"|latte art|steam(?:ing|ed)? milk|microfoam|milk foam",
    re.I)
COFFEE_WORD = re.compile(r"กาแฟ|เอสเปรสโซ|เอสเพรสโซ่|คั่ว|เมล็ด|coffee|espresso|roast|\bbean", re.I)
SHORT = 32   # ข้อความสั้นกว่านี้ถือว่าเป็นคำถามได้ แม้ไม่มีคำแสดงคำถาม ("cold brew ratio")



@dataclass
class Topic:
    id: str
    match: str                          # regex (ไม่สนตัวพิมพ์เล็กใหญ่)
    title: dict
    lines: dict
    sources: list                       # [(ไฟล์, ต้นชื่อหัวข้อ)] — ชี้ไปที่ chunk ในฐานความรู้
    related: list = field(default_factory=list)    # id ของหัวข้อที่ชวนถามต่อ
    covers: list = field(default_factory=list)     # หัวข้ออื่นที่หัวข้อนี้ตอบแทนได้เมื่อจับคู่พร้อมกัน
    allow_compare: bool = False         # หัวข้อที่ตั้งใจตอบคำถามเทียบโดยเฉพาะ
    ask: dict = field(default_factory=dict)       # คำถามตัวอย่างของหัวข้อนี้ (ใช้เป็นปุ่มถามต่อ)

    def __post_init__(self):
        self.rx = re.compile(self.match, re.I)


BREW = ["pourover", "espresso", "frenchpress", "moka", "coldbrew", "aeropress", "turkish", "water", "grind", "pressure"]

TOPICS: list[Topic] = [
    # ---------------- จับคู่ระดับคั่วกับเมนู (มาก่อนหัวข้อวิธีชง เพราะมีชื่อวิธีชงอยู่ในคำถาม)
    Topic(
        "roast-pairing",
        r"(คั่ว|roast).*(ลาเต้|ลาเต้|latte|คาปู|cappuccino|มอคค่า|mocha|เมนูนม|ใส่นม|milk|ดริป|drip|v60|pour|"
        r"เอสเปรสโซ|espresso|french ?press|เฟรนช์|moka|โมก้า|cold ?brew|โคลด์|aero|โอเลี้ยง|โบราณ|oliang)"
        r"|(ลาเต้|latte|คาปู|cappuccino|มอคค่า|mocha|เมนูนม|ใส่นม|milk drink|ดริป|drip|v60|pour.?over|"
        r"เอสเปรสโซ|espresso|french ?press|เฟรนช์|moka|โมก้า|cold ?brew|โคลด์|aero|โอเลี้ยง|โบราณ|oliang).*(คั่ว|roast)",
        {"th": "ระดับการคั่วที่เข้ากับแต่ละเมนู", "en": "Which roast suits which drink"},
        {"th": ["ลาเต้ · คาปูชิโน่ · มอคค่า (เมนูนม) → คั่วกลางค่อนเข้มถึงคั่วเข้ม รสเข้มพอจะสู้กับนม",
                "เอสเปรสโซ / Single Origin → คั่วกลางถึงกลางค่อนเข้ม",
                "Pour-over · V60 · Chemex → คั่วอ่อนถึงคั่วกลาง",
                "French Press → คั่วกลางถึงกลางค่อนเข้ม · Moka Pot → คั่วกลางค่อนเข้ม",
                "Cold Brew → คั่วกลางถึงคั่วเข้ม · AeroPress → คั่วอ่อนถึงคั่วกลาง",
                "กาแฟโบราณ / โอเลี้ยง → โรบัสต้าคั่วเข้ม"],
         "en": ["Latte · cappuccino · mocha (milk drinks) → medium-dark to dark, strong enough to stand up to milk",
                "Espresso / single origin → medium to medium-dark",
                "Pour-over · V60 · Chemex → light to medium",
                "French press → medium to medium-dark · Moka pot → medium-dark",
                "Cold brew → medium to dark · AeroPress → light to medium",
                "Thai oliang / traditional iced coffee → dark-roasted Robusta"]},
        [("coffee/roast.md", "ตารางจับคู่"), ("coffee/roast.md", "Medium-Dark Roast")],
        related=["cracks", "degassing", "espresso"],
        covers=BREW + ["roast-levels"],
        ask={"th": "คั่วระดับไหนเหมาะกับลาเต้", "en": "Which roast level works best for a latte?"},
    ),
    Topic(
        "roast-levels",
        r"ระดับการคั่ว|ระดับคั่ว|คั่วอ่อน|คั่วกลาง|คั่วเข้ม|light roast|medium roast|dark roast|roast levels?|"
        r"full city|city roast|french roast|italian roast|cinnamon roast",
        {"th": "ระดับการคั่ว 4 ระดับ", "en": "The four roast levels"},
        {"th": ["คั่วอ่อน (Light) — หยุดหลัง First Crack ไม่นาน ~196–205°C · เปรี้ยวสูงสุด บอดี้เบา เก็บกลิ่นแหล่งปลูกได้มากสุด",
                "คั่วกลาง (Medium / City) — ~210–220°C ก่อน Second Crack · สมดุล คาราเมล ถั่ว",
                "คั่วกลางค่อนเข้ม (Full City) — ~225°C เริ่มได้ยิน Second Crack · ช็อกโกแลตเข้ม เหมาะเมนูนมที่สุด",
                "คั่วเข้ม (French / Italian) — 230°C ขึ้นไป · ขม กลิ่นไหม้เด่น มีน้ำมันเคลือบผิว"],
         "en": ["Light — dropped soon after first crack, ~196–205°C · brightest acidity, light body, most origin character",
                "Medium (City) — ~210–220°C, before second crack · balanced, caramel and nutty",
                "Medium-dark (Full City) — ~225°C, second crack starting · dark chocolate, best for milk drinks",
                "Dark (French / Italian) — 230°C and above · bitter, roasty, oily surface"]},
        [("coffee/roast.md", "Light Roast"), ("coffee/roast.md", "Medium Roast"),
         ("coffee/roast.md", "Medium-Dark Roast"), ("coffee/roast.md", "Dark Roast")],
        related=["roast-pairing", "cracks", "caffeine-roast"],
        ask={"th": "ระดับการคั่วมีกี่ระดับ", "en": "What are the roast levels?"},
    ),
    Topic(
        "cracks",
        r"first ?crack|second ?crack|แตกครั้งแรก|แตกครั้งที่ ?(สอง|2)|เสียงแตก|เฟิร์สแคร็ก|เฟิร์สต์แคร็ก",
        {"th": "First Crack และ Second Crack", "en": "First crack and second crack"},
        {"th": ["First Crack — เมล็ดประมาณ 196–205°C · ไอน้ำและ CO₂ ดันเมล็ดแตก เสียงคล้ายข้าวโพดคั่ว หลังจุดนี้ดื่มได้แล้ว",
                "Second Crack — ประมาณ 224–230°C · เสียงเบาและถี่กว่า เซลลูโลสแตก น้ำมันถูกดันออกมาที่ผิว"],
         "en": ["First crack — bean at about 196–205°C · steam and CO₂ crack the bean, sounds like popcorn; drinkable from here",
                "Second crack — about 224–230°C · quieter and faster, cellulose breaks and oils come to the surface"]},
        [("coffee/roast.md", "First Crack")],
        related=["roast-levels", "roast-pairing"],
        ask={"th": "First Crack กับ Second Crack เกิดที่กี่องศา", "en": "At what temperature do first and second crack happen?"},
    ),
    Topic(
        "degassing",
        r"พักเมล็ด|พักกาแฟ|degas|หลังคั่ว.*(กี่วัน|นาน|เมื่อไหร่)|เก็บเมล็ด|เก็บกาแฟ|เก็บรักษา|เก็บ.*ตู้เย็น|"
        r"เก็บได้(นาน|กี่)|rest(ing)? (the )?beans|after roast|store (coffee|beans)|storage|how long .{0,20}(keep|last)",
        {"th": "พักเมล็ดหลังคั่ว และการเก็บรักษา", "en": "Resting beans after roasting, and storage"},
        {"th": ["ดริป: พักอย่างน้อย 3–7 วัน · เอสเปรสโซ: 7–21 วัน",
                "รสดีที่สุดราว 1–4 สัปดาห์หลังคั่ว",
                "เก็บในถุงวาล์วทางเดียว ที่แห้ง เย็น ไม่โดนแสง",
                "ตู้เย็น/ช่องแข็ง: แหล่งข้อมูลยังเห็นไม่ตรงกัน — ถ้าแช่แข็งให้แบ่งถุงปิดสนิท ไม่เอาเข้าออกบ่อย (ความชื้นควบแน่น)"],
         "en": ["Filter: rest at least 3–7 days · espresso: 7–21 days",
                "Best flavour about 1–4 weeks after roasting",
                "Keep in a one-way-valve bag, somewhere dry, cool and dark",
                "Fridge/freezer: sources disagree — if freezing, split into sealed portions and don't take them in and out (condensation)"]},
        [("coffee/roast.md", "การพักเมล็ด"), ("coffee/storage.md", "เก็บเมล็ดกาแฟคั่ว")],
        related=["grind", "espresso"],
        ask={"th": "คั่วเสร็จแล้วต้องพักเมล็ดกี่วันก่อนชง", "en": "How long should beans rest after roasting?"},
    ),
    Topic(
        "caffeine-roast",
        r"คาเฟอีน.*(คั่ว|เข้ม|อ่อน)|(คั่ว|เข้ม|อ่อน).*คาเฟอีน|caffeine.*roast|roast.*caffeine",
        {"th": "คั่วเข้มคาเฟอีนมากกว่าจริงไหม", "en": "Does dark roast have more caffeine?"},
        {"th": ["ไม่จริง — คาเฟอีนสลายจากการคั่วน้อยมาก",
                "ตวงด้วยน้ำหนักเท่ากัน: คั่วอ่อนมีคาเฟอีนมากกว่าเล็กน้อย (เมล็ดแน่นกว่า)",
                "ตวงด้วยช้อน (ปริมาตร): คั่วเข้มพองกว่า จึงได้คาเฟอีนน้อยกว่า",
                "ในทางปฏิบัติต่างกันน้อยมาก"],
         "en": ["Not really — roasting destroys very little caffeine",
                "Same weight: light roast has slightly more (denser beans)",
                "Same scoop (volume): dark roast is puffier, so a bit less caffeine",
                "In practice the difference is tiny"]},
        [("coffee/roast.md", "ความเข้าใจผิด")],
        related=["caffeine", "roast-levels"],
        covers=["caffeine", "roast-levels"],
        ask={"th": "กาแฟคั่วเข้มมีคาเฟอีนมากกว่าไหม", "en": "Does dark roast have more caffeine?"},
    ),
    Topic(
        "caffeine",
        r"(คาเฟอีน|caffeine).*(โรบัสต้า|โรบัสตา|อาราบิก้า|อราบิก้า|robusta|arabica|สายพันธุ์|พันธุ์|species)"
        r"|(โรบัสต้า|โรบัสตา|อาราบิก้า|อราบิก้า|robusta|arabica).*(คาเฟอีน|caffeine)",
        {"th": "ปริมาณคาเฟอีน อาราบิก้า vs โรบัสต้า", "en": "Caffeine: Arabica vs Robusta"},
        {"th": ["โรบัสต้า ≈ 2.2–2.7%", "อาราบิก้า ≈ 1.2–1.5%", "โรบัสต้ามีคาเฟอีนเกือบสองเท่าของอาราบิก้า"],
         "en": ["Robusta ≈ 2.2–2.7%", "Arabica ≈ 1.2–1.5%", "Robusta has almost twice the caffeine of Arabica"]},
        [("coffee/climate.md", "เงื่อนไขการปลูกโรบัสต้า")],
        related=["caffeine-roast", "species"],
        ask={"th": "โรบัสต้ามีคาเฟอีนเท่าไหร่", "en": "How much caffeine does Robusta have?"},
    ),

    # ---------------- วิธีชง
    Topic(
        "pourover",
        r"v ?60|pour.?over|ดริป|drip|chemex|เคเม็กซ์|filter coffee|กาแฟกรอง|ฮาริโอ|hario",
        {"th": "ดริป / Pour-over (V60)", "en": "Pour-over (V60)"},
        {"th": ["อัตราส่วน 1:15–1:17 เช่น กาแฟ 20 g : น้ำ 300–340 g",
                "บดกลางค่อนละเอียด คล้ายน้ำตาลทราย",
                "น้ำ 92–96°C",
                "Bloom: รินน้ำราว 2 เท่าของน้ำหนักกาแฟ รอ 30–45 วินาที แล้วรินวนต่อเนื่อง",
                "เวลารวม 2:30–3:30 นาที · เหมาะกับคั่วอ่อนถึงคั่วกลาง"],
         "en": ["Ratio 1:15–1:17, e.g. 20 g coffee : 300–340 g water",
                "Medium-fine grind, like granulated sugar",
                "Water 92–96°C",
                "Bloom with about 2× the coffee weight in water, wait 30–45 s, then pour in steady circles",
                "Total time 2:30–3:30 · suits light to medium roasts"]},
        [("coffee/brewing.md", "Pour-over")],
        related=["grind", "troubleshoot", "water"],
        covers=["water", "grind"],
        ask={"th": "ดริป V60 ใช้อัตราส่วนเท่าไหร่", "en": "What ratio for a V60 pour-over?"},
    ),
    Topic(
        "espresso",
        r"espresso|เอสเปรสโซ|เอสเพรสโซ|เอ็กซ์เพรสโซ|ristretto|ริสเตรตโต|lungo|ลุงโก",
        {"th": "เอสเปรสโซ", "en": "Espresso"},
        {"th": ["อัตราส่วน ~1:2 เช่น กาแฟบด 18 g → น้ำกาแฟ 36 g",
                "บดละเอียดมากคล้ายแป้ง · แรงดัน 9 บาร์ · น้ำ 90–94°C",
                "เวลาสกัด 25–30 วินาที",
                "ไหลเร็วไป → บดละเอียดขึ้น · ไหลช้า/หยด → บดหยาบลงหรืออัดเบาลง",
                "Ristretto 1:1–1:1.5 (เข้ม หวานกว่า) · Lungo 1:3 ขึ้นไป (บาง ขมกว่า)",
                "ช็อตเดี่ยว ~7 g (น้ำกาแฟ ~25–30 มล.) · ช็อตคู่ ~14 g · มาตรฐานอิตาลี 9 ± 1 บาร์ 25 ± 5 วินาที"],
         "en": ["Ratio ~1:2, e.g. 18 g ground coffee → 36 g in the cup",
                "Very fine grind, like flour · 9 bar · water 90–94°C",
                "Extraction time 25–30 seconds",
                "Running fast → grind finer · slow or dripping → grind coarser or tamp lighter",
                "Ristretto 1:1–1:1.5 (richer, sweeter) · Lungo 1:3 or longer (thinner, more bitter)",
                "Single shot ~7 g (~25–30 ml out) · double ~14 g · Italian standard 9 ± 1 bar, 25 ± 5 s"]},
        [("coffee/brewing.md", "Espresso"), ("coffee/brewing.md", "ขนาดช็อต")],
        related=["roast-pairing", "troubleshoot", "degassing"],
        covers=["water", "grind", "pressure"],
        ask={"th": "เอสเปรสโซควรใช้อัตราส่วนและเวลาสกัดเท่าไหร่", "en": "What ratio and time for espresso?"},
    ),
    Topic(
        "frenchpress",
        r"french ?press|เฟรนช์ ?เพรส|เฟรนช์ ?เพรสส์|เฟรนเพรส|เฟรนซ์เพรส",
        {"th": "French Press", "en": "French press"},
        {"th": ["อัตราส่วน 1:15 · บดหยาบคล้ายเกล็ดขนมปัง",
                "น้ำ 93–96°C · แช่ 4 นาที แล้วกดก้านลงช้า ๆ",
                "รินออกจากโททันทีหลังกด ไม่งั้นสกัดต่อจนขม",
                "บอดี้หนัก มีน้ำมันกาแฟ · เหมาะกับคั่วกลางถึงกลางค่อนเข้ม"],
         "en": ["Ratio 1:15 · coarse grind, like breadcrumbs",
                "Water 93–96°C · steep 4 minutes, then press slowly",
                "Pour it all out right after pressing or it keeps extracting and turns bitter",
                "Heavy body with coffee oils · suits medium to medium-dark roasts"]},
        [("coffee/brewing.md", "French Press")],
        related=["grind", "pourover"],
        covers=["water", "grind"],
        ask={"th": "French Press ต้องแช่กี่นาที", "en": "How long do I steep a French press?"},
    ),
    Topic(
        "moka",
        r"moka|โมก้า|หม้อต้มกาแฟ",
        {"th": "Moka Pot", "en": "Moka pot"},
        {"th": ["น้ำในหม้อล่างไม่เกินวาล์วนิรภัย · บดกลางค่อนละเอียด (หยาบกว่าเอสเปรสโซ) ไม่ต้องอัด",
                "ไฟอ่อนถึงกลาง · ได้ยินเสียงฟู่ให้ยกลงทันที แล้วแช่ฐานในน้ำเย็นหยุดการสกัด",
                "เคล็ดลับ: เติมน้ำร้อนตั้งแต่แรก ลดเวลาที่กาแฟโดนความร้อน",
                "อัตราส่วนประมาณ 1:10 (น้ำ 200 g ใช้กาแฟราว 20 g) · แรงดันไอน้ำ 1–2 บาร์ · 1 ถ้วย ≈ 50 มล.",
                "รสเข้มคล้ายเอสเปรสโซแต่ไม่มีครีมา · เหมาะกับคั่วกลางค่อนเข้ม"],
         "en": ["Fill the base up to the safety valve · medium-fine grind (coarser than espresso), no tamping",
                "Low to medium heat · take it off as soon as it starts gurgling and cool the base in cold water",
                "Tip: start with hot water so the coffee spends less time on the heat",
                "Ratio about 1:10 (200 g water ≈ 20 g coffee) · steam pressure 1–2 bar · 1 cup ≈ 50 ml",
                "Strong like espresso but without crema · suits medium-dark roasts"]},
        [("coffee/brewing.md", "Moka Pot")],
        related=["espresso", "grind"],
        covers=["water", "grind", "pressure"],
        ask={"th": "Moka Pot ใช้ไฟแรงแค่ไหน", "en": "How do I use a moka pot?"},
    ),
    Topic(
        "coldbrew",
        r"cold ?brew|โคลด์ ?บรู|โคล ?บรู|โคลด์ ?บริว|กาแฟสกัดเย็น",
        {"th": "Cold Brew", "en": "Cold brew"},
        {"th": ["หัวเชื้ออัตราส่วน 1:8–1:10 · บดหยาบมาก",
                "แช่ที่อุณหภูมิห้องหรือในตู้เย็น 12–24 ชั่วโมง แล้วกรองด้วยกระดาษหรือผ้า",
                "หวานนุ่ม กรดต่ำกว่ากาแฟร้อนราว 60–70%",
                "เก็บในตู้เย็นได้ 7–10 วัน · เหมาะกับคั่วกลางถึงคั่วเข้ม",
                "ก่อนดื่มผสมหัวเชื้อ:น้ำ (หรือนม) 2:1 ถึง 1:1 · ไม่อยากเจือจางให้ชงพร้อมดื่ม 1:11"],
         "en": ["Concentrate at 1:8–1:10 · very coarse grind",
                "Steep at room temperature or in the fridge for 12–24 hours, then filter through paper or cloth",
                "Smooth and sweet, about 60–70% less acid than hot coffee",
                "Keeps 7–10 days in the fridge · suits medium to dark roasts",
                "Dilute concentrate:water (or milk) 2:1 to 1:1 before drinking · or brew ready-to-drink at 1:11"]},
        [("coffee/brewing.md", "Cold Brew"), ("coffee/brewing.md", "การเจือจาง")],
        related=["grind", "roast-pairing"],
        covers=["water", "grind", "degassing"],
        ask={"th": "อยากชงโคลด์บรูว์ ใช้อัตราส่วนเท่าไหร่", "en": "What ratio should I use for cold brew?"},
    ),
    Topic(
        "aeropress",
        r"aero ?press|แอโร่ ?เพรส|แอโร ?เพรส|แอร์โร่ ?เพรส",
        {"th": "AeroPress", "en": "AeroPress"},
        {"th": ["อัตราส่วน 1:12–1:15 · บดกลางถึงกลางค่อนละเอียด",
                "น้ำ 80–90°C · แช่ 1–2 นาที แล้วกดลงช้า ๆ ราว 20–30 วินาที",
                "มีวิธีกลับหัว (Inverted) คุมเวลาแช่ได้ดีกว่า · ใช้ได้กับทุกระดับการคั่ว",
                "แรงกดมือต่ำกว่า 1 บาร์ (แต่ละแหล่ง 0.25–0.75) จึงไม่ใช่เอสเปรสโซจริง · สูตรแข่งขัน 14–20 g น้ำ 200–230 มล."],
         "en": ["Ratio 1:12–1:15 · medium to medium-fine grind",
                "Water 80–90°C · steep 1–2 minutes, then press slowly for about 20–30 seconds",
                "The inverted method gives better control of steep time · works with any roast",
                "Hand pressure stays below 1 bar (sources give 0.25–0.75), so it is not true espresso · competition recipes 14–20 g with 200–230 ml"]},
        [("coffee/brewing.md", "AeroPress")],
        related=["pourover", "grind"],
        covers=["water", "grind", "pressure"],
        ask={"th": "AeroPress ใช้น้ำกี่องศา", "en": "What water temperature for AeroPress?"},
    ),
    Topic(
        "turkish",
        r"ตุรกี|turkish|cezve|เซซเว|ibrik|อิบริก",
        {"th": "กาแฟตุรกี (Cezve)", "en": "Turkish coffee (cezve)"},
        {"th": ["บดละเอียดที่สุดเหมือนแป้ง ~75–125 ไมครอน",
                "กาแฟอย่างน้อย 7 g ต่อถ้วย · ถ้วยตุรกีจุราว 90 มล.",
                "เริ่มจากน้ำเย็นใน Cezve ไฟอ่อน อุ่นจนเกือบเดือด พอเริ่มฟูยกออกทันที · นิยมให้ฟูอีก 2 ครั้งเพิ่มฟอง",
                "เสิร์ฟทั้งกากไม่กรอง รอให้ตกตะกอนก่อนดื่ม"],
         "en": ["The finest grind of all, like flour (~75–125 microns)",
                "At least 7 g of coffee per cup · a Turkish cup holds about 90 ml",
                "Start with cold water in the cezve on low heat, take it off as soon as it froths · usually frothed 2 more times",
                "Served unfiltered with the grounds — let them settle before drinking"]},
        [("coffee/brewing.md", "กาแฟตุรกี")],
        related=["grind", "espresso"],
        covers=["water", "grind", "pressure"],
        ask={"th": "กาแฟตุรกีชงยังไง", "en": "How do I make Turkish coffee?"},
    ),
    Topic(
        "pressure",
        r"แรงดัน|กี่บาร์|\bbars?\b|pressure",
        {"th": "แรงดันของแต่ละวิธีชง", "en": "Brewing pressure by method"},
        {"th": ["เอสเปรสโซ 9 บาร์ (มาตรฐานอิตาลี 9 ± 1 บาร์)", "Moka Pot 1–2 บาร์ (แรงดันไอน้ำ)",
                "AeroPress ต่ำกว่า 1 บาร์ (แรงกดมือ)",
                "ดริป · French Press · Cold Brew · กาแฟตุรกี ไม่ใช้แรงดัน (แรงโน้มถ่วง/การแช่)"],
         "en": ["Espresso 9 bar (Italian standard 9 ± 1 bar)", "Moka pot 1–2 bar (steam pressure)",
                "AeroPress below 1 bar (hand pressure)",
                "Pour-over · French press · cold brew · Turkish coffee use no pressure (gravity or immersion)"]},
        [("coffee/brewing.md", "แรงดันของแต่ละ")],
        related=["espresso", "moka"],
        ask={"th": "แต่ละวิธีชงใช้แรงดันกี่บาร์", "en": "How much pressure does each brew method use?"},
    ),
    Topic(
        "water",
        r"อุณหภูมิน้ำ|น้ำ.{0,6}กี่องศา|น้ำร้อน.{0,6}(กี่|เท่าไหร่)|น้ำแร่|น้ำกระด้าง|น้ำกลั่น|ppm|"
        r"water temp|water hardness|what water|which water|distilled",
        {"th": "อุณหภูมิน้ำและคุณภาพน้ำ", "en": "Water temperature and water quality"},
        {"th": ["ทั่วไป 90–96°C", "คั่วอ่อน 93–96°C (ช่วยสกัดให้พอ) · คั่วเข้ม 88–92°C (ไม่ให้ขมเกิน)",
                "ความกระด้างรวม ~50–175 ppm · ค่าด่าง ~40–75 ppm",
                "น้ำกลั่นไม่เหมาะ (ไม่มีแร่ธาตุช่วยดึงรส) · น้ำกระด้างเกินทำให้รสทึบและเกิดตะกรัน"],
         "en": ["Generally 90–96°C", "Light roasts 93–96°C (to extract enough) · dark roasts 88–92°C (to avoid bitterness)",
                "Total hardness ~50–175 ppm · alkalinity ~40–75 ppm",
                "Distilled water is a poor choice (no minerals to pull flavour) · very hard water tastes dull and scales"]},
        [("coffee/brewing.md", "อุณหภูมิน้ำ")],
        related=["pourover", "troubleshoot"],
        ask={"th": "ชงกาแฟใช้น้ำกี่องศา", "en": "What water temperature for coffee?"},
    ),
    Topic(
        "grind",
        r"บดหยาบ|บดละเอียด|ขนาดการบด|ความละเอียด.{0,6}บด|บด.{0,8}(แค่ไหน|ระดับไหน|ขนาดไหน)|เครื่องบด|"
        r"grind size|how fine|how coarse|burr|blade grinder|grinder",
        {"th": "ความละเอียดของการบด", "en": "Grind size"},
        {"th": ["หยาบ → ละเอียด: Cold Brew · French Press · Chemex · V60 · AeroPress · Moka Pot · Espresso · Turkish",
                "เครื่องบดแบบเฟือง (Burr) ได้ผงสม่ำเสมอกว่าแบบใบมีด (Blade) มาก",
                "บดก่อนชงทันทีเสมอ — ผงกาแฟเสียกลิ่นภายใน 15–30 นาที"],
         "en": ["Coarse → fine: cold brew · French press · Chemex · V60 · AeroPress · moka pot · espresso · Turkish",
                "Burr grinders give far more even particles than blade grinders",
                "Always grind right before brewing — ground coffee loses aroma within 15–30 minutes"]},
        [("coffee/brewing.md", "การบด")],
        related=["troubleshoot", "espresso"],
        ask={"th": "ชงแต่ละแบบต้องบดละเอียดแค่ไหน", "en": "What grind size for each brew method?"},
    ),
    Topic(
        "troubleshoot",
        r"เปรี้ยวเกิน|ขมเกิน|ฝาดเกิน|เปรี้ยวแหลม|รสบาง|จืดไป|จืดเกิน|(ชง|ออกมา|แล้ว|กาแฟ)(มัน)?(เปรี้ยว|ขม|ฝาด|จืด)|"
        r"too (sour|bitter|weak|thin)|tastes? (sour|bitter|weak)|under.?extract|over.?extract|แก้.{0,6}(เปรี้ยว|ขม|ฝาด|จืด)",
        {"th": "แก้รสชาติ เปรี้ยว / ขม / จืด", "en": "Fixing sour, bitter or weak coffee"},
        {"th": ["เปรี้ยวแหลมและบาง (สกัดน้อยไป) → บดละเอียดขึ้น · น้ำร้อนขึ้น · หรือเพิ่มเวลา",
                "ขมและฝาด (สกัดมากไป) → บดหยาบขึ้น · ลดอุณหภูมิน้ำ · หรือลดเวลา",
                "จืดและบาง → เพิ่มกาแฟหรือลดน้ำ",
                "รสไม่เหมือนเดิมทุกครั้ง → เช็กความสม่ำเสมอของการบดและการชั่งก่อน",
                "เป้าหมาย: Extraction Yield ~18–22% · TDS ~1.15–1.45% (ดริป)"],
         "en": ["Sour and thin (under-extracted) → grind finer · hotter water · or longer brew",
                "Bitter and astringent (over-extracted) → grind coarser · cooler water · or shorter brew",
                "Weak and thin → more coffee or less water",
                "Different every time → check grind consistency and weighing first",
                "Target: extraction yield ~18–22% · TDS ~1.15–1.45% (filter)"]},
        [("coffee/brewing.md", "การแก้ปัญหา"), ("coffee/brewing.md", "หลักพื้นฐาน")],
        related=["grind", "water"],
        covers=BREW,
        ask={"th": "กาแฟที่ชงออกมาเปรี้ยวเกิน แก้ยังไง", "en": "My coffee tastes too sour, how do I fix it?"},
    ),

    # ---------------- สายพันธุ์
    Topic(
        "species",
        r"(อาราบิก้า|อราบิก้า|arabica).*(โรบัสต้า|โรบัสตา|robusta)|(โรบัสต้า|โรบัสตา|robusta).*(อาราบิก้า|อราบิก้า|arabica)",
        {"th": "อาราบิก้า vs โรบัสต้า", "en": "Arabica vs Robusta"},
        {"th": ["สัดส่วนผลผลิตโลก: อาราบิก้า ~60–70% · โรบัสต้า ~30–40%",
                "ความสูงที่ปลูก: อาราบิก้า 800–2,200 ม. · โรบัสต้า ระดับน้ำทะเลถึง ~800 ม.",
                "อุณหภูมิ: อาราบิก้า 15–24°C · โรบัสต้า 22–30°C (ทนร้อนและทนโรคกว่า)",
                "คาเฟอีน: อาราบิก้า ~1.2–1.5% · โรบัสต้า ~2.2–2.7%",
                "รส: อาราบิก้าเปรี้ยวสดใส ซับซ้อน · โรบัสต้าขมหนักแน่น ให้ครีมาหนา นิยมผสมในเอสเปรสโซ"],
         "en": ["World output: Arabica ~60–70% · Robusta ~30–40%",
                "Altitude: Arabica 800–2,200 m · Robusta sea level to ~800 m",
                "Temperature: Arabica 15–24°C · Robusta 22–30°C (hardier, more disease-resistant)",
                "Caffeine: Arabica ~1.2–1.5% · Robusta ~2.2–2.7%",
                "Taste: Arabica bright and complex · Robusta bitter and heavy with thick crema, used in espresso blends"]},
        [("coffee/varieties.md", "สปีชีส์หลัก"), ("coffee/climate.md", "เงื่อนไขการปลูกอาราบิก้า"),
         ("coffee/climate.md", "เงื่อนไขการปลูกโรบัสต้า")],
        related=["caffeine", "thailand"],
        covers=["caffeine", "arabica-grow", "robusta-grow"],
        allow_compare=True,
        ask={"th": "โรบัสต้ากับอาราบิก้าต่างกันยังไง", "en": "How is Robusta different from Arabica?"},
    ),
    Topic(
        "arabica-grow",
        r"(อาราบิก้า|อราบิก้า|arabica).*(ปลูก|ความสูง|อุณหภูมิ|ฝน|ดิน|grow|altitude|elevation|climate|rain)"
        r"|(ปลูก|ความสูง|grow|altitude).*(อาราบิก้า|อราบิก้า|arabica)",
        {"th": "เงื่อนไขการปลูกอาราบิก้า", "en": "Growing conditions for Arabica"},
        {"th": ["ความสูง 800–2,200 เมตร · อุณหภูมิเฉลี่ย 15–24°C · ฝน 1,200–2,200 มม./ปี",
                "ดินภูเขาไฟระบายน้ำดี pH ~6.0–6.5 · ต้องการฤดูแล้งสั้น ๆ กระตุ้นการออกดอก",
                "อ่อนแอต่อราสนิม และทนอุณหภูมิเกิน 30°C ไม่ได้ — โดนภาวะโลกร้อนหนักที่สุด"],
         "en": ["Altitude 800–2,200 m · average 15–24°C · rainfall 1,200–2,200 mm a year",
                "Well-drained volcanic soil, pH ~6.0–6.5 · a short dry season to trigger flowering",
                "Vulnerable to leaf rust and cannot take temperatures above 30°C — hit hardest by climate change"]},
        [("coffee/climate.md", "เงื่อนไขการปลูกอาราบิก้า")],
        related=["species", "altitude"],
        ask={"th": "อาราบิก้าปลูกที่ความสูงเท่าไหร่", "en": "At what altitude does Arabica grow?"},
    ),
    Topic(
        "robusta-grow",
        r"(โรบัสต้า|โรบัสตา|robusta).*(ปลูก|ความสูง|อุณหภูมิ|ฝน|grow|altitude|elevation|climate|rain)"
        r"|(ปลูก|ความสูง|grow|altitude).*(โรบัสต้า|โรบัสตา|robusta)",
        {"th": "เงื่อนไขการปลูกโรบัสต้า", "en": "Growing conditions for Robusta"},
        {"th": ["ระดับน้ำทะเลถึงราว 800 เมตร · อุณหภูมิ 22–30°C · ฝน 2,000–3,000 มม./ปี",
                "ทนร้อนและทนโรคกว่าอาราบิก้ามาก ผลผลิตต่อไร่สูงกว่า",
                "คาเฟอีน ~2.2–2.7% (อาราบิก้า ~1.2–1.5%) · ขม หนักแน่น ครีมาหนา"],
         "en": ["Sea level to about 800 m · 22–30°C · rainfall 2,000–3,000 mm a year",
                "Far hardier and more disease-resistant than Arabica, higher yield per area",
                "Caffeine ~2.2–2.7% (Arabica ~1.2–1.5%) · bitter, heavy, thick crema"]},
        [("coffee/climate.md", "เงื่อนไขการปลูกโรบัสต้า")],
        related=["species", "vietnam"],
        covers=["caffeine"],
        ask={"th": "โรบัสต้าปลูกที่ความสูงเท่าไหร่", "en": "Where does Robusta grow?"},
    ),
    Topic(
        "geisha",
        r"เกอิชา|เกชา|geisha|gesha",
        {"th": "Geisha (เกอิชา)", "en": "Geisha (Gesha)"},
        {"th": ["ต้นกำเนิดป่า Gesha เอธิโอเปีย · โด่งดังจากปานามาตั้งแต่ปี 2004",
                "ต้องปลูกสูง 1,400–1,800 เมตรขึ้นไป",
                "กลิ่นดอกมะลิ เบอร์กาม็อต ชาดำ ผลไม้เมืองร้อน · ราคาสูงที่สุดในตลาด",
                "ควรคั่วอ่อนเสมอ ไม่ให้กลิ่นดอกไม้หาย · ชงแบบดริป"],
         "en": ["Originally from the Gesha forest in Ethiopia · famous from Panama since 2004",
                "Needs high altitude: 1,400–1,800 m and above",
                "Jasmine, bergamot, black tea and tropical fruit · the most expensive coffee on the market",
                "Always roast light to keep the florals · brew as pour-over"]},
        [("coffee/varieties.md", "Geisha"), ("coffee/origins.md", "ปานามา")],
        related=["panama", "roast-levels", "pourover"],
        covers=["panama", "roast-pairing", "roast-levels", "pourover"],
        ask={"th": "เกอิชาจากปานามาปลูกที่ความสูงเท่าไหร่", "en": "At what altitude is Panama Geisha grown?"},
    ),

    # ---------------- กระบวนการแปรรูป
    Topic(
        "process-compare",
        r"(washed|ล้าง|wet process).*(natural|ตากแห้ง|dry process|honey process|ฮันนี่)|"
        r"(natural|ตากแห้ง|dry process|honey process|ฮันนี่).*(washed|ล้าง|wet process)|"
        r"(natural|dry process).*(honey process|ฮันนี่)|(honey process|ฮันนี่).*(natural|dry process)",
        {"th": "กระบวนการแปรรูปเทียบกัน", "en": "Processing methods compared"},
        {"th": ["Washed — ลอกเปลือกและเนื้อออกก่อน หมักในน้ำ 12–48 ชม. · สะอาด เปรี้ยวสดใส แสดงแหล่งปลูกชัดสุด",
                "Honey — คงเมือกไว้บางส่วนแล้วตาก (White → Black ยิ่งเหลือเมือกมากยิ่งหวาน บอดี้หนัก)",
                "Natural — ตากทั้งผล 2–4 สัปดาห์ · หวานจัด บอดี้หนัก กลิ่นผลไม้สุก/เบอร์รี่ แต่คุมยาก",
                "เรียงจากเปรี้ยว-เบา → หวาน-หนัก: Washed · White/Yellow/Red/Black Honey · Natural · Anaerobic"],
         "en": ["Washed — skin and pulp removed first, fermented in water 12–48 h · clean, bright, shows origin best",
                "Honey — some mucilage left on while drying (White → Black: more mucilage, sweeter, heavier)",
                "Natural — whole cherry dried 2–4 weeks · very sweet, heavy, ripe fruit/berry, but hard to control",
                "Brighter-lighter → sweeter-heavier: Washed · White/Yellow/Red/Black Honey · Natural · Anaerobic"]},
        [("coffee/processing.md", "Washed"), ("coffee/processing.md", "Honey"),
         ("coffee/processing.md", "Natural"), ("coffee/processing.md", "สรุปผล")],
        related=["wethulled", "anaerobic"],
        covers=["washed", "natural", "honey"],
        allow_compare=True,
        ask={"th": "Natural process ต่างจาก Washed ยังไง", "en": "How is natural process different from washed?"},
    ),
    Topic(
        "washed", r"washed|wet process|แบบล้าง|กาแฟล้าง|โปรเซสล้าง",
        {"th": "Washed Process", "en": "Washed process"},
        {"th": ["ลอกเปลือกและเนื้อผลออกก่อน หมักในถังน้ำ 12–48 ชั่วโมงให้เมือกหลุด แล้วล้างและตาก",
                "รสสะอาด โปร่ง เปรี้ยวสดใส แสดงสายพันธุ์และแหล่งปลูกชัดที่สุด",
                "ใช้น้ำมาก · นิยมในเคนยา โคลอมเบีย · เหมาะคั่วอ่อนและชงดริป"],
         "en": ["Skin and pulp removed first, fermented in water tanks for 12–48 hours, then washed and dried",
                "Clean, bright acidity, shows variety and origin most clearly",
                "Uses a lot of water · common in Kenya and Colombia · suits light roasts and pour-over"]},
        [("coffee/processing.md", "Washed")], related=["process-compare", "natural"],
        ask={"th": "Washed process คืออะไร", "en": "What is washed process?"},
    ),
    Topic(
        "natural", r"natural process|natural processed|dry process|แบบแห้ง|ตากทั้งผล|โปรเซสแห้ง|เนเชอรัล",
        {"th": "Natural Process", "en": "Natural process"},
        {"th": ["ตากผลกาแฟทั้งลูก 2–4 สัปดาห์โดยไม่ลอกเปลือก แล้วค่อยสีเปลือกแห้งออก",
                "น้ำตาลจากเนื้อผลซึมเข้าเมล็ด → หวานจัด บอดี้หนัก กลิ่นผลไม้สุก/เบอร์รี่หมัก",
                "ควบคุมยาก เสี่ยงรสหมักเกินหรือขึ้นรา · นิยมในบราซิลและเอธิโอเปีย"],
         "en": ["Whole cherries dried for 2–4 weeks with the skin on, then hulled",
                "Sugars from the fruit soak in → very sweet, heavy body, ripe or fermented berry notes",
                "Hard to control, risk of over-ferment or mould · common in Brazil and Ethiopia"]},
        [("coffee/processing.md", "Natural")], related=["process-compare", "honey"],
        ask={"th": "Natural process คืออะไร", "en": "What is natural process?"},
    ),
    Topic(
        "honey", r"honey process|honey processed|(white|yellow|red|black) honey|ฮันนี่|ฮันนี|pulped natural",
        {"th": "Honey Process", "en": "Honey process"},
        {"th": ["ลอกเปลือกออกแต่คงเมือกไว้บางส่วนแล้วนำไปตาก — ทางสายกลางระหว่าง Washed กับ Natural",
                "White → Yellow → Red → Black Honey: เมือกเหลือมากขึ้นและตากในร่มนานขึ้น",
                "ยิ่งเหลือเมือกมาก ยิ่งหวาน บอดี้หนัก แต่เปรี้ยวน้อยลง · นิยมในคอสตาริกาและเอลซัลวาดอร์"],
         "en": ["Skin removed but some mucilage kept on while drying — between washed and natural",
                "White → Yellow → Red → Black honey: more mucilage left and longer drying in shade",
                "More mucilage = sweeter and heavier, less acidity · common in Costa Rica and El Salvador"]},
        [("coffee/processing.md", "Honey")], related=["process-compare"],
        ask={"th": "Honey process คืออะไร", "en": "What is honey process?"},
    ),
    Topic(
        "wethulled", r"wet.?hull|giling basah|กิลิง",
        {"th": "Wet-hulled (Giling Basah)", "en": "Wet-hulled (Giling Basah)"},
        {"th": ["วิธีเฉพาะของอินโดนีเซีย — สีกะลาออกตอนเมล็ดยังชื้น ~30–35% แล้วตากต่อ",
                "เมล็ดสีเขียวอมน้ำเงินเข้ม · กลิ่นดิน ไม้ สมุนไพร ยาสูบ · บอดี้หนักมาก เปรี้ยวต่ำมาก",
                "เป็นที่มาของบุคลิกกาแฟสุมาตรา"],
         "en": ["Indonesia's own method — hulled while the bean is still ~30–35% moisture, then dried",
                "Dark blue-green beans · earthy, woody, herbal, tobacco · very heavy body, very low acidity",
                "This is where Sumatra coffee gets its character"]},
        [("coffee/processing.md", "Wet-hulled")], related=["indonesia"],
        ask={"th": "Wet-hulled คืออะไร", "en": "What is wet-hulled?"},
    ),
    Topic(
        "anaerobic", r"anaerobic|แอนแอโรบิก|ไร้ออกซิเจน|carbonic|คาร์บอนิก",
        {"th": "Anaerobic / Carbonic Maceration", "en": "Anaerobic / carbonic maceration"},
        {"th": ["Anaerobic — หมักในถังปิดไล่ออกซิเจน 24–120 ชั่วโมง · รสจัด เปรี้ยวคล้ายไวน์ อบเชย ผลไม้เขตร้อน",
                "Carbonic Maceration — อัด CO₂ แทนออกซิเจน หมักทั้งผล (ยืมจากการทำไวน์) · หวานจัดและซับซ้อน",
                "เทรนด์กาแฟพิเศษยุคใหม่ · คุมยาก ต้นทุนสูง มักพบในกาแฟประกวด"],
         "en": ["Anaerobic — fermented in sealed, oxygen-free tanks for 24–120 hours · intense, winey, cinnamon, tropical fruit",
                "Carbonic maceration — whole cherries under CO₂ (borrowed from winemaking) · very sweet and complex",
                "A modern specialty trend · hard to control, costly, common in competition coffees"]},
        [("coffee/processing.md", "Anaerobic"), ("coffee/processing.md", "Carbonic")], related=["process-compare"],
        ask={"th": "Anaerobic คืออะไร", "en": "What is anaerobic fermentation?"},
    ),

    # ---------------- ความสูง / เขตปลูก
    Topic(
        "grades", r"\bshb\b|\bshg\b|strictly hard|strictly high|เกรด.{0,10}(ความสูง|กาแฟ)|\baa\b.*\bab\b|peaberry|พีเบอร์รี่",
        {"th": "เกรดกาแฟตามความสูง", "en": "Altitude grades"},
        {"th": ["SHB / SHG — ปลูกสูงกว่า 1,200 ม. (เกรดสูงสุด)", "HB / HG — 1,000–1,200 ม.", "MHB / MG — 800–1,000 ม.",
                "เคนยาและบางประเทศในแอฟริกาแบ่งตามขนาดเมล็ดแทน: AA, AB, PB (Peaberry)"],
         "en": ["SHB / SHG — grown above 1,200 m (top grade)", "HB / HG — 1,000–1,200 m", "MHB / MG — 800–1,000 m",
                "Kenya and some African countries grade by bean size instead: AA, AB, PB (peaberry)"]},
        [("coffee/climate.md", "ระบบเกรด")], related=["altitude", "kenya"],
        ask={"th": "SHB คือเกรดอะไร", "en": "What does SHB mean?"},
    ),
    Topic(
        "altitude", r"ความสูง.{0,12}(รสชาติ|สำคัญ|ผล)|ปลูก(ยิ่ง)?สูง.{0,10}(ดี|อร่อย|รส)|hard bean|altitude.{0,20}(taste|flavou?r|matter)",
        {"th": "ทำไมความสูงสำคัญต่อรสชาติ", "en": "Why altitude matters for flavour"},
        {"th": ["ยิ่งสูง อุณหภูมิยิ่งต่ำ ผลสุกช้าลง เมล็ดสะสมน้ำตาลและสารให้กลิ่นได้มากขึ้น",
                "เมล็ดแน่นกว่า (Hard Bean) · เปรี้ยวสดใสและซับซ้อนกว่า",
                "ที่ต่ำ: รสนุ่ม บอดี้หนัก เปรี้ยวน้อย"],
         "en": ["Higher = cooler, cherries ripen slower and build more sugars and aroma compounds",
                "Denser beans (hard bean) · brighter acidity and more complexity",
                "Low-grown: softer, heavier body, less acidity"]},
        [("coffee/climate.md", "ทำไมความสูง")], related=["grades", "species"],
        ask={"th": "ความสูงที่ปลูกมีผลกับรสชาติยังไง", "en": "How does altitude affect flavour?"},
    ),
    Topic(
        "belt", r"coffee belt|bean belt|เขตปลูกกาแฟ|ปลูกกาแฟได้ที่ไหน|where (is|does) coffee grow",
        {"th": "Coffee Belt เขตปลูกกาแฟของโลก", "en": "The Coffee Belt"},
        {"th": ["ระหว่างทรอปิกออฟแคนเซอร์กับแคปริคอร์น ≈ ละติจูด 23.5° เหนือ ถึง 23.5° ใต้",
                "ครอบคลุมอเมริกากลาง อเมริกาใต้ แอฟริกาตะวันออก และเอเชียตะวันออกเฉียงใต้",
                "ปัจจัยคุณภาพ: อุณหภูมิ ฝน ความสูง ดิน และร่มเงา"],
         "en": ["Between the Tropics of Cancer and Capricorn ≈ 23.5° N to 23.5° S",
                "Covers Central and South America, East Africa and Southeast Asia",
                "Quality factors: temperature, rainfall, altitude, soil and shade"]},
        [("coffee/climate.md", "Coffee Belt")], related=["altitude", "species"],
        ask={"th": "Coffee Belt คืออะไร", "en": "What is the Coffee Belt?"},
    ),
]

# ---------------- แหล่งปลูก (โครงเดียวกันทุกประเทศ: ความสูง · แหล่ง/พันธุ์ · รส · ชงยังไง)
_ORIGINS = [
    ("thailand", r"กาแฟไทย|ประเทศไทย|ในไทย|ของไทย|ดอยช้าง|ดอยตุง|thai coffee|thailand",
     ("กาแฟไทย", "Thai coffee"), "ประเทศไทย",
     ["ภาคเหนือปลูกอาราบิก้าที่ 1,000–1,600 ม. · ดอยช้าง ดอยตุง ดอยแม่สลอง (เชียงราย) · ดอยอินทนนท์ ดอยสะเก็ด (เชียงใหม่)",
      "พันธุ์หลัก Catimor, Caturra, Typica และ Geisha บางแปลง",
      "รสถั่ว ช็อกโกแลต คาราเมล ผลไม้สุก",
      "ภาคใต้ (ชุมพร ระนอง) ปลูกโรบัสต้าในที่ต่ำ · หลายแปลงมาจากโครงการหลวงที่ปลูกแทนฝิ่น"],
     ["North: Arabica at 1,000–1,600 m · Doi Chang, Doi Tung, Doi Mae Salong (Chiang Rai) · Doi Inthanon, Doi Saket (Chiang Mai)",
      "Main varieties Catimor, Caturra, Typica, and Geisha on some farms",
      "Nutty, chocolate, caramel, ripe fruit",
      "South (Chumphon, Ranong): lowland Robusta · many farms began as Royal Project opium-replacement crops"]),
    ("ethiopia", r"เอธิโอเปีย|เอธิโอเปีย|ethiopia|yirgacheffe|เยอกาเชฟ|sidamo|ซิดาโม|guji|กูจิ",
     ("เอธิโอเปีย", "Ethiopia"), "เอธิโอเปีย",
     ["แหล่งกำเนิดอาราบิก้า · ปลูกที่ 1,500–2,200 ม.",
      "พันธุ์พื้นเมือง Heirloom · แหล่งดัง Yirgacheffe, Sidamo, Guji, Limu, Harrar",
      "ดอกไม้ มะลิ ชาดำ มะนาว เบอร์กาม็อต เบอร์รี่ · เปรี้ยวสดใส บอดี้เบา",
      "เหมาะคั่วอ่อน ชงดริป"],
     ["Birthplace of Arabica · grown at 1,500–2,200 m",
      "Heirloom landraces · famous regions Yirgacheffe, Sidamo, Guji, Limu, Harrar",
      "Floral, jasmine, black tea, lemon, bergamot, berries · bright acidity, light body",
      "Best light-roasted, as pour-over"]),
    ("kenya", r"เคนยา|kenya",
     ("เคนยา", "Kenya"), "เคนยา",
     ["ปลูกที่ 1,400–2,100 ม. บนดินภูเขาไฟสีแดงรอบภูเขาเคนยา",
      "พันธุ์ SL28, SL34, Ruiru 11, Batian · Washed หมักสองครั้ง",
      "ลูกเกดดำ (Blackcurrant) มะเขือเทศ ผลไม้เปรี้ยวจัด · เปรี้ยวสูงที่สุดแห่งหนึ่งของโลก",
      "แบ่งเกรดตามขนาดเมล็ด AA, AB, PB"],
     ["Grown at 1,400–2,100 m on red volcanic soil around Mount Kenya",
      "SL28, SL34, Ruiru 11, Batian · washed with double fermentation",
      "Blackcurrant, tomato, sharp fruit · among the most acidic coffees in the world",
      "Graded by bean size: AA, AB, PB"]),
    ("colombia", r"โคลอมเบีย|colombia",
     ("โคลอมเบีย", "Colombia"), "โคลอมเบีย",
     ["ปลูกที่ 1,200–2,000 ม. บนเทือกเขาแอนดีส · เก็บเกี่ยวสองฤดูต่อปี",
      "พันธุ์ Castillo, Caturra, Colombia, Typica, Bourbon",
      "สมดุล คาราเมล ถั่ว ช็อกโกแลตนม ผลไม้เปรี้ยวอ่อน · เข้าถึงง่าย",
      "เหมาะทั้งดริปและเอสเปรสโซ"],
     ["Grown at 1,200–2,000 m in the Andes · two harvests a year",
      "Castillo, Caturra, Colombia, Typica, Bourbon",
      "Balanced: caramel, nuts, milk chocolate, gentle fruit · very approachable",
      "Works for both pour-over and espresso"]),
    ("brazil", r"บราซิล|brazil|cerrado|minas",
     ("บราซิล", "Brazil"), "บราซิล",
     ["ผู้ผลิตรายใหญ่ที่สุดของโลก · ปลูกต่ำเพียง 800–1,350 ม.",
      "Minas Gerais, Sul de Minas, Cerrado, Mogiana · พันธุ์ Mundo Novo, Bourbon, Catuai, Icatu",
      "ส่วนใหญ่ Natural / Pulped Natural · ช็อกโกแลต ถั่ว คาราเมล บอดี้หนัก เปรี้ยวต่ำ",
      "ฐานหลักของเบลนด์เอสเปรสโซทั่วโลก"],
     ["World's largest producer · grown low at 800–1,350 m",
      "Minas Gerais, Sul de Minas, Cerrado, Mogiana · Mundo Novo, Bourbon, Catuai, Icatu",
      "Mostly natural / pulped natural · chocolate, nuts, caramel, heavy body, low acidity",
      "The base of espresso blends worldwide"]),
    ("guatemala", r"กัวเตมาลา|guatemala|antigua|huehuetenango",
     ("กัวเตมาลา", "Guatemala"), "กัวเตมาลา",
     ["ปลูกที่ 1,300–2,000 ม. บนดินภูเขาไฟ · Antigua, Huehuetenango, Atitlán, Cobán",
      "พันธุ์ Bourbon, Caturra, Catuai, Typica",
      "ช็อกโกแลต เครื่องเทศ ควันอ่อน ๆ ผลไม้แห้ง · บอดี้แน่น เปรี้ยวปานกลางถึงสูง"],
     ["Grown at 1,300–2,000 m on volcanic soil · Antigua, Huehuetenango, Atitlán, Cobán",
      "Bourbon, Caturra, Catuai, Typica",
      "Chocolate, spice, light smoke, dried fruit · firm body, medium to high acidity"]),
    ("panama", r"ปานามา|panama|boquete|โบเกเต",
     ("ปานามา", "Panama"), "ปานามา",
     ["ดังที่สุดจาก Geisha ในเขต Boquete และ Volcán · ความสูง 1,400–1,800 ม. บนไหล่ภูเขาไฟ Barú",
      "ทำราคาประมูลสูงที่สุดในโลกหลายปีติดต่อกัน",
      "ดอกมะลิ เบอร์กาม็อต ชาดำ ผลไม้เมืองร้อน · คั่วอ่อน ชงดริป"],
     ["Famous for Geisha from Boquete and Volcán · 1,400–1,800 m on the slopes of Volcán Barú",
      "Record auction prices for several years running",
      "Jasmine, bergamot, black tea, tropical fruit · roast light, brew as pour-over"]),
    ("indonesia", r"อินโดนีเซีย|indonesia|สุมาตรา|sumatra|mandheling|แมนดีลิง|gayo|ชวา|java|สุลาเวสี|sulawesi",
     ("อินโดนีเซีย (สุมาตรา)", "Indonesia (Sumatra)"), "อินโดนีเซีย",
     ["สุมาตรา (Mandheling, Gayo) ชวา สุลาเวสี บาหลี · ปลูกที่ 900–1,500 ม.",
      "ใช้ Giling Basah (Wet-hulled) เป็นเอกลักษณ์",
      "กลิ่นดิน ไม้ สมุนไพร ยาสูบ · บอดี้หนักมาก เปรี้ยวต่ำมาก — เหมาะกับคนไม่ชอบเปรี้ยว"],
     ["Sumatra (Mandheling, Gayo), Java, Sulawesi, Bali · grown at 900–1,500 m",
      "Signature Giling Basah (wet-hulled) processing",
      "Earthy, woody, herbal, tobacco · very heavy body, very low acidity — good if you dislike sour coffee"]),
    ("vietnam", r"เวียดนาม|vietnam|dak lak|ดักลัก",
     ("เวียดนาม", "Vietnam"), "เวียดนาม",
     ["ผู้ผลิตโรบัสต้าอันดับ 1 ของโลก และผู้ผลิตรวมอันดับ 2 รองจากบราซิล",
      "ปลูกที่ 500–1,000 ม. ในที่ราบสูงตอนกลาง โดยเฉพาะ Dak Lak",
      "หนักแน่น ขม กลิ่นถั่วและไม้ · นิยมหยดแบบเวียดนามผสมนมข้นหวาน"],
     ["World's #1 Robusta producer and #2 overall after Brazil",
      "Grown at 500–1,000 m in the Central Highlands, especially Dak Lak",
      "Strong, bitter, nutty and woody · classic Vietnamese drip with condensed milk"]),
]
for _id, _rx, (_th, _en), _head, _lth, _len in _ORIGINS:
    TOPICS.append(Topic(
        _id, _rx, {"th": _th, "en": _en}, {"th": _lth, "en": _len}, [("coffee/origins.md", _head)],
        related=["altitude", "process-compare"],
        covers=["belt"],                                # "Where is coffee grown in Thailand?" = เรื่องประเทศ ไม่ใช่ Coffee Belt
        ask={"th": f"กาแฟ{_th.split(' ')[0]}มีรสชาติแบบไหน", "en": f"What does {_en.split(' ')[0]} coffee taste like?"},
    ))

# ---------------- สายพันธุ์รายตัว
_VARIETIES = [
    ("typica", r"typica|ทิปปิก้า|ทิปิก้า", "Typica",
     ["สายพันธุ์ต้นแบบของอาราบิก้า กระจายจากเยเมนไปทั่วโลก", "รสสะอาด หวาน ซับซ้อน แต่ผลผลิตต่ำ อ่อนแอต่อราสนิม",
      "ปลูกได้ดีที่ 1,200 ม. ขึ้นไป"],
     ["The original Arabica, spread from Yemen around the world", "Clean, sweet and complex, but low-yielding and rust-prone",
      "Does well from 1,200 m up"]),
    ("bourbon", r"bourbon|เบอร์บอน", "Bourbon",
     ["กลายพันธุ์จาก Typica บนเกาะ Bourbon (เรอูนียง) · ผลผลิตมากกว่า Typica ~20–30%",
      "หวานกว่า ซับซ้อนสูง · มี Red, Yellow, Orange Bourbon", "ปลูกได้ดีที่ 1,100–2,000 ม. · ยังอ่อนแอต่อราสนิม"],
     ["Mutation of Typica on Bourbon island (Réunion) · ~20–30% higher yield than Typica",
      "Sweeter and very complex · Red, Yellow and Orange Bourbon", "Does well at 1,100–2,000 m · still rust-prone"]),
    ("caturra", r"caturra|คาทูร์รา|คาทูรา", "Caturra",
     ["กลายพันธุ์แคระของ Bourbon พบในบราซิล · ต้นเตี้ย ปลูกถี่ได้ ผลผลิตสูง",
      "รสใกล้ Bourbon แต่เปรี้ยวกว่าเล็กน้อย บอดี้เบากว่า", "ปลูกได้ดีที่ 1,000–1,800 ม. · นิยมในโคลอมเบียและอเมริกากลาง"],
     ["Dwarf mutation of Bourbon found in Brazil · short trees, dense planting, high yield",
      "Close to Bourbon but slightly brighter and lighter-bodied", "Does well at 1,000–1,800 m · popular in Colombia and Central America"]),
    ("sl28", r"\bsl ?28\b|\bsl ?34\b|เอสแอล", "SL28 / SL34",
     ["พัฒนาโดย Scott Agricultural Laboratories ในเคนยา ทศวรรษ 1930",
      "SL28 (เชื้อสาย Bourbon) ทนแล้ง ให้รสลูกเกดดำ · SL34 (เชื้อสาย Typica) ทนฝนกว่า",
      "คุณภาพถ้วยสูงมากแต่ไม่ทนราสนิม · ปลูกที่ 1,400–2,000 ม."],
     ["Developed by Scott Agricultural Laboratories in Kenya in the 1930s",
      "SL28 (Bourbon line) is drought-tolerant with the blackcurrant note · SL34 (Typica line) copes better with rain",
      "Excellent cup quality but rust-prone · grown at 1,400–2,000 m"]),
    ("pacamara", r"pacamara|ปาคามารา", "Pacamara",
     ["ลูกผสม Pacas × Maragogipe พัฒนาในเอลซัลวาดอร์", "เมล็ดใหญ่มาก รสซับซ้อน ผลไม้ ช็อกโกแลต สมุนไพร",
      "ปลูกได้ดีที่ 1,200 ม. ขึ้นไป"],
     ["Pacas × Maragogipe cross from El Salvador", "Very large beans; complex fruit, chocolate and herbal notes",
      "Does well from 1,200 m up"]),
    ("catimor", r"catimor|คาติมอร์|sarchimor|ซาร์คิมอร์", "Catimor / Sarchimor",
     ["ลูกผสมอาราบิก้ากับ Timor Hybrid (มีเชื้อโรบัสต้า) · ทนราสนิมดีมาก ผลผลิตสูง",
      "คุณภาพถ้วยมักต่ำกว่าพันธุ์ดั้งเดิม แต่ถ้าปลูกสูงกว่า 1,200 ม. และดูแลดีก็ให้คุณภาพดีได้",
      "เป็นพันธุ์ที่ปลูกมากที่สุดในประเทศไทย"],
     ["Arabica × Timor Hybrid (with Robusta genes) · very rust-resistant, high-yielding",
      "Cup quality often below heirloom varieties, but good above 1,200 m with care",
      "The most planted variety in Thailand"]),
]
for _id, _rx, _name, _lth, _len in _VARIETIES:
    TOPICS.append(Topic(
        _id, _rx, {"th": _name, "en": _name}, {"th": _lth, "en": _len}, [("coffee/varieties.md", _name.split(" ")[0])],
        related=["species", "geisha"],
        ask={"th": f"{_name} เป็นพันธุ์แบบไหน", "en": f"What is {_name}?"},
    ))

BY_ID = {t.id: t for t in TOPICS}


# ---------------- ผูกหัวข้อเข้ากับ chunk จริงในฐานความรู้
def resolve_sources(chunks) -> list[str]:
    """แปลง (ไฟล์, ต้นชื่อหัวข้อ) เป็น label ของ chunk จริง · คืนรายการที่หาไม่เจอ (ให้เทสต์ฟ้อง)"""
    missing = []
    for t in TOPICS:
        t.labels, t.texts = [], []
        for src, head in t.sources:
            hit = next((c for c in chunks if c.source == src and c.title.startswith(head)), None)
            if hit is None:
                missing.append(f"{t.id}: {src} § {head}")
                continue
            t.labels.append(hit.label)
            t.texts.append(hit.text)
    return missing


# ---------------- เครื่องคิดสูตรชง ("กาแฟ 20 กรัม ดริป ใช้น้ำเท่าไหร่", "เอสเปรสโซ ได้น้ำกาแฟ 36 กรัม")
#
# สมการทั้งหมด (ตัวเลขทุกตัวมาจาก data/coffee/brewing.md — tests ตรวจว่าตรงกับไฟล์)
#   ชงแบบแช่/ริน (ดริป, French Press, AeroPress, Cold Brew)
#       น้ำ  W = C × R          กาแฟ C = W ÷ R          R = ช่วงอัตราส่วนของวิธีนั้น เช่น ดริป 15–17
#       Bloom (ดริป) B = 2 × C  ("รินน้ำประมาณสองเท่าของน้ำหนักกาแฟ")
#   เอสเปรสโซ (นับ "น้ำกาแฟที่ได้ในถ้วย" ไม่ใช่น้ำที่ใส่)
#       น้ำกาแฟ Y = C × R       กาแฟ C = Y ÷ R          R = 2 (ปกติ) · 1–1.5 (Ristretto) · ≥ 3 (Lungo)
#       เวลา 25–30 วินาที · 9 บาร์ · 90–94°C เป็น "ค่าคงที่" ไม่เปลี่ยนตามปริมาณ — ปรับความละเอียดการบดให้ได้เวลานี้
#   หน่วย: 1 ลิตร = 1000 มล. · น้ำ 1 มล. ≈ 1 กรัม · "2 แก้ว แก้วละ 200 มล." = 400 มล.
#   Moka Pot  W = C × 10 (≈ 1:10) · 1 ถ้วย = 50 มล.
#   กาแฟตุรกี  C ≥ 7 g × จำนวนถ้วย · 1 ถ้วย ≈ 90 มล. (ให้น้ำมา → ถ้วย = W ÷ 90)
#   เจือจาง Cold Brew  น้ำที่ผสม = หัวเชื้อ ÷ 2 ถึง หัวเชื้อ ÷ 1 (หัวเชื้อ:น้ำ 2:1 ถึง 1:1)
#   จำนวนช็อต  กาแฟบด = 7 g × จำนวนช็อต (ช็อตเดี่ยว ~7 g · ดับเบิล ~14 g)
# ไม่คำนวณ (ฐานความรู้ไม่มีตัวเลข): ขนาด "1 แก้ว" ของดริป/French Press/AeroPress/Cold Brew
RATIOS = {   # id: (ชื่อ th, ชื่อ en, ต่ำ, สูง | None = "ขึ้นไป")
    "pourover": ("ดริป / Pour-over", "Pour-over / V60", 15, 17),
    "frenchpress": ("French Press", "French press", 15, 15),
    "coldbrew": ("Cold Brew (หัวเชื้อ)", "Cold brew (concentrate)", 8, 10),
    "aeropress": ("AeroPress", "AeroPress", 12, 15),
    "moka": ("Moka Pot", "Moka pot", 10, 10),
    "espresso": ("เอสเปรสโซ", "Espresso", 2, 2),
    "ristretto": ("Ristretto", "Ristretto", 1, 1.5),
    "lungo": ("Lungo", "Lungo", 3, None),
}
SHOTS = ("espresso", "ristretto", "lungo")
_VARIANT = {"ristretto": re.compile(r"ristretto|ริสเตรตโต|ริสเทรตโต", re.I),
            "lungo": re.compile(r"lungo|ลุงโก", re.I)}
_NUM = r"(\d+(?:[.,]\d+)?)"
_G = r"\s*(?:g|กรัม|กรัมส์|grams?|gr)\b"
_ML = r"\s*(?:ml|มล\.?|มิลลิลิตร|มิลลิ|cc)\b"
_L = r"\s*(?:ลิตร|l|liters?|litres?)\b"
# "น้ำกาแฟ 36 กรัม" คือน้ำกาแฟที่ได้ ไม่ใช่ผงกาแฟ (เคยตีความผิดจนตอบว่าต้องใช้กาแฟ 36 g ได้ 72 g)
_COFFEE_AMT = re.compile(rf"(?:(?<!น้ำ)กาแฟ|ผงกาแฟ|เมล็ด|(?<!\w)coffee|beans?|grounds?|dose)\D{{0,12}}?{_NUM}{_G}"
                         rf"|{_NUM}{_G}\s*(?:ของ)?\s*(?:(?<!น้ำ)กาแฟ|coffee|beans?|grounds?)", re.I)
_WATER_AMT = re.compile(rf"(?:น้ำ(?!กาแฟ)|water)\D{{0,12}}?{_NUM}(?:{_ML}|{_G})|{_NUM}(?:{_ML}|{_G})\s*(?:ของ)?\s*(?:น้ำ|water)", re.I)
_YIELD_AMT = re.compile(rf"(?:น้ำกาแฟ|ได้(?:น้ำ)?|ออกมา|ในถ้วย|yield|out(?:put)?|in the cup)\D{{0,8}}?{_NUM}(?:{_G}|{_ML})"
                        rf"|{_NUM}(?:{_G}|{_ML})\s*(?:out|yield|in the cup|ในถ้วย|น้ำกาแฟ)", re.I)
_ANY_G = re.compile(rf"{_NUM}{_G}", re.I)
_ANY_ML = re.compile(rf"{_NUM}(?:{_ML}|({_L}))", re.I)
_CUPS = re.compile(r"(\d+)\s*(?:แก้ว|ถ้วย|cups?)", re.I)
_PER_CUP = re.compile(rf"(?:แก้วละ|ถ้วยละ|per cup|each)\s*{_NUM}(?:{_ML}|{_G})", re.I)
_WANT_COFFEE = re.compile(r"กาแฟ.{0,10}(เท่าไหร่|เท่าไร|กี่)|กี่กรัม|how much coffee|how many grams", re.I)

CALC = {
    "th": {"title": "{m} · กาแฟ {c} : น้ำ {w}", "shot": "{m} · กาแฟบด {c} → น้ำกาแฟในถ้วย {w}",
           "eq_w": "วิธีคิด: น้ำ = กาแฟ × {r} → {work}", "eq_c": "วิธีคิด: กาแฟ = น้ำ ÷ {r} → {work}",
           "eq_y": "วิธีคิด: น้ำกาแฟ = กาแฟบด × {r} → {work}", "eq_d": "วิธีคิด: กาแฟบด = น้ำกาแฟ ÷ {r} → {work}",
           "bloom": "Bloom: รินน้ำ ≈ 2 × {c} = {b} g แล้วรอ 30–45 วินาที",
           "shotfix": "เวลา 25–30 วินาที · แรงดัน 9 บาร์ · น้ำ 90–94°C — ใช้ค่าเดิมไม่ว่าจะชงกี่กรัม ปรับที่ความละเอียดการบดแทน",
           "cups": "{n} แก้ว × {v} มล. = {w} มล.", "at_least": "ขึ้นไป",
           "cupstd": "{n} ถ้วย × {v} มล. (ขนาดถ้วยตามฐานความรู้) = {w} มล.",
           "shots": "{n} ช็อต × ~7 g = {c} g (ช็อตเดี่ยว ~7 g)",
           "dil_title": "เจือจาง Cold Brew · หัวเชื้อ {c} มล. + น้ำหรือนม {w}",
           "dil_eq": "วิธีคิด: หัวเชื้อ:น้ำ = 2:1 ถึง 1:1 → น้ำ = {c} ÷ 2 ถึง {c} ÷ 1 = {w} (รวม {t})",
           "tk_title": "กาแฟตุรกี · {n} ถ้วย (~{w} มล.) : กาแฟอย่างน้อย {c}",
           "tk_eq": "วิธีคิด: กาแฟ ≥ 7 g × {n} ถ้วย = {c}",
           "tk_cups": "น้ำ {w} มล. ÷ 90 มล./ถ้วย ≈ {n} ถ้วย",
           "assume": "อัตราส่วน {r} ตามฐานความรู้ · น้ำ 1 มล. ≈ 1 กรัม",
           "noratio": "ฐานความรู้ไม่มีอัตราส่วนกาแฟต่อน้ำของ {m} จึงคำนวณกรัมให้ไม่ได้ (ไม่เดาตัวเลขเอง) — ด้านล่างคือวิธีชงที่มี",
           "cuphint": "ฐานความรู้ไม่ได้กำหนดขนาด 1 แก้ว — บอกเป็นกรัมกาแฟหรือ มล. น้ำ เช่น \"ดริป 2 แก้ว แก้วละ 200 มล. ใช้กาแฟกี่กรัม\" แล้วจะคำนวณให้"},
    "en": {"title": "{m} · coffee {c} : water {w}", "shot": "{m} · {c} ground coffee → {w} in the cup",
           "eq_w": "Working: water = coffee × {r} → {work}", "eq_c": "Working: coffee = water ÷ {r} → {work}",
           "eq_y": "Working: beverage = dose × {r} → {work}", "eq_d": "Working: dose = beverage ÷ {r} → {work}",
           "bloom": "Bloom: pour ≈ 2 × {c} = {b} g and wait 30–45 seconds",
           "shotfix": "25–30 seconds · 9 bar · water 90–94°C — the same whatever the dose; adjust the grind to hit this time",
           "cups": "{n} cups × {v} ml = {w} ml", "at_least": "or more",
           "cupstd": "{n} cups × {v} ml (cup size from the knowledge base) = {w} ml",
           "shots": "{n} shots × ~7 g = {c} g (single shot ~7 g)",
           "dil_title": "Diluting cold brew · {c} ml concentrate + {w} water or milk",
           "dil_eq": "Working: concentrate:water = 2:1 to 1:1 → water = {c} ÷ 2 to {c} ÷ 1 = {w} (total {t})",
           "tk_title": "Turkish coffee · {n} cups (~{w} ml) : at least {c} coffee",
           "tk_eq": "Working: coffee ≥ 7 g × {n} cups = {c}",
           "tk_cups": "{w} ml ÷ 90 ml per cup ≈ {n} cups",
           "assume": "Ratio {r} from the knowledge base · 1 ml water ≈ 1 g",
           "noratio": "The knowledge base has no coffee-to-water ratio for {m}, so no grams can be calculated (no guessing) — here is the method it does have",
           "cuphint": "The knowledge base has no standard cup size — give grams of coffee or ml of water, e.g. \"pour-over 2 cups of 200 ml each, how much coffee\""},
}


def _f(x: str) -> float:
    return float(x.replace(",", "."))


def _r(x: float) -> str:
    return f"{x:.0f}" if x >= 10 else f"{x:.1f}".rstrip("0").rstrip(".")


def _rng(a: float, b: float, unit: str) -> str:
    return f"{_r(a)} {unit}" if _r(a) == _r(b) else f"{_r(a)}–{_r(b)} {unit}"


def _first(m) -> float:
    return _f(next(g for g in m.groups() if g))


NO_RATIO: tuple = ()          # มีวิธีชงในฐานความรู้ แต่ไม่มีอัตราส่วน (ตอนนี้ไม่มีแล้ว — เพิ่ม Moka 3 ต.ค. 2569)
CUP_ML = {"moka": 50, "turkish": 90}     # ขนาดถ้วยที่ฐานความรู้ระบุ (มล.)
SHOT_G = 7                               # ช็อตเดี่ยว ~7 g
TURKISH_G = 7                            # อย่างน้อย 7 g ต่อถ้วย
_SHOT_N = re.compile(r"(\d+)\s*(?:ช็อต|ชอต|shots?)", re.I)
_DOUBLE = re.compile(r"ดับเบิ้?ล|double|doppio|ดอปปิโอ", re.I)
_CONC = re.compile(rf"(?:หัวเชื้อ|concentrate)\D{{0,24}}?{_NUM}(?:{_ML}|{_G}|({_L}))", re.I)
_DILUTE = re.compile(r"ผสม|เจือจาง|dilut|mix|ใส่น้ำ|เติมน้ำ", re.I)


def _special(text: str, lang: str) -> dict | None:
    """สูตรที่ไม่ใช่อัตราส่วนกาแฟ:น้ำ — เจือจาง Cold Brew และกาแฟตุรกี (ต่อถ้วย)"""
    k = CALC[lang]
    if BY_ID["coldbrew"].rx.search(text) and (m := _CONC.search(text)) and _DILUTE.search(text):
        c = _f(m.group(1)) * (1000 if m.group(2) else 1)
        if not 0 < c <= 20000:
            return None
        w = _rng(c / 2, c, "ml")
        t = BY_ID["coldbrew"]
        return {"kind": "calc", "id": "coldbrew-dilute",
                "title": k["dil_title"].format(c=_r(c), w=w),
                "lines": [k["dil_eq"].format(c=_r(c), w=w, t=_rng(c * 1.5, c * 2, "ml")),
                          t.lines[lang][-1]],
                "sources": list(t.labels), "related": _related(t, lang)}
    if BY_ID["turkish"].rx.search(text):
        cups, vol = _CUPS.search(text), _ANY_ML.search(text)
        pre = []
        if cups:
            n = int(cups.group(1))
        elif vol:
            w = _first(vol) * (1000 if vol.group(2) else 1)
            n = max(1, round(w / CUP_ML["turkish"]))
            pre.append(k["tk_cups"].format(w=_r(w), n=n))
        else:
            return None
        if not 0 < n <= 50:
            return None
        t = BY_ID["turkish"]
        c = _rng(n * TURKISH_G, n * TURKISH_G, "g")
        return {"kind": "calc", "id": "turkish",
                "title": k["tk_title"].format(n=n, w=_r(n * CUP_ML["turkish"]), c=c),
                "lines": pre + [k["tk_eq"].format(n=n, c=c)] + [ln for ln in t.lines[lang] if "7 g" not in ln],
                "sources": list(t.labels), "related": _related(t, lang)}
    return None


def brew_calc(text: str, lang: str) -> dict | None:
    if sp := _special(text, lang):
        return sp
    method = next((m for m in RATIOS if m in BY_ID and BY_ID[m].rx.search(text)), None)
    if not method:
        nr = next((m for m in NO_RATIO if BY_ID[m].rx.search(text)), None)
        if nr and (_ANY_G.search(text) or _ANY_ML.search(text)):
            t = BY_ID[nr]
            return {"kind": "local", "id": nr, "title": t.title[lang],
                    "lines": [CALC[lang]["noratio"].format(m=t.title[lang])] + list(t.lines[lang]),
                    "sources": list(t.labels), "related": _related(t, lang)}
        return None
    if method == "espresso":
        method = next((v for v, rx in _VARIANT.items() if rx.search(text)), "espresso")
    k = CALC[lang]
    topic = BY_ID["espresso" if method in SHOTS else method]
    name_th, name_en, lo, hi = RATIOS[method]
    name = name_th if lang == "th" else name_en
    r_txt = f"1:{_r(lo)}" + ("" if hi == lo else f" {k['at_least']}" if hi is None else f"–1:{_r(hi)}")
    r_eq = _r(lo) if hi == lo else (f"≥ {_r(lo)}" if hi is None else f"{_r(lo)}–{_r(hi)}")
    hi_ = hi if hi is not None else lo                      # "ขึ้นไป" คิดที่ค่าต่ำสุด แล้วบอกว่า "ขึ้นไป"
    more = f" {k['at_least']}" if hi is None else ""

    # ---- หาว่าผู้ใช้ให้ตัวเลขอะไรมา
    lines_pre = []
    coffee = yield_ = water = None
    cups, per = _CUPS.search(text), _PER_CUP.search(text)
    if cups and per:
        n, v = int(cups.group(1)), _first(per)
        water = n * v
        lines_pre.append(k["cups"].format(n=n, v=_r(v), w=_r(water)))
    elif cups and method in CUP_ML and not _ANY_G.search(text) and not _ANY_ML.search(text):
        n, v = int(cups.group(1)), CUP_ML[method]
        water = n * v
        lines_pre.append(k["cupstd"].format(n=n, v=v, w=_r(water)))
    elif method in SHOTS and not _ANY_G.search(text) and not _ANY_ML.search(text) and \
            ((m := _SHOT_N.search(text)) or _DOUBLE.search(text)):
        n = int(m.group(1)) if m else 2
        coffee = n * SHOT_G
        lines_pre.append(k["shots"].format(n=n, c=_r(coffee)))
    elif method in SHOTS and (m := _YIELD_AMT.search(text) or _WATER_AMT.search(text)):
        yield_ = _first(m)                                  # เอสเปรสโซ: "น้ำ" = น้ำกาแฟที่ได้
    elif m := _COFFEE_AMT.search(text):
        coffee = _first(m)
    elif m := _WATER_AMT.search(text):
        water = _first(m)
    elif m := _ANY_ML.search(text):
        water = _first(m) * (1000 if m.group(2) else 1)     # "cold brew 1 ลิตร" ปริมาตรเดี่ยว ๆ = น้ำ
    elif (m := _ANY_G.search(text)) and (method in SHOTS or not _WANT_COFFEE.search(text)):
        coffee = _first(m)                                  # "cold brew 100g" / "ristretto 18 กรัม ได้กี่กรัม" = กาแฟ
    elif cups:
        return {"kind": "local", "id": topic.id, "title": topic.title[lang],
                "lines": [k["cuphint"]] + list(topic.lines[lang]), "sources": list(topic.labels),
                "related": _related(topic, lang)}
    else:
        return None
    if method in SHOTS and coffee is None and yield_ is None and water is not None:
        yield_, water = water, None

    # ---- คำนวณตามสมการด้านบน
    amount = next(x for x in (coffee, yield_, water) if x is not None)
    if not 0 < amount <= 20000:
        return None
    if method in SHOTS:
        if coffee is not None:
            c_txt, out_txt = _rng(coffee, coffee, "g"), _rng(coffee * lo, coffee * hi_, "g") + more
            eq = k["eq_y"].format(r=r_eq, work=f"{_r(coffee)} × {_r(lo) if hi is None else r_eq} = {out_txt}")
        else:
            c_txt, out_txt = _rng(yield_ / hi_, yield_ / lo, "g"), _rng(yield_, yield_, "g")
            if hi is None:
                c_txt = f"≤ {_r(yield_ / lo)} g"            # Lungo 1:3 ขึ้นไป → กาแฟไม่เกิน น้ำกาแฟ ÷ 3
            eq = k["eq_d"].format(r=r_eq, work=f"{_r(yield_)} ÷ {_r(lo) if hi is None else r_eq} = {c_txt}")
        title = k["shot"].format(m=name, c=c_txt, w=out_txt)
        body = [eq, k["shotfix"]] + [ln for ln in topic.lines[lang] if "→" in ln and "1:" not in ln][:1]
    else:
        if coffee is not None:
            c_txt, w_txt = _rng(coffee, coffee, "g"), _rng(coffee * lo, coffee * hi_, "g")
            eq = k["eq_w"].format(r=r_eq, work=f"{_r(coffee)} × {r_eq} = {w_txt}")
        else:
            c_txt, w_txt = _rng(water / hi_, water / lo, "g"), _rng(water, water, "ml")
            eq = k["eq_c"].format(r=r_eq, work=f"{_r(water)} ÷ {r_eq} = {c_txt}")
        title = k["title"].format(m=name, c=c_txt, w=w_txt)
        rest = [ln for ln in topic.lines[lang] if not re.search(r"1:\d", ln)]
        if method == "pourover":
            c_mid = coffee if coffee is not None else water / ((lo + hi_) / 2)
            rest = [k["bloom"].format(c=_r(c_mid), b=_r(2 * c_mid)) if ln.lower().startswith("bloom") else ln
                    for ln in rest]
        body = [eq] + rest[:4]
    return {"kind": "calc", "id": method, "title": title,
            "lines": lines_pre + body + [k["assume"].format(r=r_txt)],
            "sources": list(topic.labels), "related": _related(topic, lang)}


def _related(t: Topic, lang: str) -> list[str]:
    return [BY_ID[r].ask[lang] for r in t.related if r in BY_ID and BY_ID[r].ask]


def match_topics(text: str) -> list[Topic]:
    hits = [t for t in TOPICS if t.rx.search(text)]
    covered = {c for t in hits for c in t.covers}
    return [t for t in hits if t.id not in covered]


_FLAVOR_CAT: dict[str, str] = {}     # ชื่อกลิ่นรสในวงล้อ → หมวดใหญ่ (เติมตอน bind)

# ศัพท์อังกฤษ → คำไทยในฐานความรู้ (ฐานความรู้เป็นไทย BM25 จับคำอังกฤษบรรยายรสไม่ได้)
# โหมดประหยัดค้นล่วงหน้าด้วยคำถามดิบ ไม่มี AI ช่วยแปลคำค้นแล้ว จึงต้องมีตัวช่วยนี้
GLOSSARY = [
    (r"low.?acid|less acid|not (sour|acidic)|non.?acidic", "เปรี้ยวต่ำ ความเปรี้ยวต่ำ เปรี้ยวน้อย"),
    (r"acid|acidity|sour|tart|bright", "ความเปรี้ยว เปรี้ยว"),
    (r"full.?bod|heavy bod|heavy|thick|rich bod", "บอดี้หนัก"),
    (r"light.?bod|thin|delicate", "บอดี้เบา"),
    (r"\bbody\b", "บอดี้"),
    (r"bitter", "ขม"),
    (r"sweet", "หวาน"),
    (r"earthy|earth", "กลิ่นดิน"),
    (r"floral|flower", "ดอกไม้"),
    (r"fruit", "ผลไม้"),
    (r"chocolat|cocoa", "ช็อกโกแลต"),
    (r"nutty|\bnuts?\b", "ถั่ว"),
    (r"spic", "เครื่องเทศ"),
    (r"smok", "ควัน"),
    (r"wine|winey", "ไวน์"),
    (r"altitude|elevation|high.?grown|\bhigh\b", "ความสูง ปลูกสูง"),
    (r"climate|weather|global warming|climate change", "ภูมิอากาศ โลกร้อน"),
    (r"temperature|degrees|°", "อุณหภูมิ องศา"),
    (r"rain", "ฝน"),
    (r"\bgrow|\bgrown|farm|plant", "ปลูก"),
    (r"disease|rust", "โรค ราสนิม"),
    (r"ferment", "หมัก"),
    (r"\bdr(y|ied|ying)\b", "ตาก"),
    (r"grind|ground", "บด"),
    (r"\bwater\b", "น้ำ"),
    (r"\bbrew", "ชง"),
    (r"milk|latte|cappuccino|flat white", "นม เมนูนม"),
    (r"\broast", "คั่ว"),
    (r"store|storage|keep|fresh", "เก็บ"),
    (r"caffeine", "คาเฟอีน"),
    (r"variet|cultivar", "สายพันธุ์"),
    (r"process", "กระบวนการแปรรูป"),
    (r"crema", "ครีมา"),
    (r"yield|harvest", "ผลผลิต เก็บเกี่ยว"),
]
_GLOSSARY = [(re.compile(rx, re.I), th) for rx, th in GLOSSARY]


def _flavor_cats(query: str) -> list[str]:
    """ชื่อกลิ่นรสจากวงล้อที่อยู่ในคำถาม ("กลิ่นรส BLUEBERRY ...") → หมวดใหญ่ของมัน (ไม่ซ้ำ ไม่เกิน 2)"""
    cats = []
    for name, cat in _FLAVOR_CAT.items():
        if cat not in cats and re.search(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", query):
            cats.append(cat)
    return cats[:2]


def expand_query(query: str) -> str:
    """เติมชื่อหัวข้อของเรื่องที่จับได้ต่อท้ายคำค้น — ช่วย BM25 เมื่อคำถามเป็นอังกฤษหรือใช้คำไม่ตรงฐานความรู้
    ("How long should beans rest" → + "การพักเมล็ดหลังคั่ว (Degassing)")"""
    hits = [t for t in TOPICS if t.rx.search(query) and getattr(t, "labels", None)]
    titles = [f"กลิ่นรสหมวด {cat}" for cat in _flavor_cats(query)]
    for t in hits[:3]:
        for label in t.labels[:2]:
            title = label.split("§ ", 1)[-1]
            if title not in titles:
                titles.append(title)
    extra = titles
    if not re.search(r"[\u0E00-\u0E7F]", query):       # คำถามไม่มีภาษาไทย → เติมคำไทยจากศัพท์ที่จับได้
        extra = titles + [th for rx, th in _GLOSSARY if rx.search(query)]
    return f"{query} {' '.join(extra)}" if extra else query


def anchors(text: str) -> frozenset:
    """"เรื่อง" ของคำถาม: หัวข้อที่จับได้ + ชื่อกลิ่นรส + ตัวเลข — ใช้กันไม่ให้ cache คำถามคล้าย
    ไปตอบผิดเรื่อง (ประโยคเหมือนกันแต่เปลี่ยนประเทศ/ตัวเลข = คนละคำถาม)"""
    ids = {t.id for t in TOPICS if t.rx.search(text)}
    flavors = {n for n in _FLAVOR_CAT if re.search(rf"(?<![A-Za-z]){re.escape(n)}(?![A-Za-z])", text)}
    return frozenset(ids | flavors | set(re.findall(r"\d+(?:[.,]\d+)?", text)))


def answer(text: str, lang: str = "th") -> dict | None:
    """ตอบเองถ้าตรงหัวข้อเดียวชัด ๆ · None = ส่งให้ agent"""
    text = " ".join(str(text or "").split())
    if lang not in LANGS or not text or len(text) > 200:
        return None
    if not getattr(TOPICS[0], "labels", None):
        return None                                     # ยังไม่ได้ผูกกับฐานความรู้
    if NOT_LOCAL.search(text) and not COFFEE_WORD.search(text):
        return None                                     # v10: ชา/การเสิร์ฟ → agent ค้น tea.md / serving.md
    calc = brew_calc(text, lang)
    if calc:
        return calc
    if not (QUESTION.search(text) or len(text) <= SHORT):
        return None
    if not COMPLEX.search(text):
        cat = pairings.catalog(text, lang)               # "มีเมนูใส่นมอะไรบ้าง" "เมล็ดมีพันธุ์อะไรบ้าง" → รายชื่อจากข้อมูลในเครื่อง
        if cat:
            return cat
    pair = pairings.answer(text, lang, _FLAVOR_CAT, "early")   # คั่ว × เมนู × เมล็ด (data/pairings_*.json)
    if pair:
        return pair
    hits = match_topics(text)
    if len(hits) != 1:
        return pairings.answer(text, lang, _FLAVOR_CAT, "late") if not hits else None
    t = hits[0]
    if COMPLEX.search(text) and not t.allow_compare:
        return None
    return {"kind": "local", "id": t.id, "title": t.title[lang], "lines": list(t.lines[lang]),
            "sources": list(t.labels), "related": _related(t, lang)}


def as_text(card: dict) -> str:
    """การ์ด → ข้อความธรรมดา (เก็บเข้าความจำระยะสั้นของ agent ให้ถามต่อได้)"""
    return card["title"] + "\n" + "\n".join(f"- {ln}" for ln in card["lines"])


def bind(data_dir: Path) -> list[str]:
    """โหลด chunk ของโดเมนกาแฟแล้วผูกหัวข้อ — เรียกครั้งเดียวตอนเปิดเซิร์ฟเวอร์"""
    from retrieval import load_pack
    try:
        from make_flavors_md import wheel
        _FLAVOR_CAT.clear()
        for cat in wheel(data_dir.parent / "ui"):        # ui/ อยู่ข้าง data/ ทั้งตอนรันปกติและใน .app
            for node in [cat, *cat.get("children", [])]:
                for leaf in [node, *node.get("children", [])]:
                    _FLAVOR_CAT.setdefault(leaf["name"], cat["name"])
    except (OSError, ValueError):
        pass                                            # ไม่มีวงล้อ ก็แค่ไม่ขยายคำค้นเรื่องกลิ่นรส
    pairings.load(data_dir)
    try:
        info = json.loads((data_dir / "flavors.json").read_text(encoding="utf-8"))
        pairings.P["good_flavors"] = [k for k, v in info.items() if isinstance(v, dict) and v.get("kind") == "good"]
    except (OSError, ValueError):
        pass
    return resolve_sources(load_pack(data_dir / "coffee"))
