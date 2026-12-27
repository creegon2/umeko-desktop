"""Exercise real QTextDocument edits and the QML binding order offscreen."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import shiboken6
from PySide6.QtCore import QEventLoop, QObject, QSignalBlocker, QTimer, QUrl
from PySide6.QtGui import (
    QColor, QFontDatabase, QGuiApplication, QTextBlockFormat, QTextCursor,
    QTextDocument, QTextImageFormat, QTextTable,
)
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickTextDocument

from app import text_spacing as spacing
from app.syntax_highlight import register_text_types
from app.text_links import TextLinks


class QuickDocument(QObject):
    def __init__(self, text):
        super().__init__()
        self.doc = QTextDocument(self)
        self.doc.setMarkdown(text)
        self.doc.documentLayout()

    def textDocument(self):
        return self.doc


class TextSpacingPerformanceTests(unittest.TestCase):
    def test_offscreen(self):
        # Other suites may already own a non-GUI QCoreApplication.
        child = subprocess.run(
            [sys.executable, __file__, "--offscreen-child"], cwd=ROOT,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                     UMEKO_PET_TEST_MUTE="1", PYTHONUTF8="1"),
            capture_output=True, text=True, encoding="utf-8", timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.assertEqual(child.returncode, 0, child.stdout + child.stderr)


def offscreen_cases():
    app = QGuiApplication([])
    if os.name == "nt" and not QFontDatabase.families():
        for name in ("msyh.ttc", "segoeui.ttf", "consola.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / name))
    register_text_types()

    class Cases(unittest.TestCase):
        def test_refresh_edit_rebind_and_fixed_height(self):
            first = QuickDocument("first")
            second = QuickDocument("other")
            helper = spacing.TextSpacing()
            helper.factor = 1.3
            with patch.object(spacing, "apply_spacing", wraps=spacing.apply_spacing) as passes:
                helper.document = first
                helper.width = 350
                helper.refresh()
                self.assertEqual(passes.call_count, 1)
                helper.document = second
                self.assertEqual(passes.call_count, 2)
                first.doc.setPlainText("disconnected")
                self.assertEqual(passes.call_count, 2)
                doc = second.doc
                with QSignalBlocker(doc):
                    QTextCursor(doc).setBlockFormat(QTextBlockFormat())
                helper.refresh()
                self.assertEqual(passes.call_count, 3)
                self.assertEqual(doc.begin().blockFormat().lineHeight(), 130)
                QTextCursor(doc).setBlockFormat(QTextBlockFormat())
                self.assertEqual(doc.begin().blockFormat().lineHeight(), 130)
                helper.factor = 1.5
                self.assertEqual(doc.begin().blockFormat().lineHeight(), 150)
            helper.fixedLineHeight = 24
            revision = doc.revision()
            helper.refresh()
            self.assertEqual(doc.revision(), revision)
            doc.setPlainText("changed\nsecond line")
            self.assertEqual(doc.lastBlock().blockFormat().lineHeight(), 24)
            helper.fixedLineHeight = 0
            self.assertEqual(doc.lastBlock().blockFormat().lineHeight(), 150)

        def test_destroy_during_initialization_and_rebind_during_formatting(self):
            helper = spacing.TextSpacing()
            helper.classBegin()
            old = QuickDocument("")
            helper.document = old
            shiboken6.delete(old)
            helper.factor = 1.4
            helper.componentComplete()
            self.assertIsNone(helper.document)
            first = QuickDocument("first")
            second = QuickDocument("second")
            first.doc.contentsChanged.connect(lambda: helper.set_document(second))
            helper.document = first
            self.assertIs(helper.document, second)
            self.assertEqual(second.doc.begin().blockFormat().lineHeight(), 140)
            shiboken6.delete(second.doc)
            helper.refresh()
            helper.document = None

        def test_empty_link_scan_keeps_retained_document_current(self):
            engine = QQmlEngine()
            component = QQmlComponent(engine)
            component.setData(b"""
                import QtQuick
                import Umeko.Text 1.0
                TextEdit {
                    id: editor
                    text: "A paragraph without links"
                    onTextChanged: helper.refresh()
                    TextSpacing { id: helper; document: editor.textDocument; factor: 1.2 }
                    TextLinks { document: editor.textDocument; enabled: true }
                }
            """, QUrl())
            self.assertTrue(component.isReady(), component.errorString())
            editor = component.create()
            links = editor.findChild(TextLinks)
            doc = editor.property("textDocument").textDocument()
            revision = doc.revision()
            loop = QEventLoop()
            timeout = QTimer(loop)
            timeout.setSingleShot(True)
            timeout.timeout.connect(loop.quit)
            links.resolved.connect(loop.quit)
            timeout.start(5000)
            with patch.object(spacing, "apply_spacing", wraps=spacing.apply_spacing) as passes:
                loop.exec()
                self.assertTrue(timeout.isActive())
                links.active = False
                links.active = True
                self.assertFalse(links.pending)
                self.assertEqual(doc.revision(), revision)
                self.assertEqual(passes.call_count, 0)

        def test_formula_replacement_and_width(self):
            quick = QuickDocument("")
            helper = spacing.TextSpacing()
            helper.document = quick
            helper.width = 200
            doc = quick.doc
            image = QTextImageFormat()
            image.setName("image://umath/dexample")
            image.setWidth(400)
            image.setHeight(80)
            QTextCursor(doc).insertImage(image)

            def width():
                return doc.begin().begin().fragment().charFormat().toImageFormat().width()

            self.assertLess(width(), 200)
            helper.width = 520
            self.assertEqual(width(), 400)
            doc.setDocumentMargin(80)
            helper.refresh()
            self.assertLess(width(), 360)
            doc.setPlainText("inline ")
            image.setName("image://umath/iexample")
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.End)
            cursor.insertImage(image)
            self.assertEqual(spacing.formula_layout(doc.begin()), spacing.INLINE)
            helper.factor = 1.5
            block = doc.begin().blockFormat()
            self.assertEqual(block.lineHeightType(), QTextBlockFormat.LineDistanceHeight.value)
            self.assertGreater(block.lineHeight(), 0)

        def test_editor_bindings_wrap_selection_and_theme(self):
            engine = QQmlEngine()
            component = QQmlComponent(engine)
            component.setData(b"""
                import QtQuick
                import Umeko.Text 1.0
                TextEdit {
                    id: editor
                    width: 520
                    font.pixelSize: 14
                    readOnly: true
                    wrapMode: TextEdit.Wrap
                    textFormat: TextEdit.MarkdownText
                    onTextChanged: helper.refresh()
                    TextSpacing {
                        id: helper
                        document: editor.textDocument
                        factor: 1.25
                        styleInlineCode: true
                        lineColor: "red"
                        Component.onCompleted: refresh()
                    }
                }
            """, QUrl())
            self.assertTrue(component.isReady(), component.errorString())
            with patch.object(spacing, "apply_spacing", wraps=spacing.apply_spacing) as passes:
                editor = component.create()
                self.assertEqual(passes.call_count, 1)
                quick = editor.property("textDocument")
                self.assertIsInstance(quick, QQuickTextDocument)
                doc = quick.textDocument()
                helper = editor.findChild(spacing.TextSpacing)
                editor.setProperty("text", "## 标题\n\n`code` " + "混排 words " * 24)
                self.assertEqual(doc.begin().blockFormat().bottomMargin(), 5)
                editor.select(0, 2)
                wide = editor.height()
                passes.reset_mock()
                helper.refresh()
                editor.setWidth(190)
                app.processEvents()
                self.assertGreater(editor.height(), wide)
                self.assertEqual(passes.call_count, 0)
                narrow = editor.height()
                font = doc.defaultFont()
                font.setFamily("Consolas" if font.family() != "Consolas" else "Arial")
                editor.setProperty("font", font)
                self.assertEqual(passes.call_count, 1)
                self.assertEqual(doc.defaultFont().family(), font.family())
                font.setPixelSize(22)
                editor.setProperty("font", font)
                app.processEvents()
                self.assertGreater(editor.height(), narrow)
                self.assertEqual(editor.property("selectedText"), "标题")
                code = doc.begin().next().begin().fragment().charFormat()
                self.assertEqual(code.font().pixelSize(), 20)
                self.assertAlmostEqual(editor.height(), doc.size().height(), delta=1)
                editor.setProperty("text", "| Header |\n|---|\n| cell |")
                table = next(f for f in doc.rootFrame().childFrames() if isinstance(f, QTextTable))
                helper.dark = True
                helper.lineColor = QColor("blue")
                self.assertEqual(table.format().property(spacing.TABLE_THEME_PROP), "dark:#0000ff")
                self.assertEqual(table.format().borderBrush().color(), QColor("blue"))
                helper.lineColor = QColor(0, 0, 255, 95)
                self.assertEqual(table.format().borderBrush().color().alpha(), 95)
                replacement = QTextDocument(editor)
                replacement.setPlainText("replacement")
                quick.setTextDocument(replacement)
                self.assertEqual(replacement.begin().blockFormat().lineHeight(), 125)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Cases)
    return unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()


if __name__ == "__main__":
    if "--offscreen-child" in sys.argv:
        sys.exit(0 if offscreen_cases() else 1)
    unittest.main()
