"""
HWPX 표 ↔ PDF 표 셀 정밀 매칭.

PDF 표는 PyMuPDF find_tables로 행/열 그리드와 셀 bbox를 얻고,
각 셀 영역의 텍스트 스팬에서 대표 글꼴/크기를 구한다.
HWPX 표 셀과 (행,열) 인덱스로 정렬해 텍스트/글꼴/크기 차이를 이슈로 만든다.
표 범위라 모든 이슈 심각도를 한 단계 상향한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pymupdf

from .fonts import fonts_equivalent, strip_subset_prefix
from . import hwpx_model
from .compare import Issue, _norm_text, SIZE_TOLERANCE_PT


@dataclass
class PdfCell:
    row: int
    col: int
    text: str
    font: str | None
    size: float | None
    bbox: tuple


@dataclass
class PdfTable:
    page: int
    index: int
    cells: list = field(default_factory=list)


def _span_font_in_rect(page, rect):
    """셀 bbox 안 스팬의 대표(첫) 글꼴/크기."""
    r = pymupdf.Rect(rect)
    data = page.get_text("dict")
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                b = span.get("bbox")
                if not b:
                    continue
                cx = (b[0] + b[2]) / 2
                cy = (b[1] + b[3]) / 2
                if r.x0 <= cx <= r.x1 and r.y0 <= cy <= r.y1 and span.get("text", "").strip():
                    return strip_subset_prefix(span.get("font", "")), round(span.get("size", 0), 2)
    return None, None


def extract_pdf_tables(pdf_path: str) -> list:
    tables: list = []
    doc = pymupdf.open(pdf_path)
    try:
        for pno in range(doc.page_count):
            page = doc[pno]
            try:
                tabs = page.find_tables()
            except Exception:
                continue
            for ti, t in enumerate(tabs.tables):
                cells = []
                try:
                    grid = t.extract()  # rows x cols 텍스트
                except Exception:
                    grid = []
                cell_bboxes = getattr(t, "cells", None) or []
                # cells는 행우선 순서의 bbox 목록(또는 None)
                bi = 0
                for r, rowvals in enumerate(grid):
                    for c, val in enumerate(rowvals):
                        bbox = None
                        while bi < len(cell_bboxes):
                            cand = cell_bboxes[bi]; bi += 1
                            if cand is not None:
                                bbox = tuple(cand)
                                break
                        font = size = None
                        if bbox:
                            font, size = _span_font_in_rect(page, bbox)
                        cells.append(PdfCell(row=r, col=c, text=val or "",
                                             font=font, size=size,
                                             bbox=bbox or (0, 0, 0, 0)))
                tables.append(PdfTable(page=pno + 1, index=ti, cells=cells))
    finally:
        doc.close()
    return tables


def _esc(sev: str) -> str:
    return {"low": "medium", "medium": "high", "high": "high"}[sev]


def match_tables(hwpx_path: str, pdf_path: str) -> list:
    """표 셀 단위 비교 이슈 목록 반환."""
    h_tables = hwpx_model.extract_tables(hwpx_path)
    p_tables = extract_pdf_tables(pdf_path)
    issues: list[Issue] = []

    for ti, ht in enumerate(h_tables):
        pt = p_tables[ti] if ti < len(p_tables) else None
        h_by_addr = {(c.row, c.col): c for c in ht.cells}
        p_by_addr = {(c.row, c.col): c for c in pt.cells} if pt else {}

        for addr, hc in h_by_addr.items():
            if not _norm_text(hc.text):
                continue
            pc = p_by_addr.get(addr)
            page = pt.page if pt else None
            bbox = pc.bbox if pc else None

            if pc is None or not _norm_text(pc.text):
                issues.append(Issue(
                    type="TABLE_CELL_MISSING", severity="high", scope="table",
                    message=f"표 셀({addr[0]},{addr[1]}) 텍스트가 PDF에 없음/깨짐",
                    intended=hc.font, text=hc.text[:40],
                    page=pt.page if pt else None))
                continue

            # 텍스트 차이
            if _norm_text(hc.text) != _norm_text(pc.text):
                issues.append(Issue(
                    type="TABLE_CELL_TEXT_DIFF", severity="high", scope="table",
                    message=f"표 셀({addr[0]},{addr[1]}) 텍스트 불일치",
                    intended=hc.text[:30], actual=pc.text[:30],
                    page=page, bbox=bbox))

            # 글꼴 치환
            if hc.font and pc.font and not fonts_equivalent(hc.font, pc.font):
                issues.append(Issue(
                    type="TABLE_CELL_FONT_DIFF", severity="high", scope="table",
                    message=f"표 셀({addr[0]},{addr[1]}) 글꼴이 의도와 다름",
                    intended=hc.font, actual=pc.font,
                    text=hc.text[:30], page=page, bbox=bbox))

            # 크기 차이
            if hc.size_pt and pc.size and abs(hc.size_pt - pc.size) > SIZE_TOLERANCE_PT:
                issues.append(Issue(
                    type="TABLE_CELL_SIZE_DIFF", severity="high", scope="table",
                    message=f"표 셀({addr[0]},{addr[1]}) 크기 {hc.size_pt}pt → {pc.size}pt",
                    intended=f"{hc.size_pt}pt", actual=f"{pc.size}pt",
                    text=hc.text[:30], page=page, bbox=bbox))

    return issues
