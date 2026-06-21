"""비정상 종료 상태 정리 + SetMessageBoxMode로 복구 팝업 자동처리 검증."""
from __future__ import annotations
import sys
from pathlib import Path
import win32com.client as win32


def main(path):
    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    try:
        hwp.SetMessageBoxMode(0x111111)
        print("SetMessageBoxMode OK")
    except Exception as e:
        print("SetMessageBoxMode ERR", e)
    try:
        hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
    except Exception:
        pass
    hwp.Open(str(Path(path).resolve()), "", "")
    print("OPENED pages=", int(hwp.PageCount))
    hwp.Clear(1)
    hwp.Quit()
    print("QUIT_CLEAN")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"))
