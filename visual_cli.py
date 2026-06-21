"""
Phase 2 CLI: 시각 비교(SSIM diff) + 두부 탐지 + 표 셀 매칭.

사용 예:
  # PDF만: 페이지 렌더 + 두부 탐지 (+ HWPX 주면 표 셀 매칭)
  python visual_cli.py --pdf 문서.pdf --hwpx 문서.hwpx --out phase2_output

  # HWP 화면 이미지(폴더)와 SSIM diff까지:
  python visual_cli.py --pdf 문서.pdf --hwp-images render_output --out phase2_output
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np

from src import pdf_analyzer, visual_diff, tofu_detect, table_match


def _save_rgb(path: Path, rgb: np.ndarray) -> None:
    cv2.imwrite(str(path), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))


def _load_hwp_images(folder: str) -> list:
    if not folder:
        return []
    p = Path(folder)
    return sorted([str(x) for x in p.glob("*.png")])


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 2 시각/표 비교")
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--hwpx", default=None, help="표 셀 매칭용 HWPX")
    parser.add_argument("--hwp-images", default=None, help="HWP 페이지 PNG 폴더(SSIM용)")
    parser.add_argument("--out", default="phase2_output")
    parser.add_argument("--dpi", type=int, default=150)
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"pdf": args.pdf, "pages": [], "table_issues": [], "errors": []}

    hwp_imgs = _load_hwp_images(args.hwp_images)
    n_pages = pdf_analyzer.page_count(args.pdf)

    for i in range(n_pages):
        page_rec: dict = {"page": i + 1}
        pdf_rgb = pdf_analyzer.render_page(args.pdf, i, dpi=args.dpi).rgb
        _save_rgb(out / f"pdf_page_{i+1:03d}.png", pdf_rgb)

        # 두부 탐지
        tofu = tofu_detect.detect_tofu(pdf_rgb)
        page_rec["tofu_count"] = tofu.count
        if tofu.boxes:
            ov = cv2.cvtColor(pdf_rgb, cv2.COLOR_RGB2BGR).copy()
            for (x, y, w, h) in tofu.boxes:
                cv2.rectangle(ov, (x, y), (x + w, y + h), (0, 165, 255), 2)
            cv2.imwrite(str(out / f"tofu_page_{i+1:03d}.png"), ov)

        # SSIM diff (HWP 이미지가 있으면)
        if i < len(hwp_imgs):
            hwp_rgb = cv2.cvtColor(cv2.imread(hwp_imgs[i]), cv2.COLOR_BGR2RGB)
            diff, overlay = visual_diff.compare_images(hwp_rgb, pdf_rgb)
            cv2.imwrite(str(out / f"diff_page_{i+1:03d}.png"), overlay)
            page_rec["ssim"] = diff.ssim
            page_rec["diff_box_count"] = len(diff.diff_boxes)
            page_rec["aligned"] = diff.aligned

        report["pages"].append(page_rec)

    # 표 셀 매칭
    if args.hwpx:
        try:
            issues = table_match.match_tables(args.hwpx, args.pdf)
            report["table_issues"] = [asdict(x) for x in issues]
        except Exception as exc:
            report["errors"].append(f"table_match: {type(exc).__name__}: {exc}")

    (out / "phase2_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"페이지 {n_pages}개 처리")
    for pr in report["pages"]:
        line = f"  p{pr['page']}: 두부 {pr.get('tofu_count', 0)}개"
        if "ssim" in pr:
            line += f", SSIM {pr['ssim']} (diff박스 {pr['diff_box_count']}, 정렬={pr['aligned']})"
        print(line)
    print(f"표 셀 이슈: {len(report['table_issues'])}건")
    print(f"[리포트] {out / 'phase2_report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
