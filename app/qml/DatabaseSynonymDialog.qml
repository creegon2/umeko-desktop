import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

PidPopup {
    id: root
    objectName: "databaseSynonymDialog"
    parent: Overlay.overlay
    anchors.centerIn: parent
    padding: 18
    width: Math.min(520, (parent?.width || 560) - 30)
    property var manager
    property string scope: "global"
    property string scopeId: "global"
    property var item: ({})
    property var sources: []
    palette.base: Theme.bg
    palette.text: Theme.ink
    palette.button: Theme.surface
    palette.buttonText: Theme.ink
    palette.placeholderText: Theme.muted
    palette.highlight: Theme.accent
    palette.highlightedText: Theme.bg

    function openFor(value, targetScope, targetId) {
        item = value || ({})
        scope = targetScope || "global"
        scopeId = targetId || "global"
        sources = manager && typeof manager.sourcesFor === "function" ? manager.sourcesFor(scope, scopeId) : []
        synonymField.text = item.synonym || ""
        canonicalField.text = item.canonical || item.column_name || ""
        sourceField.currentIndex = 1 + sources.findIndex(s => s.source_id === item.logical_source_id)
        if (!item.id && !item.logical_source_id && sources.length === 1) sourceField.currentIndex = 1
        const selectedSource = sources[sourceField.currentIndex - 1]
        tableField.text = item.table_name || selectedSource?.table_name || selectedSource?.table || selectedSource?.name || ""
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
        if (typeof manager.saveSynonym === "function") manager.saveSynonym(scope, scopeId, payload)
        else if (typeof manager.saveKnowledge === "function") manager.saveKnowledge(scope, scopeId, "synonym", payload)
        close()
    }

    contentItem: ColumnLayout {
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
                if (source) tableField.text = source.table_name || source.table || source.name || ""
            }
            objectName: "databaseSynonymSource"; Layout.fillWidth: true; plainText: true; model: [I18n.t("所有可见数据表")].concat(root.sources.map(s => s.name || s.display_name || s.source_id)) }
        CheckBox { id: enabledField; text: I18n.t("启用这条同义词"); palette.windowText: Theme.ink }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            ActionButton { text: I18n.t("取消"); onClicked: root.close() }
            ActionButton { objectName: "databaseSynonymSave"; primary: true; text: I18n.t("保存同义词"); enabled: !!synonymField.text.trim() && !!canonicalField.text.trim() && !!tableField.text.trim() && !root.manager?.engineVersionMismatch; onClicked: root.save() }
        }
    }
}
