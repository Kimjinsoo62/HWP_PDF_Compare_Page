"""Phase 2 모듈 자체 검증: 두부 탐지 + SSIM diff(동일/변형)."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import tofu_detect, visual_diff  # noqa: E402


def test_tofu() -> None:
    img = np.full((200, 400, 3), 255, np.uint8)
    n = 6
    for i in range(n):  # 빈 사각 박스(두부 모사)
        x = 20 + i * 40
        cv2.rectangle(img, (x, 90), (x + 18, 108), (0, 0, 0), 1)
    res = tofu_detect.detect_tofu(img)
    print(f"[두부] 그린 박스 {n}개 → 검출 {res.count}개")


def test_ssim() -> None:
    base = np.full((600, 420, 3), 255, np.uint8)
    cv2.putText(base, "SAMPLE TEXT LINE", (30, 100),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
    cv2.putText(base, "SECOND LINE HERE", (30, 200),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)

    same = base.copy()
    modified = base.copy()
    cv2.rectangle(modified, (30, 280), (300, 340), (0, 0, 0), -1)  # 큰 차이 영역

    d1, _ = visual_diff.compare_images(base, same)
    d2, ov = visual_diff.compare_images(base, modified)
    print(f"[SSIM] 동일: {d1.ssim} (박스 {len(d1.diff_boxes)})")
    print(f"[SSIM] 변형: {d2.ssim} (박스 {len(d2.diff_boxes)})")
    out = Path(__file__).resolve().parents[1] / "phase2_output"
    out.mkdir(exist_ok=True)
    cv2.imwrite(str(out / "selftest_diff.png"), ov)


if __name__ == "__main__":
    test_tofu()
    test_ssim()
