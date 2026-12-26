import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: root
    objectName: "teamLoginDialog"
    modal: true
    signal passwordRequired()
    title: I18n.t("登录团队空间")
    background: Rectangle { color: Theme.surface; radius: 10; border.color: Theme.line }
    palette.base: Theme.bg
    palette.text: Theme.ink
    palette.button: Theme.surface
    palette.buttonText: Theme.ink
    palette.placeholderText: Theme.muted
    palette.window: Theme.surface
    palette.windowText: Theme.ink
    footer: ActionButton { text: I18n.t("取消"); quiet: true; onClicked: root.reject() }
    property string serverUrl: "http://127.0.0.1:8790"
    property string username: ""
    anchors.centerIn: parent
    onClosed: passField.clear()
    property bool waiting: false
    function openForLogin() { errorLabel.text = ""; serverField.text = serverUrl; userField.text = username; passField.text = ""; open(); Qt.callLater(() => userField.forceActiveFocus()) }
    onAccepted: login()
    Connections {
        target: backend.team
        function onLoginFinished(ok) {
            if (!root.waiting) return
            root.waiting = false
            if (ok) {
                root.close()
                if (backend.team.mustChangePassword) root.passwordRequired()
            } else {
                errorLabel.text = I18n.t(backend.team.lastError || "登录失败")
                root.open()
            }
        }
    }
    width: Math.min(430, parent ? parent.width - 32 : 430)
    contentItem: ColumnLayout {
        spacing: 12
        Label { text: I18n.t("团队服务器"); color: Theme.muted }
        TextField { id: serverField; objectName: "serverField"; Layout.fillWidth: true; placeholderText: "https://team.example"; selectByMouse: true }
        Label { text: I18n.t("用户名"); color: Theme.muted }
        TextField { id: userField; objectName: "userField"; Layout.fillWidth: true; selectByMouse: true }
        Label { text: I18n.t("密码"); color: Theme.muted }
        TextField { id: passField; objectName: "passField"; Layout.fillWidth: true; echoMode: TextInput.Password; selectByMouse: true; onAccepted: root.login() }
        ActionButton { objectName: "teamLoginButton"; Layout.fillWidth: true; text: root.waiting ? I18n.t("正在登录…") : I18n.t("登录"); enabled: !root.waiting; onClicked: root.login() }
        Label { id: errorLabel; textFormat: Text.PlainText; Layout.fillWidth: true; visible: text.length > 0; wrapMode: Text.Wrap; color: Theme.danger }
        Label { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.font(11); text: I18n.t("团队模式只保存加密的会话令牌，个人数据不会上传。") }
        ActionButton { Layout.fillWidth: true; quiet: true; text: I18n.t("切换到个人版"); onClicked: { if (backend.team) backend.team.switchToPersonal(); close() } }
    }
    function login() {
        if (!serverField.text.trim() || !userField.text.trim() || !passField.text) { errorLabel.text = I18n.t("请填写服务器、用户名和密码"); return }
        if (waiting || !backend.team || typeof backend.team.connectAndLogin !== "function") { errorLabel.text = I18n.t("团队功能不可用"); return }
        root.serverUrl = serverField.text.trim(); root.username = userField.text.trim()
        waiting = true
        backend.team.connectAndLogin(root.serverUrl, root.username, passField.text)
        passField.text = ""
    }
}
