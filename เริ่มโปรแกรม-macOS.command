#!/bin/bash
# Coffee Expert Agent — ตัวเริ่มโปรแกรมสำหรับ macOS
# วิธีใช้: ดับเบิลคลิกไฟล์นี้ (ถ้าเปิดไม่ได้ ให้คลิกขวา > Open แล้วกด Open อีกครั้ง)

cd "$(dirname "$0")" || exit 1

echo "============================================================"
echo "  Coffee Expert Agent — ผู้ช่วยตอบคำถามเรื่องกาแฟ"
echo "============================================================"
echo

# ---------- 1. หา Python 3.10 ขึ้นไป ----------
PY=""
for candidate in python3 python3.13 python3.12 python3.11 python3.10 /usr/bin/python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
        if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then
            PY="$candidate"; break
        fi
    fi
done

if [ -z "$PY" ]; then
    echo "  ไม่พบ Python เวอร์ชัน 3.10 ขึ้นไปในเครื่องนี้"
    echo
    echo "  วิธีติดตั้ง เลือกอย่างใดอย่างหนึ่ง"
    echo "    1) เปิด https://www.python.org/downloads/macos/ แล้วโหลดตัวติดตั้งมาลง"
    echo "    2) ถ้ามี Homebrew อยู่แล้ว พิมพ์ในเทอร์มินัลว่า:  brew install python"
    echo
    echo "  ลงเสร็จแล้วดับเบิลคลิกไฟล์นี้ใหม่อีกครั้ง"
    echo
    read -r -p "  กด Enter เพื่อปิดหน้าต่าง..."
    exit 1
fi

echo "  พบ Python: $($PY --version)"

# ---------- 2. เตรียม virtual environment (ทำครั้งแรกครั้งเดียว) ----------
if [ ! -x ".venv/bin/python" ]; then
    echo "  กำลังติดตั้งครั้งแรก อาจใช้เวลาสัก 1-2 นาที โปรดรอ..."
    rm -rf .venv
    "$PY" -m venv .venv || { echo "  สร้าง virtual environment ไม่สำเร็จ"; read -r -p "  กด Enter..."; exit 1; }
    ./.venv/bin/python -m pip install --quiet --upgrade pip
    ./.venv/bin/python -m pip install --quiet -r requirements.txt \
        || { echo "  ติดตั้งไลบรารีไม่สำเร็จ ตรวจว่าเครื่องต่ออินเทอร์เน็ตอยู่"; read -r -p "  กด Enter..."; exit 1; }
    echo "  ติดตั้งเรียบร้อย"
fi

# ---------- 3. เปิดหน้าแชท ----------
echo
./.venv/bin/python server.py

echo
read -r -p "  โปรแกรมปิดแล้ว กด Enter เพื่อปิดหน้าต่าง..."
