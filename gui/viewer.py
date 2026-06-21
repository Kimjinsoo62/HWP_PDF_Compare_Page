"""이미지 + 이슈 오버레이를 표시하는 페이지 뷰어(QGraphicsView)."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal, QRectF, QEvent, QTimer
from PySide6.QtGui import QImage, QPixmap, QPen, QColor, QBrush, QPainter, QFont
from PySide6.QtWidgets import (QGraphicsView, QGraphicsScene, QGraphicsRectItem,
                               QGraphicsTextItem, QFrame)

from gui.file_drop import has_drop_files, parse_drop_paths


def numpy_to_pixmap(rgb: np.ndarray) -> QPixmap:
    h, w = rgb.shape[:2]
    rgb = np.ascontiguousarray(rgb)
    img = QImage(rgb.data, w, h, w * 3, QImage.Format_RGB888)
    return QPixmap.fromImage(img.copy())


_ERROR_RED = QColor(220, 20, 20)


class _Box(QGraphicsRectItem):
    """오류 위치 표시: 빨간 테두리만(내부 채움 없음, 화면 전용)."""

    def __init__(self, rect: QRectF, idx: int):
        super().__init__(rect)
        self.idx = idx
        pen = QPen(_ERROR_RED)
        pen.setWidthF(1.8)
        pen.setCosmetic(True)
        self.setPen(pen)
        self.setBrush(QBrush(Qt.NoBrush))
        self.setAcceptHoverEvents(True)


_WORKSPACE_BG = QColor("#a8a8a8")
_PAGE_BORDER = QColor("#4a4a4a")


class PageView(QGraphicsView):
    """단일 페이지 이미지 + 이슈 박스 오버레이. 박스 클릭 시 신호 방출."""

    box_clicked = Signal(int)  # 이슈 인덱스
    page_step = Signal(int)    # 휠로 페이지 넘김(+1 다음 / -1 이전)

    def __init__(self, title: str = ""):
        super().__init__()
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self._pixmap_item = None
        self._page_frame: QGraphicsRectItem | None = None
        self._page_shadow: QGraphicsRectItem | None = None
        self._boxes: list[_Box] = []
        self._page_pixel_size: tuple[int, int] | None = None
        self._scale = 1.0
        self.title = title
        self._overlay_visible = True
        self._auto_fit = True  # 수동 줌 전까지 리사이즈 시 자동 맞춤
        self._fit_mode = "page"  # "width"(폭 맞춤) / "page"(쪽 맞춤, 기본)
        self._drop_callback = None

        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.viewport().installEventFilter(self)

        # 한글 뷰처럼: 회색 작업 영역 + 흰 페이지 시트(테두리로 대지 구분)
        self.setFrameShape(QFrame.NoFrame)
        self.setAlignment(Qt.AlignCenter)
        self._workspace_color = _WORKSPACE_BG
        self.setBackgroundBrush(QBrush(self._workspace_color))
        self._scene.setBackgroundBrush(QBrush(self._workspace_color))

        # 선택 문제점 강조용 깜박임(클릭 시 10초)
        self._blink_timer = QTimer(self)
        self._blink_timer.timeout.connect(self._on_blink)
        self._blink_box: _Box | None = None
        self._blink_left = 0
        self._blink_on = False

    def set_workspace_color(self, color: QColor):
        """작업 영역(페이지 바깥) 배경색을 한글 라이브 창 여백색과 통일."""
        if not isinstance(color, QColor) or not color.isValid():
            return
        self._workspace_color = color
        self.setBackgroundBrush(QBrush(color))
        self._scene.setBackgroundBrush(QBrush(color))
        self.viewport().update()

    def set_drop_callback(self, callback):
        """(hwpx_path|None, pdf_path|None) -> None"""
        self._drop_callback = callback

    def eventFilter(self, obj, event):
        if obj is self.viewport():
            et = event.type()
            if et == QEvent.Type.DragEnter:
                if has_drop_files(event.mimeData()):
                    event.acceptProposedAction()
                    return True
            elif et == QEvent.Type.DragMove:
                if event.mimeData().hasUrls():
                    event.acceptProposedAction()
                    return True
            elif et == QEvent.Type.Drop:
                hwpx, pdf = parse_drop_paths(event.mimeData())
                if hwpx or pdf:
                    event.acceptProposedAction()
                    if self._drop_callback:
                        self._drop_callback(hwpx, pdf)
                    return True
            elif et == QEvent.Type.DragLeave:
                return False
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
        if not hwpx and not pdf:
            event.ignore()
            return
        event.acceptProposedAction()
        if self._drop_callback:
            self._drop_callback(hwpx, pdf)

    def set_image(self, pixmap: QPixmap | None):
        self._scene.clear()
        self._boxes = []
        self._pixmap_item = None
        self._page_frame = None
        self._page_shadow = None
        self._page_pixel_size = None
        if pixmap is not None:
            w, h = pixmap.width(), pixmap.height()
            self._page_pixel_size = (w, h)

            shadow = QGraphicsRectItem(4, 4, w, h)
            shadow.setBrush(QBrush(QColor(0, 0, 0, 55)))
            shadow.setPen(QPen(Qt.NoPen))
            shadow.setZValue(-2)
            self._scene.addItem(shadow)
            self._page_shadow = shadow

            frame = QGraphicsRectItem(0, 0, w, h)
            frame.setBrush(QBrush(Qt.white))
            border = QPen(_PAGE_BORDER)
            border.setWidthF(1.4)
            border.setCosmetic(True)
            frame.setPen(border)
            frame.setZValue(-1)
            self._scene.addItem(frame)
            self._page_frame = frame

            self._pixmap_item = self._scene.addPixmap(pixmap)
            self._pixmap_item.setPos(0, 0)
            self._pixmap_item.setZValue(0)
            self._set_page_scene_rect()
            self._auto_fit = True
            self.fit()

    def _set_page_scene_rect(self):
        """씬 크기 = 페이지 대지 + 그림자 여백."""
        if not self._page_pixel_size:
            return
        w, h = self._page_pixel_size
        pad = 6
        self._scene.setSceneRect(QRectF(0, 0, w + pad, h + pad))

    def set_message(self, text: str):
        """이미지가 없을 때 안내 문구 표시."""
        self._scene.clear()
        self._boxes = []
        self._pixmap_item = None
        self._page_frame = None
        self._page_shadow = None
        self._page_pixel_size = None
        self._scene.setBackgroundBrush(QBrush(self._workspace_color))
        item = QGraphicsTextItem(text)
        item.setDefaultTextColor(QColor("#888888"))
        f = QFont()
        f.setPointSize(13)
        item.setFont(f)
        self._scene.addItem(item)
        self._scene.setSceneRect(item.boundingRect())

    def set_boxes(self, boxes: list):
        """boxes: list of (x0,y0,x1,y1, idx) — 이미지 픽셀 좌표."""
        for b in self._boxes:
            self._scene.removeItem(b)
        self._boxes = []
        for item in boxes:
            if len(item) == 5:
                x0, y0, x1, y1, idx = item
            else:
                x0, y0, x1, y1, _c, idx = item
            box = _Box(QRectF(x0, y0, x1 - x0, y1 - y0), idx)
            box.setVisible(self._overlay_visible)
            self._scene.addItem(box)
            self._boxes.append(box)
        self._set_page_scene_rect()

    def set_overlay_visible(self, visible: bool):
        self._overlay_visible = visible
        for b in self._boxes:
            b.setVisible(visible)

    def focus_box(self, idx: int):
        self._blink_timer.stop()
        target = None
        for b in self._boxes:
            b.setVisible(self._overlay_visible)   # 이전 깜박임 잔상 복원
            pen = QPen(_ERROR_RED)
            pen.setCosmetic(True)
            if b.idx == idx:
                self.centerOn(b)
                pen.setWidthF(3.0)
                target = b
            else:
                pen.setWidthF(1.8)
            b.setPen(pen)
        if target is not None:
            self._start_blink(target)

    def _start_blink(self, box: "_Box", duration_ms: int = 10000,
                     interval_ms: int = 400):
        """선택된 문제 요소의 빨간 테두리를 duration_ms 동안 깜박인다."""
        self._blink_box = box
        self._blink_left = max(1, duration_ms // interval_ms)
        self._blink_on = True
        box.setVisible(True)
        self._blink_timer.start(interval_ms)

    def _on_blink(self):
        box = self._blink_box
        if box is None or box not in self._boxes:
            self._blink_timer.stop()
            self._blink_box = None
            return
        self._blink_on = not self._blink_on
        box.setVisible(self._blink_on)
        self._blink_left -= 1
        if self._blink_left <= 0:
            self._blink_timer.stop()
            box.setVisible(self._overlay_visible)   # 깜박임 종료 → 정상 표시 복귀
            self._blink_box = None

    def set_scale(self, scale: float):
        self._scale = scale
        self.resetTransform()
        self.scale(scale, scale)

    def set_fit_mode(self, mode: str):
        self._fit_mode = mode if mode in ("width", "page") else "page"
        self._auto_fit = True
        self.fit()

    def fit(self):
        if self._pixmap_item is None or not self._page_pixel_size:
            return
        w, h = self._page_pixel_size
        page_rect = QRectF(0, 0, w, h)
        if self._fit_mode == "width" and w > 0:
            vw = self.viewport().width()
            s = vw / w
            self.resetTransform()
            self.scale(s, s)
            self._scale = s
            self.horizontalScrollBar().setValue(0)
            self.verticalScrollBar().setValue(0)
        else:
            self.fitInView(page_rect, Qt.KeepAspectRatio)
            self._scale = self.transform().m11()
            self.centerOn(page_rect.center())
        self._update_scroll_policy(page_rect)

    def _update_scroll_policy(self, page_rect: QRectF):
        vp = self.viewport().size()
        scaled_w = page_rect.width() * self._scale
        scaled_h = page_rect.height() * self._scale
        fits = scaled_w <= vp.width() + 1 and scaled_h <= vp.height() + 1
        policy = Qt.ScrollBarAlwaysOff if fits else Qt.ScrollBarAsNeeded
        self.setHorizontalScrollBarPolicy(policy)
        self.setVerticalScrollBarPolicy(policy)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        vp = self.viewport().size()
        if self._auto_fit and self._pixmap_item is not None and \
                vp.width() > 50 and vp.height() > 50:
            self.fit()

    def mousePressEvent(self, event):
        item = self.itemAt(event.pos())
        if isinstance(item, _Box):
            self.box_clicked.emit(item.idx)
        super().mousePressEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self._auto_fit = False
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            self._scale *= factor
            self.scale(factor, factor)
            event.accept()
            return

        dy = event.angleDelta().y()
        if dy == 0 or self._pixmap_item is None:
            super().wheelEvent(event)
            return

        vbar = self.verticalScrollBar()
        scrollable = vbar.maximum() > vbar.minimum()
        at_top = vbar.value() <= vbar.minimum()
        at_bottom = vbar.value() >= vbar.maximum()
        # 페이지 내부에 스크롤 여지가 있으면 먼저 스크롤, 경계(또는 쪽 맞춤)에서 페이지 전환
        if scrollable and not ((dy > 0 and at_top) or (dy < 0 and at_bottom)):
            super().wheelEvent(event)
            return

        self.page_step.emit(-1 if dy > 0 else 1)
        event.accept()
