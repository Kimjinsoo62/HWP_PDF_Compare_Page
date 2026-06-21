# PyInstaller 스펙: HWP-PDF 비교 뷰어(GUI)를 단일 실행 파일로 패키징.
# 빌드:  pyinstaller packaging/hwp_pdf_compare.spec --noconfirm
# 산출:  dist/HWP_PDF_Compare.exe

import os
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

hidden = []
for pkg in ("src", "gui"):
    hidden += collect_submodules(pkg)
hidden += [
    "win32com", "win32com.client", "win32gui", "win32con", "win32ui",
    "skimage.metrics", "openpyxl",
]

# 한컴 자동화 보안 모듈 DLL을 번들 루트에 동봉 → 실행 시 자동 등록(접근 허용 경고 차단).
_sec_dll = os.path.join(ROOT, "resources", "FilePathCheckerModule.dll")
_datas = [(_sec_dll, ".")] if os.path.isfile(_sec_dll) else []

# 사용설명서(도움말)를 docs/help 그대로 번들에 포함.
_help_dir = os.path.join(ROOT, "docs", "help")
if os.path.isdir(_help_dir):
    for _f in os.listdir(_help_dir):
        _fp = os.path.join(_help_dir, _f)
        if os.path.isfile(_fp):
            _datas.append((_fp, os.path.join("docs", "help")))

a = Analysis(
    [os.path.join(ROOT, "gui_app.py")],
    pathex=[ROOT],
    binaries=[],
    datas=_datas,
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="HWP_PDF_Compare",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    runtime_tmpdir=None,
    console=False,   # GUI 앱 (콘솔 창 숨김)
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
