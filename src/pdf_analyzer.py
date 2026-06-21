"""
PyMuPDF 기반 PDF 분석기.

페이지별로:
  - 텍스트 스팬: text / 폰트(원본·베이스명) / 크기 / 스타일플래그 / 색 / bbox / 표내부여부
  - 사용 폰트 목록 + 임베딩 여부
  - 표 영역(find_tables) bbox
를 추출한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pymupdf

from .fonts import strip_subset_prefix


# get_text dict의 span flags 비트
FLAG_SUPERSCRIPT = 1 << 0
FLAG_ITALIC = 1 << 1
FLAG_SERIF = 1 << 2
FLAG_MONO = 1 << 3
FLAG_BOLD = 1 << 4


@dataclass
class PdfSpan:
    text: str
    font_raw: str
    font_base: str
    size: float
    bold: bool
    italic: bool
    color: int
    bbox: tuple
    page: int
    in_table: bool


@dataclass
class PdfFont:
    basefont: str
    embedded: bool
    type: str
    ext: str


@dataclass
class PdfPage:
    page_no: int
    width: float
    height: float
    spans: list = field(default_factory=list)
    fonts: list = field(default_factory=list)
    tables: list = field(default_factory=list)


@dataclass
class PdfModel:
    file: str
    pages: list = field(default_factory=list)
    errors: list = field(default_factory=list)

    def all_spans(self):
        for p in self.pages:
            yield from p.spans

    def font_inventory(self) -> dict:
        """베이스 폰트명 -> {'embedded':bool, 'pages':set} 전역 집계."""
        inv: dict = {}
        for p in self.pages:
            for f in p.fonts:
                base = strip_subset_prefix(f.basefont)
                rec = inv.setdefault(base, {"embedded": f.embedded, "pages": set()})
                rec["pages"].add(p.page_no)
                rec["embedded"] = rec["embedded"] and f.embedded
        return inv


def _point_in_rect(x: float, y: float, rect) -> bool:
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]


@dataclass
class RenderedPage:
    """렌더된 PDF 페이지 이미지 + PDF 좌표계 기준 표시 영역."""
    rgb: "np.ndarray"
    clip_rect: tuple[float, float, float, float]  # x0,y0,x1,y1 (pt)


def _page_clip_rect(page) -> "pymupdf.Rect":
    """화면에 보여줄 페이지 영역(CropBox)."""
    crop = page.cropbox
    if crop.width > 0 and crop.height > 0:
        return crop
    return page.mediabox


def render_page(path: str, page_index: int = 0, dpi: int = 150) -> RenderedPage:
    """PDF 한 페이지를 RGB numpy 배열로 렌더링 (CropBox = 문서 대지)."""
    import numpy as np

    doc = pymupdf.open(path)
    try:
        page = doc[page_index]
        clip = _page_clip_rect(page)
        pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if pix.n == 4:
            arr = arr[:, :, :3]
        elif pix.n == 1:
            arr = np.repeat(arr, 3, axis=2)
        return RenderedPage(
            rgb=np.ascontiguousarray(arr),
            clip_rect=(clip.x0, clip.y0, clip.x1, clip.y1),
        )
    finally:
        doc.close()


def page_count(path: str) -> int:
    doc = pymupdf.open(path)
    try:
        return doc.page_count
    finally:
        doc.close()


def analyze(path: str) -> PdfModel:
    model = PdfModel(file=str(path))
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        model.errors.append(f"open: {type(exc).__name__}: {exc}")
        return model

    for pno in range(doc.page_count):
        page = doc[pno]
        pp = PdfPage(page_no=pno + 1, width=page.rect.width, height=page.rect.height)

        # 표 영역
        table_rects = []
        try:
            tabs = page.find_tables()
            for t in tabs.tables:
                table_rects.append(tuple(t.bbox))
                pp.tables.append(tuple(t.bbox))
        except Exception as exc:
            model.errors.append(f"p{pno+1} find_tables: {type(exc).__name__}: {exc}")

        # 임베딩 폰트 목록
        try:
            for f in page.get_fonts(full=True):
                # (xref, ext, type, basefont, name, encoding, ...)
                xref = f[0]
                ext = f[1] if len(f) > 1 else ""
                ftype = f[2] if len(f) > 2 else ""
                basefont = f[3] if len(f) > 3 else ""
                embedded = bool(xref) and ext not in ("", "n/a")
                pp.fonts.append(PdfFont(basefont=basefont, embedded=embedded,
                                        type=ftype, ext=ext))
        except Exception as exc:
            model.errors.append(f"p{pno+1} get_fonts: {type(exc).__name__}: {exc}")

        # 텍스트 스팬
        try:
            data = page.get_text("dict")
            for block in data.get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        text = span.get("text", "")
                        if not text.strip():
                            continue
                        bbox = tuple(span.get("bbox", (0, 0, 0, 0)))
                        cx = (bbox[0] + bbox[2]) / 2
                        cy = (bbox[1] + bbox[3]) / 2
                        in_table = any(_point_in_rect(cx, cy, r) for r in table_rects)
                        flags = span.get("flags", 0)
                        font_raw = span.get("font", "")
                        pp.spans.append(PdfSpan(
                            text=text,
                            font_raw=font_raw,
                            font_base=strip_subset_prefix(font_raw),
                            size=round(span.get("size", 0.0), 2),
                            bold=bool(flags & FLAG_BOLD),
                            italic=bool(flags & FLAG_ITALIC),
                            color=span.get("color", 0),
                            bbox=bbox,
                            page=pno + 1,
                            in_table=in_table,
                        ))
        except Exception as exc:
            model.errors.append(f"p{pno+1} get_text: {type(exc).__name__}: {exc}")

        model.pages.append(pp)

    doc.close()
    return model
