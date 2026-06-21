"""HWP-PDF 비교 뷰어 런처.

사용법:
  python gui_app.py --hwpx 문서.hwpx --pdf 문서.pdf
  python gui_app.py --hwpx 문서.hwpx --pdf 문서.pdf --hwp-images render_output
"""

from gui.hwp_cache import clear_runtime_caches
from gui.main import main

if __name__ == "__main__":
    clear_runtime_caches()
    raise SystemExit(main())
