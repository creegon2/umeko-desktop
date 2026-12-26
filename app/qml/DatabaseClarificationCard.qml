import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    objectName: "databaseClarificationCard"
    property var payload: null
    property string runId: ""
    property string selectedChoice: ""
    property string customText: ""
    readonly property bool active: !!payload && !!payload.question
    readonly property bool allowCustom: !!payload && payload.allow_custom === true
    readonly property var options: payload?.options || []
    readonly property var evidence: payload ? payload.evidence_preview : null
    signal submitted(string runId, string choice, string text)
    signal cancelled(string runId)
    width: parent ? parent.width : 0
    visible: active
    opacity: active ? 1 : 0
    implicitHeight: active ? cardScroller.height + actions.height + 6 : 0
    onRunIdChanged: {
        if (cardScroller) cardScroller.contentY = 0
        selectedChoice = ""
        customText = ""
        if (customInput) customInput.text = ""
    }
    Component.onCompleted: if (customInput) customInput.text = root.customText
    Behavior on opacity { NumberAnimation { duration: 140 } }

    readonly property bool personalBusy: !!backend && backend.team?.mode !== "team" &&
                                         !!(backend.running || backend.loading || backend.kernelBusy)
    function submit() {
        if (!root.runId || root.personalBusy) return false
        const text = root.customText.trim()
        if (!root.selectedChoice && (!root.allowCustom || !text)) return false
        let accepted = false
        if (backend.database && typeof backend.database.submitClarification === "function")
            accepted = backend.database.submitClarification(root.runId, root.selectedChoice, text) === true
        else if (backend && typeof backend.submitClarification === "function")
            accepted = backend.submitClarification(root.runId, root.selectedChoice, text) === true
        if (!accepted) return false
        root.submitted(root.runId, root.selectedChoice, text)
        return true
    }
    function cancel() {
        if (root.runId) {
            if (backend.database && typeof backend.database.cancelClarification === "function") backend.database.cancelClarification(root.runId)
            else if (backend && typeof backend.cancelClarification === "function") backend.cancelClarification(root.runId)
        }
        root.cancelled(root.runId)
    }

    Flickable {
        id: cardScroller
        width: root.width
        height: Math.min(254 - actions.height, cardRect.height)
        ScrollBar.vertical: ScrollBar {}
        contentWidth: width
        contentHeight: cardRect.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        Rectangle {
            id: cardRect
            width: cardScroller.width
            height: cardColumn.implicitHeight + 24
            radius: 12
            color: Theme.dark ? "#17261c" : "#f2f8f1"
            border.color: Theme.dark ? "#42684a" : "#c4ddc6"
            Column {
                id: cardColumn
                x: 14; y: 12; width: Math.max(0, parent.width - 28)
                spacing: 7
                Text {
                    objectName: "databaseClarificationQuestion"
                    width: parent.width; text: root.payload ? (root.payload.question || "") : ""
                    textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.ink
                    font.family: Theme.fontFamily; font.pixelSize: Theme.font(13, visible); font.weight: Font.DemiBold
                }
                Text {
                    objectName: "databaseClarificationWhy"
                    width: parent.width; visible: text.length > 0; text: root.payload ? (root.payload.why_it_matters || "") : ""
                    textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.muted
                    font.family: Theme.fontFamily; font.pixelSize: Theme.font(11, visible)
                }
                Column {
                    objectName: "databaseClarificationEvidence"
                    width: parent.width; visible: !!root.evidence && (root.evidence.rows || []).length > 0; spacing: 2
                    Text { text: I18n.t("参考数据"); color: Theme.muted; font.family: Theme.fontFamily; font.pixelSize: Theme.font(10, visible) }
                    Repeater {
                        model: root.evidence ? (root.evidence.rows || []).slice(0, 3) : []
                        delegate: Text {
                            required property var modelData
                            width: parent.width
                            text: (root.evidence.columns || []).map((column, i) => column + "：" + (modelData[i] ?? "")).join("  ·  ")
                            textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.ink
                            font.family: Theme.fontFamily; font.pixelSize: Theme.font(10, visible)
                        }
                    }
                }
                Column {
                    objectName: "databaseClarificationOptions"
                    width: parent.width; spacing: 5
                    Repeater {
                        model: root.options
                        delegate: AbstractButton {
                            required property var modelData
                            required property int index
                            width: parent.width; height: Math.max(42, optionText.implicitHeight + 16)
                            padding: 0
                            activeFocusOnTab: true
                            Keys.onReturnPressed: click()
                            Keys.onEnterPressed: click()
                            onActiveFocusChanged: if (activeFocus) {
                                const top = mapToItem(cardRect, 0, 0).y
                                cardScroller.contentY = Math.max(0, Math.min(top, cardScroller.contentHeight - cardScroller.height))
                            }
                            background: Rectangle {
                                radius: 8
                                color: root.selectedChoice === (modelData.title || "") ? (Theme.dark ? "#2b5635" : "#dceedd") : (Theme.dark ? "#203126" : "#ffffff")
                                border.color: root.selectedChoice === (modelData.title || "") ? Theme.accent : Theme.line
                            }
                            contentItem: Row {
                                anchors.fill: parent; anchors.margins: 8; spacing: 8
                                Rectangle {
                                    width: 20; height: 20; radius: 10; anchors.verticalCenter: parent.verticalCenter
                                    color: root.selectedChoice === (modelData.title || "") ? Theme.accent : "transparent"
                                    border.color: root.selectedChoice === (modelData.title || "") ? Theme.accent : Theme.muted
                                    Text { anchors.centerIn: parent; text: String.fromCharCode(65 + index); color: root.selectedChoice === (modelData.title || "") ? Theme.buttonText : Theme.muted; font.pixelSize: Theme.font(10, visible) }
                                }
                                Column {
                                    id: optionText; width: Math.max(0, parent.width - 28); spacing: 2
                                    Text { width: parent.width; text: modelData.title || ""; textFormat: Text.PlainText; color: Theme.ink; font.family: Theme.fontFamily; font.pixelSize: Theme.font(11, visible); font.weight: Font.DemiBold; wrapMode: Text.Wrap }
                                    Text { width: parent.width; text: modelData.description || ""; textFormat: Text.PlainText; visible: text.length > 0; color: Theme.muted; font.family: Theme.fontFamily; font.pixelSize: Theme.font(10, visible); wrapMode: Text.Wrap }
                                }
                            }
                            // The wire choice is the displayed option.title, never the A/B/C marker.
                            onClicked: { root.customText = ""; root.selectedChoice = modelData.title || ""; customInput.text = "" }
                            Accessible.role: Accessible.RadioButton; Accessible.name: (modelData.title || "") + (modelData.description ? " · " + modelData.description : "")
                        }
                    }
                }
                TextArea {
                    objectName: "databaseClarificationCustomInput"
                    visible: root.allowCustom; width: parent.width; implicitHeight: visible ? 52 : 0
                    placeholderText: I18n.t("也可以输入其他答案")
                    id: customInput
                    color: Theme.ink; placeholderTextColor: Theme.muted
                    wrapMode: TextArea.Wrap; onTextChanged: { root.customText = text; if (text.trim().length) root.selectedChoice = "" }
                    background: Rectangle { radius: 7; color: Theme.surface; border.color: parent.activeFocus ? Theme.accent : Theme.line }
                }
            }
        }
    }
    Row {
        id: actions
        y: cardScroller.height + 6
        width: parent.width
        spacing: 8
        ActionButton { objectName: "databaseClarificationSubmit"; text: I18n.t("确认继续"); enabled: !root.personalBusy && (!!root.selectedChoice || (root.allowCustom && root.customText.trim().length > 0)); onClicked: root.submit() }
        ActionButton { objectName: "databaseClarificationCancel"; text: I18n.t("取消"); quiet: true; onClicked: root.cancel() }
    }
}
