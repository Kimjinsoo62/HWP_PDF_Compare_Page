"""
글자 깨짐(두부 '□') 탐지 — 휴리스틱.

폰트 글리프가 없으면 뷰어가 빈 사각 박스(.notdef)를 그린다. 렌더 이미지에서
  - 거의 정사각형이고
  - 내부가 비어 있으며(테두리만 어두움)
  - 텍스트 글자 크기 범위의
연결 요소를 찾아 후보로 카운트한다. 동일 크기 박스가 모여 있을수록 깨짐 가능성↑.

완벽한 판별은 아니며(아이콘/네모 글머리표 등 오탐 가능), Phase 3에서 폰트 임베딩
신호(Phase 1)와 교차검증해 신뢰도를 높인다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass
class TofuResult:
    count: int = 0
    boxes: list = field(default_factory=list)  # (x, y, w, h)


def detect_tofu(img_rgb: np.ndarray,
                min_size: int = 6, max_size: int = 60,
                interior_fill_max: float = 0.25) -> TofuResult:
    """렌더 이미지에서 빈 사각 박스(두부) 후보 검출."""
    gray = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2GRAY) if img_rgb.ndim == 3 else img_rgb
    # 어두운 획 = 전경
    _, binimg = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    contours, _ = cv2.findContours(binimg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if not (min_size <= w <= max_size and min_size <= h <= max_size):
            continue
        ar = w / float(h)
        if not (0.7 <= ar <= 1.4):  # 거의 정사각형
            continue
        # 내부가 비어 있는가: 사각형 둘레는 어둡고 내부는 밝음
        roi = binimg[y:y + h, x:x + w]
        if roi.size == 0:
            continue
        inner = roi[max(1, h // 4):h - max(1, h // 4), max(1, w // 4):w - max(1, w // 4)]
        if inner.size == 0:
            continue
        interior_fill = inner.mean() / 255.0
        border = (roi.mean() / 255.0)
        if interior_fill <= interior_fill_max and border > interior_fill:
            boxes.append((int(x), int(y), int(w), int(h)))

    # 비슷한 크기끼리 모여 있는지(군집)로 신뢰도 보강: 단순히 개수만 보고
    return TofuResult(count=len(boxes), boxes=boxes)
