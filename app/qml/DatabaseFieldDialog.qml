import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Only prepare column choices for the spreadsheet explicitly opened in the sidebar.
PidPopup {
    id: dialog
    closePolicy: saveStatus.busy ? Popup.NoAutoClose : (Popup.CloseOnEscape | Popup.CloseOnPressOutside)
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(480, (parent?.width || 520) - 32)
    padding: 20
    required property var manager
    required property string scope
    required property string scopeId
    required property bool writable
    property string sourceId
    property var fields: []
    readonly property var field: fields[selector.currentIndex]
    property string descriptionId
    readonly property bool teamMember: scope === "team" && backend?.team?.mode === "team" && !backend?.team?.isAdmin

    function selectField() {
        if (!field) return
        const rows = manager.descriptionsFor(scope, scopeId, sourceId)
        const row = rows.find(r => r.table_name === field.table && (r.column_name || "") === field.column)
        descriptionId = row?.id || ""
        input.text = row?.content || ""
    }
    function openFor(source) {
        sourceId = source.source_id
        const options = []
        for (const table of source.tables || []) {
            const name = typeof table === "string" ? table : String(table.name || "").replace(/^main\./, "")
            if (name) options.push({table: name, column: ""})
            for (const column of table.columns || []) {
                if (name && column.name) options.push({table: name, column: column.name})
            }
        }
        if (!options.length) return
        fields = options
        selector.currentIndex = 0
        selectField()
        open()
    }
    onClosed: fields = []
    contentItem: ColumnLayout {
        enabled: !saveStatus.busy
        spacing: 12
        Text {
            text: I18n.t("编辑字段说明")
            font.family: Theme.fontFamily
            font.pixelSize: Theme.font(15)
            font.weight: Font.DemiBold
            color: Theme.ink
        }
        Picker {
            id: selector
            objectName: "databaseFieldSelector"
            Layout.fillWidth: true
            plainText: true
            model: dialog.fields.map(row => row.table + "  ·  " + (row.column || I18n.t("整张表（表级说明）")))
            onActivated: dialog.selectField()
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.control(100)
            TextArea {
                id: input
                objectName: "databaseDescriptionInput"
                padding: 10
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(12)
                wrapMode: TextEdit.Wrap
                color: Theme.ink
                placeholderTextColor: Theme.muted
                placeholderText: I18n.t("填写该字段的业务含义或统计口径…")
                background: Rectangle {
                    radius: 8
                    color: Theme.surface
                    border.color: input.activeFocus ? Theme.accent : Theme.line
                }
            }
        }
        DatabaseSaveStatus { id: saveStatus; ownerPopup: dialog; objectName: "databaseFieldSaveStatus" }
        RowLayout {
            ActionButton {
                objectName: "databaseDescriptionClear"
                visible: !!dialog.descriptionId
                enabled: dialog.writable
                destructive: true
                quiet: true
                text: I18n.t("清空说明")
                onClicked: {
                    dialog.manager.saveMaterial(dialog.scope, dialog.scopeId, "description", dialog.descriptionId, {}, saveStatus.begin())
                }
            }
            Item { Layout.fillWidth: true }
            ActionButton { text: I18n.t("取消"); onClicked: dialog.close() }
            ActionButton {
                objectName: "databaseDescriptionPropose"
                visible: dialog.teamMember
                text: I18n.t("提交团队审核")
                enabled: !!dialog.field && !!input.text.trim()
                onClicked: {
                    if (typeof backend?.team?.submitTeamProposal === "function") backend.team.submitTeamProposal("description", {
                        logical_source_id: dialog.sourceId, table_name: dialog.field.table,
                        column_name: dialog.field.column, content: input.text.trim(), scope: dialog.scope, scope_id: dialog.scopeId
                    }, saveStatus.begin())
                }
            }
            ActionButton {
                objectName: "databaseDescriptionSave"
                primary: true
                visible: !dialog.teamMember
                text: I18n.t("保存说明")
                enabled: dialog.writable && !!dialog.field && !!input.text.trim()
                onClicked: {
                    const payload = {
                        logical_source_id: dialog.sourceId, table_name: dialog.field.table,
                        column_name: dialog.field.column, content: input.text.trim()
                    }
                    if (backend?.team?.mode === "team") payload.id = dialog.descriptionId
                    dialog.manager.saveMaterial(dialog.scope, dialog.scopeId, "description", payload.id || "", payload, saveStatus.begin())
                }
            }
        }
    }
}
