import QtQuick
import "DatabaseStatus.js" as Status
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: library
    required property var manager
    required property bool canEdit
    signal addRequested(var button, string scope, string key)
    signal previewRequested(var file)
    property var target: null
    property var savedQuestions: []
    property var starterQuestions: []
    property var sources: []
    property string sourceFilter: ""
    readonly property var extraScopes: manager?.extraScopes || []
    readonly property bool draggingFile: session.receiving || project.receiving || globalSection.receiving
    onDraggingFileChanged: if (draggingFile && menu.selecting) menu.close()
    readonly property string owner: manager.traceSession + "/" + manager.workspaceScopeId
    onOwnerChanged: {
        menu.close()
        target = null
        sourceFilter = ""
        Qt.callLater(library.resetLists)
    }
    function title(scope) {
        return scope === "session" ? I18n.t("当前会话") : scope === "project" ? I18n.t("当前项目") : I18n.t("全局")
    }
    function description(scope) {
        if (scope === "session") return I18n.t("仅在当前对话中使用，删除对话时自动清理")
        if (scope === "project") return I18n.t("同一项目下的对话共享，不同项目互不干扰")
        const extra = library.extraScopes.find(item => String(item.scope || item.id || "") === scope)
        if (extra) return I18n.t(extra.description || "由团队或外部数据库提供的共享资料范围")
        return I18n.t("所有启用数据库的本地对话通用")
    }
    function editable(section) {
        if (!canEdit || !section || (section.scope === "project" && !section.key)) return false
        if (typeof manager.scopeWritable === "function") return !!manager.scopeWritable(section.scope)
        return section.scope !== "project" || !!section.key
    }
    function sameItem(a, b) {
        return !!a && !!b && a.scope === b.scope && a.key === b.key && a.kind === b.kind && a.uid === b.uid
    }
    function reload() {
        session.reload()
        project.reload()
        globalSection.reload()
        for (let i = 0; i < extraSections.count; ++i) extraSections.itemAt(i)?.reload()
        const projectId = manager.workspaceScopeId
        savedQuestions = (projectId ? manager.listSavedQuestions("project", projectId) : [])
            .concat(manager.listSavedQuestions("global", "global"))
        const starters = []
        const labels = []
        const sections = [session, project, globalSection]
        for (let i = 0; i < extraSections.count; ++i) sections.push(extraSections.itemAt(i))
        for (const section of sections) {
            if (!section) continue
            for (const row of section.rows) {
                if (row.kind !== "table" || row.item.state !== "ready") continue
                for (const question of row.item.starters || [])
                    if (question && !starters.some(q => q.question === question && q.source_id === row.uid && q.scope === section.scope))
                    {
                        const key = JSON.stringify([section.scope, row.uid])
                        const name = row.item.source_name || row.item.display_name || row.item.name || row.item.filename || row.uid
                        if (!labels.some(source => source.key === key)) labels.push({key, name})
                        starters.push({question, scope: section.scope, source_id: row.uid, source_name: name, key})
                    }
            }
        }
        sources = labels
        if (labels.length < 2 || !labels.some(source => source.key === sourceFilter)) sourceFilter = ""
        starterQuestions = starters
    }
    function resetLists() {
        reload()
        session.scrollToTop()
        project.scrollToTop()
        globalSection.scrollToTop()
        for (let i = 0; i < extraSections.count; ++i) extraSections.itemAt(i)?.scrollToTop()
    }
    function refresh() {
        for (const [scope, key] of [["session", manager.sessionId], ["project", manager.workspaceScopeId], ["global", "global"]])
            if (key) manager.refreshSources(scope, key)
        for (const item of library.extraScopes) {
            const scope = String(item.scope || item.id || "")
            const key = String(item.scope_id || item.key || item.id || "")
            if (scope && key) manager.refreshSources(scope, key)
        }
        reload()
    }
    function open(r) {
        if (["synonym", "example"].includes(r.kind) && (!editable(r) || manager.engineVersionMismatch)) return
        if (r.kind === "synonym") {
            synonymDialog.openFor(r.item, r.scope, r.key)
        } else if (r.kind === "example") {
            exampleDialog.openFor(r.item, r.scope, r.key)
        } else if (r.kind !== "rule") {
            const file = manager.previewSource(r.scope, r.key, r.kind, r.uid)
            if (file.path) previewRequested(file)
        } else if (editable(r) && !manager.engineVersionMismatch) {
            target = r
            actions.edit(r.item)
        }
    }
    function deleteKnowledge(row, kind) {
        const item = row?.item || ({})
        if (typeof manager.deleteKnowledge === "function") manager.deleteKnowledge(row.scope, row.key, kind, item.id)
        else if (kind === "synonym" && typeof manager.deleteSynonym === "function") manager.deleteSynonym(row.scope, row.key, item.id, item.revision)
        else if (kind === "example" && typeof manager.deleteExample === "function") manager.deleteExample(row.scope, row.key, item.id, item.revision)
    }
    function useSavedQuestion(row) {
        const question = String(row?.question || row?.text || "").trim()
        if (!question) return
        manager.stageStarter(question, row.source_id || "", row.source_scope || row.scope || "project", row.source_name || "")
        backend.send(question)
    }
    function deleteSavedQuestion(row) {
        if (typeof manager.deleteSavedQuestion === "function") manager.deleteSavedQuestion(row.scope || "project", row.scope_id || manager.workspaceScopeId, row.id || row.question)
    }
    DatabaseSourceActions {
        id: actions
        manager: library.manager
        scope: library.target?.scope || ""
        scopeId: library.target?.key || ""
        writable: !!library.target && library.editable(library.target) && !manager.engineVersionMismatch
    }
    DatabaseSynonymDialog { id: synonymDialog; manager: library.manager }
    DatabaseExampleDialog { id: exampleDialog; manager: library.manager }
    FloatingMenu {
        id: menu
        objectName: "databaseSourceMenu"
        focus: true
        modal: true
        dim: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        // Keep the originating row highlighted throughout the popup animation.
        // QVariant maps can be rewrapped on every access and on engine refresh.
        property bool selecting: false
        onClosed: selecting = false
        readonly property string kind: library.target?.kind || ""
        ContextAction {
            objectName: "databaseRevealSource"
            visible: menu.kind === "table" || menu.kind === "document"
            text: I18n.t("在文件管理器中打开")
            glyph: "folder"
            onTriggered: {
                const row = library.target
                if (row) library.manager.revealSource(row.scope, row.key, row.kind, row.uid)
            }
        }
        ContextAction {
            objectName: "databaseMenuRebuild"
            visible: menu.kind === "table" && actions.writable
            text: I18n.t("刷新重建")
            glyph: "refresh"
            onTriggered: actions.rebuild(library.target.item)
        }
        ContextAction {
            objectName: "databaseMenuDescription"
            visible: menu.kind === "table" && actions.writable && library.manager.supportsKnowledge
                     && library.target.item.state === "ready"
                     && (library.target.item.tables || []).some(t => t.columns?.length)
            text: I18n.t("编辑字段说明")
            glyph: "edit"
            onTriggered: actions.describe(library.target.item)
        }
        ContextAction {
            objectName: "databaseDocumentReplace"
            visible: menu.kind === "document" && actions.writable
            text: I18n.t("替换文档")
            onTriggered: actions.replace(library.target.item)
        }
        ContextAction {
            visible: menu.kind === "rule" && actions.writable
            text: I18n.t("编辑规则")
            onTriggered: actions.edit(library.target.item)
        }
        ContextAction {
            objectName: "databaseMenuEditSynonym"
            visible: menu.kind === "synonym" && actions.writable
            text: I18n.t("编辑同义词")
            glyph: "edit"
            onTriggered: synonymDialog.openFor(library.target.item, library.target.scope, library.target.key)
        }
        ContextAction {
            objectName: "databaseMenuEditExample"
            visible: menu.kind === "example" && actions.writable
            text: I18n.t("编辑问答范例")
            glyph: "edit"
            onTriggered: exampleDialog.openFor(library.target.item, library.target.scope, library.target.key)
        }
        ContextAction {
            objectName: "databaseMenuDelete"
            visible: actions.writable && menu.kind !== "synonym" && menu.kind !== "example"
            destructive: true
            glyph: "trash"
            text: menu.kind === "table" ? I18n.t("删除数据源") : menu.kind === "document" ? I18n.t("删除文档") : I18n.t("删除")
            onTriggered: actions.remove(library.target.item, menu.kind)
        }
        ContextAction {
            objectName: "databaseMenuDeleteSynonym"
            visible: menu.kind === "synonym" && actions.writable
            destructive: true
            glyph: "trash"
            text: I18n.t("删除同义词")
            onTriggered: library.deleteKnowledge(library.target, "synonym")
        }
        ContextAction {
            objectName: "databaseMenuDeleteExample"
            visible: menu.kind === "example" && actions.writable
            destructive: true
            glyph: "trash"
            text: I18n.t("删除问答范例")
            onTriggered: library.deleteKnowledge(library.target, "example")
        }
    }
    Component.onCompleted: refresh()
    Connections {
        target: library.manager
        function onSourcesChanged() { Qt.callLater(library.reload) }
        function onKnowledgeChanged() { Qt.callLater(library.reload) }
        function onInstalledChanged() { Qt.callLater(library.reload) }
        function onSavedQuestionsChanged() { Qt.callLater(library.reload) }
    }

    Text {
        id: warning
        visible: !!library.manager.unavailableReason || !library.canEdit
        width: parent.width
        padding: 12
        text: I18n.t(library.manager.unavailableReason || "当前对话已关闭数据库，打开上方开关即可继续查数。")
        color: library.manager.unavailableReason ? Theme.danger : Theme.muted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.font(11)
        wrapMode: Text.Wrap
    }
    Flickable {
        id: savedBar
        objectName: "databaseSavedQuestions"
        visible: library.savedQuestions.length > 0 || library.starterQuestions.length > 0
        x: 12
        y: warning.visible ? warning.height : 0
        width: parent.width - 24
        height: visible ? Math.min(contentHeight, Theme.control(150)) : 0
        clip: true
        contentWidth: width
        contentHeight: questionBar.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        Column {
            id: questionBar
            width: savedBar.width - 10
            spacing: 4
            Text {
                visible: library.savedQuestions.length > 0
                text: I18n.t("常用问题")
                color: Theme.muted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(11)
            }
            Repeater {
                model: library.savedQuestions
                delegate: QuestionButton {
                    objectName: "databaseSavedQuestion_" + index
                    TapHandler {
                        enabled: parent.enabled
                        acceptedButtons: Qt.RightButton
                        onTapped: library.deleteSavedQuestion(parent.modelData)
                    }
                }
            }
            Text {
                visible: library.starterQuestions.length > 0
                text: I18n.t("推荐提问")
                color: Theme.muted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(11)
            }
            Flow {
                width: parent.width
                spacing: 4
                visible: library.sources.length >= 2
                Repeater {
                    model: library.sources.length >= 2 ? [{key: "", name: I18n.t("全部")}].concat(library.sources) : []
                    delegate: ActionButton {
                        required property var modelData
                        required property int index
                        objectName: "databaseSourceFilter_" + index
                        text: modelData.name
                        hint: text
                        primary: library.sourceFilter === modelData.key
                        width: Math.min(parent.width, chipText.implicitWidth + 16)
                        height: Theme.control(25)
                        contentItem: Text {
                            id: chipText
                            text: parent.text
                            color: parent.textColor
                            font.family: Theme.fontFamily; font.pixelSize: Theme.font(11)
                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                            textFormat: Text.PlainText; elide: Text.ElideMiddle
                        }
                        onClicked: library.sourceFilter = modelData.key
                    }
                }
            }
            Repeater {
                model: library.starterQuestions
                delegate: QuestionButton {
                    objectName: "databaseStarter_" + index
                    visible: !library.sourceFilter || modelData.key === library.sourceFilter
                }
            }
        }
    }
    component QuestionButton: ActionButton {
        id: questionButton
        required property var modelData
        required property int index
        width: questionBar.width
        height: Math.max(Theme.control(28), questionText.implicitHeight + 8)
        enabled: library.canEdit && !library.manager.unavailableReason
        text: String(modelData.question || modelData.text || "").replace(/\s+/g, " ")
        hint: (badge.visible ? badge.text + " " : "") + text
        quiet: true
        onClicked: library.useSavedQuestion(modelData)
        contentItem: RowLayout {
            spacing: 6
            Text {
                id: badge
                objectName: "databaseSourceBadge_" + questionButton.index
                visible: !!questionButton.modelData.source_name
                text: "[" + (questionButton.modelData.source_name || "") + "]"
                Layout.maximumWidth: questionButton.width * 0.38
                textFormat: Text.PlainText; elide: Text.ElideMiddle
                font.family: Theme.fontFamily; font.pixelSize: Theme.font(10); color: Theme.accent
            }
            Text {
                id: questionText
                objectName: questionButton.objectName + "_text"
                Layout.fillWidth: true
                text: questionButton.text
                textFormat: Text.PlainText; wrapMode: Text.Wrap
                maximumLineCount: 2; elide: Text.ElideRight
                font.family: Theme.fontFamily; font.pixelSize: Theme.font(12); color: Theme.ink
            }
        }
    }
    SplitView {
        id: split
        objectName: "databaseLibrarySplit"
        anchors.fill: parent
        anchors.topMargin: (warning.visible ? warning.height : 0) + savedBar.height
        orientation: Qt.Vertical
        handle: Rectangle {
            id: grip
            objectName: "databaseScopeHandle"
            implicitHeight: 11
            color: Theme.surface
            readonly property bool active: SplitHandle.pressed || SplitHandle.hovered
            Rectangle { width: parent.width; height: 1; anchors.verticalCenter: parent.verticalCenter; color: Theme.line }
            Rectangle {
                width: Theme.control(32); height: 3; radius: 2; anchors.centerIn: parent
                color: grip.active ? Theme.accent : Theme.muted
                opacity: grip.active ? 1 : 0.55
            }
            HoverHandler { cursorShape: Qt.SplitVCursor }
        }
        ScopePane { id: session; scope: "session"; key: library.manager.sessionId }
        ScopePane { id: project; scope: "project"; key: library.manager.workspaceScopeId }
        ScopePane { id: globalSection; scope: "global"; key: "global"; SplitView.fillHeight: !library.extraScopes.length }
        Repeater {
            id: extraSections
            model: library.extraScopes
            delegate: ScopePane {
                required property var modelData
                required property int index
                Component.onCompleted: reload()
                scope: String(modelData.scope || "")
                key: String(modelData.scope_id || modelData.key || "")
                labelOverride: String(modelData.title || modelData.name || scope)
                SplitView.fillHeight: index === library.extraScopes.length - 1
            }
        }
    }

    component ScopePane: Item {
        id: section
        required property string scope
        required property string key
        property string labelOverride: ""
        property var rows: []
        readonly property bool receiving: drop.containsDrag
        readonly property bool globalScope: scope === "global"
        readonly property string label: labelOverride || library.title(scope)
        readonly property string objectToken: ["session", "project", "global"].includes(scope)
            ? scope : encodeURIComponent(scope) + "/" + encodeURIComponent(key)
        objectName: "databaseScope_" + objectToken
        clip: true
        // Compact until resized. Only the file rows scroll, keeping each drop target accessible.
        implicitHeight: Math.min(split.height * 0.42, header.height + Math.max(2, rows.length) * Theme.control(28) + 4)
        SplitView.minimumHeight: Math.min(header.height + Theme.control(30), Math.max(0, (split.height - 22) / 3))
        function scrollToTop() { list.positionViewAtBeginning() }
        function reload() {
            const entries = []
            function append(kind, items) {
                for (const item of items) {
                    const uid = kind === "table" ? item.source_id : item.id || item.doc_id || item.document_id
                    if (uid) entries.push({scope: section.scope, key: section.key, kind, uid, item})
                }
            }
            append("table", library.manager.sourcesFor(scope, key))
            if (library.manager.supportsDocuments) append("document", library.manager.documentsFor(scope, key))
            if (library.manager.supportsKnowledge) append("rule", library.manager.rulesFor(scope, key))
            if (library.manager.supportsSynonyms && typeof library.manager.synonymsFor === "function") append("synonym", library.manager.synonymsFor(scope, key))
            if (library.manager.supportsExamples && typeof library.manager.examplesFor === "function") append("example", library.manager.examplesFor(scope, key))
            if (menu.selecting && library.target?.scope === scope) {
                const next = entries.find(entry => library.sameItem(entry, library.target))
                if (next) library.target = next
                else menu.close()
            }
            rows = entries
        }

        RowLayout {
            id: header
            x: 16
            width: parent.width - 20
            height: Math.max(Theme.control(32), implicitHeight)
            spacing: 7
            Text {
                HoverHandler { id: headingHover }
                HoverTip { active: headingHover.hovered && !menu.selecting && !library.draggingFile; text: library.description(section.scope) }
                text: section.label
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(12)
                font.weight: Font.DemiBold
                color: Theme.ink
            }
            Text {
                text: section.rows.length
                font.family: Theme.fontFamily
                font.pixelSize: Theme.font(11)
                color: Theme.muted
            }
            Item { Layout.fillWidth: true }
            ActionButton {
                objectName: section.globalScope ? "databaseGlobalAddButton" : section.scope === "session" ? "databaseSessionAddButton" : section.scope === "project" ? "databaseProjectAddButton" : "databaseExtraAddButton_" + section.objectToken
                Layout.preferredHeight: Theme.control(28)
                text: I18n.t(library.manager.supportsDocuments ? "添加资料" : "添加表格")
                glyph: "plus"
                quiet: true
                enabled: library.editable(section)
                onClicked: library.addRequested(this, section.scope, section.key)
            }
        }
        Text {
            visible: !section.rows.length
            anchors.top: header.bottom
            leftPadding: 16
            height: Theme.control(28)
            verticalAlignment: Text.AlignVCenter
            text: I18n.t("暂无资料")
            font.family: Theme.fontFamily
            font.pixelSize: Theme.font(11)
            color: Theme.muted
        }
        ListView {
            id: list
            objectName: "databaseLibraryList_" + section.objectToken
            anchors { top: header.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            currentIndex: -1
            cacheBuffer: Math.max(0, Math.ceil(height / 2))
            reuseItems: true
            ScrollBar.vertical: ScrollBar {}
            // Retain the delegates and scroll position when only status or progress changes.
            model: section.rows.length
            delegate: AbstractButton {
                id: entry
                required property int index
                readonly property var row: section.rows[index] || ({})
                readonly property var record: row.item || ({})
                readonly property string kind: row.kind || ""
                readonly property string title: kind === "synonym" ? ((record.synonym || "") + " → " + (record.canonical || ""))
                    : kind === "example" ? (record.question || record.title || "")
                    : record.display_name || record.title || record.name || record.filename || record.path || row.uid || ""
                objectName: "databaseLibrary_" + section.objectToken + "_" + kind + "_" + row.uid
                width: list.width
                implicitHeight: Math.max(Theme.control(28), contentItem.implicitHeight + 6)
                leftPadding: 16
                rightPadding: 12
                verticalPadding: 0
                hoverEnabled: true
                readonly property string status: kind === "table" ? Status.statusText(record, I18n)
                    : kind === "rule" ? record.content || record.desc || ""
                    : kind === "synonym" ? (record.table_name ? record.table_name + (record.column_name ? " · " + record.column_name : "") : I18n.t("同义词"))
                    : kind === "example" ? I18n.t("已确认范例")
                    : I18n.t(record.state === "ready" ? "已就绪" : record.state || "")
                Accessible.name: title + " · " + status
                onClicked: library.open(row)
                function context(x, y) {
                    library.target = row
                    menu.selecting = true
                    menu.openAt(mapToItem(menu.parent, x, y))
                }
                Keys.onMenuPressed: context(12, height)
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_F10 && event.modifiers & Qt.ShiftModifier) {
                        context(12, height)
                        event.accepted = true
                    }
                }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: point => entry.context(point.position.x, point.position.y)
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                HoverTip { active: entry.hovered && !menu.selecting && !library.draggingFile; text: entry.title + (entry.status ? "\n" + entry.status : "") }
                background: Rectangle {
                    color: menu.selecting ? (library.sameItem(entry.row, library.target) ? Theme.hover : "transparent")
                        : library.draggingFile ? "transparent"
                        : entry.down ? Theme.accentBg : entry.hovered || entry.visualFocus ? Theme.hover : "transparent"
                }
                contentItem: RowLayout {
                    spacing: 7
                    FileArtwork {
                        visible: entry.kind === "table" || entry.kind === "document"
                        fileName: entry.title
                        Layout.preferredWidth: Theme.icon(15)
                        Layout.preferredHeight: Theme.icon(15)
                    }
                    Glyph {
                        visible: entry.kind === "rule" || entry.kind === "synonym" || entry.kind === "example"
                        name: entry.kind === "synonym" ? "link-bold" : entry.kind === "example" ? "check" : "tool-badge-list"
                        color: Theme.accent
                        Layout.preferredWidth: Theme.icon(15)
                        Layout.preferredHeight: Theme.icon(15)
                    }
                    Text {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: entry.title
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.font(12)
                        color: entry.kind === "rule" && entry.record.enabled === false ? Theme.muted : Theme.ink
                    }
                    Text {
                        visible: entry.kind === "table" && (entry.record.state !== "ready" || !!entry.record.pending_rebuild)
                        text: entry.status
                        textFormat: Text.PlainText
                        color: entry.record.state === "failed" ? Theme.danger : Theme.muted
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.font(10)
                    }
                }
            }
        }
        DatabaseDropArea {
            id: drop
            objectName: section.globalScope ? "databaseLibraryGlobalDropArea" : section.scope === "session" ? "databaseSessionDropArea" : section.scope === "project" ? "databaseProjectDropArea" : "databaseExtraDropArea_" + section.objectToken
            enabled: library.editable(section)
            anchors.fill: parent
            manager: library.manager
            scope: section.scope
            scopeId: section.key
            Rectangle {
                visible: drop.containsDrag
                anchors.fill: parent
                anchors.margins: 2
                radius: 7
                color: Theme.accentBg
                Text {
                    width: parent.width - 20
                    anchors.centerIn: parent
                    horizontalAlignment: Text.AlignHCenter
                    text: I18n.t("松开以添加至「%1」").arg(section.label)
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.font(12)
                    font.weight: Font.DemiBold
                    color: Theme.accent
                    elide: Text.ElideRight
                }
            }
        }
    }
}
