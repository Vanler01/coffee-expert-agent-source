"""จับคู่ ระดับคั่ว (7) × เมนู × เมล็ด (สายพันธุ์ + แหล่งปลูก) — ตอบทันทีในเครื่อง + สร้างฐานความรู้

ข้อมูล: data/pairings_beans.json (ระดับคั่ว + เมล็ด) · data/pairings_menus.json (เมนู)
      data/images_menus.json, images_beans.json (รูปจาก Wikimedia Commons + คำบรรยายลักษณะ · ไม่มีไฟล์ก็ใช้ได้)
      ไฟล์รูปไม่ได้อยู่ในแอป — อยู่ที่ Cloudflare Worker (web/worker/public/img/) ตาม IMAGE_BASE ใน config.py
พอร์ตเป็น JS ใน web/engine.js (pairAnswer) — ต้องให้ผลตรงกัน (web/test_engine.mjs)

กฎอนุมาน (เดาคำตอบจากคุณสมบัติ เมื่อไม่มีแหล่งไหนเขียนคู่นั้นไว้ตรง ๆ)
    sm  = 2 ถ้าระดับคั่วอยู่ใน roast_best ของเมนู · 1 ถ้าอยู่ใน roast_ok · 0 ไม่อยู่
    sb  = เหมือนกันแต่ดูช่วงคั่วที่ดึงจุดเด่นของเมล็ด
    fit = จำนวนคุณสมบัติ (เปรี้ยว บอดี้ หวาน) หลังคั่วที่อยู่ในช่วงที่เมนูต้องการ (0–3)
          คุณสมบัติหลังคั่ว = ค่าของเมล็ด (ที่คั่วกลาง) + ผลของระดับคั่ว (d) แล้วบีบให้อยู่ใน 1–5
    คะแนน = 2·sm + 2·sb + fit (เต็ม 11)
    ผล    = ไม่แนะนำ ถ้า sm = 0 หรือ sb = 0 (ระดับคั่วผิดทางของเมนูหรือของเมล็ด) หรือ fit < 2 (รสหลังคั่วไม่ตรงที่เมนูต้องการ
            เกินครึ่ง เช่น Geisha คั่ว City+ ทำลาเต้ บอดี้บาง เปรี้ยวสูง สู้นมไม่ได้) · แนะนำ ถ้า ≥ 8 · ใช้ได้ ถ้า ≥ 5 · นอกนั้นไม่แนะนำ
    เมล็ดสาร (green) ใช้ได้กับ green-coffee-drink เท่านั้น
"""
import json
import re
from pathlib import Path

ATTRS = ("acidity", "body", "sweetness")
LEVEL = {"th": ["", "ต่ำมาก", "ต่ำ", "กลาง", "สูง", "สูงมาก"], "en": ["", "very low", "low", "medium", "high", "very high"]}
ATTR_NAME = {"th": {"acidity": "ความเปรี้ยว", "body": "บอดี้", "sweetness": "ความหวาน", "complexity": "ความซับซ้อน"},
             "en": {"acidity": "acidity", "body": "body", "sweetness": "sweetness", "complexity": "complexity"}}
VERDICT = {"th": {"best": "✅ แนะนำ", "ok": "👌 ใช้ได้", "no": "⚠️ ไม่แนะนำ", "green": "🚫 ไม่ใช้ชง"},
           "en": {"best": "✅ Recommended", "ok": "👌 Works", "no": "⚠️ Not recommended", "green": "🚫 Not brewed"}}
KIND = {"th": {"variety": "สายพันธุ์", "origin": "แหล่งปลูก"}, "en": {"variety": "variety", "origin": "origin"}}

# คำที่บอกเจตนาของคำถาม
BEAN_Q = r"เมล็ด|พันธุ์|แหล่งปลูก|ประเทศ|กาแฟอะไร|กาแฟตัวไหน|ตัวไหน|ใช้อะไร|origin|bean|variet|which coffee|what coffee"
ROAST_Q = r"ระดับคั่ว|ระดับการคั่ว|คั่วระดับ|คั่วแบบไหน|คั่วอะไร|คั่วยังไง|roast level|which roast|what roast|how dark"
MENU_Q = r"เมนู|ทำอะไร|ชงอะไร|ชงแบบไหน|ชงยังไงดี|menu|drink|brew method|what to make|what to brew"
FIT_Q = r"เหมาะ|ควร|ได้ไหม|ได้มั้ย|ดีไหม|ดีมั้ย|แนะนำ|pair|suit|good for|best for|recommend|works? with|go with"
FLAVOR_Q = r"กลิ่น|รสชาติ|รสแบบไหน|flavou?r|taste|notes?\b"
LOOK_Q = r"หน้าตา|ลักษณะ|รูปร่าง|รูป(?!แบบ)|ภาพ(?!รวม)|สีอะไร|look(?:s)? like|appearance|photo|picture|image|what does .{1,40} look"
BLOCK = r"ทำไม|เพราะอะไร|อธิบาย|ประวัติ|ราคา|ซื้อ|ร้าน|\bwhy\b|explain|history|price|\bbuy\b|shop"
RX = {k: re.compile(v, re.I) for k, v in
      {"bean_q": BEAN_Q, "roast_q": ROAST_Q, "menu_q": MENU_Q, "fit_q": FIT_Q, "flavor_q": FLAVOR_Q, "look_q": LOOK_Q, "block": BLOCK}.items()}

T = {
    "th": {
        "src_note": "อนุมานจากคุณสมบัติของเมล็ด ระดับคั่ว และเมนู (ไม่ใช่มาตรฐานตายตัว) · แหล่งอ้างอิงของแต่ละตัวอยู่ในฐานความรู้",
        "t_menu_roast": "{menu} + {roast}: เมล็ดที่เหมาะ",
        "t_triple": "{bean} + {roast} → {menu}",
        "t_pair": "{bean} กับ {menu}: คั่วระดับไหนดี",
        "t_bean_roast": "{bean} คั่วระดับ {roast}: เหมาะกับเมนูอะไร",
        "t_menu": "{menu}: ระดับคั่วและเมล็ดที่เหมาะ",
        "t_bean": "{bean}: เหมาะกับคั่วและเมนูอะไร",
        "t_roast": "{roast}: เหมาะกับเมนูและเมล็ดอะไร",
        "t_flavor": "เมล็ดที่มักให้กลิ่น {flavor}",
        "t_look": "{name}: หน้าตาและลักษณะ",
        "look": "ลักษณะ: {look}",
        "photo": "ในรูป: {subject}",
        "no_photo": "ยังไม่มีรูปในแอป ({reason}) — กดลิงก์ 📷 ด้านล่างเพื่อดูรูปที่เว็บต้นทาง",
        "roast_for_menu": "ระดับคั่วนี้กับ{menu}: {v}",
        "best_beans": "เมล็ดที่แนะนำ: {list}",
        "ok_beans": "ใช้ได้: {list}",
        "avoid_beans": "ไม่แนะนำ: {list}",
        "none": "—",
        "roasts_best": "คั่วที่แนะนำ: {list}",
        "roasts_ok": "คั่วที่ใช้ได้: {list}",
        "per_roast": "{roast}: {v}",
        "menus_best": "เมนูที่แนะนำ: {list}",
        "menus_ok": "เมนูที่ใช้ได้: {list}",
        "menus_avoid": "ไม่แนะนำกับ: {list}",
        "profile": "{kind} · {attrs}",
        "flavors": "กลิ่นรสในวงล้อ: {list}",
        "why": "เหตุผลของเมนู: {why}",
        "r_menu2": "อยู่ในช่วงคั่วที่แนะนำของ{menu}",
        "r_menu1": "เป็นช่วงคั่วที่ใช้ได้กับ{menu}",
        "r_menu0": "ไม่อยู่ในช่วงคั่วของ{menu} (แนะนำ {list})",
        "r_bean_menu0": "{bean} ไม่เหมาะกับ{menu} ในทุกระดับคั่ว — ช่วงคั่วที่ดึงจุดเด่นของเมล็ดกับช่วงคั่วของเมนูไม่ตรงกัน",
        "r_bean2": "ดึงจุดเด่นของ {bean} ได้ดี",
        "r_bean1": "พอดึงจุดเด่นของ {bean} ได้",
        "r_bean0": "ไม่ใช่ช่วงที่ดึงจุดเด่นของ {bean} (เหมาะ {list})",
        "r_attr_ok": "หลังคั่ว{attr}{lv} ตรงกับที่เมนูต้องการ",
        "r_attr_bad": "หลังคั่ว{attr}{lv} แต่เมนูต้องการ{want}",
        "closest": "ถ้าฝืนคั่ว {roast} (ใกล้ที่สุด):",
        "alt": "ลองใช้แทน (เหมาะกับ{menu}): {list}",
        "green": "เมล็ดสารยังไม่คั่ว ใช้ชงเป็นกาแฟทั่วไปไม่ได้ ยกเว้นเครื่องดื่มสารสกัดกาแฟเขียว",
        "sep": ", ", "range": "{a}–{b}",
    },
    "en": {
        "src_note": "Inferred from bean, roast and drink attributes (not a fixed standard) · each item's references are in the knowledge base",
        "t_menu_roast": "{menu} + {roast}: suitable beans",
        "t_triple": "{bean} + {roast} → {menu}",
        "t_pair": "{bean} for {menu}: which roast",
        "t_bean_roast": "{bean} at {roast}: which drinks",
        "t_menu": "{menu}: roast levels and beans",
        "t_bean": "{bean}: best roasts and drinks",
        "t_roast": "{roast}: drinks and beans",
        "t_flavor": "Beans that often show {flavor}",
        "t_look": "{name}: appearance",
        "look": "Looks: {look}",
        "photo": "Photo: {subject}",
        "no_photo": "No photo in the app ({reason}) — tap the 📷 link below to see photos on the source site",
        "roast_for_menu": "This roast for {menu}: {v}",
        "best_beans": "Recommended beans: {list}",
        "ok_beans": "Also works: {list}",
        "avoid_beans": "Not recommended: {list}",
        "none": "—",
        "roasts_best": "Best roasts: {list}",
        "roasts_ok": "Also works: {list}",
        "per_roast": "{roast}: {v}",
        "menus_best": "Recommended drinks: {list}",
        "menus_ok": "Also works: {list}",
        "menus_avoid": "Not recommended for: {list}",
        "profile": "{kind} · {attrs}",
        "flavors": "Flavor wheel notes: {list}",
        "why": "Why: {why}",
        "r_menu2": "within the recommended roast range for {menu}",
        "r_menu1": "an acceptable roast for {menu}",
        "r_menu0": "outside the roast range for {menu} (best: {list})",
        "r_bean_menu0": "{bean} does not suit {menu} at any roast — the bean's sweet spot and the drink's roast range do not overlap",
        "r_bean2": "brings out {bean}'s character well",
        "r_bean1": "shows {bean}'s character reasonably",
        "r_bean0": "outside {bean}'s sweet spot (best: {list})",
        "r_attr_ok": "{attr} after roasting is {lv}, as the drink needs",
        "r_attr_bad": "{attr} after roasting is {lv} but the drink wants {want}",
        "closest": "At {roast} (the closest fit):",
        "alt": "Better beans for {menu}: {list}",
        "green": "Green beans are unroasted and not brewed as normal coffee, except green coffee extract drinks",
        "sep": ", ", "range": "{a}–{b}",
    },
}

# ---------------------------------------------------------------- รายการ (catalog) — "มีเมนูไหนบ้าง" "เมล็ดมีพันธุ์อะไรบ้าง"
# คำถามง่าย ๆ แบบขอรายชื่อ ตอบจาก data/pairings_*.json ในเครื่อง ไม่ต้องใช้ AI (Vanler 27 พ.ย. 2569)
# ทุกค่าอยู่ในตารางนี้ → web/export_data.py ส่งให้ engine.js ใช้ชุดเดียวกัน
CAT = {
    "list_q": r"อะไรบ้าง|ไหนบ้าง|อันไหนบ้าง|ตัวไหนบ้าง|แบบไหนบ้าง|ชนิดไหนบ้าง|มีกี่|ทั้งหมด|รายการ|รายชื่อ|\blist\b|are there|do you have"
              r"|\b(?:which|what)\b.{0,40}\b(?:menus|drinks|beans|varieties|origins|countries)\b",
    "menu_s": r"เมนู|เครื่องดื่ม|\bmenus?\b|\bdrinks?\b",
    "variety_s": r"สายพันธุ์|พันธุ์|เมล็ด|\bvariet|\bbeans?\b|\bcultivars?\b",
    "origin_s": r"แหล่งปลูก|ประเทศ|ปลูกที่ไหน|\borigins?\b|\bcountr",
    "no_milk": r"ไม่ใส่นม|ไม่มีนม|ไม่ผสมนม|ไม่เอานม|ไร้นม|without milk|no milk|non-?dairy|dairy-?free|\bblack\b",
    # ตัวกรองส่วนผสม: (คำในคำถาม, ค่าใน mix ที่นับ)
    "mix": [
        [r"นมข้น|condensed", ["condensed-milk"]],
        [r"ไอศกรีม|ไอติม|ice[- ]?cream", ["ice-cream"]],
        [r"ครีม(?!มี่)|\bcream\b", ["cream"]],
        [r"นม(?![ัิีึืุูา่้๊๋็์ำ])|\bmilk|\blatte|dairy", ["milk", "cream", "condensed-milk"]],   # "เย็นมี" "ร้อนมั้ย" มี น+ม ซ้อนอยู่
        [r"ช็อกโกแลต|ช็อคโกแลต|โกโก้|chocolate|cocoa", ["chocolate"]],
        [r"โทนิค|tonic", ["tonic"]],
        [r"ส้ม|มะนาว|ผลไม้|citrus|orange|lemon|juice|fruit", ["citrus"]],
        [r"มะพร้าว|coconut", ["coconut"]],
        [r"ไข่|\begg", ["egg"]],
        [r"เหล้า|แอลกอฮอล์|วิสกี้|alcohol|whisk|liquor", ["alcohol"]],
        [r"เครื่องเทศ|อบเชย|spice|cinnamon", ["spice"]],
        [r"เกลือ|\bsalt", ["salt"]],
    ],
    "iced": r"เย็น|\biced?\b|\bcold\b(?!\s*brew)",
    "hot": r"ร้อน|\bhot\b",
    "species": [["arabica", r"อาราบิก้า|อาราบิกา|arabica"], ["robusta", r"โรบัสต้า|โรบัสตา|robusta"],
                ["liberica", r"ลิเบอริก้า|ลิเบอริกา|liberica"], ["excelsa", r"เอ็กเซลซ่า|เอ็กเซลซา|excelsa"]],
    "T": {
        "th": {"t_menu": "เมนูกาแฟ{f} — {n} เมนู", "t_var": "สายพันธุ์กาแฟ{f} — {n} สายพันธุ์", "t_ori": "แหล่งปลูกกาแฟ{f} — {n} แหล่ง",
               "hot": "☕ ร้อน", "iced": "🧊 เย็น", "both": "☕🧊 ได้ทั้งร้อนและเย็น", "none_found": "ไม่พบเมนูที่ตรงเงื่อนไขในฐานข้อมูลของแอป",
               "f_milk": "ใส่นม", "f_nomilk": "ไม่ใส่นม", "f_iced": "เย็น", "f_hot": "ร้อน", "f_with": "ใส่{x}", "f_sp": " ({x})",
               "x": {"condensed-milk": "นมข้น", "ice-cream": "ไอศกรีม", "cream": "ครีม", "chocolate": "ช็อกโกแลต", "tonic": "โทนิค",
                     "citrus": "ส้ม/มะนาว", "coconut": "มะพร้าว", "egg": "ไข่", "alcohol": "แอลกอฮอล์", "spice": "เครื่องเทศ", "salt": "เกลือ"},
               "more_var": "แหล่งปลูกมีอีก {n} แหล่ง (ถาม \"แหล่งปลูกกาแฟมีที่ไหนบ้าง\")",
               "note": "รายชื่อจากฐานข้อมูลในเครื่อง (ไม่ใช้ AI) · ถามต่อได้ เช่น \"{ex} ใช้คั่วระดับไหน\"",
               "ask_roast": "{x} ใช้คั่วระดับไหน", "ask_menu": "{x} เหมาะกับเมนูอะไร"},
        "en": {"t_menu": "Coffee drinks{f} — {n}", "t_var": "Coffee varieties{f} — {n}", "t_ori": "Coffee origins{f} — {n}",
               "hot": "☕ Hot", "iced": "🧊 Iced", "both": "☕🧊 Hot or iced", "none_found": "No drinks in the app's database match that",
               "f_milk": " with milk", "f_nomilk": " without milk", "f_iced": " (iced)", "f_hot": " (hot)", "f_with": " with {x}", "f_sp": " ({x})",
               "x": {"condensed-milk": "condensed milk", "ice-cream": "ice cream", "cream": "cream", "chocolate": "chocolate", "tonic": "tonic",
                     "citrus": "citrus", "coconut": "coconut", "egg": "egg", "alcohol": "alcohol", "spice": "spice", "salt": "salt"},
               "more_var": "There are also {n} origins (ask \"which coffee origins are there\")",
               "note": "List from the app's own database (no AI) · ask more, e.g. \"which roast for {ex}\"",
               "ask_roast": "Which roast suits {x}?", "ask_menu": "Which drinks suit {x}?"},
    },
}
CRX = {k: re.compile(CAT[k], re.I) for k in ("list_q", "menu_s", "variety_s", "origin_s", "no_milk", "iced", "hot")}
CMIX = [(re.compile(rx, re.I), vals) for rx, vals in CAT["mix"]]
CSP = [(sp, re.compile(rx, re.I)) for sp, rx in CAT["species"]]


def catalog(text: str, lang: str) -> dict | None:
    """คำถามขอรายชื่อเมนู/สายพันธุ์/แหล่งปลูก (ไม่ระบุชื่อเฉพาะ) → การ์ดรายการ · None = ไม่ใช่คำถามแบบนี้"""
    if not P or lang not in CAT["T"] or RX["block"].search(text):
        return None
    t = CAT["T"][lang]
    f = find(text)
    sp = [x for x, rx in CSP if rx.search(text)]
    named = f["menu"] + f["roast"] + [b for b in f["bean"] if b not in sp]
    if named:
        return None                                   # ถามถึงตัวไหนเจาะจง → การ์ดจับคู่เดิม
    is_list = bool(CRX["list_q"].search(text))
    if CRX["menu_s"].search(text) or (is_list and (CRX["no_milk"].search(text) or any(rx.search(text) for rx, _ in CMIX))
                                       and not CRX["variety_s"].search(text) and not CRX["origin_s"].search(text)):
        no_milk = bool(CRX["no_milk"].search(text))
        mix = None
        if not no_milk:
            for rx, vals in CMIX:
                if rx.search(text):
                    mix = vals
                    break
        iced, hot = bool(CRX["iced"].search(text)), bool(CRX["hot"].search(text))
        if not (is_list or text.strip().lower().startswith(("เมนู", "menu", "drinks"))):
            return None
        if not (is_list or no_milk or mix or iced != hot):
            return None
        milky = {"milk", "cream", "condensed-milk"}
        ms = [m for m in P["menus"] if (not no_milk or not milky & set(m["mix"])) and (not mix or set(mix) & set(m["mix"]))]
        if iced != hot:
            ms = [m for m in ms if m["temp"] in ("iced" if iced else "hot", "both")]
        fl = ""
        if no_milk:
            fl += t["f_nomilk"]
        elif mix:
            fl += t["f_milk"] if mix[0] == "milk" else t["f_with"].format(x=t["x"][mix[0]])
        if iced != hot:
            fl += t["f_iced"] if iced else t["f_hot"]
        if not ms:
            return {"kind": "local", "id": "cat:menu", "title": t["t_menu"].format(f=fl, n=0), "lines": [t["none_found"]],
                    "sources": [], "related": []}
        lines = []
        for k in ("hot", "iced", "both"):
            names = [m[lang] for m in ms if m["temp"] == k]
            if names:
                lines.append(f"{t[k]} ({len(names)}): " + ", ".join(names))
        lines.append(t["note"].format(ex=ms[0][lang]))
        return {"kind": "local", "id": "cat:menu", "title": t["t_menu"].format(f=fl, n=len(ms)), "lines": lines,
                "sources": [menu_label(m["id"]) for m in ms[:3]],
                "related": [t["ask_roast"].format(x=ms[0][lang]), t["ask_roast"].format(x=ms[-1][lang])]}
    want_ori, want_var = bool(CRX["origin_s"].search(text)), bool(CRX["variety_s"].search(text))
    if not is_list or not (want_ori or want_var or sp):
        return None
    kind = "origin" if want_ori else "variety"
    bs = [b for b in P["beans"] if b["kind"] == kind and (not sp or b["species"] in sp)]
    if not bs:
        return None
    fl = t["f_sp"].format(x=", ".join(x.capitalize() for x in sp)) if sp else ""
    lines = [", ".join(b[lang] for b in bs)]
    if kind == "variety":
        n_ori = sum(1 for b in P["beans"] if b["kind"] == "origin" and (not sp or b["species"] in sp))
        if n_ori:
            lines.append(t["more_var"].format(n=n_ori))
    lines.append(t["note"].format(ex=bs[0][lang]))
    return {"kind": "local", "id": f"cat:{kind}", "title": t["t_var" if kind == "variety" else "t_ori"].format(f=fl, n=len(bs)),
            "lines": lines, "sources": [bean_label(b["id"]) for b in bs[:3]],
            "related": [t["ask_menu"].format(x=bs[0][lang]), t["ask_roast"].format(x=bs[1 if len(bs) > 1 else 0][lang])]}


P: dict = {}            # ข้อมูลที่โหลดแล้ว
_ENTRIES: list = []     # (alias, kind, id, weak) เรียงยาว→สั้น · weak = ชื่อกว้าง (ประเทศ) หลบให้ชื่อเจาะจงถ้าเจอคู่กัน


def load(data_dir: Path) -> dict:
    """โหลด json ทั้งสองไฟล์ · ไม่มีไฟล์เมนู = ใช้ไม่ได้ (คืน {})"""
    P.clear()
    _ENTRIES.clear()
    try:
        b = json.loads((data_dir / "pairings_beans.json").read_text(encoding="utf-8"))
        m = json.loads((data_dir / "pairings_menus.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return P
    P.update(roasts=b["roasts"], beans=b["beans"], menus=m["menus"])
    P["IMG"] = {}
    for name in ("images_menus.json", "images_beans.json"):
        try:
            for it in json.loads((data_dir / name).read_text(encoding="utf-8")).get("items", []):
                P["IMG"][it["id"]] = it
        except (OSError, ValueError):
            pass                                     # ยังไม่มีรูป ก็ตอบได้ตามเดิม แค่ไม่มีลักษณะ/รูป
    P["R"] = {r["id"]: r for r in P["roasts"]}
    P["B"] = {x["id"]: x for x in P["beans"]}
    P["M"] = {x["id"]: x for x in P["menus"]}
    ents = set()
    for kind, items in (("roast", P["roasts"]), ("bean", P["beans"]), ("menu", P["menus"])):
        for x in items:
            for a in [*x["aliases"], x["en"].split(" (")[0]]:
                a = a.strip().lower()
                if len(a) >= 3:
                    ents.add((a, kind, x["id"], False))
            for a in x.get("weak_aliases", []):
                ents.add((a.strip().lower(), kind, x["id"], True))
    _ENTRIES.extend(sorted(ents, key=lambda e: (-len(e[0]), e[0], e[1], e[2], e[3])))
    return P


# ---------------------------------------------------------------- จับชื่อในคำถาม
def _latin(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("0" <= ch <= "9")


def find(text: str) -> dict:
    """คืน {"roast": [...], "bean": [...], "menu": [...]} ตามลำดับที่พบ (ชื่อยาวก่อน ไม่ทับกัน)"""
    s = text.lower()
    taken = [False] * len(s)
    hits = []
    for alias, kind, id_, weak in _ENTRIES:
        start = 0
        latin = any(_latin(c) for c in alias)
        while True:
            i = s.find(alias, start)
            if i < 0:
                break
            j = i + len(alias)
            start = i + 1
            if latin and ((i > 0 and _latin(s[i - 1])) or (j < len(s) and _latin(s[j]))):
                continue
            if any(taken[i:j]):
                continue
            for k in range(i, j):
                taken[k] = True
            hits.append((i, kind, id_, weak))
    hits.sort()
    if any(w for *_, w in hits) and sum(1 for _, k, _, w in hits if k == "bean" and not w):
        hits = [h for h in hits if not (h[1] == "bean" and h[3])]   # "เอธิโอเปีย เยอกาเชฟ" = เยอกาเชฟ
    out = {"roast": [], "bean": [], "menu": []}
    for _, kind, id_, _ in hits:
        if id_ not in out[kind]:
            out[kind].append(id_)
    return out


# ---------------------------------------------------------------- กฎอนุมาน
def _clamp(x: int) -> int:
    return max(1, min(5, x))


def after_roast(bean: dict, roast_id: str) -> dict:
    d = P["R"][roast_id]["d"] or {}
    return {a: _clamp(bean[a] + d.get(a, 0)) for a in ATTRS}


def score(roast_id: str, menu_id: str, bean_id: str) -> dict:
    m, b = P["M"][menu_id], P["B"][bean_id]
    if roast_id == "green" or menu_id == "green-coffee-drink":
        ok = roast_id == "green" and menu_id == "green-coffee-drink"
        return {"verdict": "ok" if ok else ("green" if roast_id == "green" else "no"),
                "sm": 2 if ok else 0, "sb": 0, "fit": 0, "total": 4 if ok else 0, "adj": {}}
    sm = 2 if roast_id in m["roast_best"] else 1 if roast_id in m["roast_ok"] else 0
    sb = 2 if roast_id in b["roast_best"] else 1 if roast_id in b["roast_ok"] else 0
    adj = after_roast(b, roast_id)
    fit = sum(1 for a in ATTRS if m["want"][a][0] <= adj[a] <= m["want"][a][1])
    total = 2 * sm + 2 * sb + fit
    verdict = "no" if sm == 0 or sb == 0 or fit < 2 else "best" if total >= 8 else "ok" if total >= 5 else "no"
    return {"verdict": verdict, "sm": sm, "sb": sb, "fit": fit, "total": total, "adj": adj}


def rank_beans(menu_id: str, roast_id: str) -> list:
    """เมล็ดทั้งหมดเรียงตามคะแนน (มาก→น้อย แล้วตามลำดับในไฟล์)"""
    rows = [(score(roast_id, menu_id, b["id"]), i, b["id"]) for i, b in enumerate(P["beans"])]
    rows.sort(key=lambda r: (-r[0]["total"], r[1]))
    return [(bid, s) for s, _, bid in rows]


def best_roast(menu_id: str, bean_id: str) -> list:
    """ระดับคั่วเรียงตามคะแนนของคู่ เมนู×เมล็ด (ไม่รวม green)"""
    rows = [(score(r["id"], menu_id, bean_id), i, r["id"]) for i, r in enumerate(P["roasts"]) if r["id"] != "green"]
    rows.sort(key=lambda r: (-r[0]["total"], r[1]))
    return [(rid, s) for s, _, rid in rows]


def menus_for(bean_id: str, roast_id: str | None) -> list:
    """เมนูเรียงตามคะแนน · roast None = ใช้ระดับคั่วที่ดีที่สุดของแต่ละเมนู"""
    rows = []
    for i, m in enumerate(P["menus"]):
        if m["id"] == "green-coffee-drink":
            continue
        s = score(roast_id, m["id"], bean_id) if roast_id else best_roast(m["id"], bean_id)[0][1]
        rows.append((s, i, m["id"]))
    rows.sort(key=lambda r: (-r[0]["total"], r[1]))
    return [(mid, s) for s, _, mid in rows]


# ---------------------------------------------------------------- ข้อความ
def _n(x: dict, lang: str) -> str:
    return x[lang]


def _names(ids: list, table: str, lang: str, limit: int) -> str:
    t = T[lang]
    return t["sep"].join(_n(P[table][i], lang) for i in ids[:limit]) or t["none"]


def _short_roast(r: dict, lang: str) -> str:
    return r[lang].split(" (")[0] if lang == "th" else r[lang]


def bean_lists(menu_id: str, roast_id: str) -> tuple:
    ranked = rank_beans(menu_id, roast_id)
    best = [b for b, s in ranked if s["verdict"] == "best"][:6]
    ok = [b for b, s in ranked if s["verdict"] == "ok"][:4]
    avoid = [b for b, s in reversed(ranked) if s["verdict"] == "no"][:3]
    return best, ok, avoid


def _want(m: dict, a: str, lang: str) -> str:
    lo, hi = m["want"][a]
    lv = LEVEL[lang]
    return lv[lo] if lo == hi else T[lang]["range"].format(a=lv[lo], b=lv[hi])


def reasons(roast_id: str, menu_id: str, bean_id: str, lang: str) -> list:
    t, m, b, r = T[lang], P["M"][menu_id], P["B"][bean_id], P["R"][roast_id]
    if roast_id == "green":
        return [t["green"]]
    s = score(roast_id, menu_id, bean_id)
    mn, bn = _n(m, lang), _n(b, lang)
    roast_list = lambda ids: t["sep"].join(_short_roast(P["R"][i], lang) for i in ids)  # noqa: E731
    out = [t[f"r_menu{s['sm']}"].format(menu=mn, list=roast_list(m["roast_best"])),
           t[f"r_bean{s['sb']}"].format(bean=bn, list=roast_list(b["roast_best"]))]
    for a in ATTRS:
        v = s["adj"][a]
        ok = m["want"][a][0] <= v <= m["want"][a][1]
        key = "r_attr_ok" if ok else "r_attr_bad"
        out.append(t[key].format(attr=ATTR_NAME[lang][a], lv=LEVEL[lang][v], want=_want(m, a, lang)))
    return out


def _card(id_: str, title: str, lines: list, sources: list, lang: str) -> dict:
    return {"kind": "local", "id": f"pair:{id_}", "title": title,
            "lines": lines + [T[lang]["src_note"]], "sources": sources, "related": []}


# label ของ chunk ที่สร้างจาก build_md() — ต้องตรงกับหัวข้อในไฟล์
def menu_label(mid: str) -> str:
    m = P["M"][mid]
    return f"coffee/menus.md § {m['th']} ({m['en']}) — ระดับคั่วและเมล็ดที่เหมาะ"


def bean_label(bid: str) -> str:
    b = P["B"][bid]
    return f"coffee/beans.md § {b['th']} — {KIND['th'][b['kind']]}ที่เหมาะกับคั่วและเมนู"


def roast_label(rid: str) -> str:
    return f"coffee/pairings.md § ระดับคั่ว {P['R'][rid]['th']} — เมนูและเมล็ดที่เหมาะ"


def flavor_label(cat: str) -> str:
    return f"coffee/pairings.md § เมล็ดที่ให้กลิ่นหมวด {cat}"


# คำในไฟล์ .md (ไม่ใช้ชื่อ process ภาษาอังกฤษซ้ำ ๆ เพราะทำให้หัวข้อ Honey/Natural ใน processing.md ค้นเจอยากขึ้น)
PROCESS_TH = {"washed": "ล้างน้ำ", "natural": "ตากแห้งทั้งผล", "honey": "ฮันนี่", "pulped natural": "ฮันนี่แบบบราซิล",
              "wet-hulled": "สีเปลือกตอนเปียก", "monsooning": "ผึ่งลมมรสุม"}
MD_ATTR = {"acidity": "ระดับกรด", "body": "บอดี้", "sweetness": "ความหวาน"}

RULE_LABEL = "coffee/pairings.md § หลักการจับคู่ระดับคั่ว × เมนู × เมล็ด (วิธีอนุมาน)"


# ---------------------------------------------------------------- การ์ดแต่ละแบบ
def card_menu_roast(mid: str, rid: str, lang: str) -> dict:
    t, m, r = T[lang], P["M"][mid], P["R"][rid]
    if rid == "green" and mid != "green-coffee-drink":
        return _card(f"{mid}+{rid}", t["t_menu_roast"].format(menu=_n(m, lang), roast=_n(r, lang)),
                     [t["green"]], [menu_label(mid), roast_label(rid)], lang)
    sm = 2 if rid in m["roast_best"] else 1 if rid in m["roast_ok"] else 0
    v = VERDICT[lang]["best" if sm == 2 else "ok" if sm == 1 else "no"]
    best, ok, avoid = bean_lists(mid, rid)
    lines = [t["roast_for_menu"].format(menu=_n(m, lang), v=v)]
    if sm == 0:
        lines.append(t["r_menu0"].format(menu=_n(m, lang), list=t["sep"].join(
            _short_roast(P["R"][i], lang) for i in m["roast_best"])))
    lines += [t["best_beans"].format(list=_names(best, "B", lang, 6))]
    lines += [t["ok_beans"].format(list=_names(ok, "B", lang, 4))] if ok else []
    lines += [t["avoid_beans"].format(list=_names(avoid, "B", lang, 3))] if avoid else []
    lines.append(t["why"].format(why=m[f"why_{lang}"]))
    return _card(f"{mid}+{rid}", t["t_menu_roast"].format(menu=_n(m, lang), roast=_n(r, lang)),
                 lines, [menu_label(mid), roast_label(rid), RULE_LABEL], lang)


def card_triple(mid: str, rid: str, bid: str, lang: str) -> dict:
    t, m, r, b = T[lang], P["M"][mid], P["R"][rid], P["B"][bid]
    s = score(rid, mid, bid)
    lines = [VERDICT[lang][s["verdict"]]] + reasons(rid, mid, bid, lang)
    if s["verdict"] != "best":
        top = [x for x, sc in best_roast(mid, bid) if sc["verdict"] == "best"][:2]
        if top:
            lines.append(t["roasts_best"].format(list=t["sep"].join(_short_roast(P["R"][x], lang) for x in top)))
    lines.append(t["why"].format(why=m[f"why_{lang}"]))
    return _card(f"{mid}+{rid}+{bid}", t["t_triple"].format(bean=_n(b, lang), roast=_n(r, lang), menu=_n(m, lang)),
                 lines, [menu_label(mid), bean_label(bid), roast_label(rid), RULE_LABEL], lang)


def card_pair(mid: str, bid: str, lang: str) -> dict:
    t, m, b = T[lang], P["M"][mid], P["B"][bid]
    ranked = best_roast(mid, bid)
    lines = [t["per_roast"].format(roast=_short_roast(P["R"][rid], lang), v=VERDICT[lang][s["verdict"]])
             for rid, s in ranked if s["verdict"] != "no"][:4]
    if not lines:
        alt = [x for x, s in rank_beans(mid, P["M"][mid]["roast_best"][0]) if s["verdict"] == "best"][:4]
        lines = [VERDICT[lang]["no"], t["r_bean_menu0"].format(bean=_n(b, lang), menu=_n(m, lang)),
                 t["closest"].format(roast=_short_roast(P["R"][ranked[0][0]], lang))] \
            + ["· " + x for x in reasons(ranked[0][0], mid, bid, lang)] \
            + ([t["alt"].format(menu=_n(m, lang), list=_names(alt, "B", lang, 4))] if alt else [])
    lines.append(t["why"].format(why=m[f"why_{lang}"]))
    return _card(f"{mid}+{bid}", t["t_pair"].format(bean=_n(b, lang), menu=_n(m, lang)),
                 lines, [menu_label(mid), bean_label(bid), RULE_LABEL], lang)


def _menus_lines(bid: str, rid: str | None, lang: str) -> list:
    t = T[lang]
    ranked = menus_for(bid, rid)
    best = [x for x, s in ranked if s["verdict"] == "best"]
    ok = [x for x, s in ranked if s["verdict"] == "ok"]
    avoid = [x for x, s in reversed(ranked) if s["verdict"] == "no"]
    out = [t["menus_best"].format(list=_names(best, "M", lang, 10))]
    out += [t["menus_ok"].format(list=_names(ok, "M", lang, 5))] if ok else []
    out += [t["menus_avoid"].format(list=_names(avoid, "M", lang, 4))] if avoid else []
    return out


def card_bean_roast(bid: str, rid: str, lang: str) -> dict:
    t, b, r = T[lang], P["B"][bid], P["R"][rid]
    if rid == "green":
        lines = [t["green"]]
    else:
        sb = 2 if rid in b["roast_best"] else 1 if rid in b["roast_ok"] else 0
        lines = [t[f"r_bean{sb}"].format(bean=_n(b, lang), list=t["sep"].join(
            _short_roast(P["R"][i], lang) for i in b["roast_best"]))] + _menus_lines(bid, rid, lang)
    return _card(f"{bid}+{rid}", t["t_bean_roast"].format(bean=_n(b, lang), roast=_n(r, lang)),
                 lines, [bean_label(bid), roast_label(rid), RULE_LABEL], lang)


def _profile(b: dict, lang: str) -> str:
    t = T[lang]
    attrs = t["sep"].join(f"{ATTR_NAME[lang][a]}{'' if lang == 'th' else ' '}{LEVEL[lang][b[a]]}"
                          for a in (*ATTRS, "complexity"))
    return t["profile"].format(kind=KIND[lang][b["kind"]], attrs=attrs)


def card_bean(bid: str, lang: str) -> dict:
    t, b = T[lang], P["B"][bid]
    lines = [b[f"note_{lang}"]] + _look_line(bid, lang) + [_profile(b, lang), t["flavors"].format(list=", ".join(b["flavors"])),
             t["roasts_best"].format(list=t["sep"].join(_short_roast(P["R"][i], lang) for i in b["roast_best"]))]
    lines += _menus_lines(bid, None, lang)[:2]
    return _card(bid, t["t_bean"].format(bean=_n(b, lang)), lines, [bean_label(bid), RULE_LABEL], lang)


def card_menu(mid: str, lang: str) -> dict:
    t, m = T[lang], P["M"][mid]
    rs = lambda ids: t["sep"].join(_short_roast(P["R"][i], lang) for i in ids) or t["none"]  # noqa: E731
    lines = [m[f"recipe_{lang}"]] + _look_line(mid, lang) + [t["roasts_best"].format(list=rs(m["roast_best"])),
             t["roasts_ok"].format(list=rs(m["roast_ok"]))]
    for rid in m["roast_best"][:2]:
        best, _, _ = bean_lists(mid, rid)
        lines.append(t["per_roast"].format(roast=_short_roast(P["R"][rid], lang), v=_names(best, "B", lang, 5)))
    lines.append(t["why"].format(why=m[f"why_{lang}"]))
    return _card(mid, t["t_menu"].format(menu=_n(m, lang)), lines, [menu_label(mid), RULE_LABEL], lang)


def card_roast(rid: str, lang: str) -> dict:
    t, r = T[lang], P["R"][rid]
    menus = [m["id"] for m in P["menus"] if rid in m["roast_best"]]
    beans = [b["id"] for b in P["beans"] if rid in b["roast_best"]]
    lines = [r[f"note_{lang}"], t["menus_best"].format(list=_names(menus, "M", lang, 10)),
             t["best_beans"].format(list=_names(beans, "B", lang, 10))]
    return _card(rid, t["t_roast"].format(roast=_n(r, lang)), lines, [roast_label(rid), RULE_LABEL], lang)


def _look_line(id_: str, lang: str) -> list:
    it = P.get("IMG", {}).get(id_)
    return [T[lang]["look"].format(look=it[f"look_{lang}"])] if it and it.get(f"look_{lang}") else []


def card_look(kind: str, id_: str, lang: str) -> dict | None:
    """"ดัลโกน่าหน้าตาเป็นยังไง" · "ผลกาแฟ Geisha สีอะไร" → ลักษณะ + บอกว่ารูปคืออะไร (รูปแนบโดย images_for)"""
    it = P.get("IMG", {}).get(id_)
    if not it or not it.get(f"look_{lang}"):
        return None
    t = T[lang]
    x = P["M" if kind == "menu" else "B"][id_]
    lines = [it[f"look_{lang}"]]
    lines.append(t["photo"].format(subject=it[f"subject_{lang}"]) if it.get("file") and it.get(f"subject_{lang}")
                 else t["no_photo"].format(reason=(it.get("reason") or "—").split(" (")[0]))   # ตัดรายละเอียดคำค้นในวงเล็บ
    lines.append(x[f"recipe_{lang}"] if kind == "menu" else x[f"note_{lang}"])
    label = menu_label(id_) if kind == "menu" else bean_label(id_)
    return _card(f"look:{id_}", t["t_look"].format(name=_n(x, lang)), lines, [label], lang)


def answer_ids(question: str, card: dict | None, sources: list, limit: int = 3) -> list:
    """เมนู/เมล็ดที่คำตอบพูดถึง — สิ่งที่การ์ดพูดถึง → ชื่อในคำถาม (เฉพาะคำตอบ AI) → หัวข้อเมนู/เมล็ดใน ที่มา"""
    if not P:
        return []
    ids: list = []
    cid = (card or {}).get("id", "")
    if cid.startswith("pair:"):
        rest = cid[5:]
        if rest.startswith("flavor:"):
            ids += flavor_beans(rest[7:])[:limit]
        else:
            ids += [x for x in rest.removeprefix("look:").split("+") if x in P["M"] or x in P["B"]]
    elif not card:
        f = find(question)
        if f["menu"] or f["bean"]:
            return list(dict.fromkeys(f["menu"] + f["bean"]))   # คำถามระบุชื่อ → แนบเฉพาะที่ถาม
    rev = P.get("_LABEL_ID")
    if rev is None:
        rev = P["_LABEL_ID"] = {**{menu_label(m["id"]): m["id"] for m in P["menus"]},
                                **{bean_label(b["id"]): b["id"] for b in P["beans"]}}
    found = [rev[s] for s in sources or [] if s in rev]
    # คำตอบ AI ที่คำถามไม่ระบุชื่อ: เอาแค่หัวข้อแรกในที่มา (หัวข้อท้าย ๆ มักติดมาจากการค้นแบบหลวม · เจอ 4 ต.ค. 2569)
    ids += found if card else found[:1]
    return list(dict.fromkeys(ids))


def photo_links(ids: list, limit: int = 2) -> list:
    """ลิงก์ให้ผู้ใช้เปิดดูรูปที่เว็บต้นทาง (ไม่ได้เอารูปมาเก็บ) — จาก more_photos ใน data/images_*.json
    World Coffee Research (หน้าของพันธุ์นั้นจริง ตรวจชื่อแล้ว) หรือ Google Images (ตัวที่ไม่มีรูปในแอป)"""
    out = []
    for i in ids:
        mp = P.get("IMG", {}).get(i, {}).get("more_photos")
        x = P.get("M", {}).get(i) or P.get("B", {}).get(i)
        if mp and x:
            out.append({"id": i, "name_th": x["th"], "name_en": x["en"], "site": mp["site"], "url": mp["url"]})
        if len(out) >= limit:
            break
    return out


def images_for(question: str, card: dict | None, sources: list, limit: int = 3) -> list:
    """รูปที่แนบกับคำตอบ — ทั้งการ์ดตอบทันทีและคำตอบจาก AI · เฉพาะตัวที่มีไฟล์รูป"""
    imgs = P.get("IMG", {})
    if not imgs:
        return []
    out, seen = [], set()
    for i in answer_ids(question, card, sources, limit):
        it = imgs.get(i)
        if i in seen or not it or not it.get("file"):
            continue
        seen.add(i)
        out.append({"id": i, "kind": it["kind"], "file": it["file"], "width": it.get("width"), "height": it.get("height"),
                    "subject_th": it.get("subject_th", ""), "subject_en": it.get("subject_en", ""),
                    "credit": it.get("credit", ""), "license": it.get("license", ""),
                    "license_url": it.get("license_url"), "source_page": it.get("source_page", "")})
        if len(out) >= limit:
            break
    return out


def flavor_beans(flavor: str) -> list:
    return [b["id"] for b in P["beans"] if flavor in b["flavors"]]


def card_flavor(flavor: str, cat: str, lang: str) -> dict:
    t = T[lang]
    beans = flavor_beans(flavor)
    lines = [t["best_beans"].format(list=_names(beans, "B", lang, 10))]
    for bid in beans[:3]:
        b = P["B"][bid]
        lines.append(f"{_n(b, lang)}: " + t["roasts_best"].format(
            list=t["sep"].join(_short_roast(P["R"][i], lang) for i in b["roast_best"])))
    return _card(f"flavor:{flavor}", t["t_flavor"].format(flavor=flavor), lines, [flavor_label(cat)], lang)


# ---------------------------------------------------------------- ตัวตัดสินว่าจะตอบเองไหม
def answer(text: str, lang: str, flavor_cat: dict, stage: str) -> dict | None:
    """stage "early" = ก่อนหัวข้อตอบทันทีเดิม (ถามข้ามแกน ≥ 2 แกน หรือแกนเดียว+ถามแกนอื่น)
       stage "late"  = หลังหัวข้อเดิมไม่ตอบ (เมล็ดอย่างเดียว · กลิ่นในวงล้อ → เมล็ด)"""
    if not P or lang not in T or RX["block"].search(text):
        return None
    f = find(text)
    ms, rs, bs = f["menu"], f["roast"], f["bean"]
    if len(ms) > 1 or len(rs) > 1 or len(bs) > 1:
        return None                                  # เทียบหลายตัว → ให้ AI
    m, r, b = (ms or [None])[0], (rs or [None])[0], (bs or [None])[0]
    want_bean, want_roast = RX["bean_q"].search(text), RX["roast_q"].search(text)
    want_menu, want_fit = RX["menu_q"].search(text), RX["fit_q"].search(text)
    if stage == "early":
        if RX["look_q"].search(text) and not r and bool(m) != bool(b):
            c = card_look("menu" if m else "bean", m or b, lang)
            if c:
                return c
        if m and r and b:
            return card_triple(m, r, b, lang)
        if m and r:
            return card_menu_roast(m, r, lang)
        if m and b:
            return card_pair(m, b, lang)
        if b and r and (want_menu or want_fit):
            return card_bean_roast(b, r, lang)
        if m and (want_bean or want_roast):
            return card_menu(m, lang)
        if b and not m and not r and (want_menu or want_roast):
            return card_bean(b, lang)
        if r and not m and not b and (want_menu or want_bean):
            return card_roast(r, lang)
        return None
    if b and not m and not r and (want_menu or want_roast or want_fit or RX["flavor_q"].search(text)):
        return card_bean(b, lang)
    if not (m or r or b) and want_bean:
        for name, cat in sorted(flavor_cat.items(), key=lambda x: (-len(x[0]), x[0])):
            if name in P.get("good_flavors", ()) and re.search(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", text, re.I):
                return card_flavor(name, cat, lang)
    return None


# ---------------------------------------------------------------- ฐานความรู้ (สร้างไฟล์ .md)
def _roast_list(ids: list, lang: str = "th") -> str:
    return ", ".join(P["R"][i][lang] for i in ids) or "—"


def _md_sources(x: dict) -> list:
    extra = P["IMG"].get(x["id"], {}).get("look_sources", [])
    return list(dict.fromkeys([*x["sources"], *extra]))


def build_md(flavors: dict, wheel_cats: dict) -> dict:
    """คืน {ชื่อไฟล์: เนื้อหา} — menus.md, beans.md, pairings.md · flavors = data/flavors.json · wheel_cats = ชื่อกลิ่น→หมวด"""
    head = "<!-- สร้างอัตโนมัติจาก data/pairings_*.json ด้วย python make_pairings_md.py — อย่าแก้ไฟล์นี้ตรง ๆ -->"
    lv = LEVEL["th"]
    menus = ["# เมนูกาแฟ ระดับคั่วและเมล็ดที่เหมาะ", "", head, ""]
    for m in P["menus"]:
        menus.append(f"## {menu_label(m['id']).split(' § ', 1)[1]}")
        menus.append(f"{m['th']} หรือ {m['en']} ({', '.join(m['aliases'][:4])}) · ส่วนผสม: {m['recipe_th']}")
        menus.append(f"เหตุผล: {m['why_th']}")
        if P["IMG"].get(m["id"], {}).get("look_th"):
            menus.append(f"ลักษณะหน้าตา: {P['IMG'][m['id']]['look_th']}")
        menus.append(f"ระดับคั่วที่แนะนำ: {_roast_list(m['roast_best'])} · ใช้ได้: {_roast_list(m['roast_ok'])}")
        # ใช้คำว่า "ระดับกรด" แทน "ความเปรี้ยว" — หัวข้อเมนูมีหลายสิบหัวข้อ ถ้าใช้คำเดียวกับคำถาม "กาแฟเปรี้ยวต่ำ"
        # จะดึงผลค้นไปที่เมนูแทนแหล่งปลูก (วัดจาก bench RAG)
        menus.append("คุณสมบัติกาแฟที่เมนูนี้ต้องการ: " + ", ".join(
            f"{MD_ATTR[a]} {_want(m, a, 'th')}" for a in ATTRS))
        for rid in [*m["roast_best"], *m["roast_ok"]]:
            if rid == "green":
                continue
            best, ok, avoid = bean_lists(m["id"], rid)
            menus.append(f"- {m['th']} คั่ว{P['R'][rid]['th']}: เมล็ดที่แนะนำ {_names(best, 'B', 'th', 6)}"
                         f" · ใช้ได้ {_names(ok, 'B', 'th', 4)} · ไม่แนะนำ {_names(avoid, 'B', 'th', 3)}")
        menus.append("แหล่งอ้างอิง: " + ", ".join(_md_sources(m)))
        menus.append("")

    beans = ["# เมล็ดกาแฟ (สายพันธุ์และแหล่งปลูก) กับระดับคั่วและเมนูที่เหมาะ", "", head, ""]
    for b in P["beans"]:
        beans.append(f"## {bean_label(b['id']).split(' § ', 1)[1]}")
        beans.append(f"{b['th']} ({b['en']}) · {b['note_th']}")
        if P["IMG"].get(b["id"], {}).get("look_th"):
            beans.append(f"ลักษณะที่มองเห็น: {P['IMG'][b['id']]['look_th']}")
        beans.append(f"{_profile(b, 'th')} · สปีชีส์ {b['species']} · การแปรรูปที่พบบ่อย "
                     f"{', '.join(PROCESS_TH.get(x, x) for x in b['process'])}")
        if b.get("varieties"):
            beans.append("สายพันธุ์ที่ปลูกมาก: " + ", ".join(P["B"][v]["th"] for v in b["varieties"] if v in P["B"]))
        beans.append("กลิ่นรสในวงล้อที่พบบ่อย: " + ", ".join(b["flavors"]))
        beans.append(f"ระดับคั่วที่ดึงจุดเด่นได้ดี: {_roast_list(b['roast_best'])} · ใช้ได้: {_roast_list(b['roast_ok'])}")
        for line in _menus_lines(b["id"], None, "th"):
            beans.append(f"- {b['th']} {line}")
        beans.append("แหล่งอ้างอิง: " + ", ".join(_md_sources(b)))
        beans.append("")

    pair = ["# การจับคู่ระดับคั่ว × เมนู × เมล็ด", "", head, ""]
    pair.append(f"## {RULE_LABEL.split(' § ', 1)[1]}")
    pair.append("ไม่มีมาตรฐานสากลที่กำหนดทุกคู่ของระดับคั่ว เมนู และเมล็ดไว้ คำแนะนำในฐานความรู้นี้จึงอนุมานจากคุณสมบัติ"
                " 3 อย่างรวมกัน: (1) ระดับคั่วอยู่ในช่วงที่แนะนำของเมนูหรือไม่ (2) ระดับคั่วอยู่ในช่วงที่ดึงจุดเด่นของเมล็ดหรือไม่"
                " (3) ความเปรี้ยว บอดี้ และความหวานของเมล็ดหลังคั่ว ตรงกับที่เมนูต้องการหรือไม่"
                " คั่วอ่อนเพิ่มความเปรี้ยว ลดบอดี้ คั่วเข้มลดความเปรี้ยว เพิ่มบอดี้ และคั่วเข้มมากลดความหวาน"
                " เมนูนมต้องการบอดี้หนัก เปรี้ยวต่ำ ส่วนเมนูที่ผสมโทนิค น้ำผลไม้ หรือน้ำมะพร้าว ต้องการกาแฟที่สดใสและมีกลิ่นผลไม้"
                " ผลมี 3 ระดับ คือ แนะนำ ใช้ได้ และไม่แนะนำ เมล็ดสารที่ยังไม่คั่วใช้ได้เฉพาะเครื่องดื่มสารสกัดกาแฟเขียว")
    pair.append("")
    for r in P["roasts"]:
        pair.append(f"## {roast_label(r['id']).split(' § ', 1)[1]}")
        pair.append(f"{r['th']} ({r['en']}) อุณหภูมิ {r['temp']} · {r['note_th']} · ชื่อเรียกอื่น {', '.join(r['aliases'])}")
        if r["d"]:
            pair.append("ผลต่อรสเทียบกับคั่วกลาง: " + ", ".join(
                f"{ATTR_NAME['th'][a]}{'เพิ่มขึ้น' if r['d'][a] > 0 else 'ลดลง' if r['d'][a] < 0 else 'เท่าเดิม'}" for a in ATTRS))
        menus_b = [m["id"] for m in P["menus"] if r["id"] in m["roast_best"]]
        menus_o = [m["id"] for m in P["menus"] if r["id"] in m["roast_ok"]]
        beans_b = [b["id"] for b in P["beans"] if r["id"] in b["roast_best"]]
        pair.append(f"เมนูที่แนะนำ: {_names(menus_b, 'M', 'th', 99)}")
        pair.append(f"เมนูที่ใช้ได้: {_names(menus_o, 'M', 'th', 99)}")
        pair.append(f"เมล็ดที่ดึงจุดเด่นได้ดีที่ระดับนี้: {_names(beans_b, 'B', 'th', 99)}")
        pair.append("แหล่งอ้างอิง: https://en.wikipedia.org/wiki/Coffee_roasting")
        pair.append("")
    by_cat: dict = {}
    for name, cat in wheel_cats.items():
        if flavors.get(name, {}).get("kind") == "good":
            by_cat.setdefault(cat, []).append(name)
    for cat, names in by_cat.items():
        pair.append(f"## {flavor_label(cat).split(' § ', 1)[1]}")
        for name in names:
            pair.append(f"- {name}: {_names(flavor_beans(name), 'B', 'th', 99)}")
        pair.append("")
    return {"menus.md": "\n".join(menus), "beans.md": "\n".join(beans), "pairings.md": "\n".join(pair)}
