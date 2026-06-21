"""각 ZoomType이 페이지를 창에 어떻게 맞추는지 흰 페이지 bbox로 측정."""
from __future__ import annotations
import sys, time
from pathlib import Path
import numpy as np
from PIL import ImageGrab
import win32com.client as win32
import win32gui, win32con


def find_win():
    m = []
    def cb(h, _):
        if win32gui.IsWindowVisible(h):
            t = win32gui.GetWindowText(h) or ""
            c = win32gui.GetClassName(h) or ""
            if "한글" in t or "HWP" in c.upper() or "Hwp" in c:
                m.append(h)
    win32gui.EnumWindows(cb, None)
    return m[0] if m else None


def measure(hwnd):
    rect = win32gui.GetWindowRect(hwnd)
    shot = ImageGrab.grab(bbox=rect)
    arr = np.asarray(shot.convert("L"))
    H, W = arr.shape
    mask = arr >= 232
    col = mask.sum(0); row = mask.sum(1)
    cols = np.where(col > 0.5 * col.max())[0]
    rows = np.where(row > 0.5 * row.max())[0]
    if len(cols) < 2 or len(rows) < 2:
        return W, H, None
    x0, x1, y0, y1 = cols[0], cols[-1], rows[0], rows[-1]
    return W, H, (int(x0), int(y0), int(x1), int(y1))


def set_zoom(hwp, ztype, ratio=None):
    act = hwp.CreateAction("ViewZoom")
    s = act.CreateSet()
    act.GetDefault(s)
    s.SetItem("ZoomType", int(ztype))
    if ratio is not None:
        try:
            s.SetItem("ZoomRatio", int(ratio))
        except Exception as e:
            print("  ratio set err", e)
    act.Execute(s)


def main(path):
    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
    hwp.Open(str(Path(path).resolve()), "", "")
    hwp.XHwpWindows.Item(0).Visible = True
    hwnd = find_win()
    win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    try: win32gui.SetForegroundWindow(hwnd)
    except Exception: pass
    time.sleep(1.0)

    for zt in (1, 2, 7):
        set_zoom(hwp, zt)
        time.sleep(0.8)
        W, H, bbox = measure(hwnd)
        if bbox:
            x0, y0, x1, y1 = bbox
            print(f"ZoomType={zt}: win={W}x{H} page_bbox=({x0},{y0},{x1},{y1}) "
                  f"pw={x1-x0} ph={y1-y0} h_frac={(y1-y0)/H:.2f}")
        else:
            print(f"ZoomType={zt}: win={W}x{H} page bbox 미검출")

    for r in (60, 70, 80):
        set_zoom(hwp, 1, r)
        time.sleep(0.8)
        W, H, bbox = measure(hwnd)
        if bbox:
            x0, y0, x1, y1 = bbox
            print(f"type=1 ratio={r}: win={W}x{H} pw={x1-x0} ph={y1-y0} h_frac={(y1-y0)/H:.2f}")
        else:
            print(f"type=1 ratio={r}: bbox 미검출")

    try: hwp.Clear(1); hwp.Quit()
    except Exception: pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"))
