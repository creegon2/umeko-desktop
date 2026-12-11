"""Cowork sidebar grouped by feature (issue #432) in the application window, offscreen.

Offscreen run from source: feature rows, plus and feature menus for 0, 1 and
several instances, rename and delete confirmations, archive menus, scroll
position, folder drops, the content search entry and unchanged coding rows.
Pass an output folder to also save the review screenshots.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software')
os.environ.setdefault('UMEKO_LANGUAGE', 'zh')
os.environ['PI_OFFLINE'] = '1'

from PySide6.QtCore import QMimeData, QObject, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from app.storage import Store
from main import create_application


class Fixture:
    """Conversations shaped like the issue mockup, with real transcript files."""

    def __init__(self, backend, base):
        self.backend, self.cowork, self.base = backend, backend.cowork, base
        self.ids = {}
        self.running = set()

    def folder(self, name):
        path = self.base / name
        path.mkdir(exist_ok=True)
        return str(path.resolve())

    def instance(self, type_id, name, workspace):
        identifier = 'custom-' + uuid.uuid4().hex
        self.cowork.profiles[identifier] = self.cowork._instance(identifier, type_id, (name, name), workspace)
        return identifier

    def session(self, instance, title, **meta):
        identifier = str(uuid.uuid4())
        role = self.cowork.profiles[instance]
        transcript = self.cowork.session_directory(instance) / (identifier + '.jsonl')
        transcript.parent.mkdir(parents=True, exist_ok=True)
        entries = [{'type': 'session', 'id': identifier, 'cwd': role['workspace']},
                   {'type': 'message', 'id': 'u1', 'parentId': None,
                    'message': {'role': 'user', 'content': f'{title}：请按本月预算整理要点。'}},
                   {'type': 'message', 'id': 'a1', 'parentId': 'u1',
                    'message': {'role': 'assistant', 'content': f'已整理「{title}」的要点和预算差异。'}}]
        transcript.write_text(''.join(json.dumps(entry, ensure_ascii=False) + chr(10) for entry in entries), encoding='utf-8')
        self.backend._sessions.append({'id': identifier, 'cowork': instance, 'workspace': role['workspace'],
                                       'title': title, 'file': str(transcript)})
        if meta:
            self.backend.store.data['sessionMeta'][identifier] = meta
        self.ids[title] = identifier
        return identifier

    def build(self):
        cowork = self.cowork
        details = cowork.typeDetails('')
        self.weekly = cowork.saveType(json.dumps({**details, 'name': '周报助手'}))
        self.legal = cowork.saveType(json.dumps({**details, 'name': '法务审阅'}))
        self.study = self.instance('study', '学习助手', self.folder('notes'))
        self.office = self.instance('office', '文档生成', self.folder('docs'))
        self.ocr = self.instance('ocr', '快速 OCR', self.folder('scans'))
        self.knowledge = self.instance('knowledge', '知识库洞察', self.folder('library'))
        self.media = self.instance('media', '图像与视频生成', self.folder('media'))
        self.sales = self.instance('data', '销售数据', self.folder('sales'))
        self.quick = self.instance('data', '数据分析', cowork.default_folder())
        self.papers = self.instance('papers', '论文翻译', self.folder('papers'))
        self.weekly_instance = self.instance(self.weekly, '周报助手', self.folder('weekly'))
        cowork._save()
        # Activity order: newest first.
        self.session(self.study, '线性代数复习')
        self.session(self.office, '部门周报 Word', unread=True)
        for title in ('用户调研纪要整理', '项目进度报告', '客户提案 PPT', '招标文件摘要', '历史会议纪要'):
            self.session(self.office, title)
        self.session(self.ocr, '发票识别')
        self.session(self.knowledge, '竞品资料对比')
        self.session(self.media, '海报生成', lastTurn={'state': 'failed'})
        self.session(self.sales, '销售数据月度分析')
        self.session(self.quick, '预算表核对')
        self.session(self.weekly_instance, '第 49 周周报', unread=True)
        self.session(self.office, '季度汇报 PPT', pinned=True)
        self.session(self.office, '已归档的旧报告', archived=True)
        self.running.add(self.ids['发票识别'])
        original = self.backend._session_flags

        # Running needs a live Pi turn; the fixture marks one conversation as
        # running in the sidebar flags instead of starting a model request.
        def flags(identifier):
            values = original(identifier)
            if identifier in self.running:
                values.update(running=True, outcome='running')
            return values
        self.backend._session_flags = flags
        for type_id in ('ocr', 'media', self.weekly):
            cowork._set_collapsed(type_id, True)
        # A real unsent draft with a title in the knowledge feature.
        cowork.configureTask(self.knowledge, self.folder('library'), '整理访谈要点')
        cowork.refresh_rows()


def run(output=None):
    if output:
        output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='umeko-cowork-sidebar-ui-') as temporary:
        base = Path(temporary).resolve()
        os.environ.update(UMEKO_DATA_DIR=str(base / 'profile'), PI_CODING_AGENT_DIR=str(base / 'agent'))
        store = Store()
        store.data['desktop']['coworkEnabled'] = True
        store.data['ui']['language'] = os.environ['UMEKO_LANGUAGE']
        store.save()
        app, engine, backend = create_application()
        window = engine.rootObjects()[0]
        window.resize(1320, 860)
        cowork = backend.cowork
        notices = []
        engine.warnings.connect(lambda rows: notices.extend(item.toString() for item in rows))

        def items():
            stack = [window.contentItem()]
            while stack:
                item = stack.pop()
                yield item
                stack.extend(item.childItems())

        def find(name):
            hidden = None
            for item in items():
                if item.objectName() == name:
                    if item.isVisible():
                        return item
                    hidden = item
            return hidden

        def visible(name):
            item = find(name)
            return bool(item and item.isVisible())

        def wait(condition, detail, timeout=15):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                QTest.qWait(25)
                value = condition()
                if value:
                    return value
            raise AssertionError((detail, notices[-15:]))

        def center(item):
            return item.mapToScene(item.boundingRect().center()).toPoint()

        def click(name, button=Qt.LeftButton):
            item = wait(lambda: find(name) if visible(name) and find(name).isEnabled() else None, name)
            QTest.mouseMove(window, center(item))
            QTest.qWait(30)
            QTest.mouseClick(window, button, Qt.NoModifier, center(item))

        def hover(name):
            item = wait(lambda: find(name) if visible(name) else None, name)
            QTest.mouseMove(window, center(item))
            return item

        def row(identifier):
            return wait(lambda: find('sidebarRow_' + identifier) if visible('sidebarRow_' + identifier) else None,
                        'row ' + identifier)

        def popup(name):
            item = window.findChild(QObject, name)
            return bool(item and item.property('opened'))

        def menu_open(name):
            # Menus scale in while opening; wait for final item positions.
            wait(lambda: popup(name) and not window.findChild(QObject, name).property('animating'), 'menu ' + name)
            QTest.qWait(40)
            return True

        def close_menus():
            for _ in range(3):
                if not any(popup(name) for name in ('coworkTypeContextMenu', 'coworkInstanceChooser', 'sessionContextMenu',
                                                    'coworkSidebarViewMenu')):
                    break
                QTest.keyClick(window, Qt.Key_Escape)
                QTest.qWait(80)
            wait(lambda: not popup('coworkTypeContextMenu') and not popup('coworkInstanceChooser')
                 and not popup('sessionContextMenu'), 'menus closed')

        def scroll_into_view(identifier):
            view = find('projectList')
            rows = view.property('sidebarRows')
            index = next(i for i, item in enumerate(rows) if item['id'] == identifier)
            top = view.property('originY')
            for item in rows[:index]:
                top += item_height(view, item) + view.property('spacing')
            span = max(0, view.property('contentHeight') - view.height())
            view.setProperty('contentY', view.property('originY') + min(span, max(0, top - view.property('originY') - view.height() / 3)))
            QTest.qWait(80)
            return row(identifier)

        def item_height(view, item):
            from PySide6.QtCore import QMetaObject, Q_ARG, Q_RETURN_ARG
            return QMetaObject.invokeMethod(view, 'rowHeight', Q_RETURN_ARG('QVariant'), Q_ARG('QVariant', item))

        def resize(width, height):
            # Offscreen resizes arrive asynchronously; wait for the real list geometry.
            window.resize(width, height)
            list_view = find('projectList')
            heights = []

            def settled():
                heights.append(list_view.height())
                return window.contentItem().height() == height and len(heights) > 3 and len(set(heights[-4:])) == 1
            wait(settled, 'resize %d' % height)
            QTest.qWait(60)

        def capture(name, keep_pointer=False):
            if output:
                if not keep_pointer:
                    # Park the pointer on the conversation area so no hover tip covers the sidebar.
                    QTest.mouseMove(window, window.contentItem().boundingRect().center().toPoint())
                QTest.qWait(250)
                assert window.grabWindow().save(str(output / name)), name

        try:
            QTest.qWait(400)
            fixture = Fixture(backend, base)
            fixture.build()
            # The fixture's titled draft already switched the window to Cowork.
            wait(lambda: cowork.active, 'Cowork mode')
            backend.openSession(fixture.ids['季度汇报 PPT'])
            wait(lambda: backend._view.id == fixture.ids['季度汇报 PPT'], 'open pinned conversation')
            view = find('projectList')

            # Default layout: grouped by feature, named in the header; no layers icon.
            assert cowork.sidebarView == 'feature'
            assert find('coworkSidebarViewLabel').property('text') == '按功能'
            assert not find('coworkGroupRolesButton')
            assert view.property('groupedCowork')
            features = [item['typeId'] for item in cowork.rows if item['kind'] == 'coworkType']
            assert features == ['study', 'office', 'ocr', 'knowledge', 'media', 'data', fixture.weekly,
                                'papers', fixture.legal], features
            for type_id in ('ocr', 'media', fixture.weekly):
                assert row('cowork-type:' + type_id).property('visible')
            assert visible('coworkFeatureRunning_ocr')
            assert visible('coworkFeatureFailed_media')
            assert find('coworkFeatureCount_' + fixture.weekly).property('text') == '未读'
            assert visible('coworkFeatureLetter_' + fixture.weekly)
            assert find('coworkFeatureCount_office').property('text') == '7'
            unread = fixture.ids['部门周报 Word']
            QTest.qWait(300)

            def unread_parts():
                status = find('sessionStatus_' + unread)
                parts = {item.objectName(): item for item in status.childItems()[0].childItems()}
                return (parts['taskStatusIcon'].isVisible(), parts['taskStatusText'].isVisible(),
                        parts['taskStatusText'].property('text'))
            assert unread_parts() == (False, True, '未读'), unread_parts()
            labels = {item['title']: item.get('instanceLabel') for item in cowork.rows if item['kind'] == 'session'}
            assert labels['销售数据月度分析'] == '销售数据 · sales' and labels['预算表核对'] == '默认目录', labels
            assert find('sidebarLabel_' + fixture.ids['预算表核对']).property('text') == '默认目录'
            assert visible('coworkDraftMark_' + fixture.knowledge)
            assert visible('sidebarRow_cowork-more:office')
            assert find('coworkFeatureNew_office').property('opacity') == 0
            hover('sidebarRow_cowork-type:data')
            wait(lambda: find('coworkFeatureNew_data').property('opacity') == 1, 'plus on hover')
            assert find('coworkFeatureMore_data').property('opacity') == 1
            assert not visible('coworkFeatureCount_data')
            QTest.mouseMove(window, window.contentItem().boundingRect().center().toPoint())
            wait(lambda: find('coworkFeatureNew_data').property('opacity') == 0, 'plus hidden after hover')
            # Keyboard focus on the row's button shows the row actions as well.
            find('coworkFeatureNew_data').forceActiveFocus()
            wait(lambda: find('coworkFeatureMore_data').property('opacity') == 1, 'row actions on keyboard focus')
            resize(1320, 1240)
            capture('1-244px-light-feature.png', keep_pointer=True)
            find('projectList').forceActiveFocus()
            resize(1320, 860)

            # Feature menu with 0 instances: no instance section.
            scroll_into_view('cowork-type:' + fixture.legal)
            click('sidebarRow_cowork-type:' + fixture.legal, Qt.RightButton)
            menu_open('coworkTypeContextMenu')
            for name in ('coworkTypeNewSession', 'coworkTypeNewInstance', 'coworkTypeConfigure'):
                assert visible(name), name
            assert not visible('coworkTypeInstancesHeader')
            assert not [item for item in items() if item.objectName().startswith('coworkInstanceItem_') and not item.objectName().endswith(('Indicator', 'Label')) and item.isVisible()]
            close_menus()

            # One instance, through the more button: rename confirmation.
            scroll_into_view('cowork-type:office')
            hover('sidebarRow_cowork-type:office')
            click('coworkFeatureMore_office')
            menu_open('coworkTypeContextMenu')
            assert visible('coworkTypeInstancesHeader')
            instance_items = [item.objectName() for item in items() if item.objectName().startswith('coworkInstanceItem_') and not item.objectName().endswith(('Indicator', 'Label')) and item.isVisible()]
            assert instance_items == ['coworkInstanceItem_' + fixture.office], instance_items
            click('coworkInstanceItem_' + fixture.office)
            menu_open('coworkInstanceMenu_' + fixture.office)
            for name in ('New', 'Rename', 'Clone', 'Folder', 'Delete'):
                assert visible(f'coworkInstance{name}_' + fixture.office), name
            click('coworkInstanceRename_' + fixture.office)
            wait(lambda: popup('renamePopup'), 'rename popup')
            assert find('renameInput').property('text') == '文档生成'
            find('renameInput').setProperty('text', '报告助手')
            click('confirmRenameButton')
            wait(lambda: cowork.profiles[fixture.office]['name'] == ('报告助手', '报告助手'), 'instance renamed')
            assert backend._view.id == fixture.ids['季度汇报 PPT']

            # Several instances: two submenus, delete confirmation names the instance.
            scroll_into_view('cowork-type:data')
            click('sidebarRow_cowork-type:data', Qt.RightButton)
            menu_open('coworkTypeContextMenu')
            instance_items = sorted(item.objectName() for item in items() if item.objectName().startswith('coworkInstanceItem_') and not item.objectName().endswith(('Indicator', 'Label')) and item.isVisible())
            assert instance_items == sorted('coworkInstanceItem_' + key for key in (fixture.sales, fixture.quick)), instance_items
            click('coworkInstanceItem_' + fixture.sales)
            menu_open('coworkInstanceMenu_' + fixture.sales)
            click('coworkInstanceDelete_' + fixture.sales)
            wait(lambda: popup('deleteProjectPopup'), 'delete instance confirmation')
            popup_texts = [item.property('text') for item in items() if item.isVisible() and item.property('text')
                           and item.parentItem() and 'deleteProjectContent' not in item.objectName()]
            assert '销售数据' in popup_texts, popup_texts
            assert '删除 Coworker 实例及其会话？' in popup_texts
            QTest.keyClick(window, Qt.Key_Escape)
            wait(lambda: not popup('deleteProjectPopup'), 'cancel delete')
            assert fixture.sales in cowork.profiles

            # Plus on a feature with several instances asks where to start.
            hover('sidebarRow_cowork-type:data')
            click('coworkFeatureNew_data')
            menu_open('coworkInstanceChooser')
            choices = [item for item in items() if item.objectName().startswith('coworkChooseInstance_') and not item.objectName().endswith(('Indicator', 'Label')) and item.isVisible()]
            choices.sort(key=lambda item: item.mapToScene(QPointF()).y())
            assert [item.objectName()[len('coworkChooseInstance_'):] for item in choices] == [fixture.sales, fixture.quick]
            assert visible('coworkChooseNewInstance')
            close_menus()

            # Feature menu and session menu for the screenshot of an expanded group.
            scroll_into_view('cowork-more:office')
            click('sidebarRow_cowork-more:office')
            wait(lambda: find('sidebarTitle_cowork-more:office').property('text') == '收起', 'view all expanded')
            assert fixture.ids['历史会话纪要' if False else '历史会议纪要'] in {item['id'] for item in cowork.rows}
            if output:
                resize(1320, 1240)
                find('projectList').setProperty('contentY', find('projectList').property('originY'))
                QTest.qWait(150)
                click('sidebarRow_' + fixture.ids['部门周报 Word'], Qt.RightButton)
                menu_open('sessionContextMenu')
                assert not visible('coworkInstanceItem_' + fixture.office)
                capture('2a-view-all-session-menu.png')
                close_menus()
                QTest.keyClick(window, Qt.Key_Escape)
                hover('sidebarRow_cowork-type:data')
                click('coworkFeatureMore_data')
                menu_open('coworkTypeContextMenu')
                click('coworkInstanceItem_' + fixture.sales)
                menu_open('coworkInstanceMenu_' + fixture.sales)
                capture('2b-view-all-feature-menu.png')
                close_menus()
                resize(1320, 860)

            # Session menu holds conversation actions only.
            unread_row = scroll_into_view(unread)
            click('sidebarRow_' + unread, Qt.RightButton)
            menu_open('sessionContextMenu')
            for name in ('contextPinSession', 'contextArchiveSession', 'contextDeleteSession'):
                assert visible(name), name
            assert not find('coworkContextNewSession') and not find('coworkContextDelete')
            close_menus()
            QTest.keyClick(window, Qt.Key_Escape)

            # Drafts and the view-all row open no menu.
            scroll_into_view(fixture.knowledge)
            click('sidebarRow_' + fixture.knowledge, Qt.RightButton)
            QTest.qWait(150)
            assert not popup('sessionContextMenu') and not popup('coworkTypeContextMenu')

            # Scroll position: switching, collapsing and view-all keep contentY.
            resize(1320, 700)
            assert view.property('contentHeight') > view.height() + 200
            middle = view.property('originY') + (view.property('contentHeight') - view.height()) / 2
            view.setProperty('contentY', middle)
            QTest.qWait(120)
            start = view.property('contentY')
            target = next(item for item in cowork.rows if item['kind'] == 'session' and item['id'] != backend._view.id
                          and find('sidebarRow_' + item['id']) and find('sidebarRow_' + item['id']).isVisible()
                          and 40 < find('sidebarRow_' + item['id']).mapToItem(view, QPointF()).y() < view.height() - 60)
            click('sidebarRow_' + target['id'])
            wait(lambda: backend._view.id == target['id'], 'switch conversation')
            QTest.qWait(200)
            assert abs(view.property('contentY') - start) < 1, (start, view.property('contentY'))
            visible_features = [item for item in cowork.rows if item['kind'] == 'coworkType' and not item['collapsed']
                                and find('sidebarRow_' + item['id']) and find('sidebarRow_' + item['id']).isVisible()
                                and 0 < find('sidebarRow_' + item['id']).mapToItem(view, QPointF()).y() < view.height() - 60]
            assert visible_features, 'an expanded feature in view'
            feature = visible_features[0]
            click('toggleCoworkType_' + feature['typeId'])
            wait(lambda: next(item for item in cowork.rows if item['id'] == feature['id'])['collapsed'], 'collapse')
            QTest.qWait(150)
            assert abs(view.property('contentY') - start) < 1, (start, view.property('contentY'))
            click('toggleCoworkType_' + feature['typeId'])
            wait(lambda: not next(item for item in cowork.rows if item['id'] == feature['id'])['collapsed'], 'expand')
            QTest.qWait(150)
            if visible('sidebarRow_cowork-more:office'):
                before = view.property('contentY')
                click('sidebarRow_cowork-more:office')
                QTest.qWait(150)
                assert abs(view.property('contentY') - before) < 1, (before, view.property('contentY'))
            resize(1320, 860)

            # An outside folder dropped on a feature row opens the new-instance dialog.
            dropped = Path(fixture.folder('dropped'))
            target_row = scroll_into_view('cowork-type:office')
            point = center(target_row)
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(dropped))])
            app.sendEvent(window, QDragEnterEvent(point, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
            app.sendEvent(window, QDragMoveEvent(point, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
            drop = QDropEvent(QPointF(point), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
            app.sendEvent(window, drop)
            assert drop.isAccepted()
            wait(lambda: visible('coworkInstanceWorkspace') and find('coworkInstanceWorkspace').property('text') == str(dropped), 'drop dialog')
            click('coworkInstanceCancel')
            wait(lambda: not visible('coworkInstanceWorkspace'), 'close dialog')

            # Cowork conversations still cannot be dragged.
            source = scroll_into_view(fixture.ids['线性代数复习'])
            start_point = center(source)
            QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start_point)
            for step in range(1, 8):
                QTest.mouseMove(window, start_point + type(start_point)(0, step * 9))
                QTest.qWait(16)
            assert window.property('draggedSession') is None
            QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, start_point + type(start_point)(0, 63))
            QTest.qWait(120)

            # Archive view: grouped, feature menu without create and delete actions.
            backend.toggleArchived()
            wait(lambda: backend.showArchived and any(item['kind'] == 'coworkType' for item in cowork.rows), 'archive view')
            assert [item['typeId'] for item in cowork.rows if item['kind'] == 'coworkType'] == ['office']
            hover('sidebarRow_cowork-type:office')
            wait(lambda: find('coworkFeatureMore_office').property('opacity') == 1, 'more on hover in archive')
            assert not visible('coworkFeatureNew_office')
            click('coworkFeatureMore_office')
            menu_open('coworkTypeContextMenu')
            assert not visible('coworkTypeNewSession') and not visible('coworkTypeNewInstance')
            assert visible('coworkTypeConfigure')
            click('coworkInstanceItem_' + fixture.office)
            menu_open('coworkInstanceMenu_' + fixture.office)
            assert visible('coworkInstanceRename_' + fixture.office) and visible('coworkInstanceFolder_' + fixture.office)
            for name in ('New', 'Clone', 'Delete'):
                assert not visible(f'coworkInstance{name}_' + fixture.office), name
            close_menus()
            backend.toggleArchived()
            wait(lambda: not backend.showArchived, 'leave archive')

            # 200 px: titles elide inside the row.
            backend.saveSidebarLayout(200, False)
            QTest.qWait(300)
            scroll_into_view(fixture.ids['用户调研纪要整理'])
            wait(lambda: find('projectList').width() == 176, '200 px list width')
            for item in cowork.rows:
                title = find('sidebarTitle_' + item['id'])
                if title and title.isVisible():
                    assert title.mapToItem(view, title.boundingRect().topRight()).x() <= view.width() + 0.5, item['id']
            find('projectList').setProperty('contentY', find('projectList').property('originY'))
            resize(1320, 1240)
            capture('3-200px.png')
            resize(1320, 860)
            backend.saveSidebarLayout(244, False)
            QTest.qWait(200)

            # Time view, saved; the layout menu switches it.
            click('coworkSidebarViewLabel')
            menu_open('coworkSidebarViewMenu')
            click('coworkSidebarViewTime')
            wait(lambda: cowork.sidebarView == 'time' and not view.property('groupedCowork'), 'time view')
            assert json.loads((base / 'profile/settings.json').read_text(encoding='utf-8'))['ui']['coworkSidebarView'] == 'time'
            assert find('coworkSidebarViewLabel').property('text') == '按时间'
            glyph = find('sidebarGlyph_' + fixture.ids['预算表核对'])
            assert glyph.isVisible() and glyph.property('name') == 'grid'
            if output:
                backend.setLanguage('en')
                QTest.qWait(300)
                assert find('coworkSidebarViewLabel').property('text') == 'By time'
                capture('5-english-time.png')
                backend.setLanguage('zh')
                QTest.qWait(200)
            click('coworkSidebarViewLabel')
            menu_open('coworkSidebarViewMenu')
            click('coworkSidebarViewFeature')
            wait(lambda: cowork.sidebarView == 'feature' and view.property('groupedCowork'), 'feature view')

            if output:
                backend.setTheme('dark')
                QTest.qWait(300)
                find('projectList').setProperty('contentY', find('projectList').property('originY'))
                resize(1320, 1240)
                capture('4-dark-feature.png')
                resize(1320, 860)
                backend.setTheme('white')
                QTest.qWait(200)

            # Launcher: last entry searches conversation content of all Cowork conversations.
            QTest.keyClick(window, Qt.Key_K, Qt.ControlModifier)
            wait(lambda: visible('coworkLauncherInput'), 'launcher')
            find('coworkLauncherInput').setProperty('text', '预算')
            wait(lambda: visible('coworkLaunch_contentSearch'), 'content search entry')
            assert find('coworkLaunchFeature_' + fixture.ids['预算表核对']).property('text') == '数据分析'
            capture('6a-launcher.png')
            click('coworkLaunch_contentSearch')
            wait(lambda: visible('conversationSearchInput') and find('conversationSearchInput').property('text') == '预算', 'content search')
            scope = find('searchScope')
            assert scope.property('count') == 2 and scope.property('currentText') == '全部 Cowork 会话'
            wait(lambda: not backend.chatSearch.busy and backend.chatSearch.property('count') > 0, 'search finished', timeout=30)
            # Hits come from conversations of several features, not one folder.
            assert backend.chatSearch.property('conversationCount') >= 10, backend.chatSearch.property('conversationCount')
            capture('6b-content-search.png')
            QTest.keyClick(window, Qt.Key_Escape)
            wait(lambda: not visible('conversationSearchInput'), 'close search')
            # From the Cowork home only one scope is offered.
            click('newChatButton')
            wait(lambda: cowork.active and not cowork.activeRole, 'Cowork home')
            QTest.keyClick(window, Qt.Key_K, Qt.ControlModifier)
            wait(lambda: visible('coworkLauncherInput'), 'launcher on home')
            find('coworkLauncherInput').setProperty('text', '预算')
            wait(lambda: visible('coworkLaunch_contentSearch'), 'content search entry on home')
            click('coworkLaunch_contentSearch')
            wait(lambda: visible('searchScope'), 'search on home')
            assert find('searchScope').property('count') == 1
            QTest.keyClick(window, Qt.Key_Escape)
            wait(lambda: not visible('conversationSearchInput'), 'close home search')

            # Launcher capabilities start like the plus button: one instance opens a conversation.
            QTest.keyClick(window, Qt.Key_K, Qt.ControlModifier)
            wait(lambda: visible('coworkLauncherInput'), 'launcher again')
            find('coworkLauncherInput').setProperty('text', '知识库')
            click('coworkLaunch_knowledge')
            wait(lambda: cowork.activeRole == fixture.knowledge, 'launcher capability starts a conversation')
            assert not visible('coworkInstanceTitle')

            # Coding mode: unread rows keep their icon and the full session menu.
            click('openCoworkButton')
            wait(lambda: not cowork.active, 'coding mode')
            workspace = fixture.folder('code')
            backend.store.data['projects'].append({'id': 'code-project', 'name': 'code', 'path': workspace})
            coding = str(uuid.uuid4())
            backend._sessions.insert(0, {'id': coding, 'title': '编程未读', 'workspace': workspace, 'projectId': 'code-project'})
            backend.store.data['sessionMeta'][coding] = {'unread': True}
            backend.chatChanged.emit()
            coding_row = wait(lambda: find('sidebarRow_' + coding) if visible('sidebarRow_' + coding) else None, 'coding row', timeout=8)
            coding_status = coding_row.findChild(QObject, 'sessionStatus_' + coding)
            assert coding_status.findChild(QObject, 'taskStatusIcon').isVisible()
            assert coding_status.property('hideUnreadIcon') is False
            click('sidebarRow_' + coding, Qt.RightButton)
            menu_open('sessionContextMenu')
            assert visible('contextPinSession') and visible('contextDeleteSession')
            close_menus()
            assert not [notice for notice in notices if 'Main.qml' in notice or 'SidebarMenus.qml' in notice
                        or 'CoworkLauncher.qml' in notice or 'TaskStatus.qml' in notice or 'ConversationSearch.qml' in notice], notices[-20:]
            print('COWORK_SIDEBAR_UI_OK: grouped default, feature summaries, menus for 0/1/many instances, rename and delete '
                  'confirmations, archive menu, stable scroll, folder drop, no Cowork drag, content search and coding rows')
        finally:
            window.hide()
            app.quit()
            backend.close()


if __name__ == '__main__':
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
