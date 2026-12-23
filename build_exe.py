"""把 PyNote 打包成 Windows 可执行文件。

产物：
    release\\PyNote.exe              单文件启动器（首次运行安装到 LocalAppData）
    release\\PyNote-Portable.zip     便携版压缩包（解压后运行 PyNote\\PyNote.exe）
    release\\portable\\PyNote\\       便携版目录

用法：
    python build_exe.py
    python build_exe.py --portable-only

依赖：PyInstaller 6.11+（pip install -r requirements-dev.txt）
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
RELEASE = ROOT / "release"
PORTABLE = RELEASE / "portable"
VERSION_FILE = ROOT / "build_tools" / "version_info.txt"
ICON = ROOT / "assets" / "pynote.ico"
ASSETS = ROOT / "assets"
LAUNCHER = ROOT / "build_tools" / "launcher.cs"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
REF_DIR = Path(r"C:\Program Files (x86)\Reference Assemblies\Microsoft\Framework\.NETFramework\v4.7.1")

EXCLUDES = [
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtGraphs",
    "PySide6.QtHelp",
    "PySide6.QtLocation",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNfc",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.QtRemoteObjects",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSpatialAudio",
    "PySide6.QtSql",
    "PySide6.QtStateMachine",
    "PySide6.QtTest",
    "PySide6.QtTextToSpeech",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets",
    "tkinter",
]


def run(args: list[str]) -> None:
    print("\n> " + " ".join(args) + "\n", flush=True)
    subprocess.run(args, cwd=ROOT, check=True)


def clean_release() -> None:
    if RELEASE.exists():
        shutil.rmtree(RELEASE)
    RELEASE.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)


def build_onedir() -> Path:
    spec_dir = BUILD / "spec-onedir"
    work_dir = BUILD / "work-onedir"
    spec_dir.mkdir(parents=True, exist_ok=True)

    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        "PyNote",
        "--icon",
        str(ICON),
        "--add-data",
        f"{ASSETS}{os.pathsep}assets",
        "--version-file",
        str(VERSION_FILE),
        "--onedir",
        "--distpath",
        str(PORTABLE),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
    ]
    for module in EXCLUDES:
        args += ["--exclude-module", module]
    args.append(str(ROOT / "main.py"))
    run(args)

    folder = PORTABLE / "PyNote"
    exe = folder / "PyNote.exe"
    if not exe.exists():
        raise RuntimeError("便携版 exe 没有生成")
    shutil.copy2(ROOT / "README.md", folder / "README.md")
    shutil.copy2(ROOT / "ROADMAP.md", folder / "ROADMAP.md")
    screenshots = ROOT / "screenshots"
    if screenshots.exists():
        shutil.copytree(screenshots, folder / "screenshots", dirs_exist_ok=True)
    return folder


def zip_portable(folder: Path) -> Path:
    target = RELEASE / "PyNote-Portable.zip"
    if target.exists():
        target.unlink()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                archive.write(path, Path("PyNote") / path.relative_to(folder))
    return target


def build_payload(folder: Path) -> Path:
    """给启动器使用的 zip：内容位于根目录，解压后直接得到 PyNote.exe。"""
    target = BUILD / "PyNoteApp.zip"
    if target.exists():
        target.unlink()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(folder))
    return target


def build_launcher(payload: Path) -> Path:
    if not CSC.exists():
        raise RuntimeError(f"找不到 C# 编译器：{CSC}")
    if not REF_DIR.exists():
        raise RuntimeError(f"找不到 .NET Framework 参考程序集：{REF_DIR}")

    output = RELEASE / "PyNote.exe"
    # csc 默认已经引用 System.Windows.Forms / System.Drawing，
    # 这里只额外加入 ZIP 所需的程序集，避免重复引用。
    references = [
        REF_DIR / "System.IO.Compression.dll",
        REF_DIR / "System.IO.Compression.FileSystem.dll",
    ]
    args = [
        str(CSC),
        "/nologo",
        "/target:winexe",
        "/optimize+",
        "/platform:anycpu",
        "/codepage:65001",
        f"/win32icon:{ICON}",
        f"/out:{output}",
        f"/resource:{payload},PyNoteApp.zip",
    ]
    for reference in references:
        args.append(f"/r:{reference}")
    args.append(str(LAUNCHER))
    run(args)
    if not output.exists():
        raise RuntimeError("单文件启动器没有生成")
    return output


def write_release_readme() -> None:
    text = """PyNote 1.6.1 使用方式
================

这一版补齐 1.4/1.5 收尾项：图片多选、墨迹套索选择移动、
matplotlib LaTeX 公式、页面拆分合并保留画布、可选文字 PDF、
文本文档打印缩放，以及数据库与资源访问密码加密。

方式一（推荐日常使用）：便携版
  解压 PyNote-Portable.zip，双击 PyNote\\PyNote.exe。
  不需要安装，启动快。

方式二：单文件版
  双击 PyNote.exe。首次运行会把程序安装到
  %LOCALAPPDATA%\\PyNote\\app，然后自动启动；
  以后再次双击会直接启动已安装的版本。

数据位置
  默认 %APPDATA%\\PyNote，包括 notes.db、图片、备份和设置。
  备份在 backups\\：每日备份 notes-YYYYMMDD.db，结构升级前会多存一份
  notes-pre-migration-v*.db。
  如果该目录不可写，会自动改用 %LOCALAPPDATA%\\PyNote\\data，
  再不行则用程序目录下的 data；界面底部会显示实际位置。

注意
  - 单文件版首次启动需要几秒钟解压，属于正常现象。
  - 单文件版安装在 %LOCALAPPDATA%\\PyNote\\app，删除该目录即可卸载。
  - 程序没有数字签名，Windows SmartScreen 可能会提示；
    选择“更多信息 → 仍要运行”即可。
  - 卸载单文件版：删除 %LOCALAPPDATA%\\PyNote 即可；
    如需同时删除笔记，再删除 %APPDATA%\\PyNote。
"""
    (RELEASE / "使用说明.txt").write_text(text, encoding="utf-8-sig")


def size_mb(path: Path) -> float:
    if path.is_file():
        return path.stat().st_size / 1024 / 1024
    total = sum(item.stat().st_size for item in path.rglob("*") if item.is_file())
    return total / 1024 / 1024


def main() -> int:
    parser = argparse.ArgumentParser(description="Build PyNote Windows executables")
    parser.add_argument("--portable-only", action="store_true", help="只构建便携版，不生成单文件启动器")
    args = parser.parse_args()

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("缺少 PyInstaller，请先运行：python -m pip install -r requirements-dev.txt")
        return 1
    if not ICON.exists():
        print(f"找不到图标：{ICON}")
        return 1

    clean_release()
    folder = build_onedir()
    archive = zip_portable(folder)
    write_release_readme()
    print(f"\n便携版目录：{folder}  ({size_mb(folder):.1f} MB)", flush=True)
    print(f"便携版压缩包：{archive}  ({size_mb(archive):.1f} MB)", flush=True)

    if not args.portable_only:
        payload = build_payload(folder)
        launcher = build_launcher(payload)
        print(f"\n单文件启动器：{launcher}  ({size_mb(launcher):.1f} MB)", flush=True)

    print("\n打包完成。", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
