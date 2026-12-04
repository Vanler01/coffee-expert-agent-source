"""คลังคำถามพร้อมเฉลย — ใช้วัดผลแบบไม่กินโควตา (python bench.py และ tests/test_quick.py)

แนวเดียวกับ KitchenFlow selftest/corpus.js: เฉลยเขียนตาม "ที่ควรเป็น" ไม่ใช่ตามที่โค้ดทำได้
ข้อที่ยังพลาดคือสิ่งที่ต้องแก้ต่อ

รูปแบบ: (คำถาม, ภาษา UI, เส้นทางที่ควรไป, หัวข้อในฐานความรู้ที่ RAG ควรค้นเจอใน 3 อันดับแรก)
    เส้นทาง = id ของหัวข้อตอบทันที · "calc:<วิธีชง>" = เครื่องคิดสูตร · None = ส่งให้ AI agent
    หัวข้อ = ต้นชื่อหัวข้อ (## ...) ในไฟล์ data/coffee/*.md
"""

CORPUS = [
    # ---- ตอบทันที: คำถามข้อมูลตรง ๆ ภาษาไทย
    ("เกอิชาจากปานามาปลูกที่ความสูงเท่าไหร่", "th", "geisha", "Geisha"),
    ("คั่วระดับไหนเหมาะกับลาเต้", "th", "pair:latte", "Medium-Dark Roast"),
    ("ทำคาปูชิโน่ควรใช้กาแฟคั่วแบบไหน", "th", "pair:cappuccino", "Medium-Dark Roast"),
    ("โรบัสต้ากับอาราบิก้าต่างกันยังไง", "th", "species", "สปีชีส์หลัก"),
    ("อยากชงโคลด์บรูว์ ใช้อัตราส่วนเท่าไหร่", "th", "coldbrew", "Cold Brew"),
    ("กาแฟไทยปลูกที่ไหนบ้าง", "th", "thailand", "ประเทศไทย"),
    ("Natural process ต่างจาก Washed ยังไง", "th", "process-compare", "Natural"),
    ("First Crack กับ Second Crack เกิดที่กี่องศา", "th", "cracks", "First Crack"),
    ("เอสเปรสโซควรใช้อัตราส่วนและเวลาสกัดเท่าไหร่", "th", "espresso", "Espresso"),
    ("คั่วเสร็จแล้วต้องพักเมล็ดกี่วันก่อนชง", "th", "degassing", "การพักเมล็ด"),
    ("V60 ใช้น้ำกี่องศา", "th", "pourover", "Pour-over"),
    ("French Press ต้องแช่กี่นาที", "th", "frenchpress", "French Press"),
    ("ใช้ moka pot ยังไง", "th", "moka", "Moka Pot"),
    ("aeropress ใช้น้ำกี่องศา", "th", "aeropress", "AeroPress"),
    ("ชงกาแฟใช้น้ำกี่องศาดี", "th", "water", "อุณหภูมิน้ำ"),
    ("กาแฟที่ชงออกมาเปรี้ยวเกิน แก้ยังไง", "th", "troubleshoot", "การแก้ปัญหา"),
    ("ชงแล้วขมมาก ต้องปรับอะไร", "th", "troubleshoot", "การแก้ปัญหา"),
    ("ต้องบดละเอียดแค่ไหน", "th", "grind", "การบด"),
    ("กาแฟคั่วเข้มมีคาเฟอีนมากกว่าไหม", "th", "caffeine-roast", "ความเข้าใจผิด"),
    ("โรบัสต้ามีคาเฟอีนเท่าไหร่", "th", "caffeine", "เงื่อนไขการปลูกโรบัสต้า"),
    ("SHB คืออะไร", "th", "grades", "ระบบเกรด"),
    ("Honey process คืออะไร", "th", "honey", "Honey"),
    ("กาแฟเอธิโอเปียรสชาติเป็นยังไง", "th", "ethiopia", "เอธิโอเปีย"),
    ("กาแฟบราซิลปลูกที่ความสูงเท่าไหร่", "th", "brazil", "บราซิล"),
    ("Catimor คืออะไร", "th", "catimor", "Catimor"),
    ("ระดับการคั่วมีกี่ระดับ", "th", "roast-levels", "Light Roast"),
    ("เก็บเมล็ดกาแฟในตู้เย็นได้ไหม", "th", "degassing", "การพักเมล็ด"),
    ("cold brew ratio", "th", "coldbrew", "Cold Brew"),

    # ---- เครื่องคิดสูตรชง
    ("กาแฟ 20 กรัม ดริป ใช้น้ำเท่าไหร่", "th", "calc:pourover", "Pour-over"),
    ("น้ำ 500 มล. V60 ใช้กาแฟกี่กรัม", "th", "calc:pourover", "Pour-over"),
    ("cold brew 100g", "th", "calc:coldbrew", "Cold Brew"),
    ("espresso 18g", "en", "calc:espresso", "Espresso"),
    ("french press with 30 g coffee, how much water?", "en", "calc:frenchpress", "French Press"),
    ("ชงเอสเปรสโซ ได้น้ำกาแฟ 36 กรัม ต้องกดกี่วินาที แรงดันเท่าไหร่", "th", "calc:espresso", "Espresso"),
    ("ristretto 18 กรัม ได้กี่กรัม", "th", "calc:ristretto", "Espresso"),
    ("lungo 18g", "en", "calc:lungo", "Espresso"),
    ("ดริป 2 แก้ว แก้วละ 200 มล. ใช้กาแฟกี่กรัม", "th", "calc:pourover", "Pour-over"),
    ("ชง 2 แก้ว ดริป ใช้กาแฟกี่กรัม", "th", "pourover", "Pour-over"),
    ("moka pot น้ำ 200 มล. ใช้กาแฟกี่กรัม", "th", "calc:moka", "Moka Pot"),
    ("moka pot 3 ถ้วย ใช้กาแฟเท่าไหร่", "th", "calc:moka", "Moka Pot"),
    ("กาแฟตุรกี 2 ถ้วย ใช้กาแฟกี่กรัม", "th", "calc:turkish", "กาแฟตุรกี"),
    ("กาแฟตุรกีชงยังไง", "th", "turkish", "กาแฟตุรกี"),
    ("หัวเชื้อ cold brew 200 มล. ผสมน้ำเท่าไหร่", "th", "calc:coldbrew-dilute", "การเจือจาง"),
    ("เอสเปรสโซ 2 ช็อต ใช้กาแฟเท่าไหร่", "th", "calc:espresso", "ขนาดช็อต"),
    ("แต่ละวิธีชงใช้แรงดันกี่บาร์", "th", "pressure", "แรงดันของแต่ละ"),
    ("How much pressure does a moka pot use?", "en", "moka", "Moka Pot"),
    ("AeroPress ใช้แรงดันเท่าไหร่", "th", "aeropress", "AeroPress"),

    # ---- holdout รอบ 2 ต.ค. 2569 (ถามโดยไม่ได้ดูโค้ด แล้วค่อยแก้ข้อที่พลาด)
    ("ลาเต้เย็นใช้เมล็ดคั่วอะไรดี", "th", "pair:iced-latte", "Medium-Dark Roast"),
    ("ดริปใช้เวลากี่นาที", "th", "pourover", "Pour-over"),
    ("อยากชงกาแฟ 15 กรัม แบบ french press", "th", "calc:frenchpress", "French Press"),
    ("ทำ cold brew น้ำ 1 ลิตร ใช้กาแฟเท่าไหร่", "th", "calc:coldbrew", "Cold Brew"),
    ("Moka pot ต้องอัดกาแฟไหม", "th", "moka", "Moka Pot"),
    ("กาแฟดอยช้างเป็นพันธุ์อะไร", "th", "thailand", "ประเทศไทย"),
    ("เมล็ดกาแฟคั่วแล้วเก็บได้นานแค่ไหน", "th", "degassing", "การพักเมล็ด"),
    ("espresso ไหลเร็วเกินไปทำไง", "th", "espresso", "Espresso"),
    ("อาราบิก้าปลูกที่ความสูงเท่าไหร่", "th", "arabica-grow", "เงื่อนไขการปลูกอาราบิก้า"),
    ("How much coffee for 500 ml of cold brew?", "en", "calc:coldbrew", "Cold Brew"),
    ("What is Yirgacheffe like?", "en", "ethiopia", "เอธิโอเปีย"),
    ("Is honey process sweeter?", "en", "honey", "Honey"),
    ("กาแฟขี้ชะมดคืออะไร", "th", None, None),
    ("คาเฟอีนในกาแฟ 1 แก้วมีเท่าไหร่", "th", None, None),

    # ---- ตอบทันที: ภาษาอังกฤษ
    ("At what altitude is Panama Geisha grown?", "en", "geisha", "Geisha"),
    ("Which roast level works best for a latte?", "en", "pair:latte", "Medium-Dark Roast"),
    ("Where is coffee grown in Thailand?", "en", "thailand", "ประเทศไทย"),
    ("How is Robusta different from Arabica?", "en", "species", "สปีชีส์หลัก"),
    ("What ratio should I use for cold brew?", "en", "coldbrew", "Cold Brew"),
    ("How long should beans rest after roasting?", "en", "degassing", "การพักเมล็ด"),
    ("My espresso tastes too sour", "en", "troubleshoot", "การแก้ปัญหา"),

    # ---- ต้องคิด/อธิบาย/หลายเรื่อง → AI agent
    ("อยากได้กาแฟที่ไม่เปรี้ยว บอดี้หนัก แนะนำอะไรดี", "th", None, "อินโดนีเซีย"),
    ("ทำไมกาแฟเคนยาถึงมีรสลูกเกดดำ", "th", None, "เคนยา"),
    ("กาแฟสุมาตราทำไมมีกลิ่นดิน", "th", None, "Wet-hulled"),
    ("ทำไมคั่วอ่อนถึงเปรี้ยวกว่าคั่วเข้ม", "th", None, "Light Roast"),
    ("Cold brew กับ French press ต่างกันยังไง", "th", None, "Cold Brew"),
    ("ช่วยอธิบาย Maillard reaction หน่อย", "th", None, "สิ่งที่เกิดขึ้นระหว่างการคั่ว"),
    ("ภาวะโลกร้อนมีผลกับกาแฟยังไง", "th", None, "ผลกระทบจากการเปลี่ยนแปลง"),
    ("กาแฟดริปซองยี่ห้อไหนอร่อย", "th", None, None),
    ("ดื่มกาแฟวันละกี่แก้วถึงจะดีต่อสุขภาพ", "th", None, None),
    ("Why do Kenyan coffees taste like blackcurrant?", "en", None, "เคนยา"),
    ("I want a low-acid, full-bodied coffee — what do you suggest?", "en", None, "อินโดนีเซีย"),
    ("How does climate change affect coffee farming?", "en", None, "ผลกระทบจากการเปลี่ยนแปลง"),
    ("Why are high-grown coffees more acidic?", "en", None, "ทำไมความสูง"),
    ("Can I put honey in my coffee?", "en", None, None),
    ("สวัสดีครับ", "th", None, None),
    ("ขอบคุณมาก", "th", None, None),

    # ---- กลิ่นรสจากวงล้อ (ปุ่ม "ถามเพิ่มเติม" ในป๊อปอัป) → AI ต้องค้นเจอหมวดนั้นใน flavors.md
    ("กาแฟที่ให้กลิ่นรส BLUEBERRY มักมาจากแหล่งไหน สายพันธุ์อะไร และคั่วระดับไหน", "th", "pair:flavor:BLUEBERRY", "กลิ่นรสหมวด FRUITY"),
    ("กาแฟที่ให้กลิ่นรส JASMINE มักมาจากแหล่งไหน สายพันธุ์อะไร และคั่วระดับไหน", "th", "pair:flavor:JASMINE", "กลิ่นรสหมวด FLORAL"),
    ("กาแฟที่ให้กลิ่นรส PHENOLIC มักมาจากแหล่งไหน สายพันธุ์อะไร และคั่วระดับไหน", "th", None, "กลิ่นรสหมวด OTHER"),
    ("Which coffees taste of DARK CHOCOLATE?", "en", "pair:flavor:DARK CHOCOLATE", "กลิ่นรสหมวด NUTTY/COCOA"),
    ("กลิ่นยางในกาแฟมาจากอะไร", "th", None, "กลิ่นรสหมวด OTHER"),

    # ---- จับคู่ คั่ว × เมนู × เมล็ด (pairings.py · 4 ต.ค. 2569)
    ("Geisha ทำลาเต้ได้ไหม", "th", "pair:latte+geisha", None),
    ("Can I use Geisha for a latte?", "en", "pair:latte+geisha", None),
    ("เมล็ดเอธิโอเปียเหมาะกับเมนูอะไร", "th", "pair:heirloom", None),
    ("เอธิโอเปีย เยอกาเชฟ ทำลาเต้ได้ไหม", "th", "pair:latte+yirgacheffe", None),
    ("กาแฟอินโดนีเซียเหมาะกับเมนูอะไร", "th", "pair:sumatra", None),
    ("กาแฟเอธิโอเปียปลูกที่ความสูงเท่าไหร่", "th", "ethiopia", None),
    ("Geisha กับ Bourbon อันไหนทำลาเต้ดีกว่า", "th", None, None),
    ("ทำไม Geisha ไม่เหมาะกับลาเต้", "th", None, None),

    # ---- หน้าตา/ลักษณะ + รูป (v6 · 4 ต.ค. 2569)
    ("ดัลโกน่าหน้าตาเป็นยังไง", "th", "pair:look:dalgona", None),
    ("What does an affogato look like?", "en", "pair:look:affogato", None),
    ("ขอดูรูปกาแฟไข่เวียดนาม", "th", "pair:look:egg-coffee", None),
    ("เบรเวหน้าตาเป็นยังไง", "th", "pair:look:breve", None),
    ("ผลกาแฟพันธุ์ Bourbon สีอะไร", "th", "pair:look:bourbon", None),
    ("Maragogipe เมล็ดลักษณะยังไง", "th", "pair:look:maragogipe", None),
    ("รูปแบบการชงกาแฟมีกี่แบบ", "th", None, None),
    ("Geisha ทำลาเต้หน้าตาเป็นยังไง", "th", "pair:latte+geisha", None),
    ("ภาพรวมของการคั่วกาแฟ", "th", None, None),

    # ---- ภาษาอื่น: ตอบทันทีเฉพาะไทย/อังกฤษ ที่เหลือให้ agent แปลจากฐานความรู้
    ("Quale tostatura è migliore per il cappuccino?", "it", None, "Medium-Dark Roast"),
    ("巴拿马瑰夏种植在多高的海拔？", "zh", None, None),

    # ---- v10 ชา/มัทฉะ/การเสิร์ฟ (ส่ง AI · RAG ต้องเจอหัวข้อใน tea.md / serving.md)
    ("มัทฉะคืออะไร ต่างจากชาเขียวธรรมดายังไง", "th", None, "มัทฉะ Matcha คืออะไร"),
    ("ceremonial grade matcha มีมาตรฐานจริงไหม", "th", None, "เกรดมัทฉะ"),
    ("usucha กับ koicha ใช้ผงกี่กรัม น้ำเท่าไหร่", "th", None, "Usucha กับ Koicha"),
    ("วิธีตีมัทฉะด้วย chasen ทำยังไง", "th", None, "วิธีตีมัทฉะ"),
    ("ต้องแช่ chasen ก่อนใช้ไหม ดูแลยังไง", "th", None, "วิธีใช้และดูแล chasen"),
    ("ชงเซ็นฉะใช้น้ำกี่องศา", "th", None, "ชาเขียวญี่ปุ่น Sencha"),
    ("ชาไทยสีส้มมาจากอะไร", "th", None, "สีส้มของชาไทย"),
    ("Earl Grey คือชาอะไร ทำไมชื่อนี้", "th", None, "Earl Grey"),
    ("ชามีคาเฟอีนมากกว่ากาแฟไหม", "th", None, "คาเฟอีนในชา"),
    ("ทำไมบางภาษาเรียกชาว่า tea บางภาษาเรียก cha", "th", None, "คำว่า cha กับ te"),
    ("masala chai ใส่เครื่องเทศอะไรบ้าง", "th", None, "มาซาลาชาย"),
    ("What is the difference between usucha and koicha?", "en", None, "Usucha กับ Koicha"),
    ("How hot should I steam milk for a latte?", "en", None, "อุณหภูมินมนึ่ง"),
    ("วิธีเทลาเต้อาร์ตรูปหัวใจ", "th", None, "ลาเต้อาร์ตเบื้องต้น"),
    ("third wave coffee คืออะไร", "th", None, "คลื่นกาแฟ"),
    ("คาปูชิโน่แก้วปกติกี่ ml", "th", None, "ขนาดแก้วเครื่องดื่มเอสเปรสโซ"),
    # ---- v10 คำถามกาแฟที่มีคำว่าชา/นม — ต้องยังเจอหัวข้อกาแฟเดิม (RV-4-09)
    ("ชาเขียวกาแฟหรือ dirty matcha ใช้กาแฟคั่วแบบไหน", "th", "pair:matcha-espresso", None),
    # ---- v10.1 สารกาแฟ / การเก็บ / แปรรูปชา / แหล่งปลูกชา (RAG ต้องเจอหัวข้อใน green_beans.md · storage.md · tea.md)
    ("สารกาแฟที่ดีควรมีความชื้นกี่เปอร์เซ็นต์", "th", None, "ความชื้นของสารกาแฟ"),
    ("สารกาแฟก่อนคั่วมีกลิ่นอะไร", "th", None, "กลิ่นของสารกาแฟ"),
    ("What are primary and secondary defects in green coffee?", "en", None, "ข้อบกพร่องของสารกาแฟ"),
    ("เมล็ดกาแฟคั่วแล้วเก็บได้กี่สัปดาห์", "th", "degassing", None),   # การ์ดพักเมล็ด+การเก็บ ตอบได้ทันที
    ("เก็บกาแฟในช่องแข็งดีไหม", "th", None, "เก็บกาแฟในตู้เย็นหรือช่องแข็ง"),
    ("ชาแปรรูปยังไง ผึ่ง นวด ออกซิเดชัน", "th", None, "ขั้นตอนการแปรรูปชา"),
    ("โฮจิฉะคั่วยังไง", "th", None, "การคั่วชา"),
    ("How should I store matcha and green tea?", "en", None, "การเก็บรักษาใบชา"),
    ("ชาอัสสัมกับชาจีนต่างกันยังไง ต้นชาสองสายพันธุ์", "th", None, "ต้นชา 2 สายพันธุ์"),
]
