"""드래그앤드롭 파일 판별·경로 추출."""

from __future__ import annotations

from pathlib import Path

_DROP_EXTS = frozenset({".hwpx", ".hwp", ".pdf"})


def has_drop_files(mime) -> bool:
    if not mime.hasUrls():
        return False
    for url in mime.urls():
        if Path(url.toLocalFile()).suffix.lower() in _DROP_EXTS:
            return True
    return False


def parse_drop_paths(mime) -> tuple[str | None, str | None]:
    hwpx = pdf = None
    for url in mime.urls():
        p = url.toLocalFile()
        ext = Path(p).suffix.lower()
        if ext in (".hwpx", ".hwp"):
            hwpx = p
        elif ext == ".pdf":
            pdf = p
    return hwpx, pdf
