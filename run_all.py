"""
통합 실행(Phase 1~5): HWPX↔PDF 비교 → 이슈 수집 → 비인쇄 주석 PDF
+ JSON/HTML/Excel 리포트.

사용법:
  python run_all.py --hwpx 문서.hwpx --pdf 문서.pdf --out result_output
  python run_all.py --hwpx 문서.hwpx --pdf 문서.pdf --out result_output --tofu
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src import (pipeline, pdf_analyzer, annotate,
                 report_html, report_excel)


def render_previews(pdf_path: str, out_dir: Path, dpi: int = 110) -> list:
    """주석 PDF 페이지를 PNG로 렌더(HTML 미리보기용)."""
    imgs = []
    n = pdf_analyzer.page_count(pdf_path)
    for i in range(n):
        rgb = pdf_analyzer.render_page(pdf_path, i, dpi=dpi).rgb
        from PIL import Image
        p = out_dir / f"preview_{i+1:03d}.png"
        Image.fromarray(rgb).save(str(p))
        imgs.append(str(p))
    return imgs


def main() -> int:
    parser = argparse.ArgumentParser(description="HWPX-PDF 통합 비교/주석/리포트")
    parser.add_argument("--hwpx", required=True)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--out", default="result_output")
    parser.add_argument("--tofu", action="store_true",
                        help="픽셀 기반 두부 탐지 포함(CJK 오탐 많음, 실험적)")
    parser.add_argument("--no-preview", action="store_true",
                        help="HTML 페이지 미리보기 생략")
    parser.add_argument("--no-elements", action="store_true",
                        help="이미지/페이지양식/도형 등 요소 비교 생략")
    parser.add_argument("--style", action="store_true",
                        help="STYLE_MISMATCH(굵게/기울임) 포함(PDF 플래그 부정확, 오탐 많음)")
    parser.add_argument("--table-cells", action="store_true",
                        help="find_tables 격자 기반 표 셀/구조 비교 포함(병합셀 양식에서 오탐 많음)")
    args = parser.parse_args()

    for p in (args.hwpx, args.pdf):
        if not Path(p).exists():
            print(f"[오류] 파일 없음: {p}")
            return 1

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    issues, summary = pipeline.collect_issues(args.hwpx, args.pdf,
                                              include_tofu=args.tofu,
                                              include_elements=not args.no_elements,
                                              include_style=args.style,
                                              include_table_match=args.table_cells)

    # 비인쇄 주석 PDF
    annotated_path = out / "annotated.pdf"
    stats = annotate.annotate_pdf(args.pdf, issues, str(annotated_path))

    # 리포트
    (out / "combined_report.json").write_text(
        json.dumps({"summary": summary, "issues": issues, "annotate": stats},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    page_images = None
    if not args.no_preview:
        page_images = render_previews(str(annotated_path), out)

    html_path = report_html.write_html(summary, issues, str(out / "report.html"),
                                       page_images=page_images)
    xlsx_path = report_excel.write_excel(summary, issues, str(out / "report.xlsx"))

    bs = summary.get("by_severity", {})
    print(f"총 이슈 {summary.get('total_issues', 0)}건 "
          f"(높음 {bs.get('high',0)}/중간 {bs.get('medium',0)}/낮음 {bs.get('low',0)})")
    print(f"  폰트 {summary.get('phase1_font',0)} / 표셀 {summary.get('phase2_table',0)} / "
          f"요소 {summary.get('elements',0)} / 두부 {summary.get('tofu',0)}")
    print(f"주석 {stats['annotated']}건  유형별 {stats['by_type']}")
    print(f"[주석 PDF] {annotated_path}")
    print(f"[HTML] {html_path}")
    print(f"[Excel] {xlsx_path}")
    print(f"[JSON] {out / 'combined_report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
