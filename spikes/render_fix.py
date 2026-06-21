"""
'정답 화면' 렌더 보강 실험.
경로 B의 PrintWindow가 GPU 가속 캔버스를 못 잡아 본문이 검게 나오는 문제,
경로 A(PDF 저장) COM 예외 문제를 우회할 방법을 여러 개 시험한다.

시험 방법
  M1) hwp.SaveAs(path, "PDF", "")              - 간단 저장 API
  M2) HAction FileSaveAsPdf (기존 방식)         - 액션 기반
  M3) PIL ImageGrab 실제 화면 픽셀 캡처         - GPU 콘텐츠 포함(전경/가시 필요)

사용법:
  python spikes/render_fix.py --file samples/test.hwpx --out spike_output
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--out", default="spike_output")
    args = parser.parse_args()

    src = Path(args.file).resolve()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {"m1_saveas_pdf": {}, "m2_action_pdf": {}, "m3_imagegrab": {}}

    import win32com.client as win32
    import win32gui
    import win32con

    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
    hwp.Open(str(src), "", "")

    # 창 전경/최대화 (M3 대비)
    try:
        hwp.XHwpWindows.Item(0).Visible = True
    except Exception:
        pass

    # --- M1: SaveAs PDF ---
    p1 = out_dir / "m1.pdf"
    try:
        hwp.SaveAs(str(p1), "PDF", "")
        result["m1_saveas_pdf"] = {"success": p1.exists(), "size": p1.stat().st_size if p1.exists() else 0}
    except Exception as exc:
        result["m1_saveas_pdf"] = {"success": False, "error": f"{type(exc).__name__}: {exc}"}

    # --- M2: Action FileSaveAsPdf (PdfSaveOption 명시) ---
    p2 = out_dir / "m2.pdf"
    try:
        pset = hwp.HParameterSet.HFileOpenSave
        hwp.HAction.GetDefault("FileSaveAsPdf", pset.HSet)
        pset.filename = str(p2)
        pset.Format = "PDF"
        pset.Attributes = 0
        ok = hwp.HAction.Execute("FileSaveAsPdf", pset.HSet)
        result["m2_action_pdf"] = {"executed": bool(ok), "success": p2.exists(),
                                   "size": p2.stat().st_size if p2.exists() else 0}
    except Exception as exc:
        result["m2_action_pdf"] = {"success": False, "error": f"{type(exc).__name__}: {exc}"}

    # --- M3: 실제 화면 픽셀 캡처 (GPU 포함) ---
    try:
        from PIL import ImageGrab

        hwnd = _find_hwp_window()
        if hwnd:
            win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                pass
            time.sleep(1.2)
            rect = win32gui.GetWindowRect(hwnd)
            img = ImageGrab.grab(bbox=rect)
            p3 = out_dir / "m3_screen.png"
            img.save(str(p3))
            # 본문 영역(상단 리본 제외) 평균 밝기로 '검은 화면' 여부 추정
            import numpy as np
            arr = np.asarray(img.convert("RGB"))
            h = arr.shape[0]
            body = arr[int(h * 0.35):, :, :]  # 대략 본문 영역
            mean_brightness = float(body.mean())
            result["m3_imagegrab"] = {
                "success": True, "image": p3.name,
                "body_mean_brightness": round(mean_brightness, 1),
                "looks_black": mean_brightness < 20,
            }
        else:
            result["m3_imagegrab"] = {"success": False, "error": "창 핸들 못 찾음"}
    except Exception as exc:
        result["m3_imagegrab"] = {"success": False, "error": f"{type(exc).__name__}: {exc}"}

    try:
        hwp.Clear(1)
        hwp.Quit()
    except Exception:
        pass

    (out_dir / "render_fix_report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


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


if __name__ == "__main__":
    raise SystemExit(main())
