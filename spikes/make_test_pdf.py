"""
비교 엔진 검증용 합성 PDF 생성.
샘플 HWPX와 같은 텍스트를, 의도(함초롬*)와 다른 '맑은 고딕'으로 렌더해
폰트 치환(FONT_SUBSTITUTED) 검출을 검증한다.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf

MALGUN = r"C:\Windows\Fonts\malgun.ttf"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="samples/test_substituted.pdf")
    args = parser.parse_args()

    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)

    fontfile = MALGUN if Path(MALGUN).exists() else None
    kw = {"fontname": "malgun", "fontfile": fontfile} if fontfile else {}

    # 제목: 의도 16pt 가정 → 일부러 14pt로 넣어 SIZE_MISMATCH도 유발
    page.insert_text((72, 100), "HWP-PDF 비교 테스트 문서", fontsize=14, **kw)
    page.insert_text((72, 130), "본문 문단입니다. 폰트 치환/변형 검증용 텍스트.",
                     fontsize=10, **kw)
    page.insert_text((72, 170), "표안 텍스트 A", fontsize=10, **kw)

    doc.save(str(out))
    doc.close()
    print(f"saved={out.exists()} path={out} embedded_malgun={fontfile is not None}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
