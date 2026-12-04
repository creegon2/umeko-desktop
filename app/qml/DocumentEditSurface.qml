import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

FocusScope {
    id: root
    required property var editor
    property string path: ""
    readonly property var state: editor.state
    readonly property bool inputFocused: activeFocus
    readonly property bool en: backend.language === "en"
    readonly property bool conflict: root.state.error === "conflict"
    signal previewRequested()
    signal discardRequested()
    Shortcut {
        sequence: "Ctrl+S"
        enabled: root.inputFocused && !edit.inputMethodComposing
        onActivated: root.editor.save()
    }

    ScrollView {
        id: scroll
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
        anchors.bottom: footer.top
        contentWidth: availableWidth
        clip: true
        // Same size and insets as the Source view (DocumentSurface.qml: 13 px, 18 px left and
        // right, text starting 18 px below the toolbar), so the first line starts at the same
        // place. The font is the Umeko UI font (Theme.fontFamily) rather than the generic
        // "monospace" family, which each system resolves to a different fallback for Chinese.
        TextArea {
            id: edit
            objectName: "documentEditInput"
            property bool initialized: false
            font.family: Theme.fontFamily
            font.pixelSize: Theme.font(13, visible)
            color: Theme.ink
            selectionColor: Theme.selectionBg; selectedTextColor: Theme.selectionText
            leftPadding: 18; rightPadding: 18; topPadding: 18; bottomPadding: 24
            selectByMouse: true
            wrapMode: TextEdit.Wrap
            textFormat: TextEdit.PlainText
            readOnly: root.state.busy
            background: null
            Accessible.name: root.en ? "Edit document contents" : "编辑成果正文"
            Component.onCompleted: {
                text = root.editor.text()
                initialized = true
                forceActiveFocus()
            }
            onTextChanged: if (initialized) root.editor.changeText(text)
        }
    }

    Rectangle { anchors.bottom: footer.top; width: parent.width; height: 1; color: Theme.line }
    Item {
        id: footer
        objectName: "documentEditFooter"
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        height: Math.max(Theme.control(46), footerColumn.implicitHeight + 14)
        ColumnLayout {
            id: footerColumn
            x: 18; width: parent.width - 36; anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            // A failed save gets the whole width for its reason, so the text is never cut short.
            Text {
                objectName: "documentEditError"
                Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.maximumWidth: footerColumn.width
                visible: !!root.state.error
                text: visible ? root.editor.errorText(root.state.error, backend.language) : ""
                wrapMode: Text.Wrap; textFormat: Text.PlainText
                color: Theme.danger; font.family: Theme.fontFamily; font.pixelSize: Theme.font(11, visible)
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Rectangle { objectName: "documentEditDirtyDot"; Layout.preferredWidth: 7; Layout.preferredHeight: 7; radius: 3.5; color: Theme.accent; visible: root.state.dirty && !root.state.busy && !root.state.error }
                Glyph { objectName: "documentEditSavedCheck"; name: "check"; color: Theme.muted; Layout.preferredWidth: Theme.icon(13); Layout.preferredHeight: Theme.icon(13); visible: root.state.saved && !root.state.dirty && !root.state.error }
                Text {
                    objectName: "documentEditStatus"
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    visible: !root.state.error
                    text: root.state.busy ? (root.en ? "Saving…" : "正在保存…")
                        : root.state.dirty ? (root.en ? "Unsaved · Ctrl+S" : "未保存 · Ctrl+S 保存")
                        : root.state.saved ? (root.en ? "Saved" : "已保存")
                        : (root.en ? "No changes" : "没有修改")
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    color: Theme.muted
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.font(11, visible)
                }
                // Shown only while the file on disk is newer than the draft: the next step is to look at it.
                ActionButton {
                    objectName: "openChangedDocumentButton"
                    visible: root.conflict
                    text: root.en ? "Open file" : "查看文件"
                    quiet: true
                    Layout.fillWidth: true; Layout.minimumWidth: implicitWidth - 20; Layout.maximumWidth: implicitWidth
                    Layout.preferredHeight: Theme.control(31)
                    hint: root.en ? "Open the file to see what changed. The draft stays here." : "打开文件看看改了什么，草稿仍在这里"
                    onClicked: backend.openChatboxPath(root.path, false)
                }
                Item { Layout.fillWidth: true; visible: !!root.state.error }
                ActionButton {
                    id: moreButton
                    objectName: "documentEditMoreButton"
                    glyph: "more"; quiet: true
                    enabled: !root.state.busy
                    Layout.preferredWidth: Theme.control(31); Layout.preferredHeight: Theme.control(31)
                    hint: root.en ? "More" : "更多"
                    onClicked: moreMenu.openAt(moreMenu.buttonAnchor)
                    FloatingMenu {
                        id: moreMenu; objectName: "documentEditMoreMenu"
                        parent: moreButton
                        readonly property point buttonAnchor: Qt.point(moreButton.width - width, -height - 6)
                        onButtonAnchorChanged: if (positionFromAnchor) {
                            requestedPosition = buttonAnchor
                            Qt.callLater(fitToWindow)
                        }
                        ContextAction { objectName: "cancelDocumentEditButton"; text: root.en ? "Back to preview" : "返回预览"; glyph: "eye"; onTriggered: root.previewRequested() }
                        ContextAction { objectName: "discardDocumentEditButton"; text: root.en ? "Discard changes…" : "放弃修改…"; glyph: "trash"; destructive: true; enabled: root.state.dirty; onTriggered: confirmDiscard.open() }
                    }
                }
                ActionButton {
                    objectName: "saveDocumentEditButton"
                    text: I18n.t("保存")
                    primary: true
                    enabled: root.state.dirty && !root.state.busy
                    Layout.fillWidth: true; Layout.minimumWidth: implicitWidth - 20; Layout.maximumWidth: implicitWidth
                    Layout.preferredHeight: Theme.control(31)
                    hint: I18n.t("保存") + " · Ctrl+S"
                    onClicked: root.editor.save()
                }
            }
        }
    }

    Popup {
        id: confirmDiscard
        objectName: "confirmDiscardDocumentEdit"
        parent: Overlay.overlay
        width: Math.min(400, parent.width - 40); height: Math.min(parent.height - 40, discardContent.implicitHeight + 44)
        x: (parent.width - width) / 2; y: (parent.height - height) / 2
        padding: 22; modal: true; focus: true
        background: Rectangle { radius: 12; color: Theme.surface; border.color: Theme.line }
        ColumnLayout {
            id: discardContent; anchors.fill: parent; spacing: 18
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; text: root.en ? "Discard this draft?" : "放弃这次修改？"; color: Theme.ink; font.family: Theme.fontFamily; font.pixelSize: Theme.font(15, visible) }
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; text: root.en ? "The changes in the draft are dropped. The file keeps what is on disk now." : "草稿里的修改会被丢弃，文件保持磁盘上现在的内容。"; color: Theme.muted; font.family: Theme.fontFamily; font.pixelSize: Theme.font(12, visible) }
            RowLayout { Layout.fillWidth: true; Item { Layout.fillWidth: true }
                ActionButton { text: I18n.t("取消"); quiet: true; onClicked: confirmDiscard.close() }
                ActionButton { objectName: "confirmDiscardDocumentEditButton"; text: root.en ? "Discard" : "放弃修改"; destructive: true; onClicked: { confirmDiscard.close(); Qt.callLater(root.discardRequested) } }
            }
        }
    }
}
