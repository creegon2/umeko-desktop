import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

PidPopup {
    id: root
    objectName: "databaseExampleDialog"
    parent: Overlay.overlay
    anchors.centerIn: parent
    padding: 18
    width: Math.min(600, (parent?.width || 640) - 28)
    height: Math.min((parent?.height || 720) - 30, form.implicitHeight + padding * 2)
    property var manager
    property string scope: "global"
    property string scopeId: "global"
    property var item: ({})
    property var sources: []
    property string saveToken: ""
    readonly property var tables: tablesField.text.split(",").map(s => s.trim()).filter(Boolean)
    Connections {
        target: root.manager
        ignoreUnknownSignals: true
        function onExampleSaveFinished(token, ok) {
            if (!token || token !== root.saveToken) return
            root.saveToken = ""
            if (ok) root.close()
        }
    }
    palette.base: Theme.bg
    palette.text: Theme.ink
    palette.button: Theme.surface
    palette.buttonText: Theme.ink
    palette.placeholderText: Theme.muted
    palette.highlight: Theme.accent
    palette.highlightedText: Theme.bg

    function openFor(value, targetScope, targetId) {
        saveToken = ""
        item = value || ({})
        scope = targetScope || "global"
        scopeId = targetId || "global"
        sources = manager.sourcesFor(scope, scopeId)
        sourceField.currentIndex = 1 + sources.findIndex(s => s.source_id === item.logical_source_id)
        questionField.text = item.question || ""
        sqlField.text = item.sql || ""
        tablesField.text = (item.referenced_tables || []).join(", ")
        notesField.text = item.notes || ""
        open()
    }
    function save() {
        if (!tables.length || saveToken || !questionField.text.trim() || !sqlField.text.trim()) return
        const payload = {id: item.id || null,
                         question: questionField.text.trim(), sql: sqlField.text.trim(),
                         referenced_tables: tables,
                         notes: notesField.text.trim(), verified_by_user: true,
                         origin_run_id: item.origin_run_id || null, origin_frame_id: item.origin_frame_id || null,
                         enabled: item.enabled !== false,
                         logical_source_id: sources[sourceField.currentIndex - 1]?.source_id || null}
        if (item.id) payload.revision = item.revision
        saveToken = Date.now().toString() + Math.random().toString()
        manager.saveExample(scope, scopeId, payload, saveToken)
    }

    contentItem: Flickable {
        id: scroll
        clip: true
        contentWidth: width
        contentHeight: form.implicitHeight
        ScrollBar.vertical: ScrollBar {}
        ColumnLayout {
            id: form
            width: scroll.width - 8
            spacing: 9
            Text { text: I18n.t(root.item.id ? "编辑问答范例" : "存为标准范例"); color: Theme.ink; font.pixelSize: Theme.font(15); font.weight: Font.DemiBold }
            Text { Layout.fillWidth: true; text: I18n.t("保存前请检查问题、SQL 和引用的数据表。保存后只作为候选范例参与检索。"); color: Theme.muted; wrapMode: Text.Wrap }
            Text { text: I18n.t("问题"); color: Theme.muted }
            TextField { id: questionField; objectName: "databaseExampleQuestion"; Layout.fillWidth: true; placeholderText: I18n.t("例如：去年各地区销售额是多少？") }
            Text { text: I18n.t("SQL"); color: Theme.muted }
            ScrollView { Layout.fillWidth: true; Layout.preferredHeight: Theme.control(110); TextArea { id: sqlField; objectName: "databaseExampleSql"; wrapMode: TextEdit.Wrap; placeholderText: I18n.t("粘贴经过检查的查询 SQL") } }
            Picker {
                id: sourceField
                objectName: "databaseExampleSource"
                Layout.fillWidth: true
                plainText: true
                model: [I18n.t("所有可见数据表")].concat(root.sources.map(s => s.name || s.display_name || s.source_id))
            }
            Text { text: I18n.t("引用的数据表"); color: Theme.muted }
            TextField { id: tablesField; objectName: "databaseExampleTables"; Layout.fillWidth: true; placeholderText: I18n.t("多个表名请用逗号分隔") }
            Text { text: I18n.t("备注（可选）"); color: Theme.muted }
            TextField { id: notesField; objectName: "databaseExampleNotes"; Layout.fillWidth: true }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { text: I18n.t("取消"); onClicked: root.close() }
                ActionButton { objectName: "databaseExampleSave"; primary: true; text: I18n.t("保存范例"); enabled: !!questionField.text.trim() && !!sqlField.text.trim() && root.tables.length > 0 && !root.saveToken && !root.manager?.engineVersionMismatch; onClicked: root.save() }
            }
        }
    }
}
