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
        # Keep bilingual routing coverage independent of the README layout.
        for table in (
            ("你们共同研究导入速度慢的原因，先商量好方案给我看。",
             "你们协作完成这次修复，直接执行。交付补丁、复现步骤和测试结果。",
             "让另一边检查一下，按原始数据重算，列出不一致的行。"),
            ("Work together on import performance. Plan first and wait for my approval.",
             "Split the task and execute directly. Deliver a patch and regression tests.",
             "Ask the other agent to review the calculations against the original data."),
        ):
            self.assertEqual([parse(row) for row in table],
                             [dict(intent=kind, mode=mode) for kind, mode in expected[2:5]])

    def test_sidebar_and_native_chat_instructions(self):
        for name in ("README.md", "docs/README_EN.md", "AI_SETUP.md", "docs/GUIDE.md", "docs/RELEASE.md"):
            with self.subTest(name=name):
                content = read(name)
                self.assertNotIn("插件 → 协作中心", content)
                self.assertNotIn("Plugins → 协作中心", content)
                self.assertRegex(content, r"Antigravity[^\n]{0,20}(?:左侧栏|left sidebar)[^\n]{0,28}协作中心|协作中心[^\n]{0,60}Antigravity left sidebar")
        for name in ("README.md", "docs/README_EN.md"):
            with self.subTest(name=name):
                top = read(name).split("```text", 1)[0]
                self.assertIn("新建共享会话", top)
                self.assertIn("已配对", top)
                self.assertIn("workflow-mobile", top)
                self.assertIn("pair-controls.png", top)
                self.assertNotIn("images/chat.png", top)
                self.assertNotIn("images/autonomy.png", top)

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
            links = re.findall(r'\]\(([^)\s]+)\)|(?:href|src|srcset)="([^"]+)"', text)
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

    def test_release_summary_only_contains_requested_version_and_public_sections(self):
        from scripts.release import release_summary
        text = """## 4.3.10
### 新增功能
- 下个版本
## 4.3.1
### 问题修复
- 修正显示
### 其他改进
- 维护细节
### 新增功能
- 选择项目
## 4.3.0
### 问题修复
- 旧版修复"""
        self.assertEqual(release_summary(text, "4.3.1"),
                         "### 新增功能\n\n- 选择项目\n\n### 问题修复\n\n- 修正显示")

    def test_partial_release_and_missing_summary(self):
        from scripts.release import release_summary
        for heading in ("新增功能", "问题修复"):
            text = f"## v5.0.0-rc.1\n### {heading}\n\n- 更新内容\n"
            self.assertEqual(release_summary(text, "5.0.0-rc.1"), f"### {heading}\n\n- 更新内容")
        with self.assertRaisesRegex(ValueError, "CHANGELOG"):
            release_summary("## 1.0.0\n### 新增功能\n- 旧版内容", "1.0.1")

    def test_publisher_uses_generated_notes(self):
        from scripts.release import release_notes
        notes = release_notes()
        self.assertRegex(notes, r"^### (新增功能|问题修复)\n\n- ")
        self.assertTrue(notes.endswith(read("docs/RELEASE.md").strip()+"\n"))
        self.assertNotIn("### 其他改进", notes)
        self.assertIn(r"dist\RELEASE.md", read("scripts/publish.ps1"))
        self.assertIn("--notes-file $notes", read("scripts/publish.ps1"))
