import QtQuick
import QtQuick.Layouts

Text {
    id: status
    required property var ownerPopup
    property string token: ""
    property string error: ""
    readonly property bool busy: !!token
    Layout.fillWidth: true
    visible: busy || !!error
    textFormat: Text.PlainText
    wrapMode: Text.Wrap
    color: busy ? Theme.muted : Theme.danger
    text: busy ? I18n.t("正在保存…") : I18n.t(error)

    function begin() {
        error = ""
        token = Date.now().toString() + Math.random().toString()
        return token
    }
    function finish(id, ok, message) {
        if (!id || token !== id) return
        token = ""
        error = message || ""
        if (ok) ownerPopup.close()
    }
    Connections {
        target: status.ownerPopup.manager || null
        ignoreUnknownSignals: true
        function onKnowledgeSaveFinished(id, ok, message) { status.finish(id, ok, message) }
        function onExampleSaveFinished(id, ok) { status.finish(id, ok, "") }
    }
    Connections {
        target: backend?.team || null
        ignoreUnknownSignals: true
        function onProposalFinished(id, ok, message) { status.finish(id, ok, message) }
        function onWorkspaceInvalidated() { status.ownerPopup.close() }
        function onWorkspaceChanged() { status.ownerPopup.close() }
    }
    Connections {
        target: status.ownerPopup
        function onAboutToShow() { status.error = ""; status.token = "" }
    }
}
