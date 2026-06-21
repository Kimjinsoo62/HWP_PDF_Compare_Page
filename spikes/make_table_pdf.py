"""표 셀 매칭 검증용: 테두리가 그려진 2x2 표 PDF 생성(셀 글꼴은 맑은 고딕 치환)."""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf

MALGUN = r"C:\Windows\Fonts\malgun.ttf"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="samples/test_table.pdf")
    args = parser.parse_args()
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    fontfile = MALGUN if Path(MALGUN).exists() else None
    kw = {"fontname": "malgun", "fontfile": fontfile} if fontfile else {}

    x0, y0, x1, y1 = 72, 200, 372, 300
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    # 표 격자
    for rect in [(x0, y0, xm, ym), (xm, y0, x1, ym),
                 (x0, ym, xm, y1), (xm, ym, x1, y1)]:
        page.draw_rect(pymupdf.Rect(rect), color=(0, 0, 0), width=1)

    # 셀(0,0)에 HWPX와 동일 텍스트
    page.insert_text((x0 + 6, y0 + 18), "표안 텍스트 A", fontsize=10, **kw)
    page.insert_text((xm + 6, y0 + 18), "B", fontsize=10, **kw)

    doc.save(str(out))
    doc.close()
    print(f"saved={out.exists()} path={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
