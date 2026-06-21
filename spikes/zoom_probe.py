"""페이지 크기 조회 + 퍼센트 줌(ViewZoom ZoomType=0) 동작 확인."""
from __future__ import annotations
import sys
from pathlib import Path
import win32com.client as win32


def main(path):
    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    try:
        hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
    except Exception:
        pass
    try:
        hwp.SetMessageBoxMode(0x111111)
    except Exception:
        pass
    hwp.Open(str(Path(path).resolve()), "", "")

    # 페이지 크기(HWPUNIT, 1pt=100unit) 조회
    try:
        pset = hwp.HParameterSet.HSecDef
        hwp.HAction.GetDefault("PageSetup", pset.HSet)
        pw = pset.PageDef.PaperWidth
        ph = pset.PageDef.PaperHeight
        ml = pset.PageDef.LeftMargin
        print("PAGE hwpunit width=%s height=%s -> pt %.1f x %.1f leftmargin=%s"
              % (pw, ph, pw / 100.0, ph / 100.0, ml))
    except Exception as e:
        print("PAGE size error:", e)

    # 퍼센트 줌 시도
    for zt, zr in ((0, 140), (0, 75)):
        try:
            act = hwp.CreateAction("ViewZoom")
            s = act.CreateSet()
            act.GetDefault(s)
            s.SetItem("ZoomType", zt)
            s.SetItem("ZoomRatio", zr)
            ok = act.Execute(s)
            print(f"ViewZoom ZoomType={zt} ZoomRatio={zr} -> {ok}")
        except Exception as e:
            print(f"ViewZoom ZoomType={zt} ZoomRatio={zr} error:", e)

    hwp.Clear(1)
    hwp.Quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"))
