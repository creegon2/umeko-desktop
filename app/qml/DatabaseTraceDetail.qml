import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var trace
    property var manager: backend.database
    readonly property bool pureDocument: trace.mode === "documents" && !trace.sql
    property int activeFrameIndex: 0
    property bool sqlExpanded: false
    property string diagnosisSummary: typeof trace.diagnosis_summary === "string" ? trace.diagnosis_summary : ""
    readonly property var sqlFrames: trace.sql_frames || []
    readonly property var activeFrame: {
        if (root.sqlFrames.length)
            return root.sqlFrames[Math.max(0, Math.min(root.activeFrameIndex, root.sqlFrames.length - 1))] || ({})
        return {frame_id: trace.main_frame_id || "", source_name: trace.source_name || trace.source || "",
                sql: trace.sql || "", row_count: trace.row_count}
    }
    signal back()
    signal previewCsv(string path)
    readonly property string selectedCsv: activeFrame.csv_path || activeFrame.csv ||
        (!trace.main_frame_id || activeFrame.frame_id === trace.main_frame_id ? trace.csv_path || trace.csv || "" : "")
    function pinSavedQuestion() {
        const scope = trace.scope === "global" || !manager.workspaceScopeId ? "global" : "project"
        const projectId = manager.workspaceScopeId || "global"
        manager.saveQuestion(scope, scope === "global" ? "global" : projectId, {
            question: trace.question, source_id: activeFrame.source_id || trace.source_id || "",
            source_scope: trace.scope || "session", run_id: trace.run_id
        })
    }
    function openExampleFromTrace() {
        const scope = trace.scope || "session"
        const sql = activeFrame.sql || trace.sql || ""
        const tables = (activeFrame.referenced_tables || trace.referenced_tables || []).slice()
        if (!tables.length) {
            const pattern = /\b(?:from|join)\s+(?:(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|[A-Za-z_][\w$]*)\s*\.\s*)?(?:"([^"]+)"|`([^`]+)`|\[([^\]]+)\]|([A-Za-z_][\w$]*))/gi
            let match
            while ((match = pattern.exec(sql))) {
                const table = match[1] || match[2] || match[3] || match[4]
                if (table && !tables.includes(table)) tables.push(table)
            }
        }
        exampleRequested({question: trace.question || "", sql, referenced_tables: tables,
            logical_source_id: activeFrame.source_id || trace.source_id || "",
            origin_run_id: trace.run_id, origin_frame_id: activeFrame.frame_id || ""},
            scope, trace.scope_id || (scope === "project" ? manager.workspaceScopeId : scope === "global" ? "global" : manager.sessionId))
    }
    signal exampleRequested(var item, string scope, string scopeId)
    spacing: 0
    objectName: "databaseTraceCard_" + (trace.run_id || trace.id || trace.status || "")
    focus: true
    Keys.onEscapePressed: root.back()

    function scopeLabel(scope) {
        return ({ global: I18n.t("全局"), project: I18n.t("当前项目"), session: I18n.t("当前会话") })[scope] || ""
    }
    function sourceNames() {
        const names = (trace.used_sources || []).map(item =>
            item.name || item.display_name || item.title || item.source_name || item.source_id || item)
        return names.join(" · ") || [trace.source_name || trace.source, scopeLabel(trace.scope)].filter(Boolean).join(" · ")
    }
    function ruleLabel(item) {
        return [item.title || item.name || item.content || item, scopeLabel(item.scope) || item.scope]
            .filter(Boolean).join(" · ")
    }
    function citationHeader(citation) {
        const title = citation?.title || citation?.display_name || citation?.document_title || citation?.source_name || ""
        const section = citation?.section || citation?.heading || ""
        const verbatimLabel = I18n.t(citation?.verbatim === true ? "逐字核验" : "未逐字核验")
        const inaccessibleLabel = citation?.accessible === false ? I18n.t("该引用来源当前不可访问") : ""
        return [title, section, verbatimLabel, inaccessibleLabel].filter(Boolean).join(" · ")
    }
    function showCitationPages(citation) {
        if (!citation || citation.page_start === undefined || citation.page_start === null)
            return false
        if (citation.accessible === false)
            return false
        const fmt = String(citation.format || "").trim().toLowerCase()
        if (fmt)
            return fmt === "pdf"
        const names = [citation.path, citation.display_name, citation.source_name, citation.title]
            .filter(v => typeof v === "string" && v.trim())
            .map(v => v.trim().toLowerCase())
        return names.some(v => v.endsWith(".pdf"))
    }
    function selectMainFrame() {
        root.activeFrameIndex = 0
        for (let i = 0; i < root.sqlFrames.length; ++i) {
            if (root.sqlFrames[i]?.frame_id === root.trace.main_frame_id) {
                root.activeFrameIndex = i
                break
            }
        }
    }
    function loadDiagnosis() {
        if (!root.diagnosisSummary && root.manager && root.trace.run_id &&
                typeof root.manager.loadDiagnosis === "function" &&
                ((root.trace.warnings || []).length || ["failed", "warning", "error"].includes(root.trace.status)))
            root.manager.loadDiagnosis(root.trace.run_id)
    }
    onTraceChanged: {
        selectMainFrame()
        diagnosisSummary = typeof trace.diagnosis_summary === "string" ? trace.diagnosis_summary : ""
        loadDiagnosis()
    }
    Component.onCompleted: { selectMainFrame(); loadDiagnosis() }
    Connections {
        target: root.manager || null
        ignoreUnknownSignals: true
        function onDiagnosisReady(runId, summary) {
            if (String(runId || "") === String(root.trace.run_id || "")) root.diagnosisSummary = String(summary || "")
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: 6
        Layout.rightMargin: 16
        Layout.topMargin: 4
        Layout.bottomMargin: 4
        spacing: 6
        ActionButton {
            objectName: "databaseTraceBack"
            glyph: "arrow-left"
            text: I18n.t("查询记录")
            quiet: true
            onClicked: root.back()
        }
        Item { Layout.fillWidth: true }
        DatabaseTraceStatus { status: root.trace.status || "" }
    }
    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.line }
    Flickable {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        contentWidth: width
        contentHeight: body.implicitHeight + 32
        ScrollBar.vertical: ScrollBar {}
        ColumnLayout {
            id: body
            x: 16
            y: 14
            width: Math.max(0, parent.width - 32)
            spacing: 10
            Text {
                Layout.fillWidth: true
                text: root.trace.question || I18n.t("查询详情")
                textFormat: Text.PlainText
                color: Theme.ink
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(14)
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
            }
            Text {
                visible: !!root.trace.timestamp
                text: visible ? new Date(root.trace.timestamp).toLocaleString(Qt.locale(I18n.language === "en" ? "en_US" : "zh_CN"), Locale.ShortFormat) : ""
                color: Theme.muted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(11)
            }
            Text {
                readonly property string displayAnswer: root.trace.answer
                    || ((["clarify", "clarification", "suspended"].indexOf(root.trace.status || "") >= 0
                         && root.trace.clarification && root.trace.clarification.question)
                        ? root.trace.clarification.question
                        : (root.trace.answer_preview || ""))
                visible: !!displayAnswer
                text: displayAnswer
                textFormat: Text.PlainText
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.ink
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(12)
                lineHeight: 1.2
            }
            RowLayout {
                objectName: "databaseNumberCheck"
                Layout.fillWidth: true
                visible: root.trace.number_check?.status === "verified" || root.trace.number_check?.mismatch_count > 0
                spacing: 6
                Rectangle {
                    implicitWidth: numberCheckLabel.implicitWidth + 16
                    implicitHeight: numberCheckLabel.implicitHeight + 8
                    radius: 8
                    color: Theme.accentBg
                    Text {
                        id: numberCheckLabel
                        anchors.centerIn: parent
                        text: (root.trace.number_check?.mismatch_count || 0) > 0
                              ? I18n.t("发现 %1 处数值差异").arg(root.trace.number_check.mismatch_count)
                              : I18n.t("数字已核验")
                        color: (root.trace.number_check?.mismatch_count || 0) > 0 ? Theme.danger : Theme.accent
                        font.pixelSize: Theme.font(10)
                    }
                }
                Item { Layout.fillWidth: true }
            }
            ColumnLayout {
                id: frameSection
                objectName: "databaseTraceFrames"
                Layout.fillWidth: true
                visible: !root.pureDocument && (!!root.trace.sql || root.sqlFrames.length > 0 || !!root.activeFrame.frame_id ||
                                                !!root.trace.csv_path || !!root.trace.csv)
                spacing: 6
                Text {
                    visible: root.sqlFrames.length > 1
                    text: I18n.t("计算步骤")
                    color: Theme.ink
                    font.pixelSize: Theme.font(11)
                    font.weight: Font.DemiBold
                }
                Flow {
                    Layout.fillWidth: true
                    visible: root.sqlFrames.length > 1
                    spacing: 5
                    Repeater {
                        model: root.sqlFrames
                        delegate: ActionButton {
                            required property int index
                            required property var modelData
                            objectName: "databaseTraceFrameTab_" + index
                            text: (modelData.source_name || modelData.step_label || I18n.t("第 %1 步").arg(index + 1)) +
                                  (modelData.row_count !== undefined && modelData.row_count !== null ? " · " + I18n.t("%1 行").arg(modelData.row_count) : "")
                            quiet: root.activeFrameIndex !== index
                            primary: root.activeFrameIndex === index
                            onClicked: { root.activeFrameIndex = index; root.sqlExpanded = false }
                        }
                    }
                }
                DatabaseFramePreview {
                    id: framePreview
                    manager: root.manager
                    runId: root.trace.run_id || ""
                    frameId: root.activeFrame.frame_id || ""
                    frame: root.activeFrame
                    fallbackCsv: root.selectedCsv
                    Layout.fillWidth: true
                    visible: !!frameId || !!fallbackCsv
                    onOpenCsv: path => root.previewCsv(path)
                    onExportRequested: (rid, fid) => {
                        if (root.manager && typeof root.manager.exportFrame === "function") root.manager.exportFrame(rid, fid)
                    }
                }
                ActionButton {
                    objectName: "databaseTraceSqlToggle"
                    Layout.alignment: Qt.AlignLeft
                    visible: !!root.activeFrame.sql || !!root.trace.sql
                    text: root.sqlExpanded ? I18n.t("收起计算依据（SQL）") : I18n.t("查看计算依据（SQL）")
                    quiet: true
                    onClicked: root.sqlExpanded = !root.sqlExpanded
                }
                TextArea {
                    objectName: "databaseTraceFrameSql"
                    visible: root.sqlExpanded && (!!root.activeFrame.sql || !!root.trace.sql)
                    Layout.fillWidth: true
                    text: root.activeFrame.sql || root.trace.sql || ""
                    readOnly: true
                    wrapMode: TextEdit.WrapAnywhere
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    padding: 10
                    font.family: Theme.monoFont
                    font.pixelSize: Theme.font(11)
                    color: Theme.ink
                    Layout.preferredHeight: Math.min(240, contentHeight + 2 * padding)
                    background: Rectangle { color: Theme.bg; radius: 5; border.color: Theme.line }
                }
                ActionButton {
                    visible: root.sqlExpanded && !!(root.activeFrame.sql || root.trace.sql)
                    objectName: "databaseTraceCopyFrameSql"
                    text: I18n.t("复制 SQL")
                    glyph: "copy"
                    quiet: true
                    onClicked: root.manager.copySql(root.activeFrame.sql || root.trace.sql || "")
                }
            }
            Text {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                visible: (root.trace.used_sources || []).length > 0 || !!root.trace.source_name || !!root.trace.source
                text: I18n.t("涉及资料") + "  " + root.sourceNames()
                color: Theme.muted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(11)
                wrapMode: Text.Wrap
            }
            Text {
                visible: (root.trace.citations || []).length > 0
                text: I18n.t("文档引用")
                color: Theme.ink
                font.pixelSize: Theme.font(11)
                font.weight: Font.DemiBold
            }
            ColumnLayout {
                visible: (root.trace.citations || []).length > 0
                Layout.fillWidth: true
                spacing: 4
                Repeater {
                    model: root.trace.citations || []
                    delegate: Rectangle {
                        required property var modelData
                        property bool expanded: false
                        Layout.fillWidth: true
                        implicitHeight: citationColumn.implicitHeight + 18
                        color: Theme.bg
                        radius: 8
                        border.color: Theme.line
                        Column {
                            id: citationColumn
                            width: parent.width - 20
                            x: 10
                            y: 9
                            spacing: 4
                            Text {
                                objectName: "databaseCitationHeader"
                                width: parent.width
                                text: root.citationHeader(modelData)
                                textFormat: Text.PlainText
                                color: Theme.muted
                                font.pixelSize: Theme.font(11)
                                wrapMode: Text.Wrap
                            }
                            Text {
                                id: quoteText
                                width: parent.width
                                text: modelData.quote || modelData.text || ""
                                color: Theme.ink
                                font.pixelSize: Theme.font(11)
                                wrapMode: Text.Wrap
                                textFormat: Text.PlainText
                                maximumLineCount: expanded ? 2147483647 : 3
                                elide: Text.ElideRight
                            }
                            Text {
                                visible: root.showCitationPages(modelData)
                                text: modelData.page_end !== undefined && modelData.page_end !== null && modelData.page_end !== modelData.page_start ? I18n.t("第 %1–%2 页").arg(modelData.page_start).arg(modelData.page_end) : I18n.t("第 %1 页").arg(modelData.page_start)
                                color: Theme.muted
                                font.pixelSize: Theme.font(9)
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            enabled: parent.expanded || quoteText.truncated
                            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: parent.expanded = !parent.expanded
                        }
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                visible: (root.trace.applied_rules || []).length > 0
                text: I18n.t("本次参考的业务规则") + "  " + (root.trace.applied_rules || []).map(root.ruleLabel).join("；")
                color: Theme.muted
                font.pixelSize: Theme.font(11)
                wrapMode: Text.Wrap
            }
            Text {
                visible: !!root.trace.error
                text: root.trace.error || ""
                textFormat: Text.PlainText
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.danger
                font.pixelSize: Theme.font(11)
            }
            Text {
                objectName: "databaseTraceMeta"
                visible: !root.pureDocument && !!text
                text: [root.trace.row_count != null ? I18n.t("%1 行").arg(root.trace.row_count) : "",
                       root.trace.duration_ms != null ? root.trace.duration_ms + " ms" : ""].filter(Boolean).join(" · ")
                color: Theme.muted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(11)
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
            DatabaseActionGrid {
                availableWidth: body.width
                objectName: "databaseTraceActions"
                visible: !root.pureDocument && (!!root.trace.sql || !!root.trace.csv_path || !!root.trace.csv ||
                                                root.sqlFrames.length > 0 || !!root.trace.main_frame_id)
                ActionButton {
                    objectName: "databaseTraceCopySql"
                    glyph: body.width >= Theme.control(382) ? "copy" : ""
                    visible: !!(root.activeFrame.sql || root.trace.sql)
                    text: I18n.t("复制 SQL")
                    quiet: true
                    onClicked: root.manager.copySql(root.activeFrame.sql || root.trace.sql)
                }
                ActionButton {
                    objectName: "databaseTraceOpenCsv"
                    glyph: body.width >= Theme.control(382) ? "file-spreadsheet" : ""
                    visible: !!root.selectedCsv
                    text: I18n.t("打开 CSV")
                    quiet: true
                    onClicked: root.previewCsv(root.selectedCsv)
                }
                ActionButton {
                    objectName: "databaseTraceOpenFolder"
                    glyph: body.width >= Theme.control(382) ? "folder" : ""
                    visible: !!root.selectedCsv
                    text: I18n.t("所在文件夹")
                    quiet: true
                    onClicked: backend.openChatboxPath(root.selectedCsv, true)
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: (root.trace.followups || []).length > 0
                spacing: 5
                Text { text: I18n.t("还可以问"); color: Theme.ink; font.pixelSize: Theme.font(11); font.weight: Font.DemiBold }
                Flow {
                    Layout.fillWidth: true
                    spacing: 5
                    Repeater {
                        model: root.trace.followups || []
                        delegate: ActionButton {
                            required property var modelData
                            objectName: "databaseTraceFollowup"
                            text: String(modelData)
                            quiet: true
                            onClicked: {
                                const question = String(modelData)
                                if (root.manager && typeof root.manager.stageStarter === "function")
                                    root.manager.stageStarter(question, root.activeFrame.source_id || root.trace.source_id || "",
                                                              root.trace.scope || "session")
                                if (backend?.team?.mode === "team") {
                                    if (typeof backend?.askTeamQuestion === "function") backend.askTeamQuestion(question)
                                } else backend.send(question)
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                visible: !!root.trace.run_id
                spacing: 6
                ActionButton {
                    objectName: "databaseTracePinQuestion"
                    visible: backend?.team?.mode !== "team"
                    text: I18n.t("收藏问题")
                    glyph: "pin"
                    quiet: true
                    enabled: !!root.trace.question
                    onClicked: root.pinSavedQuestion()
                }
                ActionButton {
                    objectName: "databaseTraceSaveExample"
                    visible: root.manager.supportsExamples && !!(root.activeFrame.sql || root.trace.sql)
                    enabled: backend?.team?.mode === "team" || root.manager.scopeWritable(root.trace.scope || "session")
                    text: I18n.t("存为标准范例")
                    quiet: true
                    onClicked: root.openExampleFromTrace()
                }
                Item { Layout.fillWidth: true }
            }
            ColumnLayout {
                objectName: "databaseDiagnosis"
                Layout.fillWidth: true
                visible: !!root.diagnosisSummary
                spacing: 5
                property bool expanded: false
                Text {
                    objectName: "databaseTraceDiagnosisToggle"
                    text: parent.expanded ? I18n.t("收起诊断摘要") : I18n.t("诊断摘要")
                    color: Theme.accent
                    font.pixelSize: Theme.font(11)
                    font.weight: Font.DemiBold
                    MouseArea { anchors.fill: parent; onClicked: parent.parent.expanded = !parent.parent.expanded }
                }
                Text {
                    visible: parent.expanded
                    Layout.fillWidth: true
                    text: root.diagnosisSummary
                    color: Theme.muted
                    font.pixelSize: Theme.font(11)
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
            }
            Repeater {
                model: ["rule", "description"].filter(k => !!root.trace[k + "_proposal"])
                delegate: DatabaseProposalCard {
                    required property string modelData
                    manager: root.manager
                    trace: root.trace
                    kind: modelData
                    Layout.fillWidth: true
                }
            }
        }
    }
}
