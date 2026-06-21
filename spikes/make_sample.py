"""
검증용 샘플 HWPX 생성 (한컴 COM 사용).
제목/문단/표를 넣어 '표 안 폰트' 시나리오까지 캡처 검증에 쓴다.

사용법:
  python spikes/make_sample.py --out samples/test.hwpx
"""

from __future__ import annotations

import argparse
from pathlib import Path


def insert_text(hwp, text: str) -> None:
    hwp.HAction.GetDefault("InsertText", hwp.HParameterSet.HInsertText.HSet)
    hwp.HParameterSet.HInsertText.Text = text
    hwp.HAction.Execute("InsertText", hwp.HParameterSet.HInsertText.HSet)


def break_para(hwp) -> None:
    hwp.HAction.Run("BreakPara")


def try_create_table(hwp, rows: int = 2, cols: int = 2) -> bool:
    try:
        hwp.HAction.GetDefault("TableCreate", hwp.HParameterSet.HTableCreation.HSet)
        pset = hwp.HParameterSet.HTableCreation
        pset.Rows = rows
        pset.Cols = cols
        pset.WidthType = 0
        pset.HeightType = 0
        pset.CreateItemArray("ColWidth", cols)
        for i in range(cols):
            pset.ColWidth.SetItem(i, 4000)
        pset.CreateItemArray("RowHeight", rows)
        for i in range(rows):
            pset.RowHeight.SetItem(i, 1000)
        hwp.HAction.Execute("TableCreate", pset.HSet)
        return True
    except Exception as exc:
        print(f"[경고] 표 생성 실패(텍스트만으로 진행): {type(exc).__name__}: {exc}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="samples/test.hwpx")
    args = parser.parse_args()

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    import win32com.client as win32
    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")

    try:
        hwp.HAction.Run("FileNew")
    except Exception:
        pass

    insert_text(hwp, "HWP-PDF 비교 테스트 문서")
    break_para(hwp)
    insert_text(hwp, "본문 문단입니다. 폰트 치환/변형 검증용 텍스트.")
    break_para(hwp)

    if try_create_table(hwp, 2, 2):
        # 표 첫 셀에 텍스트 입력 (표 안 폰트 검증용)
        insert_text(hwp, "표안 텍스트 A")

    saved = False
    try:
        hwp.SaveAs(str(out_path), "HWPX", "")
        saved = out_path.exists()
    except Exception as exc:
        print(f"[오류] HWPX 저장 실패: {type(exc).__name__}: {exc}")

    try:
        hwp.Clear(1)
        hwp.Quit()
    except Exception:
        pass

    print(f"saved={saved} path={out_path}")
    return 0 if saved else 1


if __name__ == "__main__":
    raise SystemExit(main())
