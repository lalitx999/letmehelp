"""แปลงเนื้อหาบทความ (Markdown ย่อ) เป็น HTML ที่ปลอดภัย — escape ทุกอย่างก่อน แล้วค่อยใส่แท็กที่อนุญาตเท่านั้น

รองรับ:  ## หัวข้อ   ### หัวข้อย่อย   - รายการ   1. รายการเรียงเลข   > ข้อสังเกต   **ตัวหนา**   *ตัวเอียง*   [ข้อความ](https://ลิงก์)
บรรทัดว่าง = ขึ้นย่อหน้าใหม่ · ขึ้นบรรทัดใหม่ในย่อหน้าเดียวกัน = <br>
"""
import re
from html import escape

from django.utils.safestring import mark_safe

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_UL = re.compile(r"^[-*] +(.*)")
_OL = re.compile(r"^\d+[.)] +(.*)")


def _link(m):
    label, url = m.group(1), m.group(2)  # ผ่าน escape มาแล้ว: & → &amp; เครื่องหมายคำพูด → &quot;
    if url.startswith("/") and not url.startswith("//"):
        return f'<a href="{url}">{label}</a>'
    if url.startswith(("http://", "https://")):
        return f'<a href="{url}" target="_blank" rel="noopener noreferrer nofollow">{label}</a>'
    return m.group(0)  # ลิงก์รูปแบบอื่น (javascript: ฯลฯ) ไม่แปลงเป็นลิงก์


def _inline(text: str) -> str:
    text = escape(text, quote=True)
    text = _LINK.sub(_link, text)
    text = _BOLD.sub(r"<strong>\1</strong>", text)
    return _ITALIC.sub(r"<em>\1</em>", text)


def render_article(text: str):
    """คืน (html, toc) — toc = [(id, ข้อความหัวข้อ ##)] ไว้ทำสารบัญ"""
    out, toc = [], []
    para, items, quote = [], [], []
    list_tag = None

    def flush():
        nonlocal para, items, quote, list_tag
        if para:
            out.append("<p>" + "<br>".join(_inline(x) for x in para) + "</p>")
        if items:
            out.append(f"<{list_tag}>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + f"</{list_tag}>")
        if quote:
            out.append("<blockquote><p>" + "<br>".join(_inline(x) for x in quote) + "</p></blockquote>")
        para, items, quote, list_tag = [], [], [], None

    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            flush()
        elif line.startswith("### "):
            flush()
            out.append(f"<h3>{_inline(line[4:])}</h3>")
        elif line.startswith("## "):
            flush()
            sid = f"s{len(toc) + 1}"
            toc.append((sid, line[3:].strip()))
            out.append(f'<h2 id="{sid}">{_inline(line[3:])}</h2>')
        elif (m := _UL.match(line)) or (m := _OL.match(line)):
            tag = "ul" if _UL.match(line) else "ol"
            if list_tag != tag:
                flush()
                list_tag = tag
            items.append(m.group(1))
        elif line.startswith("> "):
            if not quote:
                flush()
            quote.append(line[2:])
        else:
            if items or quote:
                flush()
            para.append(line)
    flush()
    return mark_safe("\n".join(out)), toc
