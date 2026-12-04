"""รายการไฟล์หน้าเว็บที่แอปเสิร์ฟ (server.py) และที่เว็บ build ก๊อป (web/build.py) — รายการเดียว ใช้ร่วมกัน (plan §4.9 R6)
ระบุทีละไฟล์เท่านั้น (ไม่ใช้ glob/โฟลเดอร์ → กัน path traversal และกันลืมไฟล์) · path = ที่อยู่ใน URL · ไฟล์จริงอยู่ใน ui/
"""
JS = "application/javascript; charset=utf-8"

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/i18n.js": ("i18n.js", JS),
    "/panels.js": ("panels.js", JS),
    "/barista.js": ("barista.js", JS),
    "/barista_data.js": ("barista_data.js", JS),
    "/tea_data.js": ("tea_data.js", JS),                  # ลูกโลกชา (สร้างจาก make_barista_data.py)
    "/coffee_data.js": ("coffee_data.js", JS),            # ลูกโลกกาแฟ
    "/globe.js": ("globe.js", JS),                        # ลูกโลก 3D (ES module · โหลดตอนกดปุ่ม)
    "/machines_data.js": ("machines_data.js", JS),        # v11 เครื่องชง 5 แบบ (สร้างจาก make_machines_data.py)
    "/brewcalc.js": ("brewcalc.js", JS),                  # v11 หาค่าผสม + แก้รส (ไม่ใช้ AI)
    "/brew3d/core.js": ("brew3d/core.js", JS),            # v11 เครื่องชง 3D ลอยหน้าแชท (ES module · โหลดตอนใช้)
    "/brew3d/labels.js": ("brew3d/labels.js", JS),        # v11.1 วางป้ายเส้นชี้
    "/brew3d/moka.js": ("brew3d/moka.js", JS),
    "/brew3d/espresso.js": ("brew3d/espresso.js", JS),
    "/brew3d/drip.js": ("brew3d/drip.js", JS),
    "/brew3d/frenchpress.js": ("brew3d/frenchpress.js", JS),
    "/brew3d/aeropress.js": ("brew3d/aeropress.js", JS),
    "/vendor/three/three.module.js": ("vendor/three/three.module.js", JS),   # three.js r187 (MIT) — ล็อกเวอร์ชัน
    "/vendor/three/three.core.js": ("vendor/three/three.core.js", JS),
    "/vendor/three/OrbitControls.js": ("vendor/three/OrbitControls.js", JS),
    "/vendor/world_110m.js": ("vendor/world_110m.js", JS),                   # Natural Earth (public domain)
    "/vendor/earth-nasa-2048.jpg": ("vendor/earth-nasa-2048.jpg", "image/jpeg"),   # NASA (public domain)
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}

# ไฟล์ที่เว็บ build ก๊อปตรง ๆ (index.html ประกอบแยกใน build.py)
WEB_COPY = sorted({name for name, _ in STATIC.values() if name != "index.html"})
