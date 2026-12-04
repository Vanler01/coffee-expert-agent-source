"""Perception — Multi-modal fusion: รวม Text / Camera (ภาพ) / Audio (transcript) / Sensors ให้เป็น input ชุดเดียว"""
import base64
import json
from dataclasses import dataclass, field
from pathlib import Path

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


@dataclass
class Percept:
    text: str
    images: list[Path] = field(default_factory=list)       # Camera
    audio: list[Path] = field(default_factory=list)        # Audio (ไฟล์ transcript .txt)
    sensors: list[Path] = field(default_factory=list)      # Sensors (ไฟล์ .json)

    def modalities(self) -> list[str]:
        found = ["text"]
        for name, items in (("camera", self.images), ("audio", self.audio), ("sensors", self.sensors)):
            if items:
                found.append(name)
        return found


def fuse(percept: Percept) -> list[dict]:
    """แปลงทุก modality เป็น content parts รูปแบบกลาง (ข้อความผู้ใช้อยู่ท้ายสุด) — adapter แปลงต่อให้แต่ละค่าย"""
    blocks = []
    for path in percept.images:
        media_type = IMAGE_TYPES.get(path.suffix.lower())
        if media_type is None:
            raise ValueError(f"unsupported image type: {path.name} (use png, jpg, gif or webp)")
        data = base64.standard_b64encode(path.read_bytes()).decode("utf-8")
        blocks.append({"type": "image", "media_type": media_type, "data": data})
    for path in percept.audio:
        # Claude API ยังไม่รับไฟล์เสียงโดยตรง จึงรับเป็นข้อความที่ถอดเสียงแล้ว (speech-to-text)
        if path.suffix.lower() != ".txt":
            raise ValueError(f"audio must be a .txt transcript: {path.name}")
        blocks.append({"type": "text", "text": f"[Audio transcript: {path.name}]\n{path.read_text(encoding='utf-8')}"})
    for path in percept.sensors:
        readings = json.loads(path.read_text(encoding="utf-8"))
        blocks.append({
            "type": "text",
            "text": f"[Sensor readings: {path.name}]\n{json.dumps(readings, ensure_ascii=False, indent=2)}",
        })
    blocks.append({"type": "text", "text": percept.text})
    return blocks
