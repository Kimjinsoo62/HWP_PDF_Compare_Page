"""
HWPX의 '폰트 외 요소' 추출: 이미지/도형/표구조/페이지양식.

HWPX 단위(HWPUNIT) = 1/7200 inch → pt = value / 100 (pt = 1/72 inch).
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

HWPUNIT_TO_PT = 1.0 / 100.0

_SHAPE_TAGS = {"rect", "line", "ellipse", "arc", "polygon", "curve",
               "connectLine", "drawText", "textbox"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _attr(elem, name: str):
    for k, v in elem.attrib.items():
        if _local(k) == name:
            return v
    return None


def _to_pt(v) -> float | None:
    try:
        return round(int(v) * HWPUNIT_TO_PT, 1)
    except (TypeError, ValueError):
        return None


@dataclass
class HwpxImage:
    bin_id: str | None
    width_pt: float | None
    height_pt: float | None


@dataclass
class HwpxTableShape:
    rows: int
    cols: int
    merged: bool


@dataclass
class HwpxElements:
    file: str
    page_width_pt: float | None = None
    page_height_pt: float | None = None
    landscape: bool = False
    margins_pt: dict = field(default_factory=dict)
    images: list = field(default_factory=list)       # HwpxImage
    shapes: dict = field(default_factory=dict)        # kind -> count
    tables: list = field(default_factory=list)        # HwpxTableShape
    bindata_count: int = 0
    errors: list = field(default_factory=list)


def extract_elements(path: str) -> HwpxElements:
    el = HwpxElements(file=str(path))
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            el.bindata_count = sum(1 for n in names if "/BinData/" in n or n.startswith("BinData/"))

            sections = sorted(n for n in names
                              if "section" in n.lower() and n.endswith(".xml"))
            for sn in sections:
                try:
                    root = ET.fromstring(zf.read(sn))
                    _scan_section(root, el)
                except Exception as exc:
                    el.errors.append(f"{sn}: {type(exc).__name__}: {exc}")
    except Exception as exc:
        el.errors.append(f"open: {type(exc).__name__}: {exc}")
    return el


def _scan_section(root, el: HwpxElements) -> None:
    for node in root.iter():
        lname = _local(node.tag)

        if lname == "secPr" and el.page_width_pt is None:
            _read_page(node, el)

        elif lname == "pic":
            el.images.append(_read_pic(node))

        elif lname in _SHAPE_TAGS:
            el.shapes[lname] = el.shapes.get(lname, 0) + 1

        elif lname == "tbl":
            el.tables.append(_read_table(node))


def _read_page(secpr, el: HwpxElements) -> None:
    for ch in secpr.iter():
        ln = _local(ch.tag)
        if ln == "pagePr":
            el.page_width_pt = _to_pt(_attr(ch, "width"))
            el.page_height_pt = _to_pt(_attr(ch, "height"))
            # landscape 속성은 제본 방향 의미라 비신뢰 → 치수로 판정(PDF와 통일)
            if el.page_width_pt and el.page_height_pt:
                el.landscape = el.page_width_pt > el.page_height_pt
        elif ln == "margin":
            el.margins_pt = {
                "left": _to_pt(_attr(ch, "left")),
                "right": _to_pt(_attr(ch, "right")),
                "top": _to_pt(_attr(ch, "top")),
                "bottom": _to_pt(_attr(ch, "bottom")),
                "header": _to_pt(_attr(ch, "header")),
                "footer": _to_pt(_attr(ch, "footer")),
            }


def _read_pic(pic) -> HwpxImage:
    bin_id = None
    w = h = None
    for ch in pic.iter():
        ln = _local(ch.tag)
        if ln == "img" and bin_id is None:
            bin_id = _attr(ch, "binaryItemIDRef")
        if ln in ("sz", "orgSz", "curSz") and w is None:
            w = _to_pt(_attr(ch, "width"))
            h = _to_pt(_attr(ch, "height"))
    return HwpxImage(bin_id=bin_id, width_pt=w, height_pt=h)


def _read_table(tbl) -> HwpxTableShape:
    rows = int(_attr(tbl, "rowCnt") or 0)
    cols = int(_attr(tbl, "colCnt") or 0)
    merged = False
    max_r = max_c = 0
    for tc in (c for c in tbl.iter() if _local(c.tag) == "tc"):
        span = next((s for s in tc if _local(s.tag) == "cellSpan"), None)
        if span is not None:
            cs = int(_attr(span, "colSpan") or 1)
            rs = int(_attr(span, "rowSpan") or 1)
            if cs > 1 or rs > 1:
                merged = True
        addr = next((a for a in tc if _local(a.tag) == "cellAddr"), None)
        if addr is not None:
            max_r = max(max_r, int(_attr(addr, "rowAddr") or 0))
            max_c = max(max_c, int(_attr(addr, "colAddr") or 0))
    if not rows:
        rows = max_r + 1
    if not cols:
        cols = max_c + 1
    return HwpxTableShape(rows=rows, cols=cols, merged=merged)
