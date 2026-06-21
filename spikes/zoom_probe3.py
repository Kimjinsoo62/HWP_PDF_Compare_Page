"""여러 ViewZoom 설정의 전체 창 스크린샷을 저장(육안 확인용)."""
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


def set_zoom(hwp, ztype, ratio=None):
    act = hwp.CreateAction("ViewZoom")
    s = act.CreateSet()
    act.GetDefault(s)
    s.SetItem("ZoomType", int(ztype))
    if ratio is not None:
        s.SetItem("ZoomRatio", int(ratio))
    act.Execute(s)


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

    for label, zt, r in (("t1", 1, None), ("t1_r70", 1, 70),
                         ("t0_r70", 0, 70), ("t2_r70", 2, 70)):
        try:
            set_zoom(hwp, zt, r)
            grab(hwnd, label)
        except Exception as e:
            print(label, "ERR", e)

    try: hwp.Clear(1); hwp.Quit()
    except Exception: pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"))
