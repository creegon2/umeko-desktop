"""Local file paths in replies: Rust and Python give the same spans; clicks never run the file."""
import os
from pathlib import Path
import random
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app import native_core
from app.conversation_links import (is_remote_or_device_path, local_target, python_local_target,
                                    python_scan_paths, recognize_paths)

REMOTE = ("\\\\host\\share\\a.md", "//host/share/a.md", "\\/host/share/a.md", "/\\host\\share\\a.md",
          "\\\\?\\C:\\x\\a.md", "\\\\.\\C:\\x\\a.md", "\\\\?\\UNC\\host\\share\\a.md", "\\??\\C:\\x\\a.md",
          "file://host/share/a.md", "file:////host/share/a.md")
CORPUS = (
    "已修改 src/app.py:12 和 C:\\工作\\报告.md:3:7，另见 ./docs/说明.txt。",
    "a/b、1/2、and/or、TCP/IP、C:\\x\\y、example.com/a.html、~/notes.md、main.py、README.md",
    "见 C:\\示例 项目\\报告.pdf 以外的 C:\\work\\report.pdf:3，以及 src/a.py",
    "😀 见 C:/repo/main.rs:42 与 file:///C:/x/a.pdf 和 https://example.com/a.py",
    "```\nsrc/in_fence.py\n```\nsrc/after.py (src/paren.py) [src/bracket.py]",
    " ".join(f"src/f{i}.py" for i in range(20)),
    "x" * 2001 + " src/a.py\nsrc/b.py",
    "1. 说明文档：C:\\示例 项目\\说明.md\n2. C:\\Program Files (x86)\\Umeko\\umeko.exe 已安装\n3. C:\\x\\会议 纪要.md",
    "见 main.py:12 和 file:///C:/a/%E7%A4%BA%E4%BE%8B%20b/x.md；10:30、1.2:3、example.com:443 是文字",
) + REMOTE


def scanned(text):
    native = native_core.scan_paths(text)
    return None if native is None else [(cs, ce, tuple(target)) for cs, ce, _us, _ue, target in native]


class PathRuleTests(unittest.TestCase):
    def test_reply_text_links_paths_but_not_slashes_in_prose(self):
        text = CORPUS[0] + "\n" + CORPUS[1]
        self.assertEqual([(text[link.start:link.end], link.target, link.line, link.column)
                          for link in recognize_paths(text)], [
            ("src/app.py:12", "src/app.py", 12, 0),
            ("C:\\工作\\报告.md:3:7", "C:\\工作\\报告.md", 3, 7),
            ("./docs/说明.txt", "./docs/说明.txt", 0, 0)])

    def test_folder_names_with_spaces_and_single_files_with_a_line(self):
        text = ("说明文档：C:\\示例 项目\\说明.md\n程序：C:\\Program Files (x86)\\Umeko\\umeko.exe 已安装\n"
                "C:\\a\\b.md 和 src\\c.py\nC:\\x\\会议 纪要.md\n见 main.py:12，file:///C:/a/%E7%A4%BA%E4%BE%8B%20b/x.md\n"
                "10:30、1.2:3、example.com:443、main.py")
        self.assertEqual([(text[s:e], target) for s, e, target in python_scan_paths(text)], [
            ("C:\\示例 项目\\说明.md", ("C:\\示例 项目\\说明.md", 0, 0)),
            ("C:\\Program Files (x86)\\Umeko\\umeko.exe", ("C:\\Program Files (x86)\\Umeko\\umeko.exe", 0, 0)),
            ("C:\\a\\b.md", ("C:\\a\\b.md", 0, 0)),
            ("src\\c.py", ("src\\c.py", 0, 0)),
            ("main.py:12", ("main.py", 12, 0)),
            ("file:///C:/a/%E7%A4%BA%E4%BE%8B%20b/x.md", ("C:/a/示例 b/x.md", 0, 0))])

    def test_unc_and_device_paths_are_rejected_in_every_form(self):
        for raw in REMOTE:
            with self.subTest(raw=raw):
                self.assertEqual(python_scan_paths(raw), [])
                for context in ("bare", "code", "href"):
                    self.assertIsNone(python_local_target(raw, context))
                    self.assertIsNone(local_target(raw, context))
        for raw in REMOTE[:8]:
            self.assertTrue(is_remote_or_device_path(raw))

    def test_line_suffixes_and_markdown_destinations(self):
        self.assertEqual(python_local_target("app/qml/Main.qml#L946", "code"), ("app/qml/Main.qml", 946, 0))
        self.assertEqual(python_local_target("src/a.rs:5:2-9:1", "bare"), ("src/a.rs", 5, 2))
        self.assertEqual(python_local_target("file:///C:/%E7%A4%BA%E4%BE%8B%20%E9%A1%B9%E7%9B%AE/a.pdf", "href"),
                         ("C:/示例 项目/a.pdf", 0, 0))
        self.assertEqual(python_local_target("docs/guide.md#install", "href"), ("docs/guide.md", 0, 0))
        self.assertIsNone(python_local_target("example.com", "href"))
        self.assertIsNone(python_local_target("C:\\x\\CON.txt", "bare"))


@unittest.skipIf(native_core.scan_paths("a/b.py") is None, "umeko-core is not built")
class RustPythonParityTests(unittest.TestCase):
    def test_same_spans_and_targets_on_the_same_input(self):
        for text in CORPUS:
            with self.subTest(text=text[:40]):
                self.assertEqual(scanned(text), python_scan_paths(text))
                for context in ("bare", "code", "href"):
                    self.assertEqual(native_core.local_target(text, context) or None,
                                     python_local_target(text, context))

    def test_same_results_on_generated_text(self):
        pieces = list("ab/\\.:-#LC09 \t\n`()[]{}\"'%?|<>,;，。：（）示例😀") + [
            "C:\\", "file:///", "file://localhost/", "\\\\", "//", "src/", ".py", ".md", ":12", ":3:4",
            "#L5", "CON", "\x1c", "\u00a0", "\u3000", "http://", "www.", "```\n", "%20"]
        generator = random.Random(1094)
        for _ in range(3000):
            text = "".join(generator.choice(pieces) for _ in range(generator.randint(1, 40)))
            self.assertEqual(scanned(text), python_scan_paths(text), repr(text))
            for context in ("bare", "code", "href"):
                self.assertEqual(native_core.local_target(text, context) or None,
                                 python_local_target(text, context), (context, repr(text)))


class ClickRoutingTests(unittest.TestCase):
    """Controller decisions for a clicked reply link, on real files."""

    def setUp(self):
        from app.controller import Controller
        self.temporary = tempfile.TemporaryDirectory(prefix="reply-links-")
        self.workspace = Path(self.temporary.name) / "示例 项目"
        self.workspace.mkdir()
        for name in ("说明.md", "main.py", "报告.pdf", "数据 表.xlsx", "方案.docx", "tool.exe", "run.bat", "page.html"):
            (self.workspace / name).write_bytes(b"%PDF-1.4\n" if name.endswith(".pdf") else b"fixture\n")
        from PySide6.QtGui import QImage, QColor
        image = QImage(32, 24, QImage.Format_RGB32)
        image.fill(QColor("#e8efff"))
        self.assertTrue(image.save(str(self.workspace / "图片.png")))
        (self.workspace / "子目录").mkdir()
        self.toasts, self.opened = [], []
        store = SimpleNamespace(data={"workspace": str(self.workspace), "desktop": {"webDisplay": "embedded"}})
        self.backend = SimpleNamespace(
            store=store, _view=SimpleNamespace(workspace=str(self.workspace)), webviewAvailable=True,
            toast=SimpleNamespace(emit=self.toasts.append),
            _remote_project_for_workspace=lambda workspace: None,
            openChatboxPath=lambda path, reveal: self.opened.append((path, reveal)))
        for name in ("previewKind", "_conversation_file", "chatboxFileInfo", "openConversationFile",
                     "conversationFilePath", "revealConversationFile", "conversationLinkTarget"):
            setattr(self.backend, name, getattr(Controller, name).__get__(self.backend))

    def tearDown(self):
        self.temporary.cleanup()

    def test_a_relative_link_after_a_folder_name_with_a_space(self):
        # Cowork works one folder above the project: the reply writes `示例 项目\\说明.md`
        # and the scanner links `项目\\说明.md`, keeping the words before it.
        from app.text_links import _plain_paths
        parent = self.workspace.parent
        self.backend._view.workspace = str(parent)
        text = "修改了 示例 项目\\说明.md 和 src\\a.py，见 [相对链接](示例 项目/main.py)"
        found = [(cs, ce, cs, ce, tuple(target)) for cs, ce, target in python_scan_paths(text)]
        links = [(text[cs:ce], info["target"], info.get("before", ""))
                 for (cs, ce, info), (_, _, _, _, _) in zip(_plain_paths(text, found, [], lambda: False), found)]
        self.assertEqual(links, [("项目\\说明.md", "项目\\说明.md", "修改了 示例"),
                                 ("src\\a.py", "src\\a.py", "和"),
                                 ("项目/main.py", "项目/main.py", "示例")])
        b = self.backend
        # Backslashes separate folders only on Windows; slashes work everywhere.
        sep = "\\" if os.name == "nt" else "/"
        self.assertEqual(b.conversationLinkTarget(f"项目{sep}说明.md", "修改了 示例"), f"示例 项目{sep}说明.md")
        self.assertEqual(b.conversationLinkTarget("项目/main.py", "示例"), "示例 项目/main.py")
        self.assertEqual(b.conversationLinkTarget(f"src{sep}a.py", "和"), f"src{sep}a.py")
        self.assertEqual(b.openConversationFile(b.conversationLinkTarget(f"项目{sep}说明.md", "修改了 示例"))["action"], "preview")
        self.assertEqual(b.conversationFilePath(b.conversationLinkTarget(f"项目{sep}说明.md", "修改了 示例")),
                         str(self.workspace / "说明.md"))

    def test_previewable_image_folder_and_other_files(self):
        b = self.backend
        decisions = {raw: (lambda r: (r.get("action"), r.get("kind", "")))(b.openConversationFile(raw)) for raw in (
            "说明.md", "main.py", "报告.pdf", "数据 表.xlsx", "page.html", "图片.png", "子目录",
            "方案.docx", "tool.exe", "run.bat", str(self.workspace / "main.py"))}
        self.assertEqual(decisions, {
            "说明.md": ("preview", "markdown"), "main.py": ("preview", "code"), "报告.pdf": ("preview", "pdf"),
            "数据 表.xlsx": ("preview", "xlsx"), "page.html": ("preview", "code"), "图片.png": ("image", "image"),
            "子目录": ("reveal", ""), "方案.docx": ("reveal", ""), "tool.exe": ("reveal", ""),
            # A script opens as source text; it is never run.
            "run.bat": ("preview", "code"),
            str(self.workspace / "main.py"): ("preview", "code")})
        self.assertEqual(self.toasts, [])
        b.revealConversationFile("tool.exe")
        self.assertEqual(self.opened, [(str(self.workspace / "tool.exe"), True)])

    def test_external_web_display_shows_html_in_its_folder(self):
        self.backend.store.data["desktop"]["webDisplay"] = "external"
        self.assertEqual(self.backend.openConversationFile("page.html")["action"], "reveal")

    def test_pdf_needs_the_web_view_and_xlsx_previews_in_coding_mode(self):
        self.assertEqual(self.backend.previewKind("C:/x/a.pdf", "file"), "pdf")
        self.assertEqual(self.backend.previewKind("C:/x/a.xlsx", "file"), "xlsx")
        self.assertEqual(self.backend.previewKind("C:/x/a.docx", "file"), "")
        self.backend.webviewAvailable = False
        self.assertEqual(self.backend.previewKind("C:/x/a.pdf", ""), "")

    def test_missing_files_show_the_existing_notice(self):
        self.assertEqual(self.backend.openConversationFile("gone.md"), {})
        self.assertEqual(self.toasts, ["文件已移动或不存在"])

    def test_remote_paths_never_reach_the_filesystem(self):
        def refuse(*_args, **_kwargs):
            raise AssertionError("filesystem touched")
        with patch.object(Path, "exists", refuse), patch.object(Path, "is_dir", refuse), \
                patch.object(Path, "resolve", refuse), patch.object(os, "stat", refuse):
            for raw in REMOTE + ("\\x\\a.md",):
                with self.subTest(raw=raw):
                    self.assertEqual(self.backend.openConversationFile(raw), {})
                    self.assertEqual(self.backend.conversationFilePath(raw), "")
                    self.backend.revealConversationFile(raw)
            self.backend.store.data["workspace"] = self.backend._view.workspace = "\\\\host\\share\\proj"
            self.assertEqual(self.backend.openConversationFile("src/a.md"), {})
        self.assertEqual((self.toasts, self.opened), ([], []))

    def test_remote_workspace_sessions_do_not_open_local_files(self):
        self.backend._remote_project_for_workspace = lambda workspace: {"host": "build", "remotePath": "/srv"}
        self.assertEqual(self.backend.openConversationFile("说明.md"), {})


if __name__ == "__main__":
    unittest.main()
