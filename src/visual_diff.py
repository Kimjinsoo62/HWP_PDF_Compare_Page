"""
시각 SSIM diff: HWP '정답 화면' 이미지 ↔ PDF 렌더 이미지를 페이지 단위로 비교.

두 이미지는 해상도/여백/DPI가 다르므로
  1) 그레이스케일 + 내용 영역 autocrop
  2) 공통 크기로 resize
  3) (선택) ECC 정렬로 미세 어긋남 보정
  4) SSIM 계산 + 차이 영역 박스 + 히트맵 오버레이
순으로 처리한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from skimage.metrics import structural_similarity


@dataclass
class DiffResult:
    ssim: float
    diff_boxes: list = field(default_factory=list)  # (x, y, w, h) in 비교 좌표계
    size: tuple = (0, 0)
    aligned: bool = False


def _to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    return img


def autocrop_content(gray: np.ndarray, bright_bg_thr: int = 245) -> np.ndarray:
    """배경(흰색) 여백을 잘라 내용 영역만 남김."""
    mask = gray < bright_bg_thr  # 내용(어두운) 픽셀
    if not mask.any():
        return gray
    ys, xs = np.where(mask)
    y0, y1 = ys.min(), ys.max()
    x0, x1 = xs.min(), xs.max()
    pad = 4
    y0 = max(0, y0 - pad); x0 = max(0, x0 - pad)
    y1 = min(gray.shape[0] - 1, y1 + pad); x1 = min(gray.shape[1] - 1, x1 + pad)
    return gray[y0:y1 + 1, x0:x1 + 1]


def preprocess(img_rgb: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    gray = _to_gray(img_rgb)
    cropped = autocrop_content(gray)
    return cv2.resize(cropped, size, interpolation=cv2.INTER_AREA)


def _align_ecc(reference: np.ndarray, moving: np.ndarray) -> tuple[np.ndarray, bool]:
    """ECC로 moving을 reference에 정렬. 실패 시 원본 반환."""
    try:
        warp = np.eye(2, 3, dtype=np.float32)
        criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 50, 1e-4)
        _, warp = cv2.findTransformECC(
            reference.astype(np.float32), moving.astype(np.float32),
            warp, cv2.MOTION_AFFINE, criteria, None, 5)
        aligned = cv2.warpAffine(moving, warp, (reference.shape[1], reference.shape[0]),
                                 flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP,
                                 borderValue=255)
        return aligned, True
    except cv2.error:
        return moving, False


def compare_images(hwp_rgb: np.ndarray, pdf_rgb: np.ndarray,
                   size: tuple[int, int] = (1000, 1414),
                   align: bool = True,
                   diff_thr: float = 0.35,
                   min_box_area: int = 80) -> tuple[DiffResult, np.ndarray]:
    """두 페이지 이미지를 비교. (결과, 히트맵 오버레이 BGR 이미지) 반환."""
    a = preprocess(hwp_rgb, size)   # reference (HWP 정답)
    b = preprocess(pdf_rgb, size)   # moving (PDF)

    aligned = False
    if align:
        b, aligned = _align_ecc(a, b)

    score, ssim_map = structural_similarity(a, b, full=True)
    diff = (1.0 - ssim_map)
    diff_u8 = np.clip(diff * 255, 0, 255).astype(np.uint8)

    _, thr = cv2.threshold(diff_u8, int(diff_thr * 255), 255, cv2.THRESH_BINARY)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    thr = cv2.morphologyEx(thr, cv2.MORPH_CLOSE, kernel, iterations=2)

    contours, _ = cv2.findContours(thr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w * h >= min_box_area:
            boxes.append((int(x), int(y), int(w), int(h)))

    # 히트맵 오버레이 (PDF 위에 차이 영역 표시)
    overlay = cv2.cvtColor(b, cv2.COLOR_GRAY2BGR)
    heat = cv2.applyColorMap(diff_u8, cv2.COLORMAP_JET)
    overlay = cv2.addWeighted(overlay, 0.7, heat, 0.3, 0)
    for (x, y, w, h) in boxes:
        cv2.rectangle(overlay, (x, y), (x + w, y + h), (0, 0, 255), 2)

    result = DiffResult(ssim=round(float(score), 4), diff_boxes=boxes,
                        size=size, aligned=aligned)
    return result, overlay
