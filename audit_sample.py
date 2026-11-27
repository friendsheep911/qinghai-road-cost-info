"""Check the 2026 issue 4 layout locally; prints diagnostics only."""
import argparse
import hashlib
import re
from pathlib import Path

import pymupdf

from check_updates import fetch_pdf

SAMPLE = "https://jtyst.qinghai.gov.cn/jtyst/2026-08/27/528aa63af92043f08d5ab0e4aea05f95/2026082717190139700.pdf"
HEADERS = ("序号", "代号", "名称", "规格", "单位", "市场价（不含税）", "备注")


def normalized(value):
    return re.sub(r"\s+", "", value or "")


def audit(pdf):
    pages = []
    complex_pages = []
    ambiguous = []
    rows = {}
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        cover = normalized(doc[0].get_text())
        if "2026年第4期" not in cover or "总第170期" not in cover:
            raise ValueError("样本封面与 2026 年第 4 期、总第 170 期不符")
        for page in doc:
            page_number = page.number + 1
            for table in page.find_tables().tables:
                extracted = table.extract()
                header = tuple(map(normalized, extracted[0]))
                if header[:4] != HEADERS[:4] or HEADERS[5] not in header:
                    continue
                if header != HEADERS:
                    complex_pages.append(page_number)
                    continue
                pages.append(page_number)
                for raw in extracted[1:]:
                    seq, code, name, spec, unit, price, note = map(normalized, raw)
                    if not seq and not price:
                        continue
                    if not (seq.isdecimal() and code.isdecimal() and name and unit and
                            re.fullmatch(r"\d+(?:\.\d+)?", price)):
                        ambiguous.append(page_number)
                        continue
                    if seq in rows:
                        raise ValueError(f"编号 {seq} 重复，需检查续表")
                    rows[seq] = (code, name, unit, price, page_number)
        count = len(doc)
    anchors = {
        "1": ("2001001", "HPB300钢筋", "t", "3091", 3),
        "2": ("2001002", "HRB400钢筋", "t", "3010", 3),
    }
    for seq, expected in anchors.items():
        if rows.get(seq) != expected:
            raise ValueError(f"样本锚点校验失败，编号 {seq}")
    print(f"PDF {count} 页，SHA-256 {hashlib.sha256(pdf).hexdigest()}")
    print(f"7 列表页 {len(pages)} 页，结构可识别候选行 {len(rows)} 条，首页 2 条锚点与原刊核对通过。")
    print("规格多列待适配的 PDF 页：" + ("、".join(map(str, complex_pages)) or "无"))
    print(f"普通表内待复核行 {len(ambiguous)} 条，涉及 PDF 页：" +
          ("、".join(map(str, sorted(set(ambiguous)))) or "无"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?", help="可选，本地第 4 期 PDF")
    args = parser.parse_args()
    audit(args.pdf.read_bytes() if args.pdf else fetch_pdf(SAMPLE))
