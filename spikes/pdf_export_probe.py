"""한컴 COM으로 HWPX -> PDF 변환이 가능한지 여러 방법 검증."""
from __future__ import annotations
import sys, time
from pathlib import Path
import win32com.client as win32


def main(path: str) -> int:
    src = Path(path).resolve()
    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
    hwp.Open(str(src), "", "")

    out1 = src.with_name("export_saveas.pdf")
    out2 = src.with_name("export_action.pdf")
    for p in (out1, out2):
        try:
            p.unlink()
        except Exception:
            pass

    # 방법 1: SaveAs(Format="PDF")
    try:
        hwp.SaveAs(str(out1), "PDF", "")
        time.sleep(1.0)
        print(f"[1] SaveAs PDF -> exists={out1.exists()} size={out1.stat().st_size if out1.exists() else 0}")
    except Exception as e:
        print("[1] SaveAs ERR:", repr(e))

    # 방법 2: HAction FileSaveAsPdf + HParameterSet
    try:
        hwp.HAction.GetDefault("FileSaveAsPdf", hwp.HParameterSet.HFileOpenSave.HSet)
        hwp.HParameterSet.HFileOpenSave.filename = str(out2)
        hwp.HParameterSet.HFileOpenSave.Format = "PDF"
        hwp.HAction.Execute("FileSaveAsPdf", hwp.HParameterSet.HFileOpenSave.HSet)
        time.sleep(1.0)
        print(f"[2] FileSaveAsPdf -> exists={out2.exists()} size={out2.stat().st_size if out2.exists() else 0}")
    except Exception as e:
        print("[2] FileSaveAsPdf ERR:", repr(e))

    try:
        hwp.Clear(1); hwp.Quit()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"))
