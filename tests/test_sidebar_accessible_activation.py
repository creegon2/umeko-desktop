"""Verify the sidebar delegate's accessible action in an isolated Qt process."""
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest


def press_sidebar_row():
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QAccessible, QAccessibleActionInterface, QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtQuick import QQuickItem

    source = Path(__file__).resolve().parents[1] / "app" / "qml" / "Main.qml"
    delegate = source.read_text(encoding="utf-8").split("id: sidebarItem", 1)[1].split("newProjectSession_", 1)[0]
    accessibility = "\n".join(re.findall(
        r"(?m)^\s*(Accessible\.(?:role|name|onPressAction):[^\n]*)", delegate,
    ))
    app = QGuiApplication([])
    QAccessible.setActive(True)
    engine = QQmlEngine()
    component = QQmlComponent(engine)
    component.setData(("""
import QtQuick
Item {
    id: window
    property string selectedSession: "current"
    function selectSidebar(row) { selectedSession = row.id }
    Item {
        objectName: "sessionRow"
        width: 200; height: 40
        property var modelData: ({ id: "target", kind: "session", title: "Target" })
        Item { id: sidebarStatus; visible: false; property string text: "" }
        MouseArea { id: rowMouse; anchors.fill: parent; enabled: modelData.kind !== "label" }
        """ + accessibility + """
    }
}
""").encode("utf-8"), QUrl())
    root = component.create()
    if root is None:
        raise RuntimeError([error.toString() for error in component.errors()])
    row = root.findChild(QQuickItem, "sessionRow")
    action = QAccessible.queryAccessibleInterface(row).actionInterface()
    press = QAccessibleActionInterface.pressAction()
    if press not in action.actionNames():
        raise RuntimeError("Sidebar does not expose a press action")
    action.doAction(press)
    app.processEvents()
    return root.property("selectedSession")


class SidebarAccessibleActivationTests(unittest.TestCase):
    def test_accessible_press_selects_the_requested_session(self):
        run = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--probe"],
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), "target")


if __name__ == "__main__":
    if "--probe" in sys.argv:
        print(press_sidebar_row())
    else:
        unittest.main()
