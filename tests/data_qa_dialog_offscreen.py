"""Run in a separate offscreen process, without a desktop or profile."""
import os
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

app = QGuiApplication([])
qml = Path(__file__).resolve().parents[1] / 'app/qml'
for language in ('zh', 'en'):
    for method in ('confirm', 'input', 'editor', 'select'):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty('backend', {
            'language': language, 'fontScale': 1, 'themeStyle': {'base': 'light', 'colors': {}},
            'config': {'fontFamily': 'Arial'}, 'canGrantDangerousApproval': False,
            'pendingApproval': {'method': method, 'id': 'test', 'dataQaDownload': method == 'confirm'},
        })
        engine.loadData(b"""
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    width: 1000; height: 800; visible: true
    property real measured: dialog.height
    property string body: ""
    property string family: ""
    function inspect(item) {
        if (item.objectName === "approvalSectionText_0") {
            body = item.text
            family = item.font.family
        }
        for (const child of item.children) inspect(child)
    }
    function measure() { inspect(dialog.contentItem) }
    ApprovalDialog { id: dialog; parent: Overlay.overlay }
}
""", QUrl.fromLocalFile(str(qml / 'Acceptance.qml')))
        window = engine.rootObjects()[0]
        for _ in range(10):
            app.processEvents()
        window.measure()
        height = window.property('measured')
        print(language, method, height, window.property('body'), flush=True)
        if method == 'confirm':
            assert 200 <= height <= 240
            assert window.property('family') == 'Arial'
            assert window.property('body').startswith('The engine' if language == 'en' else '问数需要')
        else:
            assert height >= 400
        window.close()
        del window, engine
