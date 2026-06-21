"""
Phase 4 GUI: HWP 화면 ↔ 주석 PDF 좌우 동기 뷰어.

기능
  - 좌(HWP 화면 이미지) / 우(PDF 렌더 + 이슈 오버레이) 동기 스크롤·줌
  - 이슈 목록(유형/심각도/범위/페이지/메시지) 클릭 시 해당 페이지로 이동 + 박스 포커스
  - 유형별 필터 토글, 오버레이 on/off, 페이지 네비게이션
  - HWP 화면 캡처(한컴 COM) 버튼
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QEvent, QSize
from PySide6.QtGui import (QColor, QAction, QTextDocument,
                           QAbstractTextDocumentLayout)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QSplitter, QVBoxLayout,
    QLabel, QListWidget, QListWidgetItem, QCheckBox,
    QToolBar, QToolButton, QMenu, QFileDialog, QMessageBox,
    QStyledItemDelegate, QStyleOptionViewItem, QStyle,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import pipeline, pdf_analyzer        # noqa: E402
from gui.viewer import PageView, numpy_to_pixmap  # noqa: E402
from gui.hwp_embed import HwpEmbed            # noqa: E402
from gui.file_drop import has_drop_files, parse_drop_paths  # noqa: E402

DPI = 220   # PDF 렌더 해상도(높일수록 선명, 메모리·시간 증가)
_PT_TO_PX = DPI / 72.0

_SEV_COLOR = {"high": "#c81414", "medium": "#e68a00", "low": "#7a7a7a"}
_SEV_KR = {"high": "높음", "medium": "중간", "low": "낮음"}

# 이슈 유형 → 한글 라벨(필터·문제점 리스트 표시용). annotate.py 색상 맵과 동일한 카탈로그.
_TYPE_LABELS = {
    "FONT_MISSING": "글꼴 없음",
    "FONT_SUBSTITUTED": "글꼴 치환",
    "FONT_NOT_EMBEDDED": "글꼴 미임베드",
    "FONT_FALLBACK": "글꼴 대체",
    "SIZE_MISMATCH": "글자 크기 불일치",
    "STYLE_MISMATCH": "스타일 불일치",
    "GLYPH_MISSING": "글자 누락/깨짐",
    "TOFU": "글자 깨짐(두부)",
    "PAGE_SIZE_MISMATCH": "페이지 크기 불일치",
    "ORIENTATION_MISMATCH": "방향 불일치",
    "IMAGE_COUNT_MISMATCH": "이미지 개수 불일치",
    "IMAGE_SIZE_MISMATCH": "이미지 크기 불일치",
    "TABLE_COUNT_MISMATCH": "표 개수 불일치",
    "TABLE_STRUCTURE_DIFF": "표 구조 차이",
    "TABLE_CELL_MISSING": "표 셀 누락",
    "TABLE_CELL_TEXT_DIFF": "표 셀 텍스트 차이",
    "TABLE_CELL_FONT_DIFF": "표 셀 글꼴 차이",
    "TABLE_CELL_SIZE_DIFF": "표 셀 크기 차이",
    "SHAPE_MISSING": "도형 누락",
}
# 이슈가 없어도 필터에 항상 노출할 유형(요청: 이미지 미스매치 토글 상시 제공).
_ALWAYS_FILTER_TYPES = ("IMAGE_COUNT_MISMATCH", "IMAGE_SIZE_MISMATCH")

_COLOR_PROBLEM = "#c00000"   # 문제 요소(유형) — 빨강
_COLOR_PAGE = "#1a237e"      # 페이지 — 군청
_COLOR_TEXT = "#000000"      # 나머지 — 검정


class _CheckableMenu(QMenu):
    """체크 항목을 클릭해도 닫히지 않는 메뉴(여러 유형을 연속 토글)."""

    def mouseReleaseEvent(self, event):
        act = self.activeAction()
        if act is not None and act.isCheckable() and act.isEnabled():
            act.trigger()      # 토글만 하고 메뉴는 유지
            return
        super().mouseReleaseEvent(event)


class _HtmlItemDelegate(QStyledItemDelegate):
    """문제점 리스트 항목을 부분 색상 HTML로 렌더(요소=빨강 / 페이지=군청 / 나머지=검정)."""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        doc = QTextDocument()
        doc.setHtml(opt.text)
        doc.setTextWidth(opt.rect.width())
        opt.text = ""
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        ctx = QAbstractTextDocumentLayout.PaintContext()
        text_rect = style.subElementRect(QStyle.SE_ItemViewItemText, opt, opt.widget)
        painter.save()
        painter.translate(text_rect.topLeft())
        painter.setClipRect(text_rect.translated(-text_rect.topLeft()))
        doc.documentLayout().draw(painter, ctx)
        painter.restore()

    def sizeHint(self, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        doc = QTextDocument()
        doc.setHtml(opt.text)
        width = opt.rect.width()
        if width <= 0:
            view = self.parent()
            if view is not None:
                width = view.viewport().width() - 8
        doc.setTextWidth(max(width, 80))
        return QSize(int(doc.idealWidth()), int(doc.size().height()) + 6)


class MainWindow(QMainWindow):
    def __init__(self, hwpx=None, pdf=None, hwp_images_dir=None):
        super().__init__()
        self.setWindowTitle("HWP–PDF 비교 뷰어")
        self.resize(1400, 900)
        self.setAcceptDrops(True)

        self.hwpx_path = hwpx
        self.pdf_path = pdf
        self.issues: list[dict] = []
        self.summary: dict = {}
        self.current_page = 1
        self.page_count = 0
        self.enabled_types: set[str] = set()
        self.filter_actions: dict[str, QAction] = {}
        self._pdf_clip_rect: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

        self.hwp_embed = HwpEmbed()              # 좌: 라이브 한글 문서
        self.right_view = PageView("PDF")        # 우: PDF 렌더 + 오버레이
        self.right_view.box_clicked.connect(self._on_box_clicked)
        self.right_view.page_step.connect(self._on_page_step)
        self.hwp_embed.page_step.connect(self._on_page_step)
        self.hwp_embed.workspace_color.connect(self._on_workspace_color)
        self.hwp_embed.set_drop_callback(self._apply_drop_files)
        self.right_view.set_drop_callback(self._apply_drop_files)

        self._build_central()
        self._build_toolbar()

        self.right_view.set_message(
            "PDF를 열거나 이 영역에\n드래그앤드롭하면 미리보기가 표시됩니다")
        # 좌(한글)와 동일하게 쪽 전체가 보이도록 기본 맞춤
        self._set_fit("page")

        if self.hwpx_path:
            self._set_hwpx(self.hwpx_path)
        if self.pdf_path:
            self._set_pdf(self.pdf_path)
        if self.hwpx_path and self.pdf_path:
            self.analyze()

    # ---------- UI 구성 ----------
    def _build_central(self):
        splitter = QSplitter(Qt.Horizontal)
        self._drop_panels: list[QWidget] = []
        # 좌(한글) → 중앙(문제점 발견 리스트) → 우(PDF) 3분할.
        splitter.addWidget(self._wrap_panel("한글 문서 (라이브)", self.hwp_embed))
        splitter.addWidget(self._build_issue_panel())
        splitter.addWidget(self._wrap_panel("PDF (이슈 오버레이)", self.right_view))
        splitter.setSizes([560, 340, 560])
        self.setCentralWidget(splitter)
        self._install_drop_forwarding()

    def _wrap_panel(self, title: str, view: QWidget) -> QWidget:
        box = QWidget()
        box.setAcceptDrops(True)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.addWidget(QLabel(title))
        lay.addWidget(view)
        self._drop_panels.append(box)   # [0]=한글, [1]=PDF
        return box

    def _build_issue_panel(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(2, 2, 2, 2)
        self.issue_title = QLabel("문제점 발견")
        self.issue_title.setStyleSheet("font-weight:bold; padding:2px;")
        lay.addWidget(self.issue_title)
        self.summary_label = QLabel("분석 전")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet("color:#555; padding:0 2px 2px 2px;")
        lay.addWidget(self.summary_label)
        self.issue_list = QListWidget()
        self.issue_list.setWordWrap(True)
        self.issue_list.setAlternatingRowColors(True)
        self.issue_list.setItemDelegate(_HtmlItemDelegate(self.issue_list))
        self.issue_list.itemClicked.connect(self._on_issue_item_clicked)
        lay.addWidget(self.issue_list)
        return box

    def _build_toolbar(self):
        tb = QToolBar("main")
        self.addToolBar(tb)

        def act(text, slot):
            a = QAction(text, self)
            a.triggered.connect(slot)
            tb.addAction(a)
            return a

        act("HWPX 열기", self.open_hwpx)
        act("PDF 열기", self.open_pdf)
        act("분석", self.analyze)
        act("새로고침", self.refresh_views)
        act("리셋", self.reset_all)
        tb.addSeparator()
        act("◀ 이전", lambda: self.goto_page(self.current_page - 1))
        act("다음 ▶", lambda: self.goto_page(self.current_page + 1))
        self.page_label = QLabel("  -/-  ")
        tb.addWidget(self.page_label)
        tb.addSeparator()
        act("폭 맞춤", lambda: self._set_fit("width"))
        act("쪽 맞춤", lambda: self._set_fit("page"))
        act("＋", lambda: self._zoom(1.15))
        act("－", lambda: self._zoom(1 / 1.15))
        tb.addSeparator()
        self.overlay_chk = QCheckBox("오버레이")
        self.overlay_chk.setChecked(True)
        self.overlay_chk.toggled.connect(self.right_view.set_overlay_visible)
        tb.addWidget(self.overlay_chk)

        # 누르면 한글 편집 메뉴/리본을 좌측 뷰어에 표시(다시 누르면 문서만).
        self.hwpx_menu_act = QAction("HWPX메뉴", self)
        self.hwpx_menu_act.setCheckable(True)
        self.hwpx_menu_act.toggled.connect(self.hwp_embed.set_chrome_visible)
        tb.addAction(self.hwpx_menu_act)
        tb.addSeparator()

        # 유형필터: 상단 드롭다운(체크 가능한 메뉴). 항목은 분석 시 _rebuild_filters에서 채움.
        self.filter_menu = _CheckableMenu(self)
        self.filter_btn = QToolButton()
        self.filter_btn.setText("유형필터 ▾")
        self.filter_btn.setMenu(self.filter_menu)
        self.filter_btn.setPopupMode(QToolButton.InstantPopup)
        tb.addWidget(self.filter_btn)

        tb.addSeparator()
        act("도움말", self.open_help)

    # ---------- 동작 ----------
    def _zoom(self, factor: float):
        self.right_view._auto_fit = False
        self.right_view._scale *= factor
        self.right_view.scale(factor, factor)

    def _set_fit(self, mode: str):
        self.right_view.set_fit_mode(mode)
        # 라이브 한글도 동일 개념으로 맞춤(폭/쪽)
        self.hwp_embed.set_zoom("FitWidth" if mode == "width" else "FitPage")

    def _fit_right(self):
        self.right_view._auto_fit = True
        self.right_view.fit()

    def open_hwpx(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "한글 문서 열기", "", "한글 문서 (*.hwpx *.hwp)")
        if path:
            self._set_hwpx(path)

    def open_pdf(self):
        path, _ = QFileDialog.getOpenFileName(self, "PDF 열기", "", "PDF (*.pdf)")
        if path:
            self._set_pdf(path)

    def refresh_views(self):
        """한글 임베드·PDF 뷰를 현재 페이지 기준으로 다시 맞춤."""
        self.hwp_embed.refresh_view()
        if self.pdf_path and self.page_count:
            self.goto_page(self.current_page)
        else:
            self._fit_right()

    def reset_all(self):
        """비교 결과·파일·뷰를 초기 화면으로 되돌려 새 파일을 다시 올릴 수 있게 한다."""
        if hasattr(self, "hwpx_menu_act"):
            self.hwpx_menu_act.setChecked(False)   # HWPX메뉴 모드 해제
        try:
            self.hwp_embed.shutdown()        # 한글 인스턴스 종료(다음 open에서 재생성)
        except Exception:
            pass
        self.hwp_embed.placeholder.show()    # 좌측 안내문 복귀

        self.hwpx_path = None
        self.pdf_path = None
        self.issues = []
        self.summary = {}
        self.current_page = 1
        self.page_count = 0
        self.enabled_types = set()
        self._list_rows = []

        self.issue_list.clear()
        self.issue_title.setText("문제점 발견")
        self.summary_label.setText("분석 전")
        self.filter_menu.clear()
        self.filter_actions = {}
        self.page_label.setText("  -/-  ")

        self.right_view.set_boxes([])
        self.right_view.set_message(
            "PDF를 열거나 이 영역에\n드래그앤드롭하면 미리보기가 표시됩니다")
        self.statusBar().showMessage("리셋됨 — 새 HWPX/PDF를 열거나 드래그앤드롭하세요")

    def _set_hwpx(self, path: str):
        self.hwpx_path = path
        self.statusBar().showMessage(f"한글 문서 여는 중: {path}")
        try:
            self.setCursor(Qt.WaitCursor)
            self.hwp_embed.open(path)
            if self.hwp_embed.page_count and not self.page_count:
                self.page_count = self.hwp_embed.page_count
            self.hwp_embed.refresh_view()
            self.statusBar().showMessage(f"한글 문서: {path}")
        except Exception as exc:
            QMessageBox.critical(self, "한글 열기 오류",
                                 f"{type(exc).__name__}: {exc}\n\n"
                                 "한컴오피스가 설치되어 있어야 합니다.")
        finally:
            self.unsetCursor()
        self._maybe_autoanalyze()
        self._restore_input_state()

    def _set_pdf(self, path: str):
        self.pdf_path = path
        self.statusBar().showMessage(f"PDF: {path}")
        try:
            self.page_count = pdf_analyzer.page_count(path)
        except Exception as exc:
            QMessageBox.critical(self, "PDF 오류", f"{type(exc).__name__}: {exc}")
            self.page_count = 0
            return
        self.current_page = 1
        self.goto_page(1)  # 분석 전에도 즉시 미리보기
        self._maybe_autoanalyze()

    def _maybe_autoanalyze(self):
        """HWPX·PDF가 모두 준비되면 자동 분석."""
        if self.hwpx_path and self.pdf_path:
            self.analyze()

    # ---------- 드래그앤드롭 ----------
    def _install_drop_forwarding(self):
        """패널 라벨·여백 영역 드롭 수신(뷰 위젯은 각자 처리)."""
        for w in self._drop_panels:
            w.setAcceptDrops(True)
            w.installEventFilter(self)

    def eventFilter(self, obj, event):
        et = event.type()
        if et == QEvent.Type.DragEnter:
            if has_drop_files(event.mimeData()):
                if self._drop_panels and obj is self._drop_panels[0]:
                    self.hwp_embed.set_drop_mode(True)
                event.acceptProposedAction()
                return True
        elif et == QEvent.Type.DragMove:
            if event.mimeData().hasUrls():
                event.acceptProposedAction()
                return True
        elif et == QEvent.Type.Drop:
            hwpx, pdf = parse_drop_paths(event.mimeData())
            if self._drop_panels and obj is self._drop_panels[0]:
                self.hwp_embed.set_drop_mode(False)
            if hwpx or pdf:
                event.acceptProposedAction()
                self._apply_drop_files(hwpx, pdf)
                return True
        elif et == QEvent.Type.DragLeave:
            if self._drop_panels and obj is self._drop_panels[0]:
                self.hwp_embed.set_drop_mode(False)
        return super().eventFilter(obj, event)

    def dragEnterEvent(self, event):
        if has_drop_files(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        hwpx, pdf = parse_drop_paths(event.mimeData())
        self.hwp_embed.set_drop_mode(False)
        if not hwpx and not pdf:
            event.ignore()
            return
        event.acceptProposedAction()
        self._apply_drop_files(hwpx, pdf)

    def _apply_drop_files(self, hwpx: str | None, pdf: str | None):
        # OLE 드롭 핸들러(DoDragDrop 컨텍스트) 안에서 한컴 COM 기동·모달 다이얼로그·
        # 장시간 분석을 곧바로 실행하면 드롭 소스(탐색기)와 메시지 펌프가 교착되어
        # 앱이 "응답 없음"으로 멈춘다. 실제 작업은 이벤트 루프 다음 틱으로 미뤄
        # 드롭이 완료된 뒤 처리한다.
        QTimer.singleShot(0, lambda: self._do_apply_drop_files(hwpx, pdf))

    def _do_apply_drop_files(self, hwpx: str | None, pdf: str | None):
        # 둘 다 들어온 경우 PDF 먼저(미리보기) 후 한글 임베드 → 자동 분석 1회
        if pdf:
            self.pdf_path = pdf
            self.statusBar().showMessage(f"PDF: {pdf}")
            try:
                self.page_count = pdf_analyzer.page_count(pdf)
                self.current_page = 1
                self.goto_page(1)
            except Exception as exc:
                QMessageBox.critical(self, "PDF 오류", f"{type(exc).__name__}: {exc}")
        if hwpx:
            self.hwpx_path = hwpx
            try:
                self.setCursor(Qt.WaitCursor)
                self.hwp_embed.open(hwpx)
                self.statusBar().showMessage(f"한글 문서: {hwpx}")
            except Exception as exc:
                QMessageBox.critical(self, "한글 열기 오류",
                                     f"{type(exc).__name__}: {exc}")
            finally:
                self.unsetCursor()
        self._maybe_autoanalyze()
        # 드롭→한글 열기·보안 다이얼로그 과정에서 입력 포커스/마우스 캡처가 한글 창에
        # 넘어가, 커서가 편집(I-beam)으로 고정되고 메뉴 클릭이 막히는 것을 회복한다.
        # 자동 승인 스레드가 잠시 뒤 포커스를 다시 가져갈 수 있어 한 번 더 회복.
        self._restore_input_state()
        QTimer.singleShot(500, self._restore_input_state)

    def open_help(self):
        """사용설명서(HTML)를 기본 브라우저로 연다."""
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        path = self._help_file()
        if path and path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            QMessageBox.information(
                self, "도움말", "사용설명서 파일을 찾을 수 없습니다.")

    @staticmethod
    def _help_file():
        """사용설명서 경로(개발 실행/PyInstaller 번들 모두 대응)."""
        name = "user_guide.html"
        candidates = []
        base = getattr(sys, "_MEIPASS", None)
        if base:
            candidates.append(Path(base) / "docs" / "help" / name)
        candidates.append(
            Path(__file__).resolve().parents[1] / "docs" / "help" / name)
        for c in candidates:
            try:
                if c.is_file():
                    return c
            except Exception:
                pass
        return candidates[-1] if candidates else None

    def _restore_input_state(self):
        try:
            import ctypes
            ctypes.windll.user32.ReleaseCapture()   # 우리 스레드가 잡은 마우스 캡처 해제
        except Exception:
            pass
        self.unsetCursor()
        self.activateWindow()       # Qt 메인 창으로 포커스 복귀
        self.raise_()

    def analyze(self):
        if not (self.hwpx_path and self.pdf_path):
            QMessageBox.warning(self, "안내", "HWPX와 PDF를 모두 선택하세요.")
            return
        # .hwp는 이미 임베드로 열린 한글 인스턴스를 재사용해 .hwpx로 변환(새 인스턴스
        # 를 띄워 같은 파일을 다시 열면 충돌해 앱이 멈춘다).
        from src import hwp_convert
        analysis_hwpx = self.hwpx_path
        tmp_hwpx = None
        if self.hwpx_path.lower().endswith(".hwp"):
            try:
                analysis_hwpx = self.hwp_embed.export_hwpx()
                tmp_hwpx = analysis_hwpx
            except Exception as exc:
                QMessageBox.critical(
                    self, "분석 오류",
                    f"HWP를 HWPX로 변환하지 못했습니다.\n{type(exc).__name__}: {exc}")
                return
        try:
            self.issues, self.summary = pipeline.collect_issues(
                analysis_hwpx, self.pdf_path)
            self.page_count = pdf_analyzer.page_count(self.pdf_path)
        except Exception as exc:
            QMessageBox.critical(self, "분석 오류", f"{type(exc).__name__}: {exc}")
            return
        finally:
            hwp_convert.cleanup(tmp_hwpx)
        self.enabled_types = {i["type"] for i in self.issues} | set(_ALWAYS_FILTER_TYPES)
        self._rebuild_filters()
        self._populate_issue_list()
        self.current_page = 1
        self.goto_page(1)
        bs = self.summary.get("by_severity", {})
        self.summary_label.setText(
            f"총 {self.summary.get('total_issues', 0)}건 "
            f"(높음 {bs.get('high', 0)}/중간 {bs.get('medium', 0)}/낮음 {bs.get('low', 0)})\n"
            f"폰트 {self.summary.get('phase1_font', 0)} / 표 {self.summary.get('phase2_table', 0)}")

    def _rebuild_filters(self):
        """상단 '유형필터' 드롭다운 메뉴를 현재 유형 목록으로 다시 구성."""
        self.filter_menu.clear()
        self.filter_actions = {}
        a_on = self.filter_menu.addAction("모두 켜기")
        a_on.triggered.connect(lambda: self._set_all_filters(True))
        a_off = self.filter_menu.addAction("모두 끄기")
        a_off.triggered.connect(lambda: self._set_all_filters(False))
        self.filter_menu.addSeparator()
        types = {i["type"] for i in self.issues} | set(_ALWAYS_FILTER_TYPES)
        # 카탈로그 순서 우선, 미등록 유형은 뒤에 정렬.
        ordered = [t for t in _TYPE_LABELS if t in types]
        ordered += sorted(t for t in types if t not in _TYPE_LABELS)
        for t in ordered:
            act = self.filter_menu.addAction(_TYPE_LABELS.get(t, t))
            act.setCheckable(True)
            act.setChecked(True)
            act.toggled.connect(self._on_filter_changed)
            self.filter_actions[t] = act   # 키는 항상 영문 타입 문자열

    def _set_all_filters(self, on: bool):
        for act in self.filter_actions.values():
            act.blockSignals(True)
            act.setChecked(on)
            act.blockSignals(False)
        self._on_filter_changed()

    def _on_filter_changed(self, *_):
        self.enabled_types = {t for t, a in self.filter_actions.items() if a.isChecked()}
        self._populate_issue_list()
        self._render_page_overlay()

    def _populate_issue_list(self):
        """좌·우 뷰 사이 중앙 패널에 문제점 발견 리스트를 내용과 함께 표시."""
        rows = [i for i in self.issues if i["type"] in self.enabled_types]
        # 페이지순 정렬(페이지 없는 항목은 맨 뒤). 안정 정렬이라 같은 페이지 내 순서 유지.
        rows.sort(key=lambda it: (it.get("page") is None, it.get("page") or 0))
        self._list_rows = rows
        self.issue_list.clear()
        for it in rows:
            item = QListWidgetItem()
            item.setText(self._issue_html(it))   # HTML 델리게이트가 부분 색상 렌더
            self.issue_list.addItem(item)
        self.issue_title.setText(f"문제점 발견 {len(rows)}건")

    @staticmethod
    def _issue_html(it: dict) -> str:
        """문제 요소(유형)=빨강, 페이지=군청, 나머지=검정으로 HTML 구성."""
        import html as _html

        def esc(v):
            return _html.escape(str(v))

        label = esc(_TYPE_LABELS.get(it["type"], it["type"]))
        sev_kr = esc(_SEV_KR.get(it["severity"], it["severity"]))
        page = esc(it.get("page") or "-")
        scope_tag = " · 표" if it.get("scope") == "table" else ""
        head = (
            f'<span style="color:{_COLOR_TEXT};">[{sev_kr}]</span> '
            f'<b style="color:{_COLOR_PROBLEM};">{label}</b>'
            f'<span style="color:{_COLOR_TEXT};">{scope_tag}</span> '
            f'<b style="color:{_COLOR_PAGE};">(p.{page})</b>'
        )
        parts = [head]
        msg = it.get("message")
        if msg:
            parts.append(f'<span style="color:{_COLOR_TEXT};">{esc(msg)}</span>')
        intended, actual = it.get("intended"), it.get("actual")
        if intended or actual:
            parts.append(
                f'<span style="color:{_COLOR_TEXT};">의도: {esc(intended or "-")} '
                f'→ 실제: {esc(actual or "-")}</span>')
        text = it.get("text")
        if text:
            snippet = text if len(text) <= 40 else text[:40] + "…"
            parts.append(f'<span style="color:{_COLOR_TEXT};">본문: {esc(snippet)}</span>')
        return "<br>".join(parts)

    def _on_workspace_color(self, color):
        """한글 라이브 창에서 실측한 여백색으로 PDF 뷰 배경을 통일."""
        self.right_view.set_workspace_color(color)

    def _on_page_step(self, step: int):
        """마우스 휠로 페이지 넘김 → PDF·한글 양쪽 동시 이동."""
        self.goto_page(self.current_page + step)

    def goto_page(self, page: int):
        hwp_pages = self.hwp_embed.page_count or 0
        pdf_pages = self.page_count or 0
        max_pages = max(hwp_pages, pdf_pages)
        if max_pages == 0:
            return
        page = max(1, min(max_pages, page))
        self.current_page = page
        self.page_label.setText(f"  {page}/{max_pages}  ")

        if self.pdf_path and pdf_pages:
            rendered = pdf_analyzer.render_page(self.pdf_path, page - 1, dpi=DPI)
            self._pdf_clip_rect = rendered.clip_rect
            self.right_view.set_image(numpy_to_pixmap(rendered.rgb))
            self._render_page_overlay()

        if self.hwp_embed.hwp is not None:
            self.hwp_embed.goto_page(page)
        QTimer.singleShot(0, self._fit_right)

    def _render_page_overlay(self):
        boxes = []
        ox, oy = self._pdf_clip_rect[0], self._pdf_clip_rect[1]
        for idx, it in enumerate(self.issues):
            if it.get("page") != self.current_page:
                continue
            if it["type"] not in self.enabled_types:
                continue
            bbox = it.get("bbox")
            if not bbox:
                continue
            x0, y0, x1, y1 = bbox
            x0 = (x0 - ox) * _PT_TO_PX
            y0 = (y0 - oy) * _PT_TO_PX
            x1 = (x1 - ox) * _PT_TO_PX
            y1 = (y1 - oy) * _PT_TO_PX
            boxes.append((x0, y0, x1, y1, idx))
        self.right_view.set_boxes(boxes)

    def _on_issue_item_clicked(self, item: QListWidgetItem):
        """문제점 리스트 클릭 → PDF의 해당 항목 페이지로 이동 + 박스 포커스."""
        row = self.issue_list.row(item)
        if row < 0 or row >= len(getattr(self, "_list_rows", [])):
            return
        it = self._list_rows[row]
        idx = self.issues.index(it)
        if it.get("page"):
            self.goto_page(it["page"])
        QTimer.singleShot(30, lambda: self.right_view.focus_box(idx))

    def _on_box_clicked(self, idx: int):
        it = self.issues[idx]
        for r, row_it in enumerate(getattr(self, "_list_rows", [])):
            if row_it is it:
                self.issue_list.setCurrentRow(r)
                break

    def closeEvent(self, event):
        try:
            self.hwp_embed.shutdown()
        except Exception:
            pass
        super().closeEvent(event)


def main() -> int:
    parser = argparse.ArgumentParser(description="HWP-PDF 비교 뷰어")
    parser.add_argument("--hwpx", default=None)
    parser.add_argument("--pdf", default=None)
    parser.add_argument("--hwp-images", default=None)
    parser.add_argument("--selftest", action="store_true",
                        help="빌드 검증: 1.5초 후 자동 종료")
    args = parser.parse_args()

    app = QApplication(sys.argv)
    win = MainWindow(hwpx=args.hwpx, pdf=args.pdf, hwp_images_dir=args.hwp_images)
    app.aboutToQuit.connect(win.hwp_embed.shutdown)  # 한컴 인스턴스 정리
    win.show()

    if args.selftest:
        print(f"GUI_BUILD_OK issues={len(win.issues)} pages={win.page_count}")

        def _shot():
            win._fit_right()
            out = Path("gui_output"); out.mkdir(exist_ok=True)
            win.grab().save(str(out / "gui_preview.png"))
            print(f"SHOT_SAVED {out / 'gui_preview.png'} "
                  f"scale={win.right_view.transform().m11():.3f}")

        QTimer.singleShot(900, _shot)
        QTimer.singleShot(1600, app.quit)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
