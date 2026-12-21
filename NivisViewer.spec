# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files, collect_dynamic_libs, collect_delvewheel_libs_directory,
)
from PyInstaller.utils.win32.icon import IconFile, RT_GROUP_ICON

from app.version import windows_version_info_text
from app.windows_app_id import TASKBAR_ICON_RESOURCE_ID
from app.bundled_tools import BUNDLED_SEVEN_ZIP
from scripts.portable_build_policy import prepare_binaries
from scripts.python_runtime_policy import require_supported_runtime, validate_release_dependencies
from scripts.verify_portable_build import BUNDLED_SEVEN_ZIP_LICENSES

require_supported_runtime(require_venv=True)

root = Path(SPECPATH)
validate_release_dependencies(root / "requirements-release.txt")
# Set this inside Python as well: process launch environments may override the
# shell's PATH. The source audit below rejects any external toolchain leakage.
os.environ["PATH"] = os.pathsep.join([
    sys.base_prefix, str(Path(sys.base_prefix) / "DLLs"),
    str(Path(os.environ["SystemRoot"]) / "System32"), os.environ["SystemRoot"],
])
license_dir = Path(os.environ.get("NIVIS_LICENSES_DIR", root / "licenses"))
bundled_license_data = (
    [(str(root / BUNDLED_SEVEN_ZIP_LICENSES), BUNDLED_SEVEN_ZIP_LICENSES.as_posix())]
    if license_dir.resolve() != (root / "licenses").resolve() else []
)
bundled_seven_zip = root / "vendor" / "7zip" / BUNDLED_SEVEN_ZIP.name
if not bundled_seven_zip.is_file():
    raise FileNotFoundError(bundled_seven_zip)
version_file = Path(workpath) / "NivisViewer_version_info.txt"
version_file.parent.mkdir(parents=True, exist_ok=True)
version_file.write_text(windows_version_info_text(), encoding="utf-8")

pypdfium_binaries = collect_dynamic_libs("pypdfium2")
pypdfium_data = collect_data_files(
    "pypdfium2",
    include_py_files=False,
)
app_icon = root / "assets" / "icons" / "nivisviewer.ico"
# Qt uses IDI_ICON1 by name and the taskbar uses a resource ID. Both groups
# share the RT_ICON images that PyInstaller assigns to its numeric group 1.
icon_file = IconFile(app_icon)
qt_icon_group = Path(workpath) / "NivisViewer.grpicon"
qt_icon_group.write_bytes(icon_file.grp_icon_dir() + icon_file.grp_icondir_entries())
jxl_data, jxl_binaries = collect_delvewheel_libs_directory(
    "pillow_jxl", libdir_name="pillow_jxl_plugin.libs",
)

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=pypdfium_binaries + jxl_binaries,
    datas=pypdfium_data + jxl_data + bundled_license_data
    + [
        (str(root / "LICENSE"), "."),
        (str(root / "PROJECT_LICENSE.md"), "."),
        (str(root / "THIRD_PARTY_NOTICES.md"), "."),
        (str(root / "portable.flag"), "."),
        (str(license_dir), "licenses"),
        (str(root / "assets" / "icons"), "assets/icons"),
    ],
    hiddenimports=["pillow_jxl.JpegXLImagePlugin", "PySide6.QtSvg", "PIL.AvifImagePlugin"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(root / "scripts" / "frozen_smoke_hook.py")],
    excludes=["pytest"],
    noarchive=False,
    optimize=0,
)
a.binaries = prepare_binaries(
    a.binaries,
    allowed_roots=[sys.base_prefix, sys.prefix, os.environ["SystemRoot"]],
    environment_root=sys.prefix,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NivisViewer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch="x86_64",
    version=str(version_file),
    icon=str(app_icon),
    resources=[
        f"{os.path.relpath(qt_icon_group, root)},{RT_GROUP_ICON},{group},0"
        for group in ("IDI_ICON1", TASKBAR_ICON_RESOURCE_ID)
    ],
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    # Copy the standalone CLI verbatim, outside Python/Qt DLL dependency analysis.
    [(BUNDLED_SEVEN_ZIP.as_posix(), str(bundled_seven_zip), "DATA")],
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NivisViewer",
)
