"""Monitors — บันทึกทุกขั้นตอนของ agent ลง logs/trace-YYYYMMDD.jsonl (จำนวน token นับที่ provider)"""
import json
from datetime import date, datetime
from pathlib import Path


class Tracer:
    def __init__(self, log_dir: Path, verbose: bool = True):
        self.log_dir = log_dir
        self.verbose = verbose
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass                       # เขียน log ไม่ได้ก็ไม่ควรทำให้เปิดโปรแกรมไม่ได้

    @property
    def path(self) -> Path:
        # คิดชื่อไฟล์ตอนเขียนจริง เพื่อให้ข้ามวันแล้วแยกไฟล์ใหม่เองถ้าเปิดโปรแกรมค้างข้ามคืน
        return self.log_dir / f"trace-{date.today():%Y%m%d}.jsonl"

    def event(self, step: str, message: str, **data) -> None:
        if self.verbose:
            print(f"  [{step}] {message}")
        record = {"time": datetime.now().isoformat(timespec="seconds"), "step": step, "message": message, **data}
        # การบันทึก log ต้องไม่ทำให้คำตอบของ agent พังตาม จึงกลืนข้อผิดพลาดทั้งหมดไว้ตรงนี้
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)   # เผื่อโฟลเดอร์ถูกลบระหว่างรัน
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        except (OSError, TypeError, ValueError):
            pass
