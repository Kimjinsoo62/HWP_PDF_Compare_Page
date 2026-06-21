"""
HWPX ↔ PDF 폰트 비교 CLI (Phase 1).

사용법:
  python compare_cli.py --hwpx 문서.hwpx --pdf 문서.pdf --out report_output
"""

from __future__ import annotations

import argparse
from pathlib import Path

from src import hwpx_model, pdf_analyzer, compare, report


def main() -> int:
    parser = argparse.ArgumentParser(description="HWPX-PDF 폰트 비교")
    parser.add_argument("--hwpx", required=True, help="원본 HWPX 경로")
    parser.add_argument("--pdf", required=True, help="비교할 PDF 경로")
    parser.add_argument("--out", default="report_output", help="리포트 출력 폴더")
    args = parser.parse_args()

    if not Path(args.hwpx).exists():
        print(f"[오류] HWPX 없음: {args.hwpx}")
        return 1
    if not Path(args.pdf).exists():
        print(f"[오류] PDF 없음: {args.pdf}")
        return 1

    hwpx = hwpx_model.extract(args.hwpx)
    pdf = pdf_analyzer.analyze(args.pdf)
    result = compare.compare(hwpx, pdf)
    paths = report.write_reports(result, args.out)

    print(report._render_text(result))
    if hwpx.errors:
        print("HWPX 파싱 경고:", hwpx.errors)
    if pdf.errors:
        print("PDF 분석 경고:", pdf.errors)
    print(f"\n[리포트] {paths['json']}")
    print(f"[요약]   {paths['txt']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
