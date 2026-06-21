"""
'정답 화면' 캡처 유틸 (Windows + 한컴 COM).

Phase 0 결론에 따라 PrintWindow(GPU 캔버스 검정 문제) 대신
창 최대화 + 전경화 후 ImageGrab으로 실제 화면 픽셀을 캡처하고,
흰 페이지 영역을 자동 crop한다. 페이지별로 스크롤하며 캡처한다.

주의: 화면이 가려지지 않고 전경에 있어야 정확히 캡처된다(스크린 그랩 특성).
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageGrab


# HwpZoomType 이름 → 정수 폴백 (버전에 따라 일부 이름은 미지원)
_ZOOM_INT = {"FitPage": 1, "WholePage": 1, "FitWidth": 2, "AutoFitWidth": 7}


def _set_zoom(hwp, zoom_type: str = "FitPage") -> bool:
    """ViewZoom 액션으로 화면 줌 설정.

    zoom_type: "FitPage"(쪽 맞춤-페이지가 창에 꽉 차게) / "FitWidth" / "AutoFitWidth"
    """
    val = None
    try:
        val = int(hwp.HwpZoomType(zoom_type))
    except Exception:
        val = _ZOOM_INT.get(zoom_type, 1)
    try:
        act = hwp.CreateAction("ViewZoom")
        s = act.CreateSet()
        act.GetDefault(s)
        s.SetItem("ZoomType", int(val))  # 정수 지정이 가장 안정적
        act.Execute(s)
        return True
    except Exception:
        return False


def _find_hwp_window():
    import win32gui
    matches = []

    def _enum(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd) or ""
        cls = win32gui.GetClassName(hwnd) or ""
        if "한글" in title or "HWP" in cls.upper() or "Hwp" in cls:
            matches.append(hwnd)

    win32gui.EnumWindows(_enum, None)
    return matches[0] if matches else None


def _crop_white_page(img: Image.Image, bright_thr: int = 232) -> Image.Image:
    """이미지에서 흰 페이지(큰 밝은 사각형) 영역을 추정해 crop."""
    arr = np.asarray(img.convert("L"))
    mask = arr >= bright_thr
    col_cnt = mask.sum(axis=0)
    row_cnt = mask.sum(axis=1)
    if col_cnt.max() == 0 or row_cnt.max() == 0:
        return img
    cols = np.where(col_cnt > 0.5 * col_cnt.max())[0]
    rows = np.where(row_cnt > 0.5 * row_cnt.max())[0]
    if len(cols) < 2 or len(rows) < 2:
        return img
    x0, x1 = int(cols[0]), int(cols[-1])
    y0, y1 = int(rows[0]), int(rows[-1])
    if x1 - x0 < 50 or y1 - y0 < 50:
        return img
    return img.crop((x0, y0, x1 + 1, y1 + 1))


def capture_document(hwpx_path: str, out_dir: str, max_pages: int = 50,
                     fit: str = "FitPage") -> dict:
    """HWPX를 열고 페이지별 화면을 캡처해 PNG로 저장.

    fit: 캡처 시 화면 줌. "FitPage"면 페이지가 창에 꽉 차게 표시된 상태로 캡처.
    """
    import win32com.client as win32
    import win32gui
    import win32con

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    result: dict = {"images": [], "errors": [], "page_count": None}

    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
    try:
        hwp.SetMessageBoxMode(0x111111)  # 팝업 자동 처리(복구/덮어쓰기 등)
    except Exception:
        pass
    hwp.Open(str(Path(hwpx_path).resolve()), "", "")

    try:
        result["page_count"] = int(hwp.PageCount)
    except Exception:
        pass

    try:
        hwp.XHwpWindows.Item(0).Visible = True
    except Exception as exc:
        result["errors"].append(f"visible: {exc}")

    try:
        hwp.SetPosBySet  # noqa  (존재 확인 용도)
    except Exception:
        pass

    hwnd = _find_hwp_window()
    if not hwnd:
        result["errors"].append("창 핸들 못 찾음")
        _quit(hwp)
        return result

    win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    time.sleep(0.6)

    # 페이지가 창에 꽉 차게 표시되도록 줌 설정(쪽 전체 보기)
    if fit:
        if not _set_zoom(hwp, fit):
            result["errors"].append(f"zoom({fit}) 설정 실패")
        time.sleep(0.6)

    n_pages = result["page_count"] or 1
    n_pages = min(n_pages, max_pages)

    # 문서 처음으로 이동
    try:
        hwp.HAction.Run("MoveDocBegin")
    except Exception:
        pass

    for p in range(n_pages):
        time.sleep(0.6)
        rect = win32gui.GetWindowRect(hwnd)
        shot = ImageGrab.grab(bbox=rect)
        page_img = _crop_white_page(shot)
        img_path = out / f"hwp_page_{p + 1:03d}.png"
        page_img.save(str(img_path))
        result["images"].append(str(img_path))
        # 다음 페이지로
        try:
            hwp.HAction.Run("MovePageDown")
        except Exception as exc:
            result["errors"].append(f"page move {p+1}: {exc}")
            break

    _quit(hwp)
    return result


def _quit(hwp) -> None:
    try:
        hwp.Clear(1)
        hwp.Quit()
    except Exception:
        pass


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--out", default="render_output")
    parser.add_argument("--fit", default="FitPage",
                        help="FitPage(쪽 맞춤) / FitWidth / AutoFitWidth")
    args = parser.parse_args()
    res = capture_document(args.file, args.out, fit=args.fit)
    print(json.dumps(res, ensure_ascii=False, indent=2))
