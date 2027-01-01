"""Build the offline-capable editor UI for a static host. No API or local data."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "player"
DEST = ROOT / "build" / "demo"
FILES = ("studio-editor.js", "studio-editor.css", "studio-stems.js",
         "studio-i18n.js", "vocal-filter.js")


def build():
    DEST.mkdir(parents=True, exist_ok=True)
    if DEST.resolve() != DEST or any(DEST.iterdir()):
        raise SystemExit("Use a fresh build/demo directory for publication.")
    html = (WEB / "studio.html").read_text(encoding="utf-8")
    marker = '<html lang="ru">'
    if html.count(marker) != 1 or "data-local-" in html:
        raise SystemExit("Unexpected editor template or active local capabilities")
    html = html.replace(marker, '<html lang="ru" data-demo>')
    (DEST / "index.html").write_text(html, encoding="utf-8")
    for name in FILES:
        if (WEB / name).is_symlink():
            raise SystemExit("Unexpected symbolic link")
        shutil.copyfile(WEB / name, DEST / name)
    if (ROOT / "sdk/js/demo.html").is_file():
        example = DEST / "sdk"
        example.mkdir()
        for name in ("demo.html", "nubo-studio.mjs"):
            src = ROOT / "sdk" / "js" / name
            if src.resolve() != src:
                raise SystemExit("Unexpected link in SDK example")
            shutil.copyfile(src, example / name)
    media = ROOT / "docs" / "media"
    if (media / "watch.html").is_file():
        watch = DEST / "watch"
        watch.mkdir()
        for name in ("watch.html", "walkthrough.mp4", "stage-en.png"):
            src = media / name
            if src.resolve() != src:
                raise SystemExit("Unexpected link in preview assets")
            shutil.copyfile(src, watch / ("index.html" if name == "watch.html" else name))
    print("Static demo ready in build/demo")


if __name__ == "__main__":
    build()
