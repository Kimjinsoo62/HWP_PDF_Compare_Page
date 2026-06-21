"""한글 프레임의 자식 창 구조 조사: 문서 캔버스 HWND 식별용."""
from __future__ import annotations
import sys
from pathlib import Path
import win32com.client as win32
import win32gui


def find_frame():
    m = []
    def cb(h, _):
        if win32gui.IsWindowVisible(h):
            t = win32gui.GetWindowText(h) or ""
            c = win32gui.GetClassName(h) or ""
            if "한글" in t or "HWP" in c.upper() or "Hwp" in c:
                m.append(h)
    win32gui.EnumWindows(cb, None)
    return m[0] if m else None


def dump(hwnd, depth, lines):
    def cb(child, _):
        cls = win32gui.GetClassName(child) or ""
        txt = (win32gui.GetWindowText(child) or "")[:30]
        rect = win32gui.GetWindowRect(child)
        vis = win32gui.IsWindowVisible(child)
        w = rect[2] - rect[0]; h = rect[3] - rect[1]
        lines.append(f"{'  '*depth}hwnd={child} cls='{cls}' vis={vis} "
                     f"size={w}x{h} txt='{txt}'")
        dump(child, depth + 1, lines)
    win32gui.EnumChildWindows(hwnd, cb, None)


def main(path):
    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    try:
        hwp.SetMessageBoxMode(0x111111)
    except Exception:
        pass
    hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
    hwp.Open(str(Path(path).resolve()), "", "")
    try:
        hwp.XHwpWindows.Item(0).Visible = True
    except Exception:
        pass
    frame = find_frame()
    print("FRAME", frame, "cls", win32gui.GetClassName(frame),
          "rect", win32gui.GetWindowRect(frame))
    lines = []
    dump(frame, 1, lines)
    print("\n".join(lines))
    hwp.Clear(1); hwp.Quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"))
