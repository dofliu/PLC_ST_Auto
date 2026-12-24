"""文件文字擷取:純文字、docx(zip+XML)、PDF(有 pypdf 用 pypdf,否則 stdlib 簡易解析)。"""
import os
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET

from .lexer import STError
from .textio import read_text


class DocError(STError, ValueError):
    """文件讀不了(格式不支援、損壞、沒有文字)。同時是 ValueError:函式庫既有的呼叫端以它判斷「不支援的類型」。"""


MAX_DOCX_XML = 100_000_000  # 解壓縮後的上限(避免壓縮炸彈)
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DOC_EXT = {".docx", ".pdf"}
TEXT_EXT = {".txt", ".md", ".st", ".csv", ".xml", ".json", ".rst"}


def read_docx(path):
    try:
        with zipfile.ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > MAX_DOCX_XML:
                raise DocError("Word 文件太大(解壓縮後超過 100 MB)")
            root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise DocError("不是有效的 Word 文件(.docx):檔案損壞、有密碼保護,或其實是舊版 .doc;請用 Word 另存成 .docx") from None
    paras = []
    for p in root.iter(W + "p"):
        text = "".join(t.text or "" for t in p.iter(W + "t"))
        if text.strip():
            paras.append(text)
    return "\n\n".join(paras)


def _pdf_unescape(s):
    s = re.sub(rb"\\([0-7]{1,3})", lambda m: bytes([int(m.group(1), 8) & 255]), s)
    return re.sub(rb"\\(.)", lambda m: {b"n": b"\n", b"t": b"\t"}.get(m.group(1), m.group(1)), s)


def read_pdf(path):
    """有 pypdf 用 pypdf;pypdf 未安裝、拋例外,或抽不出任何文字(U5:部分版本/字型編碼回傳空字串)
    時改用 stdlib 簡易解析;兩者都沒有文字時回傳空字串。"""
    text = ""
    try:
        from pypdf import PdfReader
        text = "\n\n".join((pg.extract_text() or "") for pg in PdfReader(path).pages)
    except Exception:  # noqa: BLE001 — ImportError 或 pypdf 解析失敗都改用 stdlib
        text = ""
    if text.strip():
        return text
    return _read_pdf_stdlib(path)


def _read_pdf_stdlib(path):
    """stdlib fallback:解 FlateDecode 串流,抽 (..) Tj / [..] TJ 字串(僅支援簡單編碼的 PDF)。"""
    with open(path, "rb") as f:
        data = f.read()
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        body = m.group(1)
        try:
            body = zlib.decompress(body)
        except zlib.error:
            pass
        if b"BT" not in body:
            continue
        for bt in re.findall(rb"BT(.*?)ET", body, re.S):
            line = []
            for s in re.findall(rb"\(((?:\\.|[^\\)])*)\)\s*(?:Tj|TJ|')|\[(.*?)\]\s*TJ", bt, re.S):
                if s[0]:
                    line.append(_pdf_unescape(s[0]))
                else:
                    line.extend(_pdf_unescape(x) for x in re.findall(rb"\(((?:\\.|[^\\)])*)\)", s[1]))
            if line:
                out.append(b"".join(line).decode("latin-1"))
    return "\n".join(out)


def read_document(path):
    """.docx / .pdf / 文字檔(UTF-8、UTF-16、Big5)→ 文字;讀不到任何文字時報錯(不留下「成功但沒有內容」的索引)。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        text = read_docx(path)
    elif ext == ".pdf":
        text = read_pdf(path)
        if not text.strip():
            raise DocError("PDF 沒有可擷取的文字:" + ("可能是掃描影像,請先做文字辨識(OCR)或改用 Word / 文字檔" if _has_pypdf() else
                          "這個 PDF 需要 pypdf 才能讀取(pip install pypdf),或是掃描影像"))
    elif ext in TEXT_EXT:
        text = read_text(path)
    elif ext == ".doc":
        raise DocError("不支援舊版 Word .doc,請另存成 .docx")
    else:
        raise DocError(f"不支援的文件類型 {ext or '(沒有副檔名)'};可用 {' '.join(sorted(TEXT_EXT | DOC_EXT))}")
    if not text.strip():
        raise DocError("文件沒有文字內容")
    return text


def _has_pypdf():
    try:
        import pypdf  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False
