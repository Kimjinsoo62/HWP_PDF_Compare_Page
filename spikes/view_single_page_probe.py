"""ViewZoom ZoomCntX/Y 로 한 페이지 보기 테스트."""
from __future__ import annotations
import sys
from pathlib import Path
import win32com.client as win32

def main(path):
    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    hwp.SetMessageBoxMode(0x111111)
    hwp.Open(str(Path(path).resolve()), "", "")
    act = hwp.CreateAction("ViewZoom")
    s = act.CreateSet()
    act.GetDefault(s)
    for name in ("ZoomType", "ZoomCntX", "ZoomCntY", "ZoomRatio", "ZoomCustomDlg"):
        try:
            print(f"  default {name} = {s.Item(name)}")
        except Exception as e:
            print(f"  default {name} error: {e}")
    s.SetItem("ZoomType", 1)  # FitPage
    s.SetItem("ZoomCntX", 1)
    s.SetItem("ZoomCntY", 1)
    ok = act.Execute(s)
    print("Execute FitPage 1x1 ->", ok)
    hwp.Clear(1)
    hwp.Quit()
    return 0

if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"
    raise SystemExit(main(p))
