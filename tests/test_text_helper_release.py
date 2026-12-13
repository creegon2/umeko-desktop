"""Text helpers keep their results until released, then hold no document.

Covers document = None, release() and Qt deleting the helper, and checks that
each helper gives the same results again for a new document afterwards.
"""
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OFFSCREEN_CHILD = '--offscreen-child' in sys.argv

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')
from PySide6.QtCore import QEventLoop, QObject, QTimer, SIGNAL
from PySide6.QtGui import QGuiApplication, QTextCursor, QTextDocument, QTextImageFormat
import shiboken6

from app import math_render, text_links
from app.math_render import FormulaSelection, URL_PREFIX
from app.syntax_highlight import SyntaxHighlighter
from app.text_links import TextLinks
from app.text_spacing import DiffLineBackdrop, InlineCodeBackdrop, TextSpacing

MARKDOWN = 'Use `inline` code here.\n\n> quoted\n\n| a | b |\n| --- | --- |\n| `x` | y |\n'
DIFF = '@@ -1,2 +1,2 @@\n-old line\n+new line\n context\n'
PYTHON = 'def answer(value):\n    return value + 42  # comment\n'


class QuickDocument(QObject):
    """Stands in for QQuickTextDocument: the helpers only call textDocument()."""

    def __init__(self, document, parent):
        super().__init__(parent)
        self.document = document

    def textDocument(self):
        return self.document


def wait_until(predicate, timeout=5.0):
    # Spin a real event loop: it releases the GIL, so worker threads that
    # scan links or tokenize code can finish while the test waits.
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError('condition not reached')
        loop = QEventLoop()
        QTimer.singleShot(10, loop.quit)
        loop.exec()


def settle(ms=60):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def documents(parent, text, markdown=False, width=420):
    document = QTextDocument(parent)
    if markdown:
        document.setMarkdown(text)
    else:
        document.setPlainText(text)
    document.setTextWidth(width)
    return document, QuickDocument(document, parent)


class TextHelperReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if OFFSCREEN_CHILD:
            cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        if OFFSCREEN_CHILD:
            self.parent = QObject()

    def tearDown(self):
        if OFFSCREEN_CHILD and shiboken6.isValid(self.parent):
            shiboken6.delete(self.parent)

    def run_in_child(self):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), '--offscreen-child', self._testMethodName],
            cwd=ROOT, env=dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software', PYTHONUTF8='1'),
            capture_output=True, text=True, encoding='utf-8', timeout=60,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('Traceback', result.stderr, result.stderr)

    def test_links_clear_and_resolve_again(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()
        document, quick = documents(self.parent, 'Read https://example.invalid/a today')
        links = TextLinks(self.parent)
        links.document = quick
        links.enabled = True
        wait_until(lambda: links.linkInfo('umeko-conversation:0').get('target') == 'https://example.invalid/a')
        links.document = None
        self.assertIsNone(links.document)
        self.assertEqual(links.linkInfo('umeko-conversation:0'), {})
        self.assertFalse(links._timer.isActive())
        links.document = None  # idempotent
        # The old document no longer triggers scans.
        document.setPlainText('https://example.invalid/old')
        settle()
        self.assertEqual(links.linkInfo('umeko-conversation:0'), {})
        second, second_quick = documents(self.parent, 'Then https://example.invalid/b')
        links.document = second_quick
        wait_until(lambda: links.linkInfo('umeko-conversation:0').get('target') == 'https://example.invalid/b')

    def test_links_release_ignores_a_scan_still_in_flight(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()
        document, quick = documents(self.parent, 'Read https://example.invalid/a today')
        links = TextLinks(self.parent)
        started, release_scan = threading.Event(), threading.Event()
        real = text_links.resolve_spans

        def blocked(*args):
            started.set()
            release_scan.wait(5)
            return real(*args)

        with patch.object(text_links, 'resolve_spans', side_effect=blocked):
            links.document = quick
            links.enabled = True
            wait_until(started.is_set)
            links.release()
            links.release()  # idempotent
            release_scan.set()
            wait_until(lambda: not links._reading)
        self.assertIsNone(links.document)
        self.assertEqual(links.linkInfo('umeko-conversation:0'), {})
        # The late result was not applied to the document.
        self.assertEqual(self.anchors(document), [])

    def test_spacing_applies_on_contents_change_until_cleared(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()
        document, quick = documents(self.parent, 'first\nsecond')
        spacing = TextSpacing(self.parent)
        spacing.factor = 1.5
        spacing.document = quick
        self.assertEqual(document.begin().blockFormat().lineHeight(), 150.0)
        # contentsChange arrives before layout; the inserted block is spaced too.
        QTextCursor(document).insertText('third\n')
        self.assertEqual([b.blockFormat().lineHeight() for b in self.blocks(document)], [150.0] * 3)
        spacing.document = None
        spacing.document = None  # idempotent
        document.setPlainText('plain again')
        self.assertEqual(document.begin().blockFormat().lineHeight(), 0.0)
        second, second_quick = documents(self.parent, 'new text')
        spacing.document = second_quick
        self.assertEqual(second.begin().blockFormat().lineHeight(), 150.0)
        spacing.release()
        spacing.release()
        self.assertIsNone(spacing.document)
        second.setPlainText('released')
        self.assertEqual(second.begin().blockFormat().lineHeight(), 0.0)

    def test_spacing_disconnects_under_a_qml_value_source(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtQuick import QQuickTextDocument  # noqa: F401  Register the wrapper.
        from app.syntax_highlight import register_text_types
        register_text_types()
        engine = QQmlApplicationEngine()
        # MessageBody's TextSpacing has "Binding on width"; PySide then fails
        # to disconnect it by bound method.
        engine.loadData(b'''import QtQuick
import Umeko.Text 1.0
Item { TextEdit { id: editor; textFormat: TextEdit.MarkdownText; text: "one"
    TextSpacing { objectName: "spacing"; document: editor.textDocument; factor: 1.5
        Binding on width { value: 0; restoreMode: Binding.RestoreNone } } } }''')
        try:
            spacing = engine.rootObjects()[0].findChild(TextSpacing, 'spacing')
            # Hold the QQuickTextDocument wrapper too: when its last reference
            # goes, PySide also invalidates the document wrapper taken from it.
            quick, document = spacing._quick, spacing._document
            signal = SIGNAL('contentsChange(int,int,int)')
            connected = document.receivers(signal)
            with warnings.catch_warnings():
                warnings.simplefilter('error')
                spacing.document = None
            self.assertEqual(document.receivers(signal), connected - 1)
            self.assertTrue(shiboken6.isValid(quick))
        finally:
            shiboken6.delete(engine)

    def test_inline_code_backdrop_results_survive_until_cleared(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()
        document, quick = documents(self.parent, MARKDOWN, markdown=True)
        backdrop = InlineCodeBackdrop(self.parent)
        backdrop.layoutWidth = 420
        backdrop.document = quick
        wait_until(lambda: backdrop.pillCount > 0)
        before = (backdrop.pillCount, backdrop.quoteCount, backdrop.items)
        self.assertGreater(before[1], 0)
        changes = []
        backdrop.changed.connect(lambda: changes.append(backdrop.hasCode))
        backdrop.document = None
        self.assertEqual((backdrop.pillCount, backdrop.quoteCount, backdrop.items, backdrop.hasCode), (0, 0, [], False))
        self.assertEqual(changes, [False])
        self.assertFalse(backdrop._timer.isActive())
        backdrop.document = None
        second, second_quick = documents(self.parent, MARKDOWN, markdown=True)
        backdrop.document = second_quick
        wait_until(lambda: backdrop.pillCount > 0)
        self.assertEqual((backdrop.pillCount, backdrop.quoteCount, backdrop.items), before)
        backdrop.release()
        backdrop.release()
        self.assertEqual((backdrop.document, backdrop.items), (None, []))
        second.setMarkdown('`changed`')
        settle()
        self.assertEqual(backdrop.items, [])

    def test_diff_backdrop_results_survive_until_cleared(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()
        document, quick = documents(self.parent, DIFF)
        backdrop = DiffLineBackdrop(self.parent)
        backdrop.active = True
        backdrop.document = quick
        wait_until(lambda: backdrop.hasBands)
        before = [(band['y'], band['h']) for band in backdrop.bands]
        self.assertEqual(len(before), 3)
        backdrop.document = None
        self.assertEqual((backdrop.bands, backdrop.hasBands), ([], False))
        self.assertFalse(backdrop._timer.isActive())
        second, second_quick = documents(self.parent, DIFF)
        backdrop.document = second_quick
        wait_until(lambda: backdrop.hasBands)
        self.assertEqual([(band['y'], band['h']) for band in backdrop.bands], before)
        backdrop.release()
        backdrop.release()
        second.setPlainText(DIFF + '+more\n')
        settle()
        self.assertEqual(backdrop.bands, [])

    def test_formula_selection_rects_survive_until_cleared(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()

        class Renderer:
            def selected_url(self, name, color):
                return 'image://umath/selected-' + color

        def formula_document():
            document, quick = documents(self.parent, 'x = ')
            cursor = QTextCursor(document)
            cursor.movePosition(QTextCursor.End)
            image = QTextImageFormat()
            image.setName(URL_PREFIX + 'Ix')
            image.setWidth(12)
            image.setHeight(10)
            cursor.insertImage(image)
            document.size()  # Lay out now; the selection reads line geometry.
            return document, quick

        with patch.object(math_render, 'shared', return_value=Renderer()):
            document, quick = formula_document()
            selection = FormulaSelection(self.parent)
            selection.document = quick
            selection.selectionEnd = document.characterCount() - 1
            wait_until(lambda: bool(selection.rects))
            before = selection.rects
            self.assertEqual([rect['w'] for rect in before], [12.0])
            changes = []
            selection.changed.connect(lambda: changes.append(len(selection.rects)))
            selection.document = None
            self.assertEqual((selection.rects, changes), ([], [0]))
            self.assertFalse(selection._timer.isActive())
            second, second_quick = formula_document()
            selection.document = second_quick
            wait_until(lambda: bool(selection.rects))
            self.assertEqual(selection.rects, before)
            selection.release()
            selection.release()
            self.assertEqual((selection.document, selection.rects), (None, []))

    def test_highlighter_colors_clear_and_return(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()
        document, quick = documents(self.parent, PYTHON)
        highlighter = SyntaxHighlighter(self.parent)
        highlighter.debounceMs = 0
        highlighter.language = 'python'
        highlighter.document = quick
        wait_until(lambda: highlighter.status == 'highlighted')
        colors = self.colors(document)
        self.assertTrue(colors)
        highlighter.document = None
        highlighter.document = None  # idempotent
        self.assertEqual((highlighter.status, highlighter.native.lines), ('plain', {}))
        self.assertFalse(highlighter.timer.isActive())
        self.assertEqual(self.colors(document), [])
        second, second_quick = documents(self.parent, PYTHON)
        highlighter.document = second_quick
        wait_until(lambda: highlighter.status == 'highlighted')
        self.assertEqual(self.colors(second), colors)

    def test_highlighter_release_ignores_late_tokens(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()
        from app import syntax_highlight
        document, quick = documents(self.parent, PYTHON + '# release\n')
        highlighter = SyntaxHighlighter(self.parent)
        highlighter.debounceMs = 0
        highlighter.language = 'python'
        started, finish = threading.Event(), threading.Event()
        real = syntax_highlight.tokenize

        def slow(text, language):
            started.set()
            finish.wait(5)
            return real(text, language)

        with patch.object(syntax_highlight, 'tokenize', side_effect=slow):
            highlighter.document = quick
            wait_until(started.is_set)
            highlighter.release()
            highlighter.release()
            finish.set()
            service = syntax_highlight.service()
            wait_until(lambda: not service.pending)
        self.assertIsNone(highlighter.document)
        self.assertNotEqual(highlighter.status, 'highlighted')
        self.assertEqual((highlighter.native.lines, self.colors(document)), ({}, []))

    def test_qt_deletion_drops_document_references(self):
        if not OFFSCREEN_CHILD:
            return self.run_in_child()
        owner = QObject()
        document, quick = documents(self.parent, PYTHON)
        helpers = [kind(owner) for kind in (TextSpacing, InlineCodeBackdrop, DiffLineBackdrop,
                                             TextLinks, FormulaSelection, SyntaxHighlighter)]
        for helper in helpers:
            helper.document = quick
        shiboken6.delete(owner)
        for helper in helpers:
            with self.subTest(helper=type(helper).__name__):
                self.assertFalse(shiboken6.isValid(helper))
                self.assertIsNone(helper._quick)
                self.assertIsNone(getattr(helper, '_doc', None) if isinstance(helper, SyntaxHighlighter)
                                  else helper._document)

    @staticmethod
    def blocks(document):
        block = document.begin()
        while block.isValid():
            yield block
            block = block.next()

    def anchors(self, document):
        found = []
        for block in self.blocks(document):
            iterator = block.begin()
            while not iterator.atEnd():
                if iterator.fragment().charFormat().isAnchor():
                    found.append(iterator.fragment().text())
                iterator += 1
        return found

    def colors(self, document):
        return [[(r.start, r.length, r.format.foreground().color().name()) for r in block.layout().formats()]
                for block in self.blocks(document) if block.layout().formats()]


if __name__ == '__main__':
    if OFFSCREEN_CHILD:
        unittest.main(argv=[sys.argv[0], 'TextHelperReleaseTests.' + sys.argv[2]])
    else:
        unittest.main()
