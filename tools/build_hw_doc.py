"""E11 H1:由硬體型錄 plc_st/hardware/s7_1200.json 產生 docs/hardware_catalog.md(不手動維護第二份)。

  python tools/build_hw_doc.py           # 重新產生
  python tools/build_hw_doc.py --check   # 只比對(不一致 exit 1;tests/test_e11_h1.py 也會比對)

產生前先跑型錄一致性檢查(plc_st.hwcatalog.validate),有問題就列出並 exit 1。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plc_st.hwcatalog import CATALOGS, Catalog, markdown, raw_data, validate  # noqa: E402

OUT = os.path.join(ROOT, "docs", "hardware_catalog.md")


def build():
    for name in CATALOGS:
        problems = validate(raw_data(name))
        if problems:
            raise SystemExit(f"型錄 {name} 不一致:\n  " + "\n  ".join(problems))
    return markdown(Catalog(raw_data("s7_1200")))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    text = build()
    if "--check" in argv:
        try:
            with open(OUT, encoding="utf-8") as f:
                same = f.read() == text
        except OSError:
            same = False
        if not same:
            print("docs/hardware_catalog.md 與 plc_st/hardware/s7_1200.json 不一致:執行 python tools/build_hw_doc.py",
                  file=sys.stderr)
            return 1
        print("docs/hardware_catalog.md OK")
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"wrote {os.path.relpath(OUT, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
