import QtQuick
import QtQuick.Shapes

DropArea {
    id: zone
    required property string scope
    required property string scopeId
    property var manager: backend.database
    readonly property bool supportsDocuments: !!manager && manager.supportsDocuments === true && manager.engineVersionMismatch !== true
    readonly property bool supportsSqliteSnapshot: !!manager && manager.supportsSqliteSnapshot === true && manager.engineVersionMismatch !== true
    readonly property bool supportsTables: !!manager && manager.engineVersionMismatch !== true
    z: 2
    onEntered: drag => {
        drag.accepted = drag.hasUrls && drag.urls.length > 0 &&
            Array.from(drag.urls).every(url => /^file:/i.test(String(url)) && (
                supportsTables && /\.(xlsx|xls|csv)$/i.test(String(url)) ||
                supportsSqliteSnapshot && /\.(sqlite|sqlite3|db)$/i.test(String(url)) ||
                supportsDocuments && /\.(docx|md|txt|pdf)$/i.test(String(url))))
    }
    onDropped: drop => {
        drop.acceptProposedAction()
        for (const url of drop.urls) {
            const value = String(url)
            if (/\.(docx|md|txt|pdf)$/i.test(value) && supportsDocuments && typeof manager.addDocument === "function")
                manager.addDocument(value, scope, scopeId)
            else if (/\.(xlsx|xls|csv)$/i.test(value) && supportsTables && typeof manager.addSource === "function")
                manager.addSource(value, scope, scopeId)
            else if (/\.(sqlite|sqlite3|db)$/i.test(value) && supportsSqliteSnapshot && typeof manager.addSource === "function")
                manager.addSource(value, scope, scopeId)
        }
    }
    Shape {
        visible: zone.containsDrag
        anchors.fill: parent
        ShapePath {
            strokeWidth: 1
            strokeColor: Theme.accent
            fillColor: "transparent"
            strokeStyle: ShapePath.DashLine
            dashPattern: [4, 4]
            startX: 0.5; startY: 0.5
            PathRectangle { width: Math.max(0, zone.width - 1); height: Math.max(0, zone.height - 1); radius: 8 }
        }
    }
}
