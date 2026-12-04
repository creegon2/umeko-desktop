"""Exercise the CoWork editing surface with real local files and Qt input."""

import os
from pathlib import Path
import stat
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QObject, QPointF, QRectF, QMetaObject, Q_ARG, Qt
from PySide6.QtTest import QTest
import shiboken6

from app.document_editor import EDIT_LIMIT
from main import create_application


class EditSurfaceSmoke:
    def __init__(self, directory):
        self.directory = directory
        os.environ["UMEKO_DATA_DIR"] = str(directory / "profile")
        os.environ["PI_CODING_AGENT_DIR"] = str(directory / "agent")
        self.app, self.engine, self.backend = create_application()
        self.window = self.engine.rootObjects()[0]
        self.preview = self.backend.documentPreview
        self.editor = self.preview.editor
        self.pane = self.find("webPane")
        self.window.resize(1320, 860)
        self.window.show()
        self.warnings = []
        self.engine.warnings.connect(lambda errors: self.warnings.extend(str(error) for error in errors))

    def close(self):
        self.backend.close()
        shiboken6.delete(self.engine)

    def find(self, name, required=True):
        pending = [self.window.contentItem()]
        while pending:
            item = pending.pop()
            if item.objectName() == name:
                return item
            if item.objectName() not in ("webSurfaceLoader", "htmlPreviewBrowser"):
                pending.extend(item.childItems())
        item = self.window.findChild(QObject, name)
        assert item is not None or not required, name
        return item

    def wait(self, predicate, label):
        for _ in range(400):
            QTest.qWait(25)
            if predicate():
                return
        raise AssertionError(f"{label}: editor={self.editor.state}, warnings={self.warnings}")

    def click(self, name):
        item = self.find(name)
        assert item.isVisible() and item.isEnabled(), name
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier,
                         item.mapToScene(item.boundingRect().center()).toPoint())

    def open(self, path, kind):
        assert QMetaObject.invokeMethod(
            self.pane, "showDocument",
            Q_ARG("QVariant", {"path": str(path), "kind": kind}),
            Q_ARG("QVariant", ""), Q_ARG("QVariant", None),
        )
        self.wait(lambda: self.preview.state.get("path") == str(path)
                  and not self.preview.state.get("busy") and not self.pane.property("moving"),
                  f"opening {path.name}")

    def enter_edit(self):
        self.click("documentMode_edit")
        self.wait(lambda: self.editor.state["editing"] and not self.editor.state["busy"]
                  and self.find("documentEditInput", required=False) is not None, "entering edit")

    def select_view(self, mode):
        name = "documentMode_" + mode
        self.click(name)
        self.wait(lambda: not self.editor.state["editing"] and not self.preview.state.get("busy")
                  and self.preview.state.get("mode") == mode and self.find(name).property("selected"),
                  f"selecting {mode} from edit")

    def type_text(self, text):
        self.find("documentEditInput").forceActiveFocus()
        self.app.clipboard().setText(text)
        QTest.keyClick(self.window, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClick(self.window, Qt.Key_V, Qt.ControlModifier)
        self.wait(lambda: self.editor.state["dirty"] and self.editor.text() == text, "typing a draft")

    def save(self, error=""):
        self.click("saveDocumentEditButton")
        self.wait(lambda: not self.editor.state["busy"]
                  and (self.editor.state["error"] == error if error else self.editor.state["saved"]),
                  f"saving ({error or 'success'})")

    def open_menu(self):
        self.click("documentEditMoreButton")
        menu = self.find("documentEditMoreMenu")
        self.wait(lambda: menu.property("opened") and not menu.property("animating"), "opening menu")
        return menu

    def close_popup(self, popup):
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.wait(lambda: not popup.property("visible"), "closing popup")

    @staticmethod
    def rect(item):
        return item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))

    def assert_footer(self, state):
        QTest.qWait(100)
        self.window.grabWindow()
        footer = self.rect(self.find("documentEditFooter"))
        inner = footer.adjusted(17.5, -0.5, -17.5, 0.5)
        names = ["documentEditError", "documentEditStatus", "documentEditDirtyDot",
                 "documentEditSavedCheck", "openChangedDocumentButton",
                 "documentEditMoreButton", "saveDocumentEditButton"]
        controls = {name: self.rect(self.find(name)) for name in names if self.find(name).isVisible()}
        for name, rect in controls.items():
            assert not rect.isEmpty() and inner.contains(rect), (state, name, rect, inner)
            overlaps = [other for other, bounds in controls.items()
                        if name != other and rect.adjusted(0.5, 0.5, -0.5, -0.5).intersects(bounds)]
            assert not overlaps, (state, name, rect, {other: controls[other] for other in overlaps})
        if state in ("readonly", "conflict"):
            error = self.find("documentEditError")
            assert error.property("text") == self.editor.errorText(state, self.backend.language)
            assert self.rect(error).bottom() < controls["documentEditMoreButton"].top()
            assert ("openChangedDocumentButton" in controls) == (state == "conflict")
        if state == "saved":
            assert self.find("documentEditStatus").property("text") == (
                "Saved" if self.backend.language == "en" else "\u5df2\u4fdd\u5b58"
            )
            assert self.find("documentEditSavedCheck").isVisible()

    def check_menu(self, language):
        menu = self.open_menu()
        expected = (["Back to preview", "Discard changes…"] if language == "en"
                    else ["\u8fd4\u56de\u9884\u89c8", "\u653e\u5f03\u4fee\u6539…"])
        pending = [menu.property("contentItem")]
        actions = []
        while pending:
            item = pending.pop()
            if item.inherits("QQuickMenuItem") and item.isVisible():
                actions.append((self.rect(item).top(), item.property("text")))
            pending.extend(item.childItems())
        assert [label for _, label in sorted(actions)] == expected, actions

        button = self.find("documentEditMoreButton")

        def bounds():
            origin = button.mapToScene(QPointF(menu.property("x"), menu.property("y")))
            rect = QRectF(origin.x(), origin.y(), menu.property("width"), menu.property("height"))
            assert QRectF(0, 0, self.window.width(), self.window.height()).contains(rect), rect
            return rect

        first = bounds()
        self.close_popup(menu)
        self.open_menu()
        assert bounds() == first, (first, bounds())
        self.capture(f"edit-menu-{language}")
        self.click("discardDocumentEditButton")
        popup = self.find("confirmDiscardDocumentEdit")
        self.wait(lambda: popup.property("opened"), "opening discard confirmation")
        self.close_popup(popup)
        assert self.editor.state["dirty"]

    def capture(self, name):
        output = ROOT / "artifacts" / "screenshots"
        output.mkdir(parents=True, exist_ok=True)
        assert self.window.grabWindow().save(str(output / f"document-{name}.png"))

    def check_markup(self):
        markdown = self.directory / "notes.md"
        markdown.write_text("# Scan result\n\nA sample line.\n", encoding="utf-8")
        self.open(markdown, "markdown")
        assert self.find("documentMode_rendered").property("selected")
        self.enter_edit()
        self.select_view("source")
        self.enter_edit()
        self.select_view("rendered")

        explicit = self.directory / "markup.txt"
        explicit.write_text("# Explicit Markdown\n", encoding="utf-8")
        self.open(explicit, "markdown")
        assert self.find("documentMode_source").isVisible()
        self.enter_edit()
        self.select_view("source")
        assert self.preview.state["fileType"] == "markdown"

        unreadable = self.directory / "binary.md"
        unreadable.write_bytes(b"\0\x01\x02")
        for path in (self.directory / "missing.md", unreadable):
            self.open(path, "markdown")
            assert self.preview.state["error"]
            for mode in ("source", "rendered"):
                tab = self.find("documentMode_" + mode, required=False)
                assert tab is None or not tab.isVisible()

    def check_text(self, language):
        self.backend.setLanguage(language)
        text = self.directory / f"notes-{language}.txt"
        text.write_text("First line\n", encoding="utf-8")
        self.open(text, "text")
        assert self.find("documentMode_preview").property("text") == (
            "Preview" if language == "en" else "\u9884\u89c8"
        )
        assert self.find("documentMode_preview").property("selected")
        edit_label = "Edit" if language == "en" else "\u7f16\u8f91"
        assert self.find("documentMode_edit").property("text") == edit_label
        self.enter_edit()
        QTest.qWait(100)
        self.assert_footer("clean")
        self.type_text("Edited text\n")
        self.assert_footer("dirty")
        self.capture(f"edit-dirty-{language}")
        self.check_menu(language)
        self.save()
        assert text.read_text(encoding="utf-8") == "Edited text\n"
        self.assert_footer("saved")
        self.type_text("Unsaved draft\n")
        text.chmod(stat.S_IREAD)
        try:
            self.save("readonly")
            self.assert_footer("readonly")
            self.capture(f"edit-readonly-{language}")
        finally:
            text.chmod(stat.S_IREAD | stat.S_IWRITE)
        text.write_text("External file edit\n", encoding="utf-8")
        self.save("conflict")
        assert text.read_text(encoding="utf-8") == "External file edit\n"
        self.assert_footer("conflict")
        self.capture(f"edit-conflict-{language}")
        self.open_menu()
        self.click("discardDocumentEditButton")
        self.wait(lambda: self.find("confirmDiscardDocumentEdit").property("opened"), "confirming discard")
        self.click("confirmDiscardDocumentEditButton")
        self.wait(lambda: not self.editor.state["editing"] and not self.editor.state["dirty"],
                  "discarding draft")

        self.wait(lambda: not self.preview.state.get("busy"), "reloading file after discard")
        self.enter_edit()
        oversized = ("A" * 255 + "\n") * (EDIT_LIMIT // 256 + 1)
        self.type_text(oversized)
        self.save("size")
        self.open_menu()
        self.click("cancelDocumentEditButton")
        self.wait(lambda: not self.editor.state["editing"] and not self.preview.state.get("busy"),
                  "leaving edit with a failed draft")
        tab = self.find("documentMode_edit")
        assert tab.isEnabled() and tab.property("text") == edit_label + " ●"
        self.enter_edit()
        assert self.find("documentEditInput").property("text") == oversized

    def run(self):
        assert self.backend.saveDesktopSettings('{"coworkEnabled":true}')
        assert not self.backend.cowork.saveInstance("", "ocr", "OCR", str(self.directory))
        assert self.backend.cowork.active
        self.backend.setTheme("white")
        self.backend.setLanguage("zh")
        self.check_markup()
        self.window.setProperty("webPreferredWidth", 320)
        self.backend.setFontScale(2.0)
        self.wait(lambda: abs(self.pane.width() - 320) < 0.5 and not self.pane.property("moving"),
                  "settling at 320 px")
        for language in ("zh", "en"):
            self.check_text(language)
        assert not [warning for warning in self.warnings
                    if "DocumentEditSurface.qml" in warning or "WebPane.qml" in warning], self.warnings


with tempfile.TemporaryDirectory(prefix="umeko-edit-surface-ui-") as temporary:
    smoke = EditSurfaceSmoke(Path(temporary))
    try:
        smoke.run()
    finally:
        smoke.close()
    print("DOCUMENT_EDIT_SURFACE_UI_OK")
