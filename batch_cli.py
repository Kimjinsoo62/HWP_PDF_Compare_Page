"""
폴더 일괄 처리: 폴더 내 같은 이름의 HWPX+PDF 쌍을 찾아 일괄 비교/주석/리포트.

매칭 규칙: 'name.hwpx' ↔ 'name.pdf' (확장자 제외 동일 stem)

사용법:
  python batch_cli.py --dir 입력폴더 --out 출력폴더
  python batch_cli.py --dir 입력폴더 --out 출력폴더 --tofu
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

from src import pipeline, annotate, report_html, report_excel


def find_pairs(folder: Path) -> list:
    pairs = []
    for hwpx in sorted(folder.glob("*.hwpx")):
        pdf = hwpx.with_suffix(".pdf")
        if pdf.exists():
            pairs.append((hwpx, pdf))
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(description="HWPX-PDF 폴더 일괄 비교")
    parser.add_argument("--dir", required=True, help="입력 폴더")
    parser.add_argument("--out", default="batch_output", help="출력 폴더")
    parser.add_argument("--tofu", action="store_true")
    args = parser.parse_args()

    src_dir = Path(args.dir)
    if not src_dir.is_dir():
        print(f"[오류] 폴더 없음: {src_dir}")
        return 1
    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)

    pairs = find_pairs(src_dir)
    if not pairs:
        print(f"[안내] '{src_dir}'에서 동일 이름의 HWPX+PDF 쌍을 찾지 못함")
        return 1

    index = []
    for hwpx, pdf in pairs:
        stem = hwpx.stem
        doc_out = out_root / stem
        doc_out.mkdir(parents=True, exist_ok=True)
        try:
            issues, summary = pipeline.collect_issues(str(hwpx), str(pdf),
                                                      include_tofu=args.tofu)
            stats = annotate.annotate_pdf(str(pdf), issues,
                                          str(doc_out / "annotated.pdf"))
            report_html.write_html(summary, issues, str(doc_out / "report.html"),
                                   title=f"{stem} 비교 리포트")
            report_excel.write_excel(summary, issues, str(doc_out / "report.xlsx"))
            (doc_out / "report.json").write_text(
                json.dumps({"summary": summary, "issues": issues},
                           ensure_ascii=False, indent=2), encoding="utf-8")
            bs = summary.get("by_severity", {})
            index.append({"doc": stem, "total": summary.get("total_issues", 0),
                          "high": bs.get("high", 0), "medium": bs.get("medium", 0),
                          "low": bs.get("low", 0), "annotated": stats["annotated"],
                          "error": None})
            print(f"[OK] {stem}: 이슈 {summary.get('total_issues',0)}건")
        except Exception as exc:
            index.append({"doc": stem, "error": f"{type(exc).__name__}: {exc}"})
            print(f"[실패] {stem}: {exc}")

    _write_index(out_root, index)
    print(f"\n문서 {len(pairs)}건 처리 완료 → {out_root / 'index.html'}")
    return 0


def _write_index(out_root: Path, index: list) -> None:
    (out_root / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = []
    for r in index:
        if r.get("error"):
            rows.append(f"<tr><td>{html.escape(r['doc'])}</td>"
                        f"<td colspan=5 style='color:#c00'>{html.escape(r['error'])}</td></tr>")
        else:
            rows.append(
                f"<tr><td><a href='{html.escape(r['doc'])}/report.html'>{html.escape(r['doc'])}</a></td>"
                f"<td style='text-align:center'>{r['total']}</td>"
                f"<td style='text-align:center;color:#c0392b'>{r['high']}</td>"
                f"<td style='text-align:center;color:#b9770e'>{r['medium']}</td>"
                f"<td style='text-align:center'>{r['low']}</td>"
                f"<td style='text-align:center'>{r['annotated']}</td></tr>")
    doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<title>일괄 비교 인덱스</title>
<style>body{{font-family:'Malgun Gothic',sans-serif;margin:24px;}}
table{{border-collapse:collapse;width:100%;}}th,td{{border:1px solid #ddd;padding:6px 10px;}}
th{{background:#f4f6fb;}}</style></head><body>
<h1>HWP–PDF 일괄 비교 인덱스</h1>
<table><thead><tr><th>문서</th><th>총 이슈</th><th>높음</th><th>중간</th><th>낮음</th><th>주석</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></body></html>"""
    (out_root / "index.html").write_text(doc, encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
