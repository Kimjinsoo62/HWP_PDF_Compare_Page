"""
한컴 한글(HWP) 창을 비교 UI에 임베드하는 위젯 (Windows 전용).

화면 캡처 대신 한컴 한글 인스턴스를 실행해 문서를 열고,
그 창 HWND를 Qt 컨테이너로 감싸 라이브로 표시한다.
페이지 이동/줌은 COM 액션으로 제어한다.
휠은 임베드 오버레이 HWND로 가로채 한글 내부 행 스크롤을 차단한다.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, QPoint
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QSizePolicy

_ZOOM_INT = {"FitPage": 1, "FitWidth": 2, "AutoFitWidth": 7}
_WORKSPACE_BG = QColor("#a8a8a8")
_GWL_STYLE = -16
_WM_MOUSEWHEEL = 0x020A
_WM_MOUSEHWHEEL = 0x020E
_WM_VSCROLL = 0x0115
_WM_SETREDRAW = 0x000B
_SB_VERT = 1
_SB_LINEUP = 0
_SB_LINEDOWN = 1
# 오버레이 → 한글 편집창 전달(클릭만, MOVE/HOVER 제외로 ctypes 오류·로그 폭주 방지)
_MOUSE_FORWARD = frozenset({
    0x0201, 0x0202, 0x0203,
    0x0204, 0x0205, 0x0206,
    0x0207, 0x0208, 0x0209,
    0x020B, 0x020C,
})

_WHEEL_SUBCLASSES: dict[int, tuple[int, object]] = {}
_OVERLAY_SUBCLASSES: dict[int, tuple[int, object]] = {}
_SUBCLASSPROC_TYPE = None


def _subclass_ctypes():
    """64-bit Windows WPARAM/LPARAM ctypes 시그니처."""
    global _SUBCLASSPROC_TYPE
    comctl32 = ctypes.windll.comctl32
    if _SUBCLASSPROC_TYPE is not None:
        return comctl32, _SUBCLASSPROC_TYPE
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        WPARAM = ctypes.c_uint64
        LPARAM = ctypes.c_int64
    else:
        WPARAM = ctypes.c_uint32
        LPARAM = ctypes.c_int32
    LRESULT = ctypes.c_ssize_t
    UINT_PTR = getattr(wintypes, "UINT_PTR", ctypes.c_size_t)
    DWORD_PTR = getattr(wintypes, "DWORD_PTR", ctypes.c_size_t)
    comctl32.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    comctl32.DefSubclassProc.restype = LRESULT
    _SUBCLASSPROC_TYPE = ctypes.WINFUNCTYPE(
        LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM, UINT_PTR, DWORD_PTR)
    return comctl32, _SUBCLASSPROC_TYPE


def _def_subclass_proc(comctl32, hwnd, msg, wparam, lparam) -> int:
    try:
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            wp = ctypes.c_uint64(int(wparam) & 0xFFFFFFFFFFFFFFFF).value
            lp = ctypes.c_int64(int(lparam)).value
        else:
            wp = ctypes.c_uint32(int(wparam) & 0xFFFFFFFF).value
            lp = ctypes.c_int32(int(lparam)).value
        return int(comctl32.DefSubclassProc(hwnd, msg, wp, lp))
    except Exception:
        return 0


class HwpEmbed(QWidget):
    """한컴 한글 창 임베드 컨테이너."""

    page_step = Signal(int)
    workspace_color = Signal(object)   # 한글 여백색 실측값(QColor) → PDF 뷰 배경 통일

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 320)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(self.backgroundRole(), _WORKSPACE_BG)
        self.setPalette(pal)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self.placeholder = QLabel(
            "한글 문서 임베드 영역\n\n"
            "HWPX/HWP 파일을 이 영역에 드래그앤드롭하거나\n"
            "'HWPX 열기'로 문서를 불러오면\n"
            "한컴 한글이 이 영역에 라이브로 표시됩니다.\n"
            "(한컴오피스 설치 필요)")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setStyleSheet("color:#888; font-size:13px;")
        self._lay.addWidget(self.placeholder)

        self.hwp = None
        self.hwnd = None
        self.frame_hwnd = None
        self.edit_hwnd = None
        self._overlay_hwnd = None
        self._embedded = False
        self._wheel_guard_pending = False
        self.page_count = 0
        self.current_page = 1
        self._zoom = "FitPage"
        self._last_wheel_ms = 0.0
        self._zoom_applied = False
        self._screen_rect: tuple[int, int, int, int] | None = None

        self._in_layout = False
        self._in_zoom = False
        self._last_layout_key = None
        self._last_zoom_viewport: tuple[int, int] | None = None
        self._paper_outline = False

        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.timeout.connect(self._do_layout)

        self._zoom_timer = QTimer(self)
        self._zoom_timer.setSingleShot(True)
        self._zoom_timer.timeout.connect(self._apply_zoom_once)

        self._resize_zoom_timer = QTimer(self)
        self._resize_zoom_timer.setSingleShot(True)
        self._resize_zoom_timer.timeout.connect(self._apply_resize_zoom)

        self._enforce_view_timer = QTimer(self)
        self._enforce_view_timer.setSingleShot(True)
        self._enforce_view_timer.timeout.connect(self._enforce_single_page_view)

        self.setAcceptDrops(True)
        self._drop_callback = None
        self._drop_mode = False
        self._chrome_visible = False   # True면 한글 편집 UI(리본/메뉴)까지 표시

    def set_drop_callback(self, callback):
        """(hwpx_path|None, pdf_path|None) -> None"""
        self._drop_callback = callback

    def set_drop_mode(self, active: bool):
        """드래그 중 Win32 오버레이·한글 HWND가 Qt 드롭을 가로채지 않도록 조정."""
        if self._drop_mode == active:
            return
        self._drop_mode = active
        try:
            import win32gui
            import win32con
            if self._overlay_hwnd and win32gui.IsWindow(self._overlay_hwnd):
                win32gui.ShowWindow(
                    self._overlay_hwnd,
                    win32con.SW_HIDE if active else win32con.SW_SHOW)
            if self.hwnd and win32gui.IsWindow(self.hwnd):
                if active:
                    win32gui.SetWindowPos(
                        self.hwnd, win32con.HWND_BOTTOM, 0, 0, 0, 0,
                        win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)
                else:
                    self._raise_hwnd()
                    self._position_overlay()
        except Exception:
            pass

    def dragEnterEvent(self, event):
        from gui.file_drop import has_drop_files
        if has_drop_files(event.mimeData()):
            self.set_drop_mode(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        from gui.file_drop import has_drop_files
        if has_drop_files(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.set_drop_mode(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        from gui.file_drop import parse_drop_paths
        hwpx, pdf = parse_drop_paths(event.mimeData())
        self.set_drop_mode(False)
        if not hwpx and not pdf:
            event.ignore()
            return
        event.acceptProposedAction()
        if self._drop_callback:
            self._drop_callback(hwpx, pdf)

    def open(self, hwpx_path: str) -> int:
        import win32com.client as win32
        import win32gui

        if self.hwp is None:
            self.hwp = self._create_hwp_dispatch(win32)
            self._register_security_module()

        self._start_access_allower()
        self.hwp.Open(str(Path(hwpx_path).resolve()), "", "")
        try:
            self.page_count = int(self.hwp.PageCount)
        except Exception:
            self.page_count = 0
        try:
            self.hwp.XHwpWindows.Item(0).Visible = True
        except Exception:
            pass

        frame = self._find_window(win32gui)
        if not frame:
            raise RuntimeError("한글 창 핸들을 찾지 못했습니다.")
        self.frame_hwnd = frame
        self.edit_hwnd = self._find_edit_window(win32gui, frame)
        self._zoom = "FitPage"
        self._zoom_applied = False
        self._last_layout_key = None
        self._last_zoom_viewport = None
        self.current_page = 0
        self._paper_outline = False
        self._embed(frame)
        self.goto_page(1)
        QTimer.singleShot(350, self.refresh_view)
        # 한글이 페이지·여백을 모두 그린 뒤 여백색을 실측해 PDF 배경과 통일.
        QTimer.singleShot(800, self._sample_workspace_color)
        return self.page_count

    @staticmethod
    def _create_hwp_dispatch(win32):
        try:
            return win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
        except Exception:
            try:
                from gui.hwp_cache import clear_pywin32_gencache
                clear_pywin32_gencache()
            except Exception:
                pass
            return win32.gencache.EnsureDispatch("HWPFrame.HwpObject")

    def _register_security_module(self):
        """한컴 자동화 보안 모듈을 등록해 '접근 허용' 경고 자체를 끈다.

        FilePathCheckerModule.dll을 찾으면 레지스트리에 등록한 뒤
        RegisterModule을 호출해 경고 없이 파일을 연다. DLL이 없으면 이 호출은
        무효하며, 이때는 _start_access_allower가 뜨는 다이얼로그를 자동 승인한다.
        """
        try:
            self._ensure_security_module_registered()
        except Exception:
            pass
        try:
            self.hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
        except Exception:
            pass

    @staticmethod
    def _find_security_dll() -> Path | None:
        """FilePathCheckerModule.dll을 알려진 위치에서 탐색."""
        import sys

        candidates: list[Path] = []
        base = getattr(sys, "_MEIPASS", None)          # PyInstaller 번들
        if base:
            candidates.append(Path(base) / "FilePathCheckerModule.dll")
        root = Path(__file__).resolve().parents[1]      # 프로젝트 동봉
        candidates.append(root / "resources" / "FilePathCheckerModule.dll")
        try:                                            # pyhwpx 번들(설치 시)
            import pyhwpx
            candidates.append(
                Path(pyhwpx.__file__).parent / "FilePathCheckerModule.dll")
        except Exception:
            pass
        for c in candidates:
            try:
                if c.is_file():
                    return c
            except Exception:
                pass
        return None

    def _ensure_security_module_registered(self):
        """DLL을 찾으면 HKCU 레지스트리에 보안 모듈 경로를 등록한다(없으면 폴백)."""
        import winreg

        key_path = r"Software\HNC\HwpAutomation\Modules"
        # 이미 유효한 경로가 등록되어 있으면 그대로 사용.
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as k:
                val, _ = winreg.QueryValueEx(k, "FilePathCheckerModule")
                if val and Path(val).is_file():
                    return
        except OSError:
            pass
        dll = self._find_security_dll()
        if not dll:
            return  # DLL 없음 → 자동 클릭 폴백에 맡긴다.
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as k:
            winreg.SetValueEx(
                k, "FilePathCheckerModule", 0, winreg.REG_SZ, str(dll))

    def refresh_view(self):
        """레이아웃·줌·휠 가로채기·페이지 위치를 다시 적용."""
        if not self._embedded or not self.hwnd:
            return
        try:
            import win32gui
            self.edit_hwnd = self._find_edit_window(win32gui, self.hwnd)
        except Exception:
            pass
        self._strip_edit_scrollbars()
        self._update_screen_rect()
        self._last_layout_key = None
        self._do_layout()
        self._schedule_zoom()          # 줌 재적용(우측 잘림 교정)
        page = max(self.current_page, 1)
        self.goto_page(page)
        self._schedule_wheel_guard()
        self._raise_hwnd()

    def _sample_workspace_color(self):
        """임베드된 한글 창의 페이지 바깥 여백색을 화면에서 실측해 방출.

        FitPage 상태에서 페이지는 중앙에 내접하므로 네 모서리·좌우 가장자리는
        대부분 여백이다. 흰 종이(밝음)·검정 글자(어두움)는 제외하고, 가장 많이
        잡힌 색을 여백색으로 보고 workspace_color 시그널로 알린다.
        """
        if not self._embedded or not self.hwnd:
            return
        self._update_screen_rect()
        r = self._screen_rect
        if not r:
            return
        x0, y0, x1, y1 = r
        w, h = x1 - x0, y1 - y0
        if w < 40 or h < 40:
            return
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        pts = [
            (x0 + 4, y0 + 4), (x1 - 5, y0 + 4),
            (x0 + 4, y1 - 5), (x1 - 5, y1 - 5),
            (x0 + 4, cy), (x1 - 5, cy),
            (cx, y0 + 4), (cx, y1 - 5),
        ]
        try:
            import win32gui
            from collections import Counter
        except Exception:
            return
        hdc = win32gui.GetDC(0)
        cnt: Counter = Counter()
        try:
            for px, py in pts:
                try:
                    c = win32gui.GetPixel(hdc, int(px), int(py))
                except Exception:
                    continue
                if c < 0:  # CLR_INVALID
                    continue
                rr, gg, bb = c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF
                if rr >= 245 and gg >= 245 and bb >= 245:   # 흰 종이
                    continue
                if rr <= 15 and gg <= 15 and bb <= 15:      # 검정 글자/테두리
                    continue
                cnt[(rr, gg, bb)] += 1
        finally:
            try:
                win32gui.ReleaseDC(0, hdc)
            except Exception:
                pass
        if not cnt:
            return
        rr, gg, bb = cnt.most_common(1)[0][0]
        self.workspace_color.emit(QColor(rr, gg, bb))

    def _update_screen_rect(self):
        if not self.isVisible():
            self._screen_rect = None
            return
        tl = self.mapToGlobal(QPoint(0, 0))
        br = self.mapToGlobal(QPoint(self.width(), self.height()))
        self._screen_rect = (tl.x(), tl.y(), br.x(), br.y())

    def _screen_contains(self, x: int, y: int) -> bool:
        r = self._screen_rect
        if not r:
            return False
        return r[0] <= x < r[2] and r[1] <= y < r[3]

    def _start_access_allower(self):
        import threading

        def _worker():
            import time as _time
            try:
                import win32gui
                import win32con
            except Exception:
                return
            deadline = _time.time() + 20.0
            # "모두 허용"을 우선해 이후 같은 세션 파일은 추가 경고 없이 처리.
            allow_labels = ("모두 허용", "접근 허용")

            def _find_button(dlg):
                hit = []

                def _cb(child, _):
                    if (win32gui.GetClassName(child) or "") != "Button":
                        return
                    txt = (win32gui.GetWindowText(child) or "").replace("&", "")
                    for lab in allow_labels:
                        if txt.startswith(lab):
                            hit.append((allow_labels.index(lab), child))

                try:
                    win32gui.EnumChildWindows(dlg, _cb, None)
                except Exception:
                    pass
                hit.sort()
                return hit[0][1] if hit else None

            while _time.time() < deadline:
                target = []

                # 한컴 보안 경고는 보통 표준 다이얼로그(#32770)이지만 버전에 따라
                # 클래스가 다를 수 있어, 클래스 대신 '허용 버튼 보유' 여부로 판별한다.
                def _cb(h, _):
                    if not win32gui.IsWindowVisible(h):
                        return
                    btn = _find_button(h)
                    if btn:
                        target.append((h, btn))

                try:
                    win32gui.EnumWindows(_cb, None)
                except Exception:
                    pass

                if target:
                    dlg, btn = target[0]
                    # 자동 클릭이 막히더라도 사용자가 직접 누를 수 있도록 앞으로 올린다.
                    try:
                        win32gui.ShowWindow(dlg, win32con.SW_SHOW)
                        win32gui.BringWindowToTop(dlg)
                        win32gui.SetForegroundWindow(dlg)
                    except Exception:
                        pass
                    # BM_CLICK + 좌표 클릭 두 경로로 신뢰성 있게 승인.
                    try:
                        win32gui.SendMessage(btn, win32con.BM_CLICK, 0, 0)
                    except Exception:
                        pass
                    try:
                        win32gui.PostMessage(
                            btn, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, 0)
                        win32gui.PostMessage(btn, win32con.WM_LBUTTONUP, 0, 0)
                    except Exception:
                        pass
                    _time.sleep(0.4)
                _time.sleep(0.1)

        threading.Thread(target=_worker, daemon=True).start()

    @staticmethod
    def _find_edit_window(win32gui, frame_hwnd):
        found = []

        def _enum(child, _):
            if (win32gui.GetClassName(child) or "") == "HwpMainEditWnd":
                found.append(child)

        try:
            win32gui.EnumChildWindows(frame_hwnd, _enum, None)
        except Exception:
            pass
        return found[0] if found else None

    @staticmethod
    def _find_window(win32gui):
        matches = []

        def _enum(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = win32gui.GetWindowText(hwnd) or ""
            cls = win32gui.GetClassName(hwnd) or ""
            if "한글" in title or "HWP" in cls.upper() or "Hwp" in cls:
                matches.append(hwnd)

        win32gui.EnumWindows(_enum, None)
        return matches[0] if matches else None

    def _embed(self, frame_hwnd: int):
        import win32gui
        import win32con

        if self._embedded:
            self._schedule_layout()
            self._schedule_zoom()
            return

        self.hwnd = frame_hwnd
        if not self.edit_hwnd:
            self.edit_hwnd = self._find_edit_window(win32gui, frame_hwnd)

        style = win32gui.GetWindowLong(frame_hwnd, _GWL_STYLE)
        style &= ~(win32con.WS_CAPTION | win32con.WS_THICKFRAME |
                   win32con.WS_MINIMIZEBOX | win32con.WS_MAXIMIZEBOX |
                   win32con.WS_SYSMENU | win32con.WS_POPUP)
        style |= win32con.WS_CHILD
        win32gui.SetWindowLong(frame_hwnd, _GWL_STYLE, style)

        win32gui.SetParent(frame_hwnd, int(self.winId()))
        win32gui.ShowWindow(frame_hwnd, win32con.SW_SHOW)

        self.placeholder.hide()
        self._embedded = True
        self._strip_edit_scrollbars()
        self._update_screen_rect()
        self._do_layout()
        self._raise_hwnd()
        self._schedule_zoom()
        self._schedule_wheel_guard()

    def _strip_edit_scrollbars(self):
        """편집창의 세로/가로 스크롤바 스타일을 제거한다.

        FitPage 줌 후 세로 스크롤바가 등장하면 클라이언트 폭이 스크롤바 폭만큼
        줄어 페이지 우측이 잘린다. ShowScrollBar(숨김)는 한글이 다시 띄울 수 있어
        스타일(WS_VSCROLL/WS_HSCROLL) 자체를 제거한다(스크롤은 COM·휠로 제어).
        """
        if not self.edit_hwnd:
            return
        try:
            import win32gui
            import win32con
            s = win32gui.GetWindowLong(self.edit_hwnd, _GWL_STYLE)
            s2 = s & ~(win32con.WS_VSCROLL | win32con.WS_HSCROLL)
            if s2 != s:
                win32gui.SetWindowLong(self.edit_hwnd, _GWL_STYLE, s2)
                win32gui.SetWindowPos(
                    self.edit_hwnd, 0, 0, 0, 0, 0,
                    win32con.SWP_NOMOVE | win32con.SWP_NOSIZE |
                    win32con.SWP_NOZORDER | win32con.SWP_FRAMECHANGED)
        except Exception:
            pass

    def _raise_hwnd(self):
        if not self.hwnd:
            return
        try:
            import win32gui
            import win32con
            win32gui.SetWindowPos(
                self.hwnd, win32con.HWND_TOP, 0, 0, 0, 0,
                win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW)
        except Exception:
            pass

    def _disable_scrollbars(self):
        if not self.hwnd:
            return
        try:
            import win32gui
            for h in self._collect_embed_hwnds():
                try:
                    win32gui.ShowScrollBar(h, _SB_VERT, False)
                except Exception:
                    pass
        except Exception:
            pass

    def _schedule_layout(self):
        self._layout_timer.start(80)

    def _schedule_zoom(self):
        self._zoom_timer.start(400)

    def _schedule_resize_zoom(self):
        self._resize_zoom_timer.start(500)

    def _freeze_redraw(self):
        """레이아웃 변경 동안 그리기를 멈춰 깜박임을 줄인다."""
        if not self.hwnd:
            return
        try:
            import win32gui
            win32gui.SendMessage(self.hwnd, _WM_SETREDRAW, 0, 0)
        except Exception:
            pass

    def _thaw_redraw(self):
        if not self.hwnd:
            return
        try:
            import win32gui
            import win32con
            win32gui.SendMessage(self.hwnd, _WM_SETREDRAW, 1, 0)
            win32gui.RedrawWindow(
                self.hwnd, None, None,
                win32con.RDW_INVALIDATE | win32con.RDW_ALLCHILDREN |
                win32con.RDW_UPDATENOW | win32con.RDW_ERASE)
        except Exception:
            pass

    def _do_layout(self):
        if self._in_layout or self._in_zoom or not self.hwnd:
            return
        try:
            import win32gui
            dpr = self.devicePixelRatioF() or 1.0
            W = max(int(self.width() * dpr), 1)
            H = max(int(self.height() * dpr), 1)

            if self._chrome_visible:
                # 한글 편집 UI(리본/메뉴/룰러) 전체 표시: region 해제 + 프레임 맞춤.
                key = ("chrome", W, H)
                if key == self._last_layout_key:
                    return
                self._in_layout = True
                self._freeze_redraw()
                try:
                    try:
                        win32gui.SetWindowRgn(self.hwnd, 0, True)
                    except Exception:
                        pass
                    win32gui.MoveWindow(self.hwnd, 0, 0, W, H, True)
                    self._last_layout_key = key
                finally:
                    self._in_layout = False
                    self._thaw_redraw()
                self._update_screen_rect()
                self._raise_hwnd()
                return

            edit = self.edit_hwnd
            left = top = right = bottom = 0
            if edit:
                win32gui.MoveWindow(self.hwnd, 0, 0, W, H, False)
                fr = win32gui.GetWindowRect(self.hwnd)
                er = win32gui.GetWindowRect(edit)
                left = max(er[0] - fr[0], 0)
                top = max(er[1] - fr[1], 0)
                right = max(fr[2] - er[2], 0)
                bottom = max(fr[3] - er[3], 0)

            layout_key = (W, H, left, top, right, bottom)
            if layout_key == self._last_layout_key:
                return

            self._in_layout = True
            self._freeze_redraw()
            try:
                if edit:
                    win32gui.MoveWindow(self.hwnd, -left, -top,
                                        left + W + right, top + H + bottom, True)
                    try:
                        rgn = win32gui.CreateRectRgn(left, top, left + W, top + H)
                        win32gui.SetWindowRgn(self.hwnd, rgn, True)
                    except Exception:
                        pass
                else:
                    win32gui.MoveWindow(self.hwnd, 0, 0, W, H, True)
                self._last_layout_key = layout_key
            finally:
                self._in_layout = False
                self._thaw_redraw()
            self._update_screen_rect()
            self._raise_hwnd()
            self._position_overlay()
        except Exception:
            self._in_layout = False

    def set_chrome_visible(self, show: bool):
        """True면 한글 편집 메뉴/리본을 뷰어에 표시, False면 문서 페이지만 표시."""
        self._chrome_visible = bool(show)
        if not self._embedded or not self.hwnd:
            return
        # 메뉴 모드에서는 휠 오버레이가 리본 클릭을 가리지 않도록 숨긴다.
        try:
            import win32gui
            import win32con
            if self._overlay_hwnd and win32gui.IsWindow(self._overlay_hwnd):
                win32gui.ShowWindow(
                    self._overlay_hwnd,
                    win32con.SW_HIDE if self._chrome_visible else win32con.SW_SHOW)
        except Exception:
            pass
        self._last_layout_key = None
        self._do_layout()
        if not self._chrome_visible:
            # 문서 모드 복귀 → 줌·한 쪽 보기 재적용
            self._schedule_zoom()
            self._schedule_enforce_view()
        self._raise_hwnd()

    def _apply_zoom_once(self):
        if self._in_zoom or not self.hwp or not self._embedded:
            return
        self._in_zoom = True
        try:
            if self._apply_zoom():
                self._zoom_applied = True
                self._last_zoom_viewport = (self.width(), self.height())
        finally:
            self._in_zoom = False
        self._raise_hwnd()
        self._disable_scrollbars()
        self._strip_edit_scrollbars()
        # 스크롤바 제거 후 편집 영역을 다시 맞춰 우측 세로 경계 잘림을 막는다.
        self._last_layout_key = None
        self._do_layout()
        self._schedule_enforce_view()
        self._schedule_wheel_guard()

    def _apply_resize_zoom(self):
        if self._in_zoom or not self.hwp or not self._embedded or not self._zoom_applied:
            return
        vp = (self.width(), self.height())
        if vp == self._last_zoom_viewport or vp[0] < 50 or vp[1] < 50:
            return
        self._in_zoom = True
        try:
            if self._apply_zoom():
                self._last_zoom_viewport = vp
        finally:
            self._in_zoom = False
        self._raise_hwnd()
        self._schedule_enforce_view()

    def _emit_page_step(self, step: int):
        now = time.monotonic() * 1000
        if now - self._last_wheel_ms < 180:
            return
        self._last_wheel_ms = now
        self.page_step.emit(step)

    def _collect_embed_hwnds(self) -> list[int]:
        import win32gui
        if not self.hwnd:
            return []
        out: list[int] = []

        def _walk(hwnd):
            out.append(hwnd)
            children = []

            def _cb(h, _):
                children.append(h)

            try:
                win32gui.EnumChildWindows(hwnd, _cb, None)
            except Exception:
                pass
            for ch in children:
                _walk(ch)

        _walk(self.hwnd)
        return out

    def _schedule_wheel_guard(self):
        """휠 가드 설치를 디바운스(중복 설치·로그 폭주 방지)."""
        if self._wheel_guard_pending:
            return
        self._wheel_guard_pending = True
        QTimer.singleShot(150, self._install_wheel_guard)

    def _install_wheel_guard(self):
        """오버레이 HWND + 서브클래스로 행 스크롤 차단(전역 훅 사용 안 함)."""
        self._wheel_guard_pending = False
        if not self.hwnd:
            return
        self._install_wheel_overlay()
        self._install_wheel_subclass()

    def _position_overlay(self):
        if not self._overlay_hwnd:
            return
        try:
            import win32gui
            import win32con
            dpr = self.devicePixelRatioF() or 1.0
            W = max(int(self.width() * dpr), 1)
            H = max(int(self.height() * dpr), 1)
            win32gui.MoveWindow(self._overlay_hwnd, 0, 0, W, H, True)
            win32gui.SetWindowPos(
                self._overlay_hwnd, win32con.HWND_TOP, 0, 0, 0, 0,
                win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW)
        except Exception:
            pass

    def _install_wheel_overlay(self):
        """한글 HWND 위 투명 오버레이: 휠만 가로채고 클릭은 편집창으로 전달."""
        import win32gui
        import win32con

        self._remove_wheel_overlay()
        if not self.hwnd:
            return

        parent = int(self.winId())
        dpr = self.devicePixelRatioF() or 1.0
        W = max(int(self.width() * dpr), 1)
        H = max(int(self.height() * dpr), 1)

        overlay = win32gui.CreateWindowEx(
            win32con.WS_EX_LAYERED,
            "STATIC",
            "",
            win32con.WS_CHILD | win32con.WS_VISIBLE,
            0, 0, W, H,
            parent, 0, None, None)
        if not overlay:
            return
        self._overlay_hwnd = overlay
        try:
            ctypes.windll.user32.SetLayeredWindowAttributes(overlay, 0, 1, 0x2)
        except Exception:
            pass

        comctl32, SUBCLASSPROC = _subclass_ctypes()
        embed = self

        def _overlay_proc(hwnd, msg, wparam, lparam, uid, ref_data):
            try:
                if msg in (_WM_MOUSEWHEEL, _WM_MOUSEHWHEEL):
                    wp = int(wparam)
                    delta = ctypes.c_short((wp >> 16) & 0xFFFF).value
                    if delta != 0:
                        step = -1 if delta > 0 else 1
                        QTimer.singleShot(0, lambda s=step: embed._emit_page_step(s))
                    return 0
                if msg in _MOUSE_FORWARD:
                    target = embed.edit_hwnd or embed.hwnd
                    if target:
                        lp = int(lparam)
                        ox = ctypes.c_short(lp & 0xFFFF).value
                        oy = ctypes.c_short((lp >> 16) & 0xFFFF).value
                        sx, sy = win32gui.ClientToScreen(hwnd, (ox, oy))
                        cx, cy = win32gui.ScreenToClient(target, (sx, sy))
                        fwd = (cy << 16) | (cx & 0xFFFF)
                        return win32gui.SendMessage(
                            target, msg, int(wparam) & 0xFFFFFFFF, fwd)
                    return 0
            except Exception:
                return 0
            return _def_subclass_proc(comctl32, hwnd, msg, wparam, lparam)

        proc = SUBCLASSPROC(_overlay_proc)
        if comctl32.SetWindowSubclass(overlay, proc, 2, 0):
            _OVERLAY_SUBCLASSES[overlay] = (2, proc)
        win32gui.SetWindowPos(
            overlay, win32con.HWND_TOP, 0, 0, 0, 0,
            win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW)

    def _remove_wheel_overlay(self):
        import ctypes
        import win32gui
        comctl32 = ctypes.windll.comctl32
        hwnd = self._overlay_hwnd
        if hwnd:
            entry = _OVERLAY_SUBCLASSES.pop(hwnd, None)
            if entry:
                uid, proc = entry
                try:
                    comctl32.RemoveWindowSubclass(hwnd, proc, uid)
                except Exception:
                    pass
            try:
                if win32gui.IsWindow(hwnd):
                    win32gui.DestroyWindow(hwnd)
            except Exception:
                pass
        self._overlay_hwnd = None

    def _install_wheel_subclass(self):
        """한글 HWND 트리에 휠/세로스크롤 가로채기(보조)."""
        import ctypes

        self._remove_wheel_subclass()
        if not self.hwnd:
            return

        comctl32, SUBCLASSPROC = _subclass_ctypes()
        embed = self

        def _make_proc():
            def _proc(hwnd, msg, wparam, lparam, uid, ref_data):
                try:
                    if msg in (_WM_MOUSEWHEEL, _WM_MOUSEHWHEEL):
                        wp = int(wparam)
                        delta = ctypes.c_short((wp >> 16) & 0xFFFF).value
                        if delta != 0:
                            step = -1 if delta > 0 else 1
                            QTimer.singleShot(0, lambda s=step: embed._emit_page_step(s))
                        return 0
                    if msg == _WM_VSCROLL:
                        cmd = int(wparam) & 0xFFFF
                        if cmd == _SB_LINEUP:
                            QTimer.singleShot(0, lambda: embed._emit_page_step(-1))
                            return 0
                        if cmd == _SB_LINEDOWN:
                            QTimer.singleShot(0, lambda: embed._emit_page_step(1))
                            return 0
                except Exception:
                    return 0
                return _def_subclass_proc(comctl32, hwnd, msg, wparam, lparam)

            return SUBCLASSPROC(_proc)

        for h in self._collect_embed_hwnds():
            proc = _make_proc()
            try:
                if comctl32.SetWindowSubclass(h, proc, 1, 0):
                    _WHEEL_SUBCLASSES[h] = (1, proc)
            except Exception:
                pass

    @staticmethod
    def _remove_wheel_subclass():
        import ctypes
        comctl32 = ctypes.windll.comctl32
        for h, (uid, proc) in list(_WHEEL_SUBCLASSES.items()):
            try:
                comctl32.RemoveWindowSubclass(h, proc, uid)
            except Exception:
                pass
            _WHEEL_SUBCLASSES.pop(h, None)

    def showEvent(self, event):
        super().showEvent(event)
        self._update_screen_rect()
        if self._embedded:
            self._schedule_wheel_guard()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._update_screen_rect()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_screen_rect()
        if not self._embedded or self._in_layout or self._in_zoom:
            return
        w, h = self.width(), self.height()
        if w < 50 or h < 50:
            return
        self._schedule_layout()
        if self._zoom_applied and (w, h) != self._last_zoom_viewport:
            self._schedule_resize_zoom()

    def wheelEvent(self, event):
        dy = event.angleDelta().y()
        if dy != 0:
            self._emit_page_step(-1 if dy > 0 else 1)
            event.accept()
        else:
            super().wheelEvent(event)

    def goto_page(self, page: int):
        """PDF 뷰어와 동일하게 한 화면에 한 쪽만 표시."""
        if not self.hwp:
            return
        max_p = self.page_count or 0
        page = max(1, page)
        if max_p:
            page = min(page, max_p)
        self.current_page = page
        self._jump_to_page(page)
        self._schedule_enforce_view()

    def _jump_to_page(self, page: int):
        if self._goto_via_action(page):
            return
        try:
            self.hwp.HAction.Run("MoveDocBegin")
            for _ in range(page - 1):
                self.hwp.HAction.Run("MovePageDown")
        except Exception:
            pass

    def _goto_via_action(self, page: int) -> bool:
        """Goto 액션으로 특정 쪽으로 직접 이동."""
        try:
            act = self.hwp.CreateAction("Goto")
            s = act.CreateSet()
            act.GetDefault(s)
            s.SetItem("SetSelectionIndex", 1)
            s.SetItem("DialogResult", int(page))
            if act.Execute(s):
                return True
        except Exception:
            pass
        try:
            hwp = self.hwp
            hwp.HAction.GetDefault("Goto", hwp.HParameterSet.HGotoE.HSet)
            hwp.HParameterSet.HGotoE.SetSelectionIndex = 1
            hwp.HParameterSet.HGotoE.HSet.SetItem("DialogResult", int(page))
            hwp.HAction.Execute("Goto", hwp.HParameterSet.HGotoE.HSet)
            return True
        except Exception:
            return False

    def _schedule_enforce_view(self):
        self._enforce_view_timer.start(80)

    def _enforce_single_page_view(self):
        """한 쪽 보기 + 쪽 윤곽 + 스크롤 차단을 재적용."""
        if not self.hwp or not self._embedded:
            return
        self._snap_page_top()
        self._apply_single_page_view()
        if not self._paper_outline:
            try:
                self.hwp.HAction.Run("ViewOptionPaper")
                self._paper_outline = True
            except Exception:
                pass
        self._disable_scrollbars()
        self._raise_hwnd()

    def _snap_page_top(self):
        if not self.hwp:
            return
        try:
            self.hwp.HAction.Run("MovePageBegin")
        except Exception:
            pass

    def set_zoom(self, zoom_type: str = "FitWidth") -> bool:
        self._zoom = zoom_type
        self._zoom_applied = False
        self._last_zoom_viewport = None
        self._schedule_zoom()
        return True

    def _apply_zoom(self) -> bool:
        return self._apply_single_page_view()

    def _apply_single_page_view(self) -> bool:
        """한 화면에 가로·세로 1쪽만 보이도록 쪽 맞춤."""
        if not self.hwp:
            return False
        zoom_type = int(_ZOOM_INT.get(self._zoom, 1))
        try:
            val = int(self.hwp.HwpZoomType(
                "FitPage" if zoom_type == 1 else "FitWidth"))
            zoom_type = val
        except Exception:
            pass
        try:
            act = self.hwp.CreateAction("ViewZoom")
            s = act.CreateSet()
            act.GetDefault(s)
            s.SetItem("ZoomType", zoom_type)
            s.SetItem("ZoomCntX", 1)
            s.SetItem("ZoomCntY", 1)
            if act.Execute(s):
                return True
        except Exception:
            pass
        try:
            hwp = self.hwp
            hwp.HAction.GetDefault("ViewZoom", hwp.HParameterSet.HViewProperties.HSet)
            vp = hwp.HParameterSet.HViewProperties
            vp.ZoomType = zoom_type
            vp.ZoomCntX = 1
            vp.ZoomCntY = 1
            hwp.HAction.Execute("ViewZoom", hwp.HParameterSet.HViewProperties.HSet)
            return True
        except Exception:
            return False

    def export_hwpx(self) -> str:
        """현재 임베드로 열려 있는 한글 문서를 임시 .hwpx로 저장하고 경로 반환.

        .hwp 비교 시 사용한다. 새 한글 인스턴스를 띄우지 않고 이미 열린 인스턴스를
        재사용하므로, 같은 파일을 두 인스턴스가 동시에 열어 생기던 충돌·멈춤이 없다.
        반환 경로는 src.hwp_convert.cleanup()으로 정리한다.
        """
        if self.hwp is None:
            raise RuntimeError("열린 한글 문서가 없습니다.")
        import os
        import shutil
        import tempfile
        tmpdir = tempfile.mkdtemp(prefix="hwpcmp_")
        out = os.path.join(tmpdir, "converted.hwpx")
        try:
            ok = self.hwp.SaveAs(out, "HWPX", "")
        except Exception as exc:
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise RuntimeError(f"HWPX 변환 실패: {exc}")
        if not ok or not os.path.isfile(out):
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise RuntimeError("HWPX로 변환(SaveAs)에 실패했습니다.")
        return out

    def shutdown(self):
        self._remove_wheel_overlay()
        self._remove_wheel_subclass()
        self._layout_timer.stop()
        self._zoom_timer.stop()
        self._resize_zoom_timer.stop()
        self._enforce_view_timer.stop()
        pid = None
        if self.hwnd:
            try:
                import win32gui
                import win32process
                _, pid = win32process.GetWindowThreadProcessId(self.hwnd)
                win32gui.SetParent(self.hwnd, 0)
            except Exception:
                pass
        if self.hwp is not None:
            try:
                self.hwp.Clear(1)
            except Exception:
                pass
            try:
                self.hwp.Quit()
            except Exception:
                pass
            self.hwp = None
        self._embedded = False
        self._zoom_applied = False
        self._paper_outline = False
        self._last_layout_key = None
        self._last_zoom_viewport = None
        self._screen_rect = None
        if pid:
            try:
                import ctypes
                import time as _time
                _time.sleep(0.5)
                SYNCHRONIZE = 0x00100000
                TERMINATE = 0x0001
                h = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE | TERMINATE, False, pid)
                if h:
                    if ctypes.windll.kernel32.WaitForSingleObject(h, 0) == 258:
                        ctypes.windll.kernel32.TerminateProcess(h, 0)
                    ctypes.windll.kernel32.CloseHandle(h)
            except Exception:
                pass
        self.hwnd = None
