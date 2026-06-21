"""
PDF의 '폰트 외 요소' 추출: 이미지/벡터 드로잉/표/페이지 양식.
좌표/크기는 PDF 포인트(pt) 단위.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pymupdf


@dataclass
class PdfImage:
    page: int
    bbox: tuple
    width_pt: float
    height_pt: float


@dataclass
class PdfPageGeom:
    page: int
    width_pt: float
    height_pt: float
    landscape: bool


@dataclass
class PdfTableShape:
    page: int
    rows: int
    cols: int


@dataclass
class PdfElements:
    file: str
    pages: list = field(default_factory=list)        # PdfPageGeom
    images: list = field(default_factory=list)        # PdfImage
    drawings: dict = field(default_factory=dict)      # kind(line/rect/curve) -> count
    tables: list = field(default_factory=list)        # PdfTableShape
    errors: list = field(default_factory=list)


def extract(pdf_path: str) -> PdfElements:
    el = PdfElements(file=str(pdf_path))
    try:
        doc = pymupdf.open(pdf_path)
    except Exception as exc:
        el.errors.append(f"open: {type(exc).__name__}: {exc}")
        return el

    for pno in range(doc.page_count):
        page = doc[pno]
        w, h = page.rect.width, page.rect.height
        el.pages.append(PdfPageGeom(page=pno + 1, width_pt=round(w, 1),
                                    height_pt=round(h, 1), landscape=w > h))

        # 이미지
        try:
            for info in page.get_image_info():
                bbox = info.get("bbox", (0, 0, 0, 0))
                el.images.append(PdfImage(
                    page=pno + 1, bbox=tuple(round(v, 1) for v in bbox),
                    width_pt=round(bbox[2] - bbox[0], 1),
                    height_pt=round(bbox[3] - bbox[1], 1)))
        except Exception as exc:
            el.errors.append(f"p{pno+1} images: {exc}")

        # 벡터 드로잉(선/사각형/곡선)
        try:
            for d in page.get_drawings():
                kind = "rect"
                items = d.get("items", [])
                kinds = {it[0] for it in items}
                if "c" in kinds:
                    kind = "curve"
                elif "l" in kinds and "re" not in kinds:
                    kind = "line"
                elif "re" in kinds:
                    kind = "rect"
                el.drawings[kind] = el.drawings.get(kind, 0) + 1
        except Exception as exc:
            el.errors.append(f"p{pno+1} drawings: {exc}")

        # 표
        try:
            tabs = page.find_tables()
            for t in tabs.tables:
                el.tables.append(PdfTableShape(page=pno + 1,
                                               rows=t.row_count,
                                               cols=t.col_count))
        except Exception as exc:
            el.errors.append(f"p{pno+1} tables: {exc}")

    doc.close()
    return el
