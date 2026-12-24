"""讀使用者的文字檔:UTF-8(有無 BOM)、UTF-16(有 BOM)、Big5。

Excel 的「CSV(逗號分隔)」與舊版記事本在繁體中文 Windows 存成 Big5(cp950);原本一律當成 UTF-8,指令列直接丟出
Python 的解碼錯誤,文件索引則把整份文字變成亂碼卻顯示成功。內容看不懂時報錯,不猜、也不以 � 取代。"""
import io
import os
import re

from .lexer import STError

_BOM = ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"))


def decode_text(data, name="檔案"):
    """位元組 → 文字(換行統一為 \\n)。"""
    enc = next((e for b, e in _BOM if data.startswith(b)), None)
    for e in ([enc] if enc else ["utf-8", "cp950"]):
        try:
            text = data.decode(e)
        except UnicodeDecodeError:
            continue
        if "\0" in text:
            break  # 二進位檔(圖片、壓縮檔、沒有 BOM 的 UTF-16……)
        return text.replace("\r\n", "\n").replace("\r", "\n")
    raise STError(f"{name}:無法辨識文字編碼或不是文字檔(支援 UTF-8、有 BOM 的 UTF-16、Big5);請另存成 UTF-8 再試")


_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def xml_safe(s):
    """XML 1.0 不允許的控制字元(例:Excel 貼上的 VT、FF)換成空白 → 匯出的 XML / xlsx 不會變成打不開的檔案。"""
    return _XML_BAD.sub(" ", s)


def read_text(path):
    if os.path.isdir(path):
        raise STError(f"{path} 是資料夾,需要檔案")
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        raise STError(f"找不到檔案:{path}") from None
    return decode_text(data, os.path.basename(path))


def open_text(path):
    """唯讀文字檔物件(給 csv / json 模組);編碼同 read_text。"""
    return io.StringIO(read_text(path))
