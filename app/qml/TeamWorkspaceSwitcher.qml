import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    objectName: "teamWorkspaceSwitcher"
    property var team: backend.team
    width: parent ? parent.width : 240
    height: switchButton.height

    ActionButton {
        id: switchButton
        objectName: "workspaceSwitcherButton"
        width: parent.width; height: Theme.control(44); quiet: true
        text: root.team && root.team.mode === "team" ? I18n.t("团队版 · %1").replace("%1", root.team.teamName || I18n.t("团队")) : I18n.t("个人版")
        hint: I18n.t("切换个人空间或团队空间")
        onClicked: menu.open()
        background: Rectangle { radius: 8; color: switchButton.interactionHovered ? Theme.hover : "transparent" }
        contentItem: RowLayout {
            spacing: 8
            Glyph { name: root.team && root.team.mode === "team" ? "sidebar-group" : "file-database"; color: Theme.accent; width: Theme.icon(18); height: width }
            ColumnLayout { Layout.fillWidth: true; spacing: 0
                Text { Layout.fillWidth: true; textFormat: Text.PlainText; text: switchButton.text; color: Theme.ink; font.family: Theme.fontFamily; font.pixelSize: Theme.font(12); elide: Text.ElideRight }
                Text { Layout.fillWidth: true; visible: root.team && root.team.mode === "team"; text: (root.team?.isAdmin ? I18n.t("管理员") : I18n.t("成员")) + (root.team?.connected ? " · " + I18n.t("已连接") : ""); color: Theme.muted; font.family: Theme.fontFamily; font.pixelSize: Theme.font(10); elide: Text.ElideRight }
            }
            Rectangle { width: 7; height: 7; radius: 4; color: root.team?.mode === "team" && root.team?.connected ? "#72a783" : Theme.muted }
        }
    }
    Popup {
        id: menu
        objectName: "workspaceSwitcherMenu"
        x: 4; y: -contentItem.implicitHeight - 8
        padding: 8
        background: Rectangle { radius: 10; color: Theme.surface; border.color: Theme.line }
        contentItem: ColumnLayout {
            width: Math.max(250, root.width - 16); spacing: 4
            Label { text: I18n.t("工作空间"); color: Theme.muted; font.pixelSize: Theme.font(11); leftPadding: 8 }
            ActionButton { objectName: "personalWorkspace"; Layout.fillWidth: true; text: I18n.t("个人空间（本机）"); onClicked: { menu.close(); if (root.team?.connected) root.team.switchToPersonal() } }
            ActionButton { objectName: "teamWorkspace"; Layout.fillWidth: true; text: root.team?.connected ? I18n.t("团队空间 · %1").replace("%1", root.team.teamName || "") : I18n.t("登录团队空间"); onClicked: { menu.close(); if (root.team?.connected) { if (root.team.mustChangePassword && root.Window.window?.openTeamPasswordChange) root.Window.window.openTeamPasswordChange() } else root.Window.window.openTeamLogin() } }
            ActionButton { Layout.fillWidth: true; visible: root.team?.hasSession && !root.team?.connected; text: I18n.t("恢复团队会话"); onClicked: { menu.close(); root.team.restoreTeam() } }
            ActionButton { Layout.fillWidth: true; visible: !!root.team?.connected; text: I18n.t("退出团队登录"); onClicked: { menu.close(); root.team.logoutTeam() } }
        }
    }
}
