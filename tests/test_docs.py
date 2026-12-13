"""Keep the public quick starts in sync with prompt routing and release assets."""
from pathlib import Path
import re
import unittest

from core import __version__
from core.intent import parse
from core.updates import REPO, asset_name

ROOT = Path(__file__).resolve().parents[1]
HOME = f"https://github.com/{REPO}"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def prompts(name):
    return re.findall(r"```text\n(.+?)\n```", read(name), re.S)


class PublicDocsTest(unittest.TestCase):
    def test_install_does_not_dispatch_to_a_paired_chat(self):
        prompt = read("docs/INSTALL_PROMPT.txt").strip()
        self.assertIn(HOME, prompt)
        self.assertIn("SHA-256", prompt)
        self.assertEqual(parse(prompt), {})
        for name in ("README.md", "AI_SETUP.md", "docs/RELEASE.md"):
            with self.subTest(name=name):
                self.assertEqual(prompts(name), [prompt])
        self.assertEqual(parse(prompts("docs/README_EN.md")[0]), {})

    def test_collaboration_examples_use_the_real_router(self):
        expected = [("team", ""), ("team", ""), ("team", "always"), ("team", "off"),
                    ("review", ""), ("resume", ""), ("solo", "")]
        actual = [parse(x) for x in prompts("docs/PROMPTS.md")]
        self.assertEqual(actual, [dict(intent=kind, mode=mode) for kind, mode in expected])
        for name in ("README.md", "docs/README_EN.md"):
            with self.subTest(name=name):
                table = read(name).split("| --- | --- |", 1)[1].strip().split("\n\n", 1)[0]
                actual = [parse(row.split("|")[2].strip()) for row in table.splitlines()]
                self.assertEqual(actual, [dict(intent=kind, mode=mode) for kind, mode in expected[2:5]])

    def test_release_links_match_the_updater(self):
        base = f"{HOME}/releases/download/v{__version__}/"
        for name in ("README.md", "docs/README_EN.md", "docs/RELEASE.md"):
            with self.subTest(name=name):
                body = read(name)
                self.assertIn(base + asset_name(__version__), body)
                self.assertIn(base + asset_name(__version__) + ".sha256", body)
        self.assertIn(base + "Dual-Agent-AI-Install.txt", read("docs/RELEASE.md"))
        self.assertIn(f"{HOME}/releases/latest/download/Dual-Agent-AI-Install.txt", read("README.md"))

    def test_document_links_resolve(self):
        for page in [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")]:
            text = page.read_text(encoding="utf-8")
            links = re.findall(r'\]\(([^)\s]+)\)|(?:href|src)="([^"]+)"', text)
            for markdown, html in links:
                link = markdown or html
                if link.startswith("https://"):
                    continue
                with self.subTest(page=page.name, target=link):
                    path, _, anchor = link.partition("#")
                    dest = (page.parent / path).resolve() if path else page
                    self.assertTrue(dest.is_relative_to(ROOT) and dest.is_file())
                    if anchor:
                        titles = re.findall(r"^#+ (.+)$", dest.read_text(encoding="utf-8"), re.M)
                        self.assertIn(anchor, [re.sub(r"[^\w -]", "", s.lower()).replace(" ", "-")
                                               for s in titles])
