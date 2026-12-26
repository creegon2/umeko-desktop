import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

/* A bounded, string-preserving preview for one result frame.  The manager owns
   transport and emits framePreviewReady, so a stalled request never blocks the
   QML thread or the daemon worker. */
ColumnLayout {
    id: root
    required property var manager
    property string runId: ""
    property string frameId: ""
    property var frame: ({})
    property string fallbackCsv: ""
    property var preview: null
    property bool loading: false
    property string errorText: ""
    readonly property int cellWidth: 150
    signal openCsv(string path)
    signal exportRequested(string runId, string frameId)
    spacing: 5
    objectName: "databaseFramePreview"

    function load() {
        preview = null
        errorText = ""
        if ((!frameId && !fallbackCsv) || !runId || !manager || typeof manager.loadFramePreview !== "function")
            return
        loading = true
        manager.loadFramePreview(runId, frameId, 0, 50)
    }

    onRunIdChanged: Qt.callLater(root.load)
    onFrameIdChanged: Qt.callLater(root.load)
    onFallbackCsvChanged: Qt.callLater(root.load)
    Component.onCompleted: Qt.callLater(root.load)

    Connections {
        target: root.manager || null
        ignoreUnknownSignals: true
        function onFramePreviewReady(runId, frameId, previewMap) {
            if (String(runId || "") !== root.runId || String(frameId || "") !== root.frameId)
                return
            root.loading = false
            root.errorText = String(previewMap?.error || "")
            root.preview = previewMap?.error ? null : (previewMap || {})
        }
    }

    RowLayout {
        Layout.fillWidth: true
        visible: root.loading || !!root.errorText || !!root.preview
        Text {
            visible: root.loading
            text: I18n.t("正在加载结果预览…")
            color: Theme.muted
            font.pixelSize: Theme.font(11)
        }
        Text {
            visible: !!root.errorText
            text: root.errorText
            textFormat: Text.PlainText
            color: Theme.danger
            font.pixelSize: Theme.font(11)
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
        Item { Layout.fillWidth: true }
    }

    Flickable {
        id: tableScroller
        objectName: "databaseFramePreviewScroller"
        visible: !!root.preview && !root.errorText
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(220, Math.max(54, table.implicitHeight + 2))
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        contentWidth: Math.max(width, table.width)
        contentHeight: table.implicitHeight
        ScrollBar.vertical: ScrollBar {}
        ScrollBar.horizontal: ScrollBar {}

        Column {
            id: table
            spacing: 0
            width: Math.max(tableScroller.width, table.columnCount * root.cellWidth)
            property int columnCount: (root.preview?.columns || []).length
            Row {
                height: Theme.control(29)
                spacing: 0
                Repeater {
                    model: root.preview?.columns || []
                    delegate: Rectangle {
                        required property var modelData
                        width: root.cellWidth
                        height: parent.height
                        color: Theme.accentBg
                        border.color: Theme.line
                        Text {
                            anchors.fill: parent
                            anchors.leftMargin: 7
                            anchors.rightMargin: 7
                            verticalAlignment: Text.AlignVCenter
                            text: String(modelData)
                            color: Theme.ink
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.font(10)
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                        }
                    }
                }
            }
            Repeater {
                model: root.preview?.rows || []
                delegate: Row {
                    required property var modelData
                    required property int index
                    readonly property int rowIndex: index
                    property var values: modelData
                    height: Theme.control(28)
                    spacing: 0
                    Repeater {
                        model: table.columnCount
                        delegate: Rectangle {
                            required property int index
                            property var values: parent.values
                            width: root.cellWidth
                            height: parent.height
                            color: (parent.rowIndex % 2) ? Theme.bg : Theme.surface
                            border.color: Theme.line
                            Text {
                                anchors.fill: parent
                                anchors.leftMargin: 7
                                anchors.rightMargin: 7
                                verticalAlignment: Text.AlignVCenter
                                text: String(parent.values[index] === undefined || parent.values[index] === null ? "" : parent.values[index])
                                color: Theme.ink
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.font(10)
                                elide: Text.ElideRight
                                textFormat: Text.PlainText
                            }
                        }
                    }
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        visible: !!root.preview && !root.errorText
        spacing: 8
        Text {
            Layout.fillWidth: true
            text: I18n.t("显示前 %1 行，共 %2 行").arg(root.preview?.preview_row_count ?? (root.preview?.rows || []).length).arg(root.preview?.row_count ?? root.preview?.total_available_rows ?? (root.preview?.rows || []).length)
            color: Theme.muted
            font.pixelSize: Theme.font(10)
            elide: Text.ElideRight
        }
        ActionButton {
            objectName: "databaseFramePreviewExport"
            text: I18n.t("导出完整 CSV")
            quiet: true
            visible: !!root.frameId && root.manager.supportsFramePreview
            onClicked: root.exportRequested(root.runId, root.frameId)
        }
        ActionButton {
            objectName: "databaseFramePreviewOpen"
            text: I18n.t("在预览中打开")
            quiet: true
            visible: !!root.fallbackCsv
            onClicked: root.openCsv(root.fallbackCsv)
        }
    }
}
