"""จุดเริ่มโปรแกรมสำหรับเวอร์ชันที่แพ็กเป็น .app (macOS) และ .exe (Windows)

ต่างจาก server.py ตรงที่เผื่อกรณีเปิดแบบ --windowed ซึ่งไม่มีหน้าต่างเทอร์มินัลให้ดู
ถ้าเกิดข้อผิดพลาดตั้งแต่ยังไม่ทันเปิดหน้าเว็บ จะเด้งกล่องข้อความให้ผู้ใช้เห็นแทน
"""
import sys
import traceback


def show_error(title: str, message: str) -> None:
    """แสดงข้อความผิดพลาดแบบที่ผู้ใช้เห็นแน่ ๆ แม้ไม่มีหน้าต่างเทอร์มินัล"""
    print(f"{title}\n{message}", file=sys.stderr, flush=True)
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror(title, message)
        root.destroy()
        return
    except Exception:                       # noqa: BLE001 — ไม่มี tkinter ก็ลองวิธีอื่น
        pass
    if sys.platform == "darwin":            # macOS มี osascript ติดมากับเครื่องเสมอ
        try:
            import subprocess
            safe = message.replace('"', "'").replace("\\", "/")
            subprocess.run(
                ["osascript", "-e",
                 f'display dialog "{safe}" with title "{title}" buttons {{"OK"}} default button 1'],
                check=False, timeout=60,
            )
        except Exception:                   # noqa: BLE001
            pass


def storage_dir() -> str:
    """ที่เก็บข้อมูลหน้าเว็บของหน้าต่าง native (localStorage = ประวัติแชท ค่าที่จำไว้)"""
    import os
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support/Coffee Expert Agent")
    else:
        base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Coffee Expert Agent")
    path = os.path.join(base, "webview")
    os.makedirs(path, exist_ok=True)
    return path


class WindowApi:
    """หน้าเว็บเรียกได้ผ่าน window.pywebview.api — ขยายหน้าต่างไปทางขวาตอนวาง 3D ไว้โซนขวา แล้วคืนขนาดเดิม"""

    def __init__(self):
        self._win = None
        self._before = None                 # (x, y, width) ก่อนขยาย · None = ยังไม่ได้ขยาย

    def widen(self, dx):
        import webview
        w = self._win
        if w is None or self._before is not None:
            return False
        self._before = (w.x, w.y, w.width)
        screen_w = webview.screens[0].width if webview.screens else w.x + w.width + int(dx)
        new_w = min(w.width + int(dx), screen_w)
        if w.x + new_w > screen_w:          # ขยายแล้วล้นจอขวา → เลื่อนหน้าต่างไปทางซ้ายแทน
            w.move(max(0, screen_w - new_w), w.y)
        w.resize(new_w, w.height)
        return True

    def restore(self):
        w, b = self._win, self._before
        if w is None or b is None:
            return False
        self._before = None
        w.resize(b[2], w.height)
        w.move(b[0], b[1])
        return True


def run_native() -> bool:
    """เปิดหน้าแชทในหน้าต่างของแอปเอง (WebKit บน macOS) แทนเบราว์เซอร์
    ไม่มี pywebview หรือตั้ง COFFEE_AGENT_BROWSER=1 → คืน False ให้ไปเปิดเบราว์เซอร์แบบเดิม"""
    import os
    if os.environ.get("COFFEE_AGENT_BROWSER") == "1":
        return False
    try:
        import webview
    except Exception:                       # noqa: BLE001
        return False
    import server
    url = server.start_background()
    print(f"  หน้าต่างแอปเปิดที่ {url}", flush=True)
    api = WindowApi()
    api._win = webview.create_window("Coffee Expert Agent", url, width=1240, height=860,
                                    min_size=(400, 560), text_select=True, js_api=api,
                                    transparent=True, vibrancy=True)   # Liquid Glass: เห็นเดสก์ท็อปเบลอข้างหลัง
    # private_mode ค่าเริ่มต้นของ pywebview = True → localStorage หายทุกครั้งที่ปิดแอป (ประวัติแชท/โหมด 3D ที่จำไว้)
    webview.start(private_mode=False, storage_path=storage_dir())   # ค้างจนปิดหน้าต่าง
    return True


def main() -> None:
    try:
        import server
        if run_native():
            return
        server.main(open_browser=True)
    except KeyboardInterrupt:
        pass
    except Exception:                       # noqa: BLE001 — ต้องไม่ปิดเงียบ ๆ โดยผู้ใช้ไม่รู้อะไรเลย
        show_error(
            "Coffee Expert Agent เปิดไม่สำเร็จ",
            "เกิดข้อผิดพลาดตอนเริ่มโปรแกรม\n\n"
            + traceback.format_exc(limit=3)
            + "\nถ้าแก้ไม่ได้ ให้ส่งข้อความนี้ให้ผู้พัฒนา",
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
