"""Check the shipped language catalog without running a server or a browser."""

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unittest


PLAYER = Path(__file__).resolve().parents[1] / "player"
CYRILLIC = re.compile(r"[А-Яа-яЁё]")


class Labels(HTMLParser):
    def __init__(self):
        super().__init__()
        self.messages = set()

    def handle_data(self, text):
        if CYRILLIC.search(text):
            self.messages.add(text.strip())

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if value and name in {"aria-label", "title", "placeholder", "content"}:
                self.handle_data(value)


class Localization(unittest.TestCase):
    def test_english_catalog_covers_ui_and_worker(self):
        source = (PLAYER / "studio-i18n.js").read_text(encoding="utf-8")
        catalog, _ = json.JSONDecoder().raw_decode(source.split("const english = ", 1)[1])
        labels = Labels()
        labels.feed((PLAYER / "studio.html").read_text(encoding="utf-8"))
        for script in ("studio-editor.js", "studio-stems.js"):
            code = (PLAYER / script).read_text(encoding="utf-8")
            for literal in re.findall(r'"(?:\\.|[^"\\\n])*"', code):
                if CYRILLIC.search(literal):
                    # Some fragments include whitespace around a number.
                    labels.messages.add(json.loads(literal))
        self.assertFalse(labels.messages.difference(catalog))
        for message, translation in catalog.items():
            with self.subTest(message=message):
                self.assertTrue(translation.strip())
                self.assertNotRegex(translation, CYRILLIC)

    def test_demo_can_load_assets_from_a_subdirectory(self):
        html = (PLAYER / "studio.html").read_text(encoding="utf-8")
        editor = (PLAYER / "studio-editor.js").read_text(encoding="utf-8")
        self.assertIn('<html lang="ru">', html)
        for name in ("studio-editor.js", "studio-editor.css"):
            self.assertIn(f'"./{name}"', html)
        for name in ("studio-i18n.js", "studio-stems.js", "vocal-filter.js"):
            self.assertIn(f'"./{name}"', editor)
