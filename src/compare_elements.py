"""
폰트 외 요소 비교: 페이지 양식 / 이미지 / 표 구조 / 도형.

HwpxElements ↔ PdfElements를 비교해 Issue 목록을 생성한다.
(HWPX는 페이지 흐름이라 위치 1:1 매칭이 어려워 문서 집계 + PDF 페이지 양식 기준으로 비교)
"""

from __future__ import annotations

from .compare import Issue
from .hwpx_elements import HwpxElements
from .pdf_elements import PdfElements

PAGE_TOL_PT = 3.0
IMG_TOL_PT = 6.0
IMG_TOL_RATIO = 0.08


def _size_diff(a: float, b: float) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) > IMG_TOL_PT and abs(a - b) / max(a, b, 1) > IMG_TOL_RATIO


def compare_elements(hwpx: HwpxElements, pdf: PdfElements,
                     include_tables: bool = False) -> list:
    """include_tables: PyMuPDF find_tables 기반 표 개수/구조 비교 포함 여부.
    병합셀이 많은 양식에서 격자 인식이 부정확해 기본 비활성."""
    issues: list[Issue] = []

    # 1) 페이지 양식: 크기/방향 (HWPX 첫 섹션 기준 ↔ 각 PDF 페이지)
    if hwpx.page_width_pt and pdf.pages:
        for pg in pdf.pages:
            if (abs(pg.width_pt - hwpx.page_width_pt) > PAGE_TOL_PT or
                    abs(pg.height_pt - hwpx.page_height_pt) > PAGE_TOL_PT):
                issues.append(Issue(
                    type="PAGE_SIZE_MISMATCH", severity="high", scope="body",
                    message=f"페이지 크기 다름 (의도 {hwpx.page_width_pt}x{hwpx.page_height_pt}pt "
                            f"→ PDF {pg.width_pt}x{pg.height_pt}pt)",
                    intended=f"{hwpx.page_width_pt}x{hwpx.page_height_pt}",
                    actual=f"{pg.width_pt}x{pg.height_pt}", page=pg.page).finalize())
            if pg.landscape != hwpx.landscape:
                issues.append(Issue(
                    type="ORIENTATION_MISMATCH", severity="high", scope="body",
                    message=f"용지 방향 다름 (의도 {'가로' if hwpx.landscape else '세로'} "
                            f"→ PDF {'가로' if pg.landscape else '세로'})",
                    page=pg.page).finalize())

    # 2) 이미지 개수/크기
    n_h, n_p = len(hwpx.images), len(pdf.images)
    if n_h != n_p:
        issues.append(Issue(
            type="IMAGE_COUNT_MISMATCH",
            severity="high" if abs(n_h - n_p) >= 1 else "medium", scope="body",
            message=f"이미지 개수 다름 (HWPX {n_h}개 → PDF {n_p}개)",
            intended=str(n_h), actual=str(n_p),
            page=pdf.images[0].page if pdf.images else None).finalize())
    else:
        h_sorted = sorted(hwpx.images,
                          key=lambda im: (im.width_pt or 0) * (im.height_pt or 0))
        p_sorted = sorted(pdf.images, key=lambda im: im.width_pt * im.height_pt)
        for hi, pi in zip(h_sorted, p_sorted):
            if _size_diff(hi.width_pt, pi.width_pt) or _size_diff(hi.height_pt, pi.height_pt):
                issues.append(Issue(
                    type="IMAGE_SIZE_MISMATCH", severity="medium", scope="body",
                    message=f"이미지 크기 다름 (의도 {hi.width_pt}x{hi.height_pt}pt "
                            f"→ PDF {pi.width_pt}x{pi.height_pt}pt)",
                    intended=f"{hi.width_pt}x{hi.height_pt}",
                    actual=f"{pi.width_pt}x{pi.height_pt}",
                    page=pi.page, bbox=pi.bbox).finalize())

    # 3) 표 구조: 개수 + 행/열 (find_tables 기반 → 병합셀 양식에서 부정확, 옵션)
    if include_tables:
        th, tp = len(hwpx.tables), len(pdf.tables)
        if th != tp:
            issues.append(Issue(
                type="TABLE_COUNT_MISMATCH", severity="high", scope="table",
                message=f"표 개수 다름 (HWPX {th}개 → PDF {tp}개)",
                intended=str(th), actual=str(tp),
                page=pdf.tables[0].page if pdf.tables else None).finalize())
        for i, ht in enumerate(hwpx.tables):
            if i >= len(pdf.tables):
                break
            pt = pdf.tables[i]
            if ht.rows != pt.rows or ht.cols != pt.cols:
                issues.append(Issue(
                    type="TABLE_STRUCTURE_DIFF", severity="high", scope="table",
                    message=f"표 #{i+1} 구조 다름 (의도 {ht.rows}x{ht.cols} → PDF {pt.rows}x{pt.cols})"
                            + ("  [병합셀 포함]" if ht.merged else ""),
                    intended=f"{ht.rows}x{ht.cols}", actual=f"{pt.rows}x{pt.cols}",
                    page=pt.page).finalize())

    # 4) 도형: HWPX에 도형이 있는데 PDF 벡터 드로잉이 거의 없으면 누락 의심
    n_shapes = sum(hwpx.shapes.values())
    n_draw = pdf.drawings.get("line", 0) + pdf.drawings.get("rect", 0) + pdf.drawings.get("curve", 0)
    if n_shapes > 0 and n_draw == 0:
        issues.append(Issue(
            type="SHAPE_MISSING", severity="medium", scope="body",
            message=f"도형 {n_shapes}개가 의도되었으나 PDF에 벡터 그래픽이 없음",
            intended=str(n_shapes), actual="0").finalize())

    return issues
