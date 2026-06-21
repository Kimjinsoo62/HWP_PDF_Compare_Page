"""이슈 수집 공통 파이프라인 (CLI/GUI 공용)."""

from __future__ import annotations

from dataclasses import asdict

from . import (hwpx_model, pdf_analyzer, compare, table_match, tofu_detect,
               hwpx_elements, pdf_elements, compare_elements, hwp_convert)


def _dedup_issues(issues: list) -> list:
    """동일 위치·동일 내용 이슈 중복 제거.

    HWPX의 같은 텍스트가 여러 런으로 나뉘어 같은 PDF 스팬(동일 bbox)에
    매칭되면 같은 이슈가 여러 번 생성된다(예: 같은 자리의 '사항'이 6회 리스트).
    bbox까지 동일할 때만 중복으로 보므로 서로 다른 위치의 항목은 보존된다.
    """
    seen: set = set()
    out: list = []
    for it in issues:
        bbox = it.get("bbox")
        bbox_key = tuple(round(float(v), 1) for v in bbox) if bbox else None
        key = (it.get("type"), it.get("scope"), it.get("page"),
               it.get("intended"), it.get("actual"), it.get("text"),
               it.get("message"), bbox_key)
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


def collect_issues(hwpx_path: str, pdf_path: str,
                   include_tofu: bool = False, include_elements: bool = True,
                   include_style: bool = False, include_table_match: bool = False,
                   dpi: int = 150) -> tuple[list, dict]:
    """Phase 1(폰트) + 요소(양식/이미지/도형)[+표셀/스타일/두부] 이슈.

    include_style: PDF의 bold/italic 플래그는 임베드 CJK 글꼴에서 부정확해 기본 비활성.
    include_table_match: PyMuPDF find_tables 격자 기반 표 셀/구조 비교. 병합셀이
        많은 양식에서 오탐이 많고 본문 비교(표 scope)와 중복돼 기본 비활성.
    """
    # .hwp(바이너리 OLE)는 임시 .hwpx로 변환해 분석(.hwpx 전용 파서 대응).
    src_hwpx = hwpx_path
    _tmp_hwpx = None
    if hwp_convert.is_hwp(hwpx_path):
        src_hwpx = hwp_convert.to_hwpx(hwpx_path)
        _tmp_hwpx = src_hwpx
    try:
        hwpx = hwpx_model.extract(src_hwpx)
        pdf = pdf_analyzer.analyze(pdf_path)
        result = compare.compare(hwpx, pdf, include_style=include_style)

        issues = [asdict(i) for i in result.issues]
        n_font = len(issues)

        table_issues = []
        if include_table_match:
            table_issues = table_match.match_tables(src_hwpx, pdf_path)
            issues.extend(asdict(i) for i in table_issues)

        n_elem = 0
        if include_elements:
            h_el = hwpx_elements.extract_elements(src_hwpx)
            p_el = pdf_elements.extract(pdf_path)
            elem_issues = compare_elements.compare_elements(
                h_el, p_el, include_tables=include_table_match)
            issues.extend(asdict(i) for i in elem_issues)
            n_elem = len(elem_issues)

        n_tofu = 0
        if include_tofu:
            scale = 72.0 / dpi
            for i in range(pdf_analyzer.page_count(pdf_path)):
                rgb = pdf_analyzer.render_page(pdf_path, i, dpi=dpi).rgb
                for (x, y, w, h) in tofu_detect.detect_tofu(rgb).boxes:
                    issues.append({
                        "type": "TOFU", "severity": "medium", "scope": "body",
                        "message": "글자 깨짐(빈 사각형) 의심", "intended": None,
                        "actual": None, "text": None, "page": i + 1,
                        "bbox": (x * scale, y * scale, (x + w) * scale, (y + h) * scale),
                    })
                    n_tofu += 1

        issues = _dedup_issues(issues)

        summary = dict(result.summary)
        summary.update({
            "phase1_font": n_font,
            "phase2_table": len(table_issues),
            "elements": n_elem,
            "tofu": n_tofu,
            "total_issues": len(issues),
        })
        # 심각도 집계 갱신(요소/두부 포함)
        by_sev = {"high": 0, "medium": 0, "low": 0}
        by_type: dict = {}
        table_cnt = 0
        for it in issues:
            by_sev[it["severity"]] = by_sev.get(it["severity"], 0) + 1
            by_type[it["type"]] = by_type.get(it["type"], 0) + 1
            if it.get("scope") == "table":
                table_cnt += 1
        summary["by_severity"] = by_sev
        summary["by_type"] = by_type
        summary["table_scope_issues"] = table_cnt
        return issues, summary
    finally:
        hwp_convert.cleanup(_tmp_hwpx)
