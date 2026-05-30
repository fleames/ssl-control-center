"""
SSL Control Center - PyInstaller Build Script

Usage:
    python build_installer.py

This generates a standalone Windows .exe in the dist/ folder.
"""

import os
import sys
import subprocess


PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(PROJECT_DIR, "dist")
BUILD_DIR = os.path.join(PROJECT_DIR, "build")
SPEC_FILE = os.path.join(PROJECT_DIR, "SSLControlCenter.spec")


def build():
    print("=" * 60)
    print("  SSL Control Center - PyInstaller Build")
    print("=" * 60)

    # Ensure PyInstaller is installed
    try:
        import PyInstaller  # noqa
    except ImportError:
        print("Installing PyInstaller...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])

    # Build command
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--name=SSLControlCenter",
        "--onefile",
        "--windowed",
        "--clean",
        "--noconfirm",
        f"--distpath={DIST_DIR}",
        f"--workpath={BUILD_DIR}",
        "--add-data", f"database{os.pathsep}database",
        "--add-data", f"config{os.pathsep}config",
        "--hidden-import=paramiko",
        "--hidden-import=cryptography",
        "--hidden-import=requests",
        "--hidden-import=PySide6.QtCore",
        "--hidden-import=PySide6.QtGui",
        "--hidden-import=PySide6.QtWidgets",
        os.path.join(PROJECT_DIR, "main.py"),
    ]

    print(f"\nRunning: {' '.join(cmd)}\n")
    result = subprocess.run(cmd, cwd=PROJECT_DIR)

    if result.returncode == 0:
        exe_path = os.path.join(DIST_DIR, "SSLControlCenter.exe")
        print(f"\n✅ Build successful!")
        print(f"   Executable: {exe_path}")
        print(f"   Size: {os.path.getsize(exe_path) / (1024*1024):.1f} MB")
    else:
        print("\n❌ Build failed!", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    build()