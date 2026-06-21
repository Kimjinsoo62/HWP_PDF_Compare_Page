"""비교 결과 리포트 출력 (JSON + 사람이 읽는 요약 텍스트)."""

from __future__ import annotations

import json
from pathlib import Path

from .compare import CompareResult

_SEV_LABEL = {"high": "[높음]", "medium": "[중간]", "low": "[낮음]"}


def write_reports(result: CompareResult, out_dir: str) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    json_path = out / "compare_report.json"
    json_path.write_text(
        json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    txt_path = out / "compare_summary.txt"
    txt_path.write_text(_render_text(result), encoding="utf-8")

    return {"json": str(json_path), "txt": str(txt_path)}


def _render_text(result: CompareResult) -> str:
    s = result.summary
    lines = []
    lines.append("=" * 60)
    lines.append("HWP-PDF 폰트 비교 리포트")
    lines.append("=" * 60)
    lines.append(f"HWPX: {s.get('hwpx')}")
    lines.append(f"PDF : {s.get('pdf')}")
    lines.append(f"HWPX 런 수: {s.get('hwpx_runs')}  /  PDF 페이지: {s.get('pdf_pages')}")
    lines.append(f"PDF 사용 폰트: {', '.join(s.get('pdf_fonts', [])) or '(없음)'}")
    lines.append("-" * 60)
    bs = s.get("by_severity", {})
    lines.append(f"총 이슈: {s.get('total_issues')}  "
                 f"(높음 {bs.get('high', 0)} / 중간 {bs.get('medium', 0)} / 낮음 {bs.get('low', 0)})")
    lines.append(f"표(table) 범위 이슈: {s.get('table_scope_issues')}")
    bt = s.get("by_type", {})
    if bt:
        lines.append("유형별: " + ", ".join(f"{k}={v}" for k, v in bt.items()))
    lines.append("-" * 60)

    if not result.issues:
        lines.append("검출된 이슈 없음 ✅")
    for i in result.issues:
        scope = "표" if i.scope == "table" else "본문"
        loc = f" p{i.page}" if i.page else ""
        lines.append(f"{_SEV_LABEL.get(i.severity, '')} ({scope}{loc}) {i.type}: {i.message}")
        if i.intended or i.actual:
            lines.append(f"      의도: {i.intended}  →  실제: {i.actual}")
    return "\n".join(lines) + "\n"
