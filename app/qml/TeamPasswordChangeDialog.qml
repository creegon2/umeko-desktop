import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: root
    objectName: "teamPasswordChangeDialog"
    modal: true
    title: I18n.t("修改团队密码")
    background: Rectangle { color: Theme.surface; radius: 10; border.color: Theme.line }
    palette.base: Theme.bg
    palette.text: Theme.ink
    palette.button: Theme.surface
    palette.buttonText: Theme.ink
    palette.placeholderText: Theme.muted
    palette.window: Theme.surface
    palette.windowText: Theme.ink
    footer: ActionButton { text: I18n.t("取消"); quiet: true; onClicked: root.reject() }
    width: Math.min(430, parent ? parent.width - 32 : 430)
    function openForChange() { oldField.text = ""; newField.text = ""; confirmField.text = ""; errorLabel.text = ""; open(); Qt.callLater(() => oldField.forceActiveFocus()) }
    anchors.centerIn: parent
    onClosed: { oldField.clear(); newField.clear(); confirmField.clear() }
    Connections {
        target: backend.team
        function onLoginFinished(ok) {
            if (!root.visible) return
            if (ok && !backend.team.mustChangePassword) root.close()
            else errorLabel.text = I18n.t(backend.team.lastError || "修改密码失败")
        }
    }
    contentItem: ColumnLayout {
        spacing: 10
        Label { text: I18n.t("当前密码"); color: Theme.muted }
        TextField { id: oldField; objectName: "oldField"; Layout.fillWidth: true; echoMode: TextInput.Password; selectByMouse: true }
        Label { text: I18n.t("新密码"); color: Theme.muted }
        TextField { id: newField; objectName: "newField"; Layout.fillWidth: true; echoMode: TextInput.Password; selectByMouse: true }
        Label { text: I18n.t("确认新密码"); color: Theme.muted }
        TextField { id: confirmField; objectName: "confirmField"; Layout.fillWidth: true; echoMode: TextInput.Password; selectByMouse: true; onAccepted: save() }
        Label { id: errorLabel; textFormat: Text.PlainText; Layout.fillWidth: true; visible: text.length > 0; color: Theme.danger; wrapMode: Text.Wrap }
        ActionButton { objectName: "changePassword"; Layout.fillWidth: true; text: I18n.t("保存新密码"); enabled: newField.text.length >= 12 && newField.text === confirmField.text; onClicked: save() }
    }
    function save() {
        if (newField.text.length < 12) { errorLabel.text = I18n.t("新密码至少需要 12 个字符"); return }
        if (newField.text !== confirmField.text) { errorLabel.text = I18n.t("两次输入的新密码不一致"); return }
        if (!backend.team || typeof backend.team.changeTeamPassword !== "function") return
        backend.team.changeTeamPassword(oldField.text, newField.text)
    }
}
