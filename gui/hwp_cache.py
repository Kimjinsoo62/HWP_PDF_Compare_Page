"""pywin32 COM 캐시 및 앱 런타임 캐시 정리."""

from __future__ import annotations

import os
import shutil
import sys


def clear_pywin32_gencache() -> int:
    """win32com gencache(gen_py) 정리. 삭제된 항목 수 반환."""
    removed = 0
    try:
        import win32com.client.gencache as gencache
        gen_path = gencache.GetGeneratePath()
        gencache.is_readonly = False
        if os.path.isdir(gen_path):
            for name in os.listdir(gen_path):
                if name in (".", ".."):
                    continue
                target = os.path.join(gen_path, name)
                try:
                    if os.path.isdir(target):
                        shutil.rmtree(target, ignore_errors=True)
                        removed += 1
                except Exception:
                    pass
    except Exception:
        pass
    return removed


def clear_pycache(root: str | None = None) -> int:
    """프로젝트 __pycache__ 폴더 삭제."""
    if root is None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    removed = 0
    for dirpath, dirnames, _filenames in os.walk(root):
        for d in list(dirnames):
            if d == "__pycache__":
                try:
                    shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
                    removed += 1
                except Exception:
                    pass
    return removed


def clear_runtime_caches(include_pycache: bool = True) -> dict:
    """GUI 실행 전/후 호출용 통합 캐시 정리."""
    stats = {"gencache_dirs": clear_pywin32_gencache(), "pycache_dirs": 0}
    if include_pycache:
        stats["pycache_dirs"] = clear_pycache()
    return stats


if __name__ == "__main__":
    s = clear_runtime_caches()
    print(f"CACHE_CLEARED gencache={s['gencache_dirs']} pycache={s['pycache_dirs']}", file=sys.stderr)
    raise SystemExit(0)
