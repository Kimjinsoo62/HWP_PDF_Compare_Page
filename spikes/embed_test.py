"""라이브 한글 임베드 검증: GUI를 띄우고 전체 화면을 캡처."""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from PIL import ImageGrab
from gui.main import MainWindow


def main():
    hwpx = sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"
    pdf = sys.argv[2] if len(sys.argv) > 2 else "samples/test_elements.pdf"
    app = QApplication(sys.argv)
    win = MainWindow(hwpx=hwpx, pdf=pdf)
    win.showMaximized()
    win.raise_()
    win.activateWindow()

    def shot():
        out = Path("gui_output"); out.mkdir(exist_ok=True)
        p = out / "embed_screen.png"
        ImageGrab.grab().save(str(p))
        print("SCREEN_SHOT", p, "pages", win.page_count)

    def done():
        try:
            win.hwp_embed.shutdown()
        except Exception:
            pass
        app.quit()

    QTimer.singleShot(6000, shot)
    QTimer.singleShot(7200, done)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
