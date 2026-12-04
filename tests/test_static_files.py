"""ไฟล์หน้าเว็บที่แอปเสิร์ฟ (static_files.py) ต้องมีจริงทุกไฟล์ และ server.py เสิร์ฟได้ 200 · path แปลก ๆ ต้อง 404 (plan §4.9 R6)"""
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys  # noqa: E402
sys.path.insert(0, str(ROOT))
import static_files  # noqa: E402


class StaticFilesTest(unittest.TestCase):
    def test_every_listed_file_exists(self):
        for path, (name, ctype) in static_files.STATIC.items():
            self.assertTrue((ROOT / "ui" / name).is_file(), f"{path} → ui/{name} ไม่มีไฟล์")
            self.assertTrue(ctype)

    def test_no_globs_or_dirs(self):
        for path, (name, _) in static_files.STATIC.items():
            self.assertNotIn("*", path + name)
            self.assertNotIn("..", path + name)

    def test_web_copy_excludes_index(self):
        self.assertNotIn("index.html", static_files.WEB_COPY)
        self.assertIn("globe.js", static_files.WEB_COPY)
        self.assertIn("vendor/three/three.module.js", static_files.WEB_COPY)

    def test_server_serves_all_and_rejects_traversal(self):
        import server
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            for path in static_files.STATIC:
                with urllib.request.urlopen(base + path, timeout=10) as r:
                    self.assertEqual(r.status, 200, path)
            for bad in ("/vendor/../server.py", "/vendor/three/", "/tea_history.js", "/vendor/x.js"):
                with self.assertRaises(urllib.error.HTTPError, msg=bad) as cm:
                    urllib.request.urlopen(base + bad, timeout=10)
                self.assertEqual(cm.exception.code, 404, bad)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
