"""
검출 이슈를 PDF 사본에 '비인쇄(non-printing) 주석'으로 표시.

핵심: PDF 주석의 Print 플래그를 끄면 화면(뷰어)에는 보이지만 인쇄물에는
나오지 않는다. PyMuPDF는 주석 생성 시 기본으로 Print 플래그를 켜므로,
생성 후 set_flags(0)으로 화면 표시(viewable) + 비인쇄로 만든다.

이슈 위치를 빨간 테두리 사각형(내부 채움 없음) 비인쇄 주석으로 표시한다.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

# 유형 -> (R,G,B) 0..1
COLOR_MAP: dict[str, tuple] = {
    "FONT_SUBSTITUTED": (0.90, 0.10, 0.10),   # 빨강: 글꼴 치환
    "FONT_MISSING": (0.55, 0.00, 0.00),       # 진빨강: 글꼴 없음
    "FONT_NOT_EMBEDDED": (1.00, 0.55, 0.00),  # 주황: 비임베딩
    "FONT_FALLBACK": (1.00, 0.70, 0.20),      # 연주황: 폴백 의심
    "SIZE_MISMATCH": (0.10, 0.35, 0.95),      # 파랑: 크기
    "STYLE_MISMATCH": (0.60, 0.10, 0.80),     # 보라: 스타일
    "GLYPH_MISSING": (1.00, 0.00, 0.85),      # 자홍: 글자 깨짐
    "TABLE_CELL_FONT_DIFF": (0.85, 0.10, 0.30),
    "TABLE_CELL_TEXT_DIFF": (0.90, 0.00, 0.70),
    "TABLE_CELL_MISSING": (0.70, 0.00, 0.50),
    "TABLE_CELL_SIZE_DIFF": (0.10, 0.55, 0.85),
    "TOFU": (1.00, 0.45, 0.00),
    # 요소(폰트 외) 비교
    "PAGE_SIZE_MISMATCH": (0.00, 0.60, 0.55),     # 청록: 페이지 양식
    "ORIENTATION_MISMATCH": (0.00, 0.45, 0.45),
    "IMAGE_COUNT_MISMATCH": (0.55, 0.35, 0.95),   # 보라: 이미지
    "IMAGE_SIZE_MISMATCH": (0.65, 0.50, 0.95),
    "TABLE_COUNT_MISMATCH": (0.85, 0.20, 0.45),
    "TABLE_STRUCTURE_DIFF": (0.80, 0.15, 0.40),
    "SHAPE_MISSING": (0.30, 0.65, 0.20),          # 초록: 도형
}
_DEFAULT_COLOR = (0.4, 0.4, 0.4)

# 오류 표시: 빨간 테두리만 (RGB 0..1)
ERROR_STROKE = (0.86, 0.0, 0.0)

# Hidden/Print/NoView 모두 off → 화면 표시 + 인쇄 안 됨
_NONPRINT_VIEWABLE = 0


def _color(issue_type: str) -> tuple:
    return COLOR_MAP.get(issue_type, _DEFAULT_COLOR)


def annotate_pdf(pdf_path: str, issues: list, out_path: str,
                 marker_size: float = 14.0) -> dict:
    """이슈 목록을 비인쇄 주석으로 PDF 사본에 추가.

    issues 항목은 dict 또는 .type/.severity/.message/.page/.bbox 속성을 가진 객체.
    bbox가 없으면 해당 페이지 좌측 여백에 마커를 찍는다.
    """
    doc = pymupdf.open(pdf_path)
    stats = {"annotated": 0, "skipped_no_page": 0, "pages": doc.page_count,
             "by_type": {}}
    used_types: set = set()

    # 페이지별 여백 마커 누적 위치
    margin_y: dict[int, float] = {}

    for it in issues:
        itype, sev, msg, page_no, bbox = _unpack(it)
        if not page_no or page_no < 1 or page_no > doc.page_count:
            stats["skipped_no_page"] += 1
            continue
        page = doc[page_no - 1]
        width = 1.6
        content = f"[{sev}] {itype}\n{msg}"

        if bbox and (bbox[2] - bbox[0]) > 1 and (bbox[3] - bbox[1]) > 1:
            rect = pymupdf.Rect(bbox)
            rect = rect + (-1.0, -1.0, 1.0, 1.0)
            annot = page.add_rect_annot(rect)
        else:
            y = margin_y.get(page_no, 36.0)
            margin_y[page_no] = y + marker_size + 4
            rect = pymupdf.Rect(8, y, 8 + marker_size, y + marker_size)
            annot = page.add_rect_annot(rect)

        annot.set_colors(stroke=ERROR_STROKE)
        annot.set_border(width=width)
        annot.set_opacity(1.0)
        annot.set_info(title="HWP-PDF Check", content=content)
        annot.set_flags(_NONPRINT_VIEWABLE)
        annot.update()

        stats["annotated"] += 1
        stats["by_type"][itype] = stats["by_type"].get(itype, 0) + 1
        used_types.add(itype)

    _add_legend(doc[0], used_types)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out), garbage=4, deflate=True)
    doc.close()
    stats["out"] = str(out)
    return stats


def _add_legend(page, used_types: set) -> None:
    """첫 페이지 우상단에 색상 범례(비인쇄) 추가."""
    if not used_types:
        return
    x = page.rect.width - 190
    y = 24.0
    line_h = 14.0
    for itype in sorted(used_types):
        color = _color(itype)
        # 색상 칩
        chip = pymupdf.Rect(x, y, x + 10, y + 10)
        a = page.add_rect_annot(chip)
        a.set_colors(stroke=ERROR_STROKE)
        a.set_border(width=0.8)
        a.set_opacity(1.0)
        a.set_flags(_NONPRINT_VIEWABLE)
        a.update()
        # 라벨(자유 텍스트)
        label_rect = pymupdf.Rect(x + 14, y - 2, x + 188, y + 12)
        ft = page.add_freetext_annot(label_rect, itype, fontsize=7,
                                     text_color=(0, 0, 0), fill_color=(1, 1, 1))
        ft.set_flags(_NONPRINT_VIEWABLE)
        ft.update()
        y += line_h


def _unpack(it):
    if isinstance(it, dict):
        return (it.get("type", ""), it.get("severity", ""), it.get("message", ""),
                it.get("page"), it.get("bbox"))
    return (getattr(it, "type", ""), getattr(it, "severity", ""),
            getattr(it, "message", ""), getattr(it, "page", None),
            getattr(it, "bbox", None))
