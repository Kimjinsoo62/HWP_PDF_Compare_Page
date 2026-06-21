"""
HWPX의 '의도된 폰트 모델' 추출기.

header.xml의 글꼴 정의/글자모양과, section*.xml의 런(run) 텍스트를 결합해
"이 텍스트는 어떤 글꼴/크기로 그려져야 하는가"를 구조화한다.
표(tbl) 내부 여부도 함께 기록(요청하신 표 안/위 폰트 집중 비교용).
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _attr(elem, name: str):
    for k, v in elem.attrib.items():
        if _local(k) == name:
            return v
    return None


def _children(elem, name: str):
    return [c for c in elem if _local(c.tag) == name]


@dataclass
class IntendedRun:
    text: str
    char_pr_id: str | None
    hangul_font: str | None
    latin_font: str | None
    size_pt: float | None
    bold: bool
    italic: bool
    in_table: bool
    section: int
    order: int


@dataclass
class HwpxModel:
    file: str
    fonts: dict = field(default_factory=dict)      # "LANG:id" -> {face,type,substFont,embedded}
    char_pr: dict = field(default_factory=dict)    # id -> {size_pt, fontRefs, bold, italic}
    runs: list = field(default_factory=list)       # list[IntendedRun]
    errors: list = field(default_factory=list)

    def font_face(self, lang: str, font_id: str | None) -> str | None:
        if font_id is None:
            return None
        rec = self.fonts.get(f"{lang}:{font_id}")
        return rec["face"] if rec else None


def _parse_fonts(header_root) -> dict:
    fonts: dict = {}
    for el in header_root.iter():
        if _local(el.tag) != "fontface":
            continue
        lang = _attr(el, "lang") or "UNKNOWN"
        for font in _children(el, "font"):
            fid = _attr(font, "id")
            subst = None
            embedded = False
            for ch in font:
                lname = _local(ch.tag)
                if lname == "substFont":
                    subst = _attr(ch, "face")
                if lname == "typeInfo" or _attr(ch, "binaryItemIDRef"):
                    embedded = True
            fonts[f"{lang}:{fid}"] = {
                "lang": lang, "id": fid, "face": _attr(font, "face"),
                "type": _attr(font, "type"), "substFont": subst, "embedded": embedded,
            }
    return fonts


def _parse_charpr(header_root) -> dict:
    charprs: dict = {}
    for el in header_root.iter():
        if _local(el.tag) != "charPr":
            continue
        cid = _attr(el, "id")
        height = _attr(el, "height")
        size_pt = round(int(height) / 100, 2) if height and height.isdigit() else None
        font_refs = {}
        for ch in el:
            if _local(ch.tag) == "fontRef":
                for lang in ("hangul", "latin", "hanja", "japanese", "other",
                             "symbol", "user"):
                    ref = _attr(ch, lang)
                    if ref is not None:
                        font_refs[lang] = ref
        charprs[cid] = {
            "id": cid, "size_pt": size_pt, "fontRefs": font_refs,
            "bold": any(_local(c.tag) == "bold" for c in el),
            "italic": any(_local(c.tag) == "italic" for c in el),
        }
    return charprs


def _run_text(run_elem) -> str:
    """run 하위의 <t> 텍스트만 수집(컨트롤/필드 제외 근사)."""
    parts: list[str] = []
    for node in run_elem.iter():
        if _local(node.tag) == "t":
            parts.append("".join(node.itertext()))
    return "".join(parts)


def extract(path: str) -> HwpxModel:
    model = HwpxModel(file=str(path))
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            header = next((n for n in names if n.endswith("header.xml")), None)
            if header:
                hroot = ET.fromstring(zf.read(header))
                model.fonts = _parse_fonts(hroot)
                model.char_pr = _parse_charpr(hroot)
            else:
                model.errors.append("header.xml 없음")

            sections = sorted(n for n in names
                              if "section" in n.lower() and n.endswith(".xml"))
            for si, sn in enumerate(sections):
                try:
                    sroot = ET.fromstring(zf.read(sn))
                    _scan_runs(sroot, si, model)
                except Exception as exc:
                    model.errors.append(f"{sn}: {type(exc).__name__}: {exc}")
    except Exception as exc:
        model.errors.append(f"open zip: {type(exc).__name__}: {exc}")
    return model


@dataclass
class HwpxCell:
    row: int
    col: int
    text: str
    font: str | None
    size_pt: float | None


@dataclass
class HwpxTable:
    section: int
    index: int
    rows: int
    cols: int
    cells: list = field(default_factory=list)  # list[HwpxCell]


def extract_tables(path: str) -> list:
    """HWPX의 표를 셀 단위로 추출(행/열 주소, 텍스트, 대표 글꼴/크기)."""
    model = extract(path)
    tables: list = []
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            sections = sorted(n for n in names
                              if "section" in n.lower() and n.endswith(".xml"))
            for si, sn in enumerate(sections):
                try:
                    sroot = ET.fromstring(zf.read(sn))
                    _scan_tables(sroot, si, model, tables)
                except Exception:
                    continue
    except Exception:
        pass
    return tables


def _scan_tables(root, section_idx: int, model: HwpxModel, tables: list) -> None:
    tbl_index = [0]

    def first_run_font(tc_elem):
        for node in tc_elem.iter():
            if _local(node.tag) == "run":
                cid = _attr(node, "charPrIDRef")
                cp = model.char_pr.get(cid, {})
                refs = cp.get("fontRefs", {})
                face = model.font_face("HANGUL", refs.get("hangul"))
                return face, cp.get("size_pt")
        return None, None

    def walk(elem):
        if _local(elem.tag) == "tbl":
            cells = []
            max_r = max_c = 0
            for tr in (c for c in elem.iter() if _local(c.tag) == "tc"):
                addr = next((a for a in tr if _local(a.tag) == "cellAddr"), None)
                col = int(_attr(addr, "colAddr") or 0) if addr is not None else 0
                row = int(_attr(addr, "rowAddr") or 0) if addr is not None else 0
                text = _run_text(tr)
                face, size = first_run_font(tr)
                cells.append(HwpxCell(row=row, col=col, text=text,
                                      font=face, size_pt=size))
                max_r = max(max_r, row); max_c = max(max_c, col)
            tables.append(HwpxTable(section=section_idx, index=tbl_index[0],
                                    rows=max_r + 1, cols=max_c + 1, cells=cells))
            tbl_index[0] += 1
            return  # 중첩 표는 단순화를 위해 더 내려가지 않음
        for ch in elem:
            walk(ch)

    walk(root)


def _scan_runs(section_root, section_idx: int, model: HwpxModel) -> None:
    order = [0]

    def walk(elem, inside_table: bool):
        lname = _local(elem.tag)
        now_table = inside_table or lname == "tbl"
        if lname == "run":
            cid = _attr(elem, "charPrIDRef")
            text = _run_text(elem)
            if text:
                cp = model.char_pr.get(cid, {})
                refs = cp.get("fontRefs", {})
                model.runs.append(IntendedRun(
                    text=text,
                    char_pr_id=cid,
                    hangul_font=model.font_face("HANGUL", refs.get("hangul")),
                    latin_font=model.font_face("LATIN", refs.get("latin")),
                    size_pt=cp.get("size_pt"),
                    bold=cp.get("bold", False),
                    italic=cp.get("italic", False),
                    in_table=now_table,
                    section=section_idx,
                    order=order[0],
                ))
                order[0] += 1
        for ch in elem:
            walk(ch, now_table)

    walk(section_root, False)
