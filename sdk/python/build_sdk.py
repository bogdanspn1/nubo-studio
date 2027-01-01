"""Build the standalone wheel and sdist from an explicit list of public files."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    here = Path(__file__).resolve().parent
    root = here.parents[1]
    dist = here / "dist"
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        package = stage / "nubo_studio"
        package.mkdir()
        shutil.copyfile(root / "LICENSE", stage / "LICENSE")
        shutil.copyfile(root / "docs/python-sdk.md", stage / "README.md")
        shutil.copyfile(here / "pyproject.toml.in", stage / "pyproject.toml")
        shutil.copyfile(here / "nubo_studio/__init__.py", package / "__init__.py")
        shutil.copyfile(root / "nbo_reader.py", package / "_reader.py")
        for hook in ("build_sdist", "build_wheel"):
            command = f"from setuptools.build_meta import {hook}; import sys; {hook}(sys.argv[1])"
            subprocess.run([sys.executable, "-I", "-c", command, str(dist)], cwd=stage, check=True)


if __name__ == "__main__":
    main()
