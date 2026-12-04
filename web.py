"""Web fetcher — ดึงหน้าเว็บมาแปลงเป็นข้อความ ใช้ไลบรารีมาตรฐานของ Python ล้วน

ทำไมไม่ใช้ requests/BeautifulSoup: จะได้ไม่ต้องเพิ่ม dependency ให้คนที่มารันต่อ
ทำไมต้องมี allowlist: agent ไม่ควรออกไปโหลดเว็บอะไรก็ได้ตามที่โมเดลสั่ง ทั้งเรื่องความปลอดภัย
และเรื่องมารยาทต่อเจ้าของเว็บ ผู้ใช้จึงต้องระบุโดเมนที่อนุญาตไว้ล่วงหน้า
"""
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from urllib import robotparser

# ต้องเป็น ASCII ล้วน — HTTP header เข้ารหัสได้แค่ latin-1
USER_AGENT = "CoffeeExpertAgent/1.0 (student project; contact via repository owner)"
TIMEOUT = 15               # วินาที
MAX_BYTES = 2_000_000      # กันโหลดไฟล์ใหญ่จนหน่วยความจำเต็ม
MAX_CHARS = 20_000         # ตัดข้อความก่อนส่งเข้าโมเดล กัน context ล้น

# โดเมนที่อนุญาตให้ดึงได้ — แก้ไขรายการนี้ก่อนใช้กับงานอื่น
DEFAULT_ALLOWLIST = (
    "wikipedia.org",
    "en.wikipedia.org",
    "th.wikipedia.org",
    "scaa.org",
    "sca.coffee",
    "ico.org",
    "varieties.worldcoffeeresearch.org",
    "worldcoffeeresearch.org",
)

SKIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "form", "svg"}
BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"}


class _TextExtractor(HTMLParser):
    """ดึงเฉพาะข้อความที่คนอ่าน ตัด script/style/nav ออก"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.skip_depth:
            return
        if self._in_title:
            self.title += data.strip()
        elif data.strip():
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        raw = re.sub(r"[ \t ]+", " ", raw)
        lines = [line.strip() for line in raw.split("\n")]
        return "\n".join(line for line in lines if line)


def html_to_text(html: str) -> tuple[str, str]:
    """แปลง HTML เป็น (หัวเรื่อง, เนื้อความ) — แยกไว้ต่างหากเพื่อให้เทสต์ได้โดยไม่ต้องต่อเน็ต"""
    parser = _TextExtractor()
    parser.feed(html)
    return parser.title, parser.text()


def normalize_url(url: str) -> str:
    """แปลง URL ให้เป็น ASCII ล้วน — urlopen ส่ง path ที่มีอักษรไทยหรือจีนตรง ๆ ไม่ได้
    (ชื่อโฮสต์ใช้ IDNA/punycode ส่วน path กับ query ใช้ percent-encoding)
    """
    parsed = urllib.parse.urlsplit(url)
    netloc = parsed.netloc
    try:
        netloc = netloc.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        pass                                   # โฮสต์เป็น ASCII อยู่แล้ว หรือแปลงไม่ได้ ปล่อยตามเดิม
    return urllib.parse.urlunsplit((
        parsed.scheme,
        netloc,
        urllib.parse.quote(parsed.path, safe="/%:@"),
        urllib.parse.quote(parsed.query, safe="=&%:@/?+"),
        "",                                    # ตัด fragment ทิ้ง เซิร์ฟเวอร์ไม่ได้ใช้
    ))


def _host_allowed(host: str, allowlist) -> bool:
    host = host.lower().removeprefix("www.")
    return any(host == d or host.endswith("." + d) for d in allowlist)


def _robots_allows(url: str) -> bool:
    """เคารพ robots.txt — ดึงเอง ไม่ใช้ rp.read() เพราะ rp.read() ใช้ User-Agent เริ่มต้นของ Python
    ซึ่งหลายเว็บ (เช่น Wikipedia) ตอบ 403 แล้ว RobotFileParser จะตีความว่า 'ห้ามทั้งเว็บ'
    """
    parsed = urllib.parse.urlsplit(url)     # url ถูก normalize มาแล้วจาก fetch_url
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    request = urllib.request.Request(robots_url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
            body = response.read(MAX_BYTES).decode("utf-8", errors="replace")
    except Exception:            # noqa: BLE001 — ไม่มีหรืออ่าน robots.txt ไม่ได้ ถือว่าไม่ได้ห้าม
        return True
    rp = robotparser.RobotFileParser()
    rp.parse(body.splitlines())
    return rp.can_fetch(USER_AGENT, url)


def fetch_url(url: str, allowlist=DEFAULT_ALLOWLIST) -> dict | str:
    """ดึงหน้าเว็บหนึ่งหน้าแล้วคืนข้อความ — ตรวจ scheme, allowlist และ robots.txt ก่อนเสมอ"""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        return f"รองรับเฉพาะ http/https (ได้รับ '{parsed.scheme}')"
    if not parsed.netloc:
        return "URL ไม่ถูกต้อง"
    url = normalize_url(url)
    parsed = urllib.parse.urlsplit(url)
    if not _host_allowed(parsed.netloc, allowlist):
        return (f"โดเมน {parsed.netloc} ไม่อยู่ใน allowlist — "
                f"โดเมนที่อนุญาตตอนนี้คือ {', '.join(allowlist)}")
    if not _robots_allows(url):
        return f"robots.txt ของ {parsed.netloc} ไม่อนุญาตให้ดึงหน้านี้"

    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "th,en;q=0.8",
    })
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 — ตรวจ scheme แล้ว
            content_type = response.headers.get("Content-Type", "")
            if "html" not in content_type and "text" not in content_type:
                return f"ไม่รองรับชนิดเนื้อหา '{content_type}' — ดึงได้เฉพาะหน้าเว็บที่เป็นข้อความ"
            charset = response.headers.get_content_charset() or "utf-8"
            raw = response.read(MAX_BYTES)
    except urllib.error.HTTPError as e:
        return f"เซิร์ฟเวอร์ตอบ HTTP {e.code} — {e.reason}"
    except urllib.error.URLError as e:
        return f"เชื่อมต่อ {parsed.netloc} ไม่ได้ — {e.reason}"
    except TimeoutError:
        return f"หมดเวลารอ {parsed.netloc} เกิน {TIMEOUT} วินาที"

    title, text = html_to_text(raw.decode(charset, errors="replace"))
    truncated = len(text) > MAX_CHARS
    return {
        "url": url,
        "title": title,
        "text": text[:MAX_CHARS],
        "truncated": truncated,
        "chars": len(text),
    }
