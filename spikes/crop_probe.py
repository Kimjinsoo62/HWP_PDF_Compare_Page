"""캡처 이미지에서 페이지 영역만 윤곽 검출로 크롭하는 로직 검증."""
from __future__ import annotations
import sys
from pathlib import Path
import numpy as np
import cv2
from PIL import Image


def crop_page(img: Image.Image, expected_aspect: float | None = 0.707,
              white_thr: int = 244) -> tuple[Image.Image, tuple | None]:
    arr = np.asarray(img.convert("L"))
    H, W = arr.shape
    _, mask = cv2.threshold(arr, white_thr, 255, cv2.THRESH_BINARY)
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    best_score = -1.0
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w < W * 0.12 or h < H * 0.25:
            continue
        if y < H * 0.07:          # 상단 툴바/리본 영역 제외
            continue
        aspect = w / h
        area = w * h
        # 세로 페이지 비율(기본 0.707)에 가까울수록 가점
        if expected_aspect:
            asp_pen = abs(aspect - expected_aspect)
            if asp_pen > 0.35:
                continue
            score = area * (1.0 - asp_pen)
        else:
            score = area
        if score > best_score:
            best_score = score
            best = (x, y, w, h)
    if not best:
        return img, None
    x, y, w, h = best
    return img.crop((x, y, x + w, y + h)), best


def main():
    out = Path("spike_output"); out.mkdir(exist_ok=True)
    files = sys.argv[1:] or [
        "render_output/hwp_page_001.png",
        "spike_output/zoom_t0_r70.png",
        "spike_output/zoom_hv_t0_r50.png",
    ]
    for f in files:
        p = Path(f)
        if not p.exists():
            print("skip(없음)", f); continue
        im = Image.open(f)
        cropped, box = crop_page(im)
        name = out / f"crop_{p.stem}.png"
        cropped.save(str(name))
        print(f"{f}: orig={im.size} box={box} -> {cropped.size} saved={name}")


if __name__ == "__main__":
    main()
