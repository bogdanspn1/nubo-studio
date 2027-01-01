"""Build a native application and one installer. Run from the checkout root."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys

from launcher import VERSION
from server import ASSETS, PLAYER

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
OUT = DIST / "installers"
NAME = "NUBO Studio"
IDENTIFIER = "com.github.bogdanspn1.nubostudio"
WINDOWS = sys.platform == "win32"


def run(*args, timeout=600):
    subprocess.run(args, cwd=ROOT, check=True, timeout=timeout)


def freeze():
    # Ship exactly the public routes, including each translation and worker.
    assets = {route.lstrip("/") for route in ASSETS}
    web = {file.relative_to(PLAYER).as_posix() for file in PLAYER.rglob("*")
           if file.suffix in {".html", ".js", ".css"}}
    if web - assets:
        raise RuntimeError(f"Register missing web resources in server.ASSETS: {sorted(web - assets)}")
    flags = []
    for rel in sorted(assets):
        path = (PLAYER / rel).resolve()
        if not path.is_relative_to(PLAYER.resolve()) or not path.is_file():
            raise FileNotFoundError(rel)
        folder = (Path("player") / Path(rel).parent).as_posix()
        flags.extend(["--add-data", f"{path}{os.pathsep}{folder}"])
    for optional in ("av", "lameenc", "mutagen", "numpy", "onnxruntime", "faster_whisper", "ctranslate2"):
        flags.extend(["--exclude-module", optional])
    if not WINDOWS:
        flags.extend(["--osx-bundle-identifier", IDENTIFIER])
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
        "--windowed", "--noupx", "--name", NAME, "--specpath", "build",
        "--paths", ROOT, "--add-data", f"{ROOT / 'LICENSE'}{os.pathsep}.",
        *flags, ROOT / "desktop" / "launcher.py")


def windows():
    compiler = shutil.which("ISCC.exe")
    if not compiler:
        for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            if env not in os.environ:
                continue
            for prefix in ("", "Programs"):
                candidate = Path(os.environ[env]) / prefix / "Inno Setup 6" / "ISCC.exe"
                if candidate.is_file():
                    compiler = candidate
                    break
            if compiler:
                break
    if not compiler:
        raise RuntimeError("Install Inno Setup 6 or add ISCC.exe to PATH")
    run(DIST / NAME / (NAME + ".exe"), "--smoke-test", timeout=60)
    run(compiler, f"/DStudioVersion={VERSION}", ROOT / "desktop" / "windows.iss")
    return OUT / f"NUBO-Studio-{VERSION}-Windows-x64.exe"


def macos():
    arch = platform.machine()
    app = DIST / (NAME + ".app")
    info = app / "Contents/Info.plist"
    config = plistlib.loads(info.read_bytes())
    config.update(CFBundleVersion=VERSION, CFBundleShortVersionString=VERSION)
    info.write_bytes(plistlib.dumps(config))
    # Ad hoc signature for local execution, no Developer ID or notarization.
    run("codesign", "--force", "--sign", "-", "--timestamp=none", app)
    run("codesign", "--verify", "--strict", app)
    binary = app / "Contents/MacOS" / NAME
    run("lipo", binary, "-verify_arch", arch)
    run(binary, "--smoke-test", timeout=60)
    target = OUT / f"NUBO-Studio-{VERSION}-macOS-{arch}.pkg"
    run("pkgbuild", "--component", app, "--identifier", IDENTIFIER, "--version", VERSION,
        "--install-location", "/Applications", target)
    return target


if __name__ == "__main__":
    if not WINDOWS and sys.platform != "darwin":
        raise SystemExit("Build on Windows x64 or macOS arm64/x86_64.")
    OUT.mkdir(parents=True, exist_ok=True)
    freeze()
    output = windows() if WINDOWS else macos()
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError("Missing installer")
    print(output)
