"""요소 비교 검증용: Letter 크기 + 이미지 1개 PDF (A4 HWPX와 양식/이미지 차이 유발)."""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf

MALGUN = r"C:\Windows\Fonts\malgun.ttf"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="samples/test_elements.pdf")
    parser.add_argument("--image", default="spike_output/m3_screen.png")
    args = parser.parse_args()
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)  # Letter (A4와 다름)
    kw = {"fontname": "malgun", "fontfile": MALGUN} if Path(MALGUN).exists() else {}
    page.insert_text((72, 100), "요소 비교 테스트 문서", fontsize=12, **kw)

    img = Path(args.image)
    if img.exists():
        page.insert_image(pymupdf.Rect(72, 150, 272, 300), filename=str(img))

    doc.save(str(out))
    doc.close()
    print(f"saved={out.exists()} path={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
