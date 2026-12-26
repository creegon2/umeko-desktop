"""Exercise the native desktop at its minimum width against the loopback Hub."""
import os
import secrets
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtTest import QTest
from tests import database_ui_offscreen, test_team_edition


class TeamUI(unittest.TestCase):
    _find = classmethod(database_ui_offscreen.DatabaseWidgetOffscreenTests._find.__func__)
    _wait = classmethod(database_ui_offscreen.DatabaseWidgetOffscreenTests._wait.__func__)
    _create_database_app = database_ui_offscreen.DatabaseWidgetOffscreenTests._create_database_app

    def test_native_workspace(self):
        b, profile, manager, warnings = self._create_database_app()
        self.enterContext(patch('app.database.SUPPORTED', False))
        self.window.resize(1060, 820)
        b.setLanguage('en')
        b.setTheme('dark')
        personal = b.database
        self.assertTrue(personal.backend.local)
        self.assertEqual(b.team.mode, 'personal')
        self.window.settings(15)
        self._wait(lambda: self._find('teamWorkspaceSettings') and
                   self._find('teamWorkspaceSettings').isVisible(), 'team settings without local engine')
        self.window.setProperty('page', 'chat')
        self._find('workspaceSwitcherButton').clicked.emit()
        self._wait(lambda: self._find('teamWorkspace'), 'workspace menu')
        self._find('teamWorkspace').clicked.emit()
        self._wait(lambda: self._find('teamLoginDialog').property('visible'), 'login')
        if not test_team_edition.HUB.is_dir():
            self.assertEqual([w for w in warnings if 'math-service' not in w], [])
            return
        hub = test_team_edition.LiveHub
        self.addCleanup(hub.doClassCleanups)
        hub.setUpClass()
        name = secrets.token_hex(6)
        initial = hub.admin.request('POST', '/admin/users', dict(username=name))['initial_password']
        for field, text in [('serverField', hub.url), ('userField', name), ('passField', initial)]:
            self._find(field).setProperty('text', text)
        self._find('teamLoginButton').clicked.emit()
        self._wait(lambda: self._find('teamPasswordChangeDialog').property('visible'), 'change password')
        replacement = secrets.token_urlsafe(18)
        for field, text in [('oldField', initial), ('newField', replacement), ('confirmField', replacement)]:
            self._find(field).setProperty('text', text)
        self._find('changePassword').clicked.emit()
        self._wait(lambda: self._find('teamQuestionInput'), 'database pane')
        self.assertFalse(b.database.scopeWritable('team'))
        self.assertFalse(b.database.sourcesFor('global', 'global'))
        self._wait(lambda: self._find('databaseScope_team'), 'shared scope')
        self._wait(lambda: self._find('databaseLibrary_team_table_' + hub.source), 'team source')
        self._find('databaseLibrary_team_table_' + hub.source).clicked.emit()
        self._wait(lambda: self._find('databaseDescriptionPropose').property('visible'), 'proposal form')
        self._find('databaseDescriptionInput').setProperty('text', 'Team revenue')
        self._find('databaseDescriptionPropose').clicked.emit()
        self._wait(lambda: b.team.pendingProposalCount == 1, 'proposal submitted')
        self._find('teamQuestionInput').setProperty('text', 'clarify')
        self._find('teamAskButton').clicked.emit()
        self._wait(lambda: b.database.pendingClarification or b.database.traceRows(''), 'clarification')
        self.assertTrue(b.database.pendingClarification, b.database.traceRows(''))
        card = self._find('teamClarification')
        self.assertTrue(card.property('visible'))
        card.setProperty('selectedChoice', 'Orders')
        card.submit()
        self._wait(lambda: self._find('databaseTraceFollowup'), 'live answer')
        self.assertEqual(b.database.traceRows('')[0]['answer'], 'Revenue')
        db = b.database
        row = db.traceRows('')[0]
        proposal = dict(kind='column', table='sales', column='total', description='Net sales',
                        logical_source_id=hub.source, scope='session')
        db._merge(db._current(), [dict(row, revision=row.get('revision', 0) + 1, description_proposal=proposal)])
        self._wait(lambda: self._find('databaseProposalSubmitTeam'), 'member proposal')
        self.assertEqual(self._find('databaseProposalCard').property('scope'), 'team')
        self._find('databaseProposalSubmitTeam').clicked.emit()
        self._wait(lambda: db.traceRows('')[0].get('proposal_state', {}).get('description') == 'submitted',
                   'member proposal completion')
        items = hub.admin.request('GET', '/admin/proposals')['items']
        self.assertTrue(any(r['payload'].get('column_name') == 'total' and
                            r['payload'].get('table_name') == 'sales' for r in items))
        hub.admin.request('POST', '/admin/groups', dict(name='revision'))
        b.database.loadFramePreview(b.database.traceRows('')[0]['run_id'], 'f')
        self._wait(lambda: b.database is not db and not b.database.traceRows(''), 'revocation')
        self.assertIn('访问权限', self.window.property('notification'))
        self.window.settings(15)
        self._wait(lambda: self._find('teamWorkspaceSettings'), 'database settings')
        self.assertIsNone(self._find('teamAdminConsole'))
        self._find('workspaceSwitcherButton').clicked.emit()
        self._find('personalWorkspace').clicked.emit()
        self.assertIs(b.database, personal)
        self.assertFalse(personal.traceRows(''))
        b.team.connectAndLogin(hub.url, 'superadmin', hub.password)
        self._wait(lambda: self._find('teamAdminConsole'), 'admin console')
        console = self._find('teamAdminConsole')
        def loaded():
            users = console.property('users')
            return isinstance(users, list) and len(users) >= 2
        self._wait(loaded, 'users')
        self._find('teamNewMemberName').setProperty('text', 'analyst')
        self._find('teamCreateMember').clicked.emit()
        self._wait(lambda: bool(console.property('password')), 'initial password')
        self.assertRegex(console.property('password'), r'^\w{4}-\w{4}-\w{4}$')
        for index in range(5):
            self._find('teamAdminTab' + str(index)).clicked.emit()
            QTest.qWait(50)
            self.assertEqual(console.property('tab'), index)
            if index == 2:
                self._find('teamKnowledgeKind').setProperty('currentIndex', 3)
                tables = self._find('teamExampleTables')
                self._wait(lambda: tables.property('text') == 'sales', 'first reference')
                tables.setProperty('text', 'sales, orders, ')
                self.assertEqual(tables.property('tables').toVariant(), ['sales', 'orders'])
            if index == 3:
                self._wait(lambda: self._find('publishProposal').property('enabled'), 'approval')
                self.assertIn('description · sales', self._find('teamProposalChoice').property('currentText'))
                self._find('publishProposal').clicked.emit()
                self._wait(lambda: b.team.pendingProposalCount == 1, 'publication')
        b.team.logoutTeam()
        QTest.qWait(100)
        self.assertFalse(warnings, warnings)


if __name__ == '__main__':
    unittest.main()
