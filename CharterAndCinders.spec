# -*- mode: python ; coding: utf-8 -*-
"""One-folder Windows build of Charter & Cinders.

Produces dist/CharterAndCinders/ with:
  CharterAndCinders.exe          windowed game launcher (no console)
  CharterAndCinders-console.exe  console twin used for headless smoke tests

Build from the repository root:
  pyinstaller --noconfirm CharterAndCinders.spec
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(SPECPATH)
PKG = ROOT / "src" / "charter_and_cinders"

datas = collect_data_files("charter_and_cinders")
# Package JSON and the bundled font, even if metadata collection misses them.
datas += [
    (str(PKG / "data"), "charter_and_cinders/data"),
    (str(PKG / "fonts"), "charter_and_cinders/fonts"),
]

# Optional music and sound effects live at the repository root.
audio_dir = ROOT / "assets" / "audio"
if audio_dir.is_dir():
    datas.append((str(audio_dir), "assets/audio"))

images_dir = ROOT / "assets" / "images"
if images_dir.is_dir():
    datas.append((str(images_dir), "assets/images"))

binaries = []
hiddenimports = [
    "charter_and_cinders",
    "charter_and_cinders.audio",
    "charter_and_cinders.export",
    "charter_and_cinders.main",
    "charter_and_cinders.noise",
    "charter_and_cinders.population",
    "charter_and_cinders.region",
    "charter_and_cinders.settlement_ui",
    "charter_and_cinders.settlements",
    "charter_and_cinders.simulation",
    "charter_and_cinders.viewer",
    "charter_and_cinders.world",
    "numpy",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageFont",
    "tcod",
    "tcod.sdl",
    "pygame",
]

for package_name in ("tcod", "numpy", "pygame"):
    collected_datas, collected_binaries, collected_hidden = collect_all(package_name)
    datas += collected_datas
    binaries += collected_binaries
    hiddenimports += collected_hidden

# pygame-ce ships HTML docs that the frozen game never opens.
datas = [
    item for item in datas
    if "/pygame/docs/" not in str(item[0]).replace("\\", "/")
    and "\\pygame\\docs\\" not in str(item[0])
]

# Title art is not on main yet. Use an .ico if one is added later.
icon = None
for candidate in (
    ROOT / "assets" / "icon.ico",
    ROOT / "assets" / "images" / "icon.ico",
    ROOT / "assets" / "images" / "title.ico",
):
    if candidate.is_file():
        icon = str(candidate)
        break

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(ROOT / "packaging" / "rthook_frozen.py")],
    excludes=["pytest", "ruff", "tkinter"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CharterAndCinders",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)

exe_console = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CharterAndCinders-console",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)

coll = COLLECT(
    exe,
    exe_console,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CharterAndCinders",
)
