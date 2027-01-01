"""Install and test each local archive offline, outside the repository."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    here = Path(__file__).resolve().parent
    for pattern in ("*.whl", "*.tar.gz"):
        archive, = (here / "dist").glob(pattern)
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "installed"
            subprocess.run([
                sys.executable, "-m", "pip", "--isolated", "--disable-pip-version-check",
                "install", "--no-index", "--no-deps", "--no-cache-dir", "--no-build-isolation",
                "--target", str(destination), str(archive),
            ], cwd=tmp, check=True)
            shutil.copyfile(here.parents[1] / "tests/test_python_sdk.py", Path(tmp) / "test_sdk.py")
            script = (
                "import sys, runpy; sys.path.insert(0, 'installed'); "
                "from importlib.metadata import version; import nubo_studio; "
                "assert version('nubo-studio') == nubo_studio.__version__; "
                "runpy.run_path('test_sdk.py', run_name='__main__')"
            )
            subprocess.run([sys.executable, "-I", "-S", "-c", script], cwd=tmp, check=True)


if __name__ == "__main__":
    main()
