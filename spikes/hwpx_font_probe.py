"""
보너스 프로브: HWPX 파일에서 '의도된 폰트 모델'을 추출한다.
(한컴 설치 없이 파일만으로 동작 — Phase 1 비교 로직의 기준 데이터)

HWPX = zip 컨테이너. 주요 파일:
  - Contents/header.xml  : 글꼴 정의(fontfaces) + 글자모양(charPr)
  - Contents/section*.xml : 문단/런(run)이 charPrIDRef로 글자모양 참조, 표는 <tbl>

추출 내용
  1) 글꼴 목록: id, face(글꼴명), type, 대체글꼴(substFont), 임베딩 여부
  2) 글자모양(charPr): id -> 언어별 fontRef, 크기(pt), bold/italic
  3) 사용 통계: 어떤 글자모양이 본문/표 안에서 각각 몇 번 쓰였는지
     -> 요청하신 "표 안/위 폰트" 집중 점검의 기준 데이터

사용법:
  python spikes/hwpx_font_probe.py --file 문서.hwpx --out spike_output
"""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


def _local(tag: str) -> str:
    """네임스페이스를 떼고 로컬 태그명만 반환 (HWPX 네임스페이스 변동 대비)."""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _attr(elem, name: str):
    """네임스페이스 무시하고 속성값 조회."""
    for k, v in elem.attrib.items():
        if _local(k) == name:
            return v
    return None


def _children(elem, name: str):
    return [c for c in elem if _local(c.tag) == name]


def parse_fonts(header_root) -> dict:
    """fontfaces 파싱 -> 언어별 글꼴 목록."""
    fonts: dict[str, dict] = {}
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
                "lang": lang,
                "id": fid,
                "face": _attr(font, "face"),
                "type": _attr(font, "type"),
                "substFont": subst,
                "embedded": embedded,
            }
    return fonts


def parse_charpr(header_root) -> dict:
    """charPr(글자모양) 파싱 -> id별 글꼴 참조 / 크기 / 스타일."""
    charprs: dict[str, dict] = {}
    for el in header_root.iter():
        if _local(el.tag) != "charPr":
            continue
        cid = _attr(el, "id")
        # height: 1/100 pt 단위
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
        bold = any(_local(c.tag) == "bold" for c in el)
        italic = any(_local(c.tag) == "italic" for c in el)
        charprs[cid] = {
            "id": cid,
            "size_pt": size_pt,
            "fontRefs": font_refs,
            "bold": bold,
            "italic": italic,
        }
    return charprs


def scan_usage(section_root) -> dict:
    """런(run)의 charPrIDRef 사용 횟수를 본문/표 안으로 구분 집계."""
    usage: dict[str, dict] = {}

    def walk(elem, inside_table: bool):
        lname = _local(elem.tag)
        now_table = inside_table or lname == "tbl"
        if lname == "run":
            cid = _attr(elem, "charPrIDRef")
            if cid is not None:
                rec = usage.setdefault(cid, {"in_body": 0, "in_table": 0})
                rec["in_table" if now_table else "in_body"] += 1
        for ch in elem:
            walk(ch, now_table)

    walk(section_root, False)
    return usage


def main() -> int:
    parser = argparse.ArgumentParser(description="HWPX 폰트 모델 프로브")
    parser.add_argument("--file", required=True, help="HWPX 파일 경로")
    parser.add_argument("--out", default="spike_output", help="산출물 폴더")
    args = parser.parse_args()

    src = Path(args.file).resolve()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not src.exists():
        print(f"[오류] 파일 없음: {src}")
        return 1

    result: dict = {"file": str(src), "fonts": {}, "charPr": {}, "usage": {},
                    "sections_scanned": 0, "errors": []}

    try:
        with zipfile.ZipFile(src) as zf:
            names = zf.namelist()
            header_name = next((n for n in names if n.endswith("header.xml")), None)
            if header_name:
                header_root = ET.fromstring(zf.read(header_name))
                result["fonts"] = parse_fonts(header_root)
                result["charPr"] = parse_charpr(header_root)
            else:
                result["errors"].append("header.xml 없음")

            section_names = sorted(
                n for n in names
                if "section" in n.lower() and n.endswith(".xml")
            )
            agg: dict[str, dict] = {}
            for sn in section_names:
                try:
                    sroot = ET.fromstring(zf.read(sn))
                    u = scan_usage(sroot)
                    for cid, rec in u.items():
                        a = agg.setdefault(cid, {"in_body": 0, "in_table": 0})
                        a["in_body"] += rec["in_body"]
                        a["in_table"] += rec["in_table"]
                    result["sections_scanned"] += 1
                except Exception as exc:
                    result["errors"].append(f"{sn}: {type(exc).__name__}: {exc}")
            result["usage"] = agg
    except Exception as exc:
        result["errors"].append(f"open zip: {type(exc).__name__}: {exc}")

    # 사람이 읽기 쉬운 요약: 표 안에서 쓰인 글자모양 -> 글꼴명 연결
    summary = []
    for cid, rec in result["usage"].items():
        cp = result["charPr"].get(cid, {})
        hangul_ref = cp.get("fontRefs", {}).get("hangul")
        face = None
        if hangul_ref is not None:
            f = result["fonts"].get(f"HANGUL:{hangul_ref}")
            face = f["face"] if f else None
        summary.append({
            "charPrID": cid,
            "hangul_font": face,
            "size_pt": cp.get("size_pt"),
            "bold": cp.get("bold"),
            "in_body": rec["in_body"],
            "in_table": rec["in_table"],
        })
    summary.sort(key=lambda x: x["in_table"], reverse=True)
    result["table_focus_summary"] = summary

    out_path = out_dir / "hwpx_font_model.json"
    out_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"글꼴 {len(result['fonts'])}개, 글자모양 {len(result['charPr'])}개, "
          f"섹션 {result['sections_scanned']}개 분석")
    print(f"[완료] 폰트 모델: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
