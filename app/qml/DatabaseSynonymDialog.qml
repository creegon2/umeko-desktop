import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

PidPopup {
    id: root
    objectName: "databaseSynonymDialog"
    closePolicy: saveStatus.busy ? Popup.NoAutoClose : (Popup.CloseOnEscape | Popup.CloseOnPressOutside)
    parent: Overlay.overlay
    anchors.centerIn: parent
    padding: 18
    width: Math.min(520, (parent?.width || 560) - 30)
    property var manager
    property string scope: "global"
    property string scopeId: "global"
    property var item: ({})
    property var sources: []
    readonly property bool teamMember: scope === "team" && backend?.team?.mode === "team" && !backend?.team?.isAdmin
    palette.base: Theme.bg
    palette.text: Theme.ink
    palette.button: Theme.surface
    palette.buttonText: Theme.ink
    palette.placeholderText: Theme.muted
    palette.highlight: Theme.accent
    palette.highlightedText: Theme.bg

    function defaultTable(source) {
        const first = source?.tables?.[0]
        return source?.table_name || source?.table || first?.name ||
               (typeof first === "string" ? first : source?.name) || ""
    }
    function openFor(value, targetScope, targetId) {
        item = value || ({})
        scope = targetScope || "global"
        scopeId = targetId || "global"
        sources = manager && typeof manager.sourcesFor === "function" ? (scope === "personal" ? manager.sourcesFor("team", "team") : manager.sourcesFor(scope, scopeId)) : []
        synonymField.text = item.synonym || ""
        canonicalField.text = item.canonical || item.column_name || ""
        sourceField.currentIndex = 1 + sources.findIndex(s => s.source_id === item.logical_source_id)
        if (!item.id && !item.logical_source_id && sources.length === 1) sourceField.currentIndex = 1
        if (!sourceField.currentIndex && sources.length && backend?.team?.mode === "team") sourceField.currentIndex = 1
        const selectedSource = sources[sourceField.currentIndex - 1]
        tableField.text = item.table_name || defaultTable(selectedSource)
        columnField.text = item.column_name || ""
        enabledField.checked = item.enabled !== false
        open()
    }
    function save() {
        if (!tableField.text.trim()) return
        const source = sources[sourceField.currentIndex - 1]
        const payload = {id: item.id || null,
                         logical_source_id: source?.source_id || null,
                         table_name: tableField.text.trim(), column_name: columnField.text.trim(),
                         synonym: synonymField.text.trim(), canonical: canonicalField.text.trim(), enabled: enabledField.checked}
        if (item.id) payload.revision = item.revision
        manager.saveSynonym(scope, scopeId, payload, saveStatus.begin())
    }
    function submitTeamProposal() {
        const source = sources[sourceField.currentIndex - 1]
        const payload = {id: item.id || null, logical_source_id: source?.source_id || null,
                         table_name: tableField.text.trim(), column_name: columnField.text.trim(),
                         synonym: synonymField.text.trim(), canonical: canonicalField.text.trim(),
                         enabled: enabledField.checked, scope, scope_id: scopeId}
        if (typeof backend?.team?.submitTeamProposal === "function") backend.team.submitTeamProposal("synonym", payload, saveStatus.begin())
    }

    contentItem: ColumnLayout {
        enabled: !saveStatus.busy
        spacing: 9
        Text { text: I18n.t(root.item.id ? "编辑同义词" : "新建同义词"); color: Theme.ink; font.pixelSize: Theme.font(15); font.weight: Font.DemiBold }
        Text { text: I18n.t("把用户常用说法映射到可见的数据字段"); color: Theme.muted; wrapMode: Text.Wrap; Layout.fillWidth: true }
        Text { text: I18n.t("常用说法"); color: Theme.muted }
        TextField { id: synonymField; objectName: "databaseSynonymText"; Layout.fillWidth: true; placeholderText: I18n.t("例如：销售额") }
        Text { text: I18n.t("标准名称"); color: Theme.muted }
        TextField { id: canonicalField; objectName: "databaseSynonymCanonical"; Layout.fillWidth: true; placeholderText: I18n.t("例如：amount") }
        Text { text: I18n.t("适用数据表"); color: Theme.muted }
        TextField { id: tableField; objectName: "databaseSynonymTable"; Layout.fillWidth: true; placeholderText: I18n.t("例如：orders") }
        Text { text: I18n.t("字段（可选）"); color: Theme.muted }
        TextField { id: columnField; objectName: "databaseSynonymColumn"; Layout.fillWidth: true; placeholderText: I18n.t("例如：total") }
        Picker { id: sourceField
            onActivated: {
                const source = root.sources[currentIndex - 1]
                if (source) tableField.text = root.defaultTable(source)
            }
            objectName: "databaseSynonymSource"; Layout.fillWidth: true; plainText: true; model: [I18n.t("所有可见数据表")].concat(root.sources.map(s => s.name || s.display_name || s.source_id)) }
        CheckBox { id: enabledField; text: I18n.t("启用这条同义词"); palette.windowText: Theme.ink }
        DatabaseSaveStatus { id: saveStatus; ownerPopup: root; objectName: "databaseSynonymSaveStatus" }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            ActionButton { text: I18n.t("取消"); onClicked: root.close() }
            ActionButton { objectName: "databaseSynonymPropose"; visible: root.teamMember; text: I18n.t("提交团队审核"); enabled: !!tableField.text.trim() && (backend?.team?.mode !== "team" || sourceField.currentIndex > 0 && !!tableField.text.trim()) && !!synonymField.text.trim() && !!canonicalField.text.trim(); onClicked: root.submitTeamProposal() }
            ActionButton { objectName: "databaseSynonymSave"; visible: !root.teamMember; primary: true; text: I18n.t("保存同义词"); enabled: !!tableField.text.trim() && (backend?.team?.mode !== "team" || sourceField.currentIndex > 0 && !!tableField.text.trim()) && !!synonymField.text.trim() && !!canonicalField.text.trim() && !root.manager?.engineVersionMismatch; onClicked: root.save() }
        }
    }
}
