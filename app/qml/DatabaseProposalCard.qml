import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var manager
    required property var trace
    property string kind: "rule"
    readonly property var proposal: (kind === "rule" ? trace.rule_proposal : trace.description_proposal) || ({})
    readonly property bool available: Object.keys(proposal).length > 0 && !trace.proposal_state?.[kind]
    readonly property bool teamMember: backend?.team?.mode === "team" && !backend?.team?.isAdmin
    readonly property bool teamMode: backend?.team?.mode === "team"
    property string pendingToken: ""
    property string pendingRun: ""
    Connections {
        target: backend?.team || null
        ignoreUnknownSignals: true
        function onProposalFinished(token, ok, error) {
            if (!token || token !== root.pendingToken) return
            root.pendingToken = ""
            if (ok) root.manager.proposalSubmitted(root.pendingRun, root.kind)
        }
    }
    readonly property string scope: teamMode ? "team" : proposal.scope || trace.scope || "session"
    readonly property string scopeId: teamMode ? "team" : proposal.scope_id || trace.scope_id || fallbackScopeId()
    property string titleValue: proposal.title || proposal.name || ""
    property string contentValue: proposal.content || proposal.desc || proposal.description || ""
    spacing: 7
    visible: available
    objectName: "databaseProposalCard"

    function fallbackScopeId() {
        if (scope === "project") return manager.workspaceScopeId || "global"
        if (scope === "global") return "global"
        return manager.sessionId || manager.workspaceScopeId || "global"
    }
    onProposalChanged: {
        titleValue = proposal.title || proposal.name || ""
        contentValue = proposal.content || proposal.desc || proposal.description || ""
        if (titleField) titleField.text = titleValue
        if (contentField) contentField.text = contentValue
    }

    Component.onCompleted: {
        titleField.text = root.titleValue
        contentField.text = root.contentValue
    }

    Rectangle {
        Layout.fillWidth: true
        implicitHeight: card.implicitHeight + 20
        color: Theme.accentBg
        radius: 9
        border.color: Theme.line
        ColumnLayout {
            id: card
            x: 10
            y: 10
            width: parent.width - 20
            spacing: 7
            Text {
                Layout.fillWidth: true
                text: I18n.t(kind === "rule" ? "建议保存为业务规则" : "建议补充字段说明")
                color: Theme.ink
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(12)
                font.weight: Font.DemiBold
            }
            TextField {
                id: titleField
                objectName: "databaseProposalTitle"
                Layout.fillWidth: true
                visible: root.kind === "rule"
                placeholderText: I18n.t("规则名称")
                onTextChanged: root.titleValue = text
                palette.base: Theme.bg
                palette.text: Theme.ink
                palette.button: Theme.surface
                palette.buttonText: Theme.ink
                palette.placeholderText: Theme.muted
                palette.highlight: Theme.accent
                palette.highlightedText: Theme.bg
            }
            TextArea {
                id: contentField
                objectName: "databaseProposalContent"
                Layout.fillWidth: true
                placeholderText: I18n.t("说明内容")
                wrapMode: TextEdit.Wrap
                selectByMouse: true
                implicitHeight: Math.min(100, Math.max(48, contentHeight + 12))
                onTextChanged: root.contentValue = text
                palette.base: Theme.bg
                palette.text: Theme.ink
                palette.button: Theme.surface
                palette.buttonText: Theme.ink
                palette.placeholderText: Theme.muted
                palette.highlight: Theme.accent
                palette.highlightedText: Theme.bg
            }
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: I18n.t("保存前可编辑内容")
                    color: Theme.muted
                    font.pixelSize: Theme.font(10)
                }
                ActionButton {
                    objectName: "databaseProposalDismiss"
                    enabled: !root.pendingToken
                    text: I18n.t("忽略")
                    quiet: true
                    onClicked: if (root.manager && typeof root.manager.dismissProposal === "function") root.manager.dismissProposal(root.trace.run_id || root.trace.id || "", root.kind)
                }
                ActionButton {
                    objectName: "databaseProposalSubmitTeam"
                    visible: root.teamMember
                    text: I18n.t("提交团队审核")
                    enabled: !root.pendingToken && !!root.contentValue.trim() && (root.kind !== "rule" || !!String(root.titleValue).trim())
                    onClicked: {
                        const payload = Object.assign({}, root.proposal, {content: root.contentValue, scope: root.scope, scope_id: root.scopeId})
                        if (root.kind === "rule") payload.title = root.titleValue
                        if (backend?.team?.mode === "team") payload.logical_source_id = payload.logical_source_id || payload.source_id || root.trace.source_id
                        if (root.kind === "description") {
                            payload.table_name = payload.table_name || payload.table || ""
                            payload.column_name = payload.kind === "table" ? "" : (payload.column_name || payload.column || "")
                        }
                        root.pendingRun = root.trace.run_id || root.trace.id || ""
                        root.pendingToken = Date.now().toString() + Math.random().toString()
                        backend.team.submitTeamProposal(root.kind, payload, root.pendingToken)
                    }
                }
                ActionButton {
                    objectName: "databaseProposalAccept"
                    visible: !root.teamMember
                    text: I18n.t("保存")
                    primary: true
                    enabled: root.manager.scopeWritable(root.scope) && !!root.contentValue.trim()
                             && (root.kind !== "rule" || !!String(root.titleValue).trim())
                    onClicked: {
                        if (!root.manager || typeof root.manager.acceptProposal !== "function") return
                        const payload = Object.assign({}, root.proposal, {content: root.contentValue})
                        if (root.kind === "rule") payload.title = root.titleValue
                        if (backend?.team?.mode === "team") payload.logical_source_id = payload.logical_source_id || payload.source_id || root.trace.source_id
                        root.manager.acceptProposal(root.trace.run_id || root.trace.id || "", root.kind,
                                                    root.scope, root.scopeId, payload)
                    }
                }
            }
        }
    }
}
