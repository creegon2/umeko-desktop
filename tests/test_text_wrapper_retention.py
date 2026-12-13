"""Destroyed QML text helpers must not keep document and frame wrappers alive.

PySide keeps the Python wrapper of a qmlRegisterType object after QML deletes
it (PYSIDE-1407). The wrapper itself is PySide's to release; these tests make
sure it no longer keeps its QTextDocument and every enumerated QTextFrame
alive. Each case loads product QML in a fresh offscreen process.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CYCLES, WARMUP = 60, 10
TRACKED = ("QTextDocument", "QTextFrame", "QQuickTextDocument", "TextSpacing", "InlineCodeBackdrop",
           "DiffLineBackdrop", "TextLinks", "FormulaSelection", "SyntaxHighlighter")

MARKDOWN = """Intro with `inline code` and https://example.invalid/page link.

| Name | Value |
| --- | --- |
| alpha | `one` |
| beta | two |

> quoted line

```diff
@@ -1,2 +1,2 @@
-old line
+new line
```

```python
def answer():
    return 42
```
"""

# Each case loads the product component through a Loader; the git viewer page
# needs a plugin SDK, so its highlighter line is copied from the product file.
CASES = {
    "SelectableText": """Umeko.SelectableText {
        width: 480; conversationLinks: true; textFormat: TextEdit.MarkdownText
        text: "See https://example.invalid/a and https://example.invalid/b"
    }""",
    "MessageBody": "Umeko.MessageBody { width: 640; messageIndex: 0; text: fixture.markdown }",
    "ThinkingHistory": """Umeko.ThinkingHistory {
        width: 640; expansionState: ({expanded: true}); text: "Thinking about https://example.invalid/x"
    }""",
    "UserMessageBody": "Umeko.UserMessageBody { width: 640; messageIndex: 0; text: 'Please read https://example.invalid/u' }",
    "DocumentSurface": """Umeko.DocumentSurface {
        width: 640; height: 400
        preview: QtObject {
            property var state: ({kind: "code", fileType: "python", mode: "source", highlight: true,
                                 language: "python", text: "def answer():\\n    return 42\\n"})
        }
    }""",
    "PagedDocument": """Umeko.PagedDocument {
        width: 640; height: 400
        preview: QtObject {
            signal changed()
            property var blocks: pagedBlocks
            function anchorIndex(name) { return -1 }
            function copySelection(value) {}
        }
    }""",
    "GitViewerDiff": """Item {
        id: root; width: 640; height: 400
        property string diff: "@@ -1 +1 @@\\n-old\\n+new\\n"
        property var c: ({dark: false})
        ScrollView {
            id: diffScroll; anchors.fill: parent
            TextArea { id: diffText; width: diffScroll.availableWidth; text: root.diff; readOnly: true; textFormat: TextEdit.PlainText
                GIT_VIEWER_HIGHLIGHTER
            }
        }
    }""",
}


def git_viewer_highlighter():
    for line in (ROOT / "umeko-plugins/git-viewer/qml/Main.qml").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SyntaxHighlighter {"):
            return line.strip()
    raise AssertionError("git viewer highlighter line not found")


def measure(case, cycles=CYCLES, warmup=WARMUP):
    """Create and destroy one component repeatedly; return wrapper counts."""
    import gc
    os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                      QT_QUICK_CONTROLS_STYLE="Basic")
    from PySide6.QtCore import QCoreApplication, QEvent, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine, QQmlPropertyMap
    from PySide6.QtQuick import QQuickTextDocument  # noqa: F401  Register the wrapper, as the app does.
    from PySide6.QtTest import QTest
    import shiboken6
    from app.document_blocks import DocumentBlocks
    from app.syntax_highlight import register_text_types

    app = QGuiApplication.instance() or QGuiApplication([])
    assert app.platformName() == "offscreen", app.platformName()
    register_text_types()
    backend = QQmlPropertyMap()
    for key, value in {"language": "en", "busy": False, "fontScale": 1.0, "lineSpacing": "standard",
                       "themeStyle": {"base": "light", "colors": {}}, "config": {"theme": "light"},
                       "webviewAvailable": False, "selectionAttachmentBusy": False}.items():
        backend.insert(key, value)
    fixture = QQmlPropertyMap()
    fixture.insert("markdown", MARKDOWN)
    blocks = DocumentBlocks()
    blocks.load([{"kind": "code", "language": "python", "text": "def answer():\n    return 42\n"},
                 {"kind": "p", "text": "", "html": "<p>Table</p><table><tr><td>a</td><td>b</td></tr></table>"}], [])
    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda errors: warnings.extend(error.toString() for error in errors))
    context = engine.rootContext()
    context.setContextProperty("backend", backend)
    context.setContextProperty("fixture", fixture)
    context.setContextProperty("pagedBlocks", blocks)
    body = CASES[case].replace("GIT_VIEWER_HIGHLIGHTER", git_viewer_highlighter())
    source = """import QtQuick
import QtQuick.Controls
import Umeko.Text 1.0
import "QML_DIRECTORY" as Umeko
Item {
    id: host
    width: 700; height: 500
    property bool showing: false
    property int created: 0
    property int destroyed: 0
    Loader {
        active: host.showing
        sourceComponent: Item {
            width: 700; height: 500
            Component.onCompleted: host.created++
            Component.onDestruction: host.destroyed++
            BODY
        }
    }
}""".replace("QML_DIRECTORY", QUrl.fromLocalFile(str(ROOT / "app/qml")).toString()).replace("BODY", body)
    engine.loadData(source.encode("utf-8"), QUrl.fromLocalFile(str(ROOT / "tests/wrapper-retention.qml")))
    if not engine.rootObjects():
        raise RuntimeError("\n".join(warnings))
    host = engine.rootObjects()[0]

    def drain():
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()

    def counts():
        engine.collectGarbage()
        drain()
        gc.collect()
        values = {name: 0 for name in TRACKED}
        for obj in gc.get_objects():
            for kind in type(obj).__mro__:
                if kind.__name__ in values:
                    values[kind.__name__] += 1
                    break
        return values

    def cycle():
        host.setProperty("showing", True)
        drain()
        # Backdrop timers, link scans and table styling read the document here.
        QTest.qWait(40)
        host.setProperty("showing", False)
        drain()

    for _ in range(warmup):
        cycle()
    before = counts()
    for _ in range(cycles):
        cycle()
    after = counts()
    result = {"case": case, "cycles": cycles, "created": host.property("created"),
              "destroyed": host.property("destroyed"), "before": before, "after": after,
              "warnings": warnings}
    # The engine owns the root item; delete it before the application.
    shiboken6.delete(engine)
    measure.application = app
    return result


def run_child(case, cycles=CYCLES):
    with tempfile.TemporaryDirectory(prefix="text-wrapper-retention-") as temporary:
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                   QT_QUICK_CONTROLS_STYLE="Basic", TMP=temporary, TEMP=temporary,
                   UMEKO_DATA_DIR=str(Path(temporary) / "profile"),
                   PI_CODING_AGENT_DIR=str(Path(temporary) / "agent"), PYTHONUTF8="1")
        child = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--measure", case, str(cycles)],
                               cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
                               timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if child.returncode != 0 or "Traceback" in child.stderr:
        raise AssertionError(child.stdout + child.stderr)
    return json.loads(child.stdout.strip().splitlines()[-1])


class TextWrapperRetentionTests(unittest.TestCase):
    def check(self, case):
        result = run_child(case)
        total = WARMUP + CYCLES
        self.assertEqual((result["created"], result["destroyed"]), (total, total), result)
        self.assertEqual(result["warnings"], [], result)
        for name in ("QTextDocument", "QTextFrame", "QQuickTextDocument"):
            with self.subTest(case=case, wrapper=name):
                self.assertLessEqual(result["after"][name], result["before"][name], result)

    def test_selectable_text(self): self.check("SelectableText")
    def test_message_body(self): self.check("MessageBody")
    def test_thinking_history(self): self.check("ThinkingHistory")
    def test_user_message_body(self): self.check("UserMessageBody")
    def test_document_surface(self): self.check("DocumentSurface")
    def test_paged_document(self): self.check("PagedDocument")
    def test_git_viewer_diff(self): self.check("GitViewerDiff")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--measure":
        print(json.dumps(measure(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else CYCLES)), flush=True)
    else:
        unittest.main()
