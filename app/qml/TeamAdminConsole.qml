import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    objectName: "teamAdminConsole"
    property var team: backend.team
    visible: !!team?.isAdmin
    spacing: 12
    property var dataSets: ({})
    property string password: ""
    property int tab: 0
    readonly property var users: dataSets.users || []
    readonly property var groups: dataSets.groups || []
    readonly property var projects: dataSets.projects || []
    readonly property var sources: dataSets.sources || []
    readonly property var grants: dataSets.grants || []
    readonly property var proposals: dataSets.proposals || []
    readonly property var tabs: [I18n.t("成员与分组"), I18n.t("权限策略"), I18n.t("团队资料与知识"),
                                I18n.t("成员建议审批"), I18n.t("操作审计日志")]
    function label(rows, id) {
        const r = rows.find(row => row.id === id)
        return r?.username || r?.name || id || ""
    }
    function refresh() {
        if (!team?.isAdmin) return
        team.loadAdminUsers()
        team.loadAdminGroups()
        team.loadAdminProjects()
        team.loadAdminSources()
        team.loadAclGrants()
        team.loadAdminKnowledge()
        team.loadAdminProposals()
        team.loadAuditLogs(action.text.trim(), actor.text.trim())
    }
    function effective() {
        if (who.key) team.loadEffectivePermissions(who.key)
    }
    Connections {
        target: root.team
        function onReceived(name, result) {
            if (!root.team.isAdmin) return
            if (name === "userCreated") username.clear()
            if (name === "groupCreated") groupName.clear()
            if (name === "review") reason.clear()
            if (name === "effective") {
                const tree = []
                function node(row, depth) {
                    tree.push({title: "    ".repeat(depth) + row.name, reason: row.reason, allowed: row.allowed})
                    for (const child of row.sources || row.tables || []) node(child, depth + 1)
                }
                for (const project of result.projects) node(project, 0)
                permissions.model = tree
            } else if (result.items) {
                const previousGroup = group.key
                root.dataSets = Object.assign({}, root.dataSets, {[name]: result.items})
                if (name === "groups" && previousGroup)
                    group.currentIndex = Math.max(0, result.items.findIndex(r => r.id === previousGroup))
            } else if (name === "password") {
                root.password = result.initial_password
                root.team.loadAdminUsers()
            } else if (name === "roleChanged") root.team.loadAdminUsers()
            else if (name === "groupChanged") { root.team.loadAdminGroups(); root.effective() }
            else if (name === "grantChanged") { root.team.loadAclGrants(); root.effective() }
            else if (name === "projectCreated") root.team.loadAdminProjects()
            else if (name === "sourceCreated") root.team.loadAdminSources()
            else if (name === "knowledgeSaved" || name === "review") root.team.loadAdminKnowledge()
        }
    }
    Component.onCompleted: refresh()
    onTabChanged: {
        password = ""
        if (tab === 1) effective()
        if (tab === 3) team.loadAdminProposals()
        if (tab === 4) team.loadAuditLogs(action.text.trim(), actor.text.trim())
    }
    component Caption: Text {
        font.family: Theme.fontFamily
        font.pixelSize: Theme.font(12)
        color: Theme.ink
        textFormat: Text.PlainText
        elide: Text.ElideRight
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    component Choice: Picker {
        property var rows: []
        readonly property var selected: rows[currentIndex] || ({})
        readonly property string key: selected.id || ""
        plainText: true
        model: rows.map(r => r.username || r.name || r.title || r.question || r.synonym || r.content || r.id)
        Layout.fillWidth: true
        Layout.minimumWidth: 65
        Layout.preferredWidth: 125
    }
    component Field: TextField {
        Layout.fillWidth: true
        Layout.preferredWidth: 130
        Layout.minimumWidth: 55
        color: Theme.ink
        placeholderTextColor: Theme.muted
        background: Rectangle { color: Theme.surface; radius: 7; border.color: Theme.line }
    }
    component Rows: ListView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        cacheBuffer: 0
        spacing: 4
        ScrollBar.vertical: ScrollBar {}
    }
    RowLayout {
        Caption { text: I18n.t("团队管理台") + "   ·   " + root.team.teamName; font.pixelSize: Theme.font(17); font.bold: true }
        ActionButton { text: I18n.t("刷新"); onClicked: root.refresh() }
    }
    GridLayout {
        Layout.fillWidth: true
        columns: width < 680 ? 3 : 5
        Repeater {
            model: root.tabs
            ActionButton {
                required property int index
                required property string modelData
                objectName: "teamAdminTab" + index
                Layout.fillWidth: true
                text: modelData
                primary: root.tab === index
                onClicked: root.tab = index
            }
        }
    }
    StackLayout {
        currentIndex: root.tab
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.control(530)
        ColumnLayout {
            RowLayout {
                Field { id: username; objectName: "teamNewMemberName"; placeholderText: I18n.t("用户名") }
                ActionButton {
                    objectName: "teamCreateMember"
                    text: I18n.t("创建成员")
                    enabled: !!username.text.trim()
                    onClicked: root.team.createTeamUser({username: username.text.trim()})
                }
            }
            RowLayout {
                visible: !!root.password
                Caption { text: I18n.t("初始密码") }
                Field { id: secret; readOnly: true; text: root.password }
                ActionButton { text: I18n.t("复制"); onClicked: { secret.selectAll(); secret.copy(); secret.deselect() } }
                ActionButton { text: I18n.t("关闭"); onClicked: root.password = "" }
            }
            Rows {
                model: root.users
                delegate: RowLayout {
                    required property var modelData
                    width: ListView.view.width - 10
                    Caption { text: modelData.username + " · " + (modelData.role === "member" ? I18n.t("成员") : modelData.role === "admin" ? I18n.t("管理员") : I18n.t("超级管理员")) }
                    ActionButton {
                        visible: root.team.isSuperadmin && modelData.role !== "superadmin"
                        text: modelData.role === "member" ? I18n.t("设为管理员") : I18n.t("设为成员")
                        onClicked: root.team.updateUserRole(modelData.id, modelData.role === "member" ? "admin" : "member")
                    }
                    ActionButton {
                        text: I18n.t("重置密码")
                        visible: modelData.role === "member" || root.team.isSuperadmin && modelData.role === "admin"
                        onClicked: root.team.resetUserPassword(modelData.id)
                    }
                }
            }
            RowLayout {
                Field { id: groupName; placeholderText: I18n.t("分组名称") }
                ActionButton { text: I18n.t("创建分组"); enabled: !!groupName.text.trim(); onClicked: root.team.createTeamGroup(groupName.text.trim()) }
            }
            RowLayout {
                Choice { id: group; rows: root.groups }
                ActionButton { text: I18n.t("删除分组"); enabled: !!group.key; destructive: true; onClicked: root.team.deleteTeamGroup(group.key) }
            }
            RowLayout {
                Choice { id: member; rows: root.users }
                ActionButton {
                    readonly property bool included: !!group.selected.members?.includes(member.key)
                    text: included ? I18n.t("移出分组") : I18n.t("加入分组")
                    enabled: !!group.key && !!member.key
                    onClicked: root.team.setGroupMember(group.key, member.key, !included)
                }
            }
            Caption { text: (group.selected.members || []).map(uid => root.label(root.users, uid)).join(", ") }
        }
        ColumnLayout {
            RowLayout {
                Choice { id: subject; model: [I18n.t("所有人"), I18n.t("用户组"), I18n.t("成员")] }
                Choice { id: principal; visible: subject.currentIndex > 0; rows: subject.currentIndex === 1 ? root.groups : root.users }
                Choice { id: effect; model: [I18n.t("允许"), I18n.t("拒绝")] }
            }
            RowLayout {
                Choice { id: level; model: [I18n.t("项目"), I18n.t("数据源"), I18n.t("数据表")] }
                Choice { id: resource; rows: level.currentIndex === 0 ? root.projects : root.sources }
                Choice { id: table; visible: level.currentIndex === 2; model: resource.selected.tables || [] }
                ActionButton {
                    text: I18n.t("授权")
                    enabled: !!resource.key && (!subject.currentIndex || !!principal.key) && (level.currentIndex !== 2 || !!table.currentText)
                    onClicked: root.team.addAclGrant({
                        subject_type: ["everyone", "group", "user"][subject.currentIndex],
                        subject_id: subject.currentIndex ? principal.key : "",
                        resource_type: ["project", "source", "table"][level.currentIndex],
                        resource_id: resource.key, table_name: level.currentIndex === 2 ? table.currentText : "",
                        effect: effect.currentIndex ? "deny" : "allow"})
                }
            }
            Rows {
                model: root.grants
                delegate: RowLayout {
                    required property var modelData
                    width: ListView.view.width - 10
                    Caption { text: (modelData.subject_type === "everyone" ? I18n.t("所有人") : root.label(modelData.subject_type === "group" ? root.groups : root.users, modelData.subject_id))
                                    + " · " + root.label(modelData.resource_type === "project" ? root.projects : root.sources, modelData.resource_id)
                                    + " " + modelData.table_name + " · " + (modelData.effect === "deny" ? I18n.t("拒绝") : I18n.t("允许")) }
                    ActionButton { text: I18n.t("撤销"); onClicked: root.team.deleteAclGrant(modelData.id) }
                }
            }
            RowLayout {
                Choice { id: who; rows: root.users; onActivated: root.effective() }
                ActionButton { text: I18n.t("查看生效权限"); onClicked: root.effective() }
            }
            Rows {
                id: permissions
                delegate: Text {
                    required property var modelData
                    width: ListView.view.width - 10
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                    color: modelData.allowed ? Theme.accent : Theme.danger
                    text: modelData.title + " · " + (modelData.allowed ? I18n.t("允许") : I18n.t("拒绝")) + " · " + modelData.reason
                }
            }
        }
        ColumnLayout {
            RowLayout {
                Field { id: projectName; placeholderText: I18n.t("项目名称") }
                ActionButton { text: I18n.t("新建项目"); enabled: !!projectName.text.trim(); onClicked: root.team.createTeamProject(projectName.text.trim()) }
            }
            RowLayout {
                Choice { id: project; rows: root.projects }
                Field { id: sourceName; placeholderText: I18n.t("数据源名称") }
                Choice { id: format; model: ["CSV", "SQLite"] }
            }
            RowLayout {
                Field { id: path; placeholderText: I18n.t("服务器导入目录中的文件路径") }
                ActionButton { text: I18n.t("接入数据源"); enabled: !!project.key && !!path.text.trim() && !!sourceName.text.trim()
                    onClicked: root.team.onboardTeamSource({project_id: project.key, name: sourceName.text.trim(), kind: format.currentText.toLowerCase(), path: path.text.trim()}) }
            }
            RowLayout {
                Choice { id: source; rows: root.sources }
                Choice { id: kind; objectName: "teamKnowledgeKind"; model: [I18n.t("业务规则"), I18n.t("字段说明"), I18n.t("同义词"), I18n.t("问答范例")] }
                Choice { id: relation; model: source.selected.tables || []; onCurrentTextChanged: references.text = currentText }
            }
            Field {
                id: references
                objectName: "teamExampleTables"
                visible: kind.currentIndex === 3
                placeholderText: I18n.t("引用表（用逗号分隔）")
                Component.onCompleted: text = relation.currentText
                readonly property var tables: text.split(",").map(s => s.trim()).filter(Boolean)
            }
            Field { id: title; placeholderText: [I18n.t("规则标题"), I18n.t("字段（可选）"), I18n.t("常用说法"), I18n.t("问题")][kind.currentIndex] || "" }
            Field { id: content; placeholderText: [I18n.t("规则内容"), I18n.t("说明"), I18n.t("标准名称"), "SQL"][kind.currentIndex] || "" }
            RowLayout {
                CheckBox { id: verified; visible: kind.currentIndex === 3; text: I18n.t("已核实 SQL 和引用表"); palette.windowText: Theme.ink }
                Item { Layout.fillWidth: true }
                ActionButton {
                    primary: true
                    text: I18n.t("发布团队知识")
                    enabled: !!source.key && !!relation.currentText && !!content.text.trim()
                             && (kind.currentIndex === 1 || !!title.text.trim())
                             && (kind.currentIndex !== 3 || (verified.checked && references.tables.length > 0))
                    onClicked: {
                        const fields = [{kind:"rule", title:title.text, content:content.text},
                            {kind:"description", column_name:title.text, content:content.text},
                            {kind:"synonym", synonym:title.text, canonical:content.text},
                            {kind:"example", question:title.text, sql:content.text, verified_by_user:verified.checked, referenced_tables:references.tables}]
                        root.team.saveAdminKnowledge(Object.assign({logical_source_id:source.key, table_name:relation.currentText}, fields[kind.currentIndex]))
                        verified.checked = false
                    }
                }
            }
            Rows {
                model: root.dataSets.knowledge || []
                delegate: RowLayout {
                    required property var modelData
                    width: ListView.view.width - 10
                    Caption { text: root.label(root.sources, modelData.logical_source_id) + " · " + (modelData.title || modelData.synonym || modelData.question || modelData.table_name) + " · " + (modelData.content || modelData.sql || modelData.canonical) }
                    ActionButton { text: I18n.t("删除"); onClicked: root.team.deleteAdminKnowledge(modelData.id) }
                }
            }
        }
        ColumnLayout {
            Choice {
                id: proposal
                objectName: "teamProposalChoice"
                rows: root.proposals
                Layout.maximumHeight: Theme.control(44)
                model: rows.map(r => (r.payload?.kind || "") + " · " +
                    (r.payload?.title || r.payload?.question || r.payload?.synonym || r.payload?.table_name || r.id))
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                TextArea {
                    readOnly: true
                    textFormat: TextEdit.PlainText
                    color: Theme.ink
                    placeholderTextColor: Theme.muted
                    background: Rectangle { color: Theme.surface; radius: 7; border.color: Theme.line }
                    wrapMode: TextEdit.WrapAnywhere
                    text: proposal.key ? JSON.stringify(proposal.selected.payload, null, 2) : I18n.t("暂无待审核建议")
                }
            }
            Field { id: reason; placeholderText: I18n.t("驳回原因") }
            RowLayout {
                ActionButton { objectName: "publishProposal"; text: I18n.t("批准并发布"); primary: true; enabled: !!proposal.key; onClicked: root.team.approveProposal(proposal.key) }
                ActionButton { text: I18n.t("驳回"); enabled: !!proposal.key && !!reason.text.trim(); onClicked: root.team.rejectProposal(proposal.key, reason.text.trim()) }
            }
        }
        ColumnLayout {
            RowLayout {
                Field { id: action; placeholderText: I18n.t("动作") }
                Field { id: actor; placeholderText: I18n.t("操作者 ID") }
                ActionButton { text: I18n.t("筛选"); onClicked: root.team.loadAuditLogs(action.text.trim(), actor.text.trim()) }
            }
            Caption { text: I18n.t("时间 · 操作者 · 动作 · 目标 · 结果 · ACL 版本"); font.bold: true }
            Rows {
                model: root.dataSets.audit || []
                delegate: TextEdit {
                    required property var modelData
                    readOnly: true
                    textFormat: TextEdit.PlainText
                    selectByMouse: true
                    width: ListView.view.width - 12
                    color: Theme.ink
                    font.pixelSize: Theme.font(12)
                    wrapMode: TextEdit.WrapAnywhere
                    text: [modelData.ts, modelData.actor_id, modelData.action, modelData.target_type + " " + modelData.target_id,
                           modelData.ok ? I18n.t("成功") : I18n.t("失败"), modelData.acl_revision].join(" · ")
                }
            }
        }
    }
}
