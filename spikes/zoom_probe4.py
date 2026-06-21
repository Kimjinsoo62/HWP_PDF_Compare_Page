"""HParameterSet.HViewProperties 속성 방식으로 줌 비율 적용 시도."""
from __future__ import annotations
import sys, time
from pathlib import Path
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


def grab(hwnd, name):
    time.sleep(0.8)
    rect = win32gui.GetWindowRect(hwnd)
    out = Path("spike_output"); out.mkdir(exist_ok=True)
    p = out / f"zoom_{name}.png"
    ImageGrab.grab(bbox=rect).save(str(p))
    print("saved", p)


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

    for label, zt, r in (("hv_t0_r50", 0, 50), ("hv_t0_r75", 0, 75),
                         ("hv_t1", 1, None)):
        try:
            hwp.HAction.GetDefault("ViewZoom", hwp.HParameterSet.HViewProperties.HSet)
            vp = hwp.HParameterSet.HViewProperties
            vp.ZoomType = zt
            if r is not None:
                vp.ZoomRatio = r
            hwp.HAction.Execute("ViewZoom", hwp.HParameterSet.HViewProperties.HSet)
            # 적용 후 현재 비율 읽기
            hwp.HAction.GetDefault("ViewZoom", hwp.HParameterSet.HViewProperties.HSet)
            print(label, "-> ZoomType=", hwp.HParameterSet.HViewProperties.ZoomType,
                  "ZoomRatio=", hwp.HParameterSet.HViewProperties.ZoomRatio)
            grab(hwnd, label)
        except Exception as e:
            print(label, "ERR", repr(e))

    try: hwp.Clear(1); hwp.Quit()
    except Exception: pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"))
