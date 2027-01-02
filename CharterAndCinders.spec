# -*- mode: python ; coding: utf-8 -*-
"""One-folder Windows build of Charter & Cinders.

Produces dist/CharterAndCinders/ with:
  CharterAndCinders.exe          windowed game launcher (no console)
  CharterAndCinders-console.exe  console twin used for headless smoke tests

The playable slice, pixel tiles, dialogue art, story JSON, audio,
minigames, pygame-ce, package JSON, fonts, title art and title audio
are included. The browser build folder web/ is left out.

Build from the repository root:
  pyinstaller --noconfirm CharterAndCinders.spec
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH)
PKG = ROOT / "src" / "charter_and_cinders"

datas = collect_data_files("charter_and_cinders")
# Package JSON and the bundled font, even if metadata collection misses them.
datas += [
    (str(PKG / "data"), "charter_and_cinders/data"),
    (str(PKG / "fonts"), "charter_and_cinders/fonts"),
    (str(PKG / "assets" / "tiles"), "charter_and_cinders/assets/tiles"),
]

# Title picture, title theme and any later audio live at the repository root.
assets_dir = ROOT / "assets"
if assets_dir.is_dir():
    datas.append((str(assets_dir), "assets"))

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
    "charter_and_cinders.settings",
    "charter_and_cinders.simulation",
    "charter_and_cinders.tiles",
    "charter_and_cinders.viewer",
    "charter_and_cinders.world",
    "charter_and_cinders.slice",
    "charter_and_cinders.slice.balance",
    "charter_and_cinders.slice.bot",
    "charter_and_cinders.slice.data",
    "charter_and_cinders.slice.dialogue",
    "charter_and_cinders.slice.dialogue_art",
    "charter_and_cinders.slice.dialogue_ui",
    "charter_and_cinders.slice.game",
    "charter_and_cinders.slice.mapgen",
    "charter_and_cinders.slice.save",
    "charter_and_cinders.slice.viewer",
    "numpy",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageFont",
    "tcod",
    "tcod.sdl",
    "pygame",
]
hiddenimports += collect_submodules("charter_and_cinders.minigames")
hiddenimports += collect_submodules("charter_and_cinders.slice")
hiddenimports += [
    "charter_and_cinders.tiles",
    "charter_and_cinders.settings",
    "charter_and_cinders.web_assets",
]

for package_name in ("tcod", "numpy", "pygame"):
    collected_datas, collected_binaries, collected_hidden = collect_all(package_name)
    datas += collected_datas
    binaries += collected_binaries
    hiddenimports += collected_hidden


def _source_path(item):
    return str(item[0]).replace("\\", "/")


# pygame-ce ships HTML docs that the frozen game never opens.
# The browser build lives in web/ and must not ride along in the desktop exe.
datas = [
    item for item in datas
    if "/pygame/docs/" not in _source_path(item)
    and "/web/" not in _source_path(item)
    and not _source_path(item).endswith("/web")
]


def _windows_icon():
    """Use an .ico if present, otherwise make one from the title picture."""
    for candidate in (
        ROOT / "assets" / "icon.ico",
        ROOT / "assets" / "images" / "icon.ico",
        ROOT / "assets" / "images" / "title.ico",
        ROOT / "packaging" / "charter.ico",
    ):
        if candidate.is_file():
            return str(candidate)
    title = ROOT / "assets" / "images" / "title.jpg"
    if not title.is_file():
        return None
    try:
        from PIL import Image
    except ImportError:
        return None
    ico = ROOT / "packaging" / "charter.ico"
    image = Image.open(title).convert("RGBA")
    image.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (256, 256)])
    return str(ico)


icon = _windows_icon()

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(ROOT / "packaging" / "rthook_frozen.py")],
    excludes=[
        "pytest",
        "ruff",
        "tkinter",
        "pygbag",
        "charter_and_cinders.web_camera",
        "charter_and_cinders.web_info",
        "charter_and_cinders.web_layout",
        "charter_and_cinders.web_viewer",
    ],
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
