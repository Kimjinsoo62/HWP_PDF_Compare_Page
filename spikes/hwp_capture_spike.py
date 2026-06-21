"""
Phase 0 스파이크: 한컴오피스(한/글) COM 자동화로 HWP/HWPX의
'정답 화면'을 페이지 단위 이미지로 추출할 수 있는지 검증한다.

이 프로젝트의 최대 리스크 = "HWP 편집기가 실제로 그리는 렌더링"을
페이지별 이미지로 안정적으로 얻는 것. 본 스크립트는 가능한 경로를
모두 시도하고, 무엇이 동작하는지 capability 리포트(JSON)로 남긴다.

검증 항목
  1) 한컴 COM 연결 / 버전 확인
  2) (선택) 보안 모듈 등록으로 파일 열기 대화상자 억제
  3) 문서 열기 + 전체 페이지 수 확인
  4) [경로 A] FileSaveAsPdf -> PyMuPDF로 페이지 렌더 (한컴 PDF 엔진)
  5) [경로 B] 편집기 창 캡처(PrintWindow) -> 실제 화면 렌더(실험적)

사용법 (한컴 설치 + Windows에서):
  python spikes/hwp_capture_spike.py                      # 연결/버전만 확인
  python spikes/hwp_capture_spike.py --file 문서.hwpx     # 전체 캡처 시도
  python spikes/hwp_capture_spike.py --file 문서.hwpx --out spike_output

주의: 경로 A는 한컴의 PDF 엔진을 쓰므로 '검증 대상 PDF'와 동일 엔진일 수 있다.
'정답 화면'으로서의 신뢰도는 경로 B(창 캡처)가 더 높다. 두 경로 중
어느 쪽이 실제로 동작하는지가 이 스파이크의 핵심 산출물이다.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Optional


@dataclass
class CapabilityReport:
    platform: str = sys.platform
    python_version: str = sys.version.split()[0]
    com_connected: bool = False
    hwp_version: Optional[str] = None
    security_module_registered: bool = False
    file_opened: bool = False
    page_count: Optional[int] = None
    path_a_pdf_export: dict = field(default_factory=dict)   # 한컴 PDF 내보내기 + 렌더
    path_b_window_capture: dict = field(default_factory=dict)  # 편집기 창 캡처
    errors: list = field(default_factory=list)

    def add_error(self, where: str, exc: Exception) -> None:
        self.errors.append({"where": where, "error": f"{type(exc).__name__}: {exc}"})


def connect_hwp(report: CapabilityReport):
    """한컴 COM 객체 생성. 실패 시 None."""
    try:
        import win32com.client as win32
    except Exception as exc:  # pywin32 미설치
        report.add_error("import win32com", exc)
        return None

    try:
        hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
    except Exception:
        try:
            hwp = win32.Dispatch("HWPFrame.HwpObject")
        except Exception as exc:
            report.add_error("Dispatch HWPFrame.HwpObject", exc)
            return None

    report.com_connected = True
    try:
        report.hwp_version = str(hwp.Version)
    except Exception as exc:
        report.add_error("read Version", exc)
    return hwp


def register_security_module(hwp, report: CapabilityReport) -> None:
    """파일 열기 시 뜨는 보안 경고 대화상자 억제 시도.

    'FilePathCheckerModule'이 레지스트리에 등록되어 있어야 조용히 열린다.
    등록 안 되어 있으면 실패할 수 있고, 그 경우 Open 시 대화상자가 뜬다.
    """
    try:
        hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
        report.security_module_registered = True
    except Exception as exc:
        report.add_error("RegisterModule(FilePathCheckDLL)", exc)


def open_document(hwp, file_path: Path, report: CapabilityReport) -> bool:
    """문서 열기. 포맷은 한컴이 자동 판별하도록 빈 문자열 전달."""
    try:
        ok = hwp.Open(str(file_path), "", "")
        # 일부 버전은 bool 대신 None 반환 -> PageCount로 성공 판단 보강
        report.file_opened = True
        try:
            report.page_count = int(hwp.PageCount)
        except Exception as exc:
            report.add_error("read PageCount", exc)
        return True if ok in (True, None) else bool(ok)
    except Exception as exc:
        report.add_error("Open", exc)
        return False


def path_a_export_pdf_and_render(hwp, out_dir: Path, report: CapabilityReport) -> None:
    """경로 A: 한컴의 FileSaveAsPdf로 PDF를 만든 뒤 PyMuPDF로 페이지 렌더."""
    info: dict[str, Any] = {"attempted": True, "success": False}
    pdf_path = out_dir / "hancom_export.pdf"
    try:
        pset = hwp.HParameterSet.HFileOpenSave
        hwp.HAction.GetDefault("FileSaveAsPdf", pset.HSet)
        pset.filename = str(pdf_path)
        pset.Format = "PDF"
        hwp.HAction.Execute("FileSaveAsPdf", pset.HSet)
        info["pdf_exported"] = pdf_path.exists()
    except Exception as exc:
        report.add_error("FileSaveAsPdf", exc)
        info["error"] = f"{type(exc).__name__}: {exc}"
        report.path_a_pdf_export = info
        return

    # 내보낸 PDF를 페이지별 PNG로 렌더
    try:
        import pymupdf  # PyMuPDF
        doc = pymupdf.open(str(pdf_path))
        page_imgs = []
        for i, page in enumerate(doc):
            pix = page.get_pixmap(dpi=150)
            img_path = out_dir / f"pageA_{i + 1:03d}.png"
            pix.save(str(img_path))
            page_imgs.append(img_path.name)
        info["rendered_pages"] = len(page_imgs)
        info["images"] = page_imgs
        info["success"] = len(page_imgs) > 0
        doc.close()
    except Exception as exc:
        report.add_error("render exported pdf", exc)
        info["error"] = f"{type(exc).__name__}: {exc}"

    report.path_a_pdf_export = info


def path_b_window_capture(hwp, out_dir: Path, report: CapabilityReport) -> None:
    """경로 B: 편집기 창을 PrintWindow로 캡처(실제 화면 렌더, 실험적).

    페이지 단위 정확 분할은 후속 과제. 여기서는 '창 캡처 자체가 되는가'를
    먼저 검증한다(첫 화면 1장 저장).
    """
    info: dict[str, Any] = {"attempted": True, "success": False}
    try:
        import ctypes
        from ctypes import wintypes
        import win32gui
        import win32ui

        # 편집기 창 표시
        try:
            win = hwp.XHwpWindows.Item(0)
            win.Visible = True
        except Exception as exc:
            report.add_error("XHwpWindows visible", exc)

        time.sleep(0.7)  # 렌더 안정화 대기

        hwnd = _find_hwp_window()
        info["hwnd_found"] = bool(hwnd)
        if not hwnd:
            info["error"] = "한/글 편집기 창 핸들을 찾지 못함"
            report.path_b_window_capture = info
            return

        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        width, height = right - left, bottom - top

        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(bmp)

        # PW_RENDERFULLCONTENT = 0x00000002 (Win10+에서 가속 콘텐츠 포함)
        result = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 2)
        info["printwindow_result"] = int(result)

        bmpinfo = bmp.GetInfo()
        bmpstr = bmp.GetBitmapBits(True)
        from PIL import Image
        img = Image.frombuffer(
            "RGB",
            (bmpinfo["bmWidth"], bmpinfo["bmHeight"]),
            bmpstr, "raw", "BGRX", 0, 1,
        )
        img_path = out_dir / "pageB_screen_001.png"
        img.save(str(img_path))
        info["image"] = img_path.name
        info["success"] = True

        win32gui.DeleteObject(bmp.GetHandle())
        save_dc.DeleteDC()
        mfc_dc.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwnd_dc)
    except Exception as exc:
        report.add_error("window capture", exc)
        info["error"] = f"{type(exc).__name__}: {exc}"

    report.path_b_window_capture = info


def _find_hwp_window() -> Optional[int]:
    """한/글 편집기 메인 창 핸들 탐색(제목/클래스 휴리스틱)."""
    import win32gui

    matches: list[int] = []

    def _enum(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd) or ""
        cls = win32gui.GetClassName(hwnd) or ""
        if "한글" in title or "HWP" in cls.upper() or "Hwp" in cls:
            matches.append(hwnd)

    win32gui.EnumWindows(_enum, None)
    return matches[0] if matches else None


def main() -> int:
    parser = argparse.ArgumentParser(description="한컴 COM 페이지 캡처 스파이크")
    parser.add_argument("--file", type=str, default=None, help="HWPX/HWP 파일 경로")
    parser.add_argument("--out", type=str, default="spike_output", help="산출물 폴더")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    report = CapabilityReport()

    hwp = connect_hwp(report)
    if hwp is None:
        _finish(report, out_dir)
        return 1

    register_security_module(hwp, report)

    if args.file:
        file_path = Path(args.file).resolve()
        if not file_path.exists():
            report.add_error("file check", FileNotFoundError(str(file_path)))
        elif open_document(hwp, file_path, report):
            path_a_export_pdf_and_render(hwp, out_dir, report)
            path_b_window_capture(hwp, out_dir, report)

    try:
        hwp.Clear(1)
        hwp.Quit()
    except Exception:
        pass

    _finish(report, out_dir)
    return 0


def _finish(report: CapabilityReport, out_dir: Path) -> None:
    report_path = out_dir / "capability_report.json"
    report_path.write_text(
        json.dumps(asdict(report), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
    print(f"\n[완료] 리포트: {report_path}")


if __name__ == "__main__":
    raise SystemExit(main())
