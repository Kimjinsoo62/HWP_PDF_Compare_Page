"""Excel(.xlsx) 리포트 생성기 — 요약 시트 + 이슈 시트."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

_SEV_FILL = {
    "high": PatternFill("solid", fgColor="F8CBAD"),
    "medium": PatternFill("solid", fgColor="FFE699"),
    "low": PatternFill("solid", fgColor="E2E2E2"),
}
_HEADER_FILL = PatternFill("solid", fgColor="D9E1F2")


def write_excel(summary: dict, issues: list, out_path: str) -> str:
    wb = Workbook()

    # 요약 시트
    ws = wb.active
    ws.title = "요약"
    ws["A1"] = "HWP–PDF 폰트 비교 리포트"
    ws["A1"].font = Font(size=14, bold=True)
    pairs = [
        ("HWPX", summary.get("hwpx", "")),
        ("PDF", summary.get("pdf", "")),
        ("총 이슈", summary.get("total_issues", 0)),
        ("높음", summary.get("by_severity", {}).get("high", 0)),
        ("중간", summary.get("by_severity", {}).get("medium", 0)),
        ("낮음", summary.get("by_severity", {}).get("low", 0)),
        ("폰트 이슈", summary.get("phase1_font", "")),
        ("표 셀 이슈", summary.get("phase2_table", "")),
        ("요소 이슈", summary.get("elements", "")),
    ]
    for i, (k, v) in enumerate(pairs, start=3):
        ws[f"A{i}"] = k
        ws[f"A{i}"].font = Font(bold=True)
        ws[f"B{i}"] = v
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 70

    # 유형별
    r = 3 + len(pairs) + 1
    ws[f"A{r}"] = "유형별 건수"; ws[f"A{r}"].font = Font(bold=True)
    for t, c in summary.get("by_type", {}).items():
        r += 1
        ws[f"A{r}"] = t
        ws[f"B{r}"] = c

    # 이슈 시트
    ws2 = wb.create_sheet("이슈")
    headers = ["유형", "심각도", "범위", "페이지", "의도", "실제", "텍스트", "메시지"]
    ws2.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws2.cell(row=1, column=c)
        cell.font = Font(bold=True)
        cell.fill = _HEADER_FILL
    for it in issues:
        ws2.append([
            it.get("type", ""), it.get("severity", ""),
            "표" if it.get("scope") == "table" else "본문",
            it.get("page") or "", it.get("intended") or "",
            it.get("actual") or "", it.get("text") or "", it.get("message", ""),
        ])
        fill = _SEV_FILL.get(it.get("severity", ""))
        if fill:
            ws2.cell(row=ws2.max_row, column=2).fill = fill
    widths = [22, 10, 8, 8, 16, 16, 24, 50]
    for i, w in enumerate(widths, start=1):
        ws2.column_dimensions[chr(64 + i)].width = w
    ws2.freeze_panes = "A2"
    ws2.auto_filter.ref = f"A1:H{ws2.max_row}"

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out))
    return str(out)
