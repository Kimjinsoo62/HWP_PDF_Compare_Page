"""한컴 COM으로 .hwp(바이너리 OLE 포맷)를 임시 .hwpx로 변환.

비교 엔진(hwpx_model/hwpx_elements)은 .hwpx(zip+XML)만 파싱하므로, .hwp 입력은
한컴오피스 자동화로 .hwpx로 저장한 뒤 분석한다. Windows + 한컴오피스 전제.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path


def is_hwp(path: str) -> bool:
    return Path(path).suffix.lower() == ".hwp"


def to_hwpx(path: str) -> str:
    """.hwp를 임시 디렉터리의 .hwpx로 변환하고 그 경로를 반환.

    반환 경로는 cleanup()으로 정리한다(임시 디렉터리째 삭제).
    """
    import win32com.client as win32

    src = os.path.abspath(path)
    if not os.path.isfile(src):
        raise FileNotFoundError(src)

    hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    try:
        # 보안 경고 없이 열고 저장(등록된 FilePathCheckerModule 사용)
        try:
            hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
        except Exception:
            pass
        if not hwp.Open(src, "", ""):
            raise RuntimeError(f"한글 파일을 열 수 없습니다: {path}")
        try:
            hwp.XHwpWindows.Item(0).Visible = False   # 변환 중 창 숨김
        except Exception:
            pass

        tmpdir = tempfile.mkdtemp(prefix="hwpcmp_")
        out = os.path.join(tmpdir, Path(path).stem + ".hwpx")
        if not hwp.SaveAs(out, "HWPX", ""):
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise RuntimeError("HWPX로 변환(SaveAs)에 실패했습니다.")
        if not os.path.isfile(out):
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise RuntimeError("변환된 HWPX 파일이 생성되지 않았습니다.")
        return out
    finally:
        try:
            hwp.Clear(1)
        except Exception:
            pass
        try:
            hwp.Quit()
        except Exception:
            pass


def cleanup(converted_path: str | None) -> None:
    """to_hwpx가 만든 임시 .hwpx(디렉터리째)를 삭제."""
    if not converted_path:
        return
    try:
        shutil.rmtree(os.path.dirname(converted_path), ignore_errors=True)
    except Exception:
        pass
