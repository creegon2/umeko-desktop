"""Desktop against a real, isolated Hub and deterministic private engine."""
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import time
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

os.environ.update(QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software')
from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QTimer

from app.database_backend import DatabaseRunStream
from app.storage import protect
from app.team import TeamWorkspaceManager
from app.team_backend import HUB_MESSAGES, HubError, TeamBackend
from app.team_database import TeamDatabase

HUB = Path(os.getenv('UMEKO_TEAM_HUB_DIR', Path(__file__).resolve().parents[2] / 'team-hub'))


class Engine(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value, sse=False):
        data = json.dumps(value).encode()
        if sse:
            data = b'data: ' + data + b'\n\n'
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream' if sse else 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.removeprefix('/v1/')
        if path.endswith('/events'):
            self.reply(dict(type='tool.call', payload=dict(name='execute_sql')), True)
            return
        self.reply({
            'health': dict(version='0.5.0'),
            'capabilities': dict(capabilities=['clarification_choice_v1', 'knowledge_examples_v1',
                                               'knowledge_synonyms_v1']),
            'projects': [], 'chat-models': [dict(id='offline')], 'jobs/job': dict(status='done'),
            'sources/db/table-names': dict(tables=['sales']), 'sources/db': dict(project_id='project'),
            'runs/eng_q01': dict(status='suspended', clarification=dict(question='Which?', options=['Orders'])),
            'runs/eng_r02': dict(status='done', result=dict(answer_markdown='Revenue', main_frame_id='f',
                frames=[dict(frame_id='f', sql='SELECT total FROM sales')], followups=['Next?'])),
            'runs/eng_r02/frames/f': dict(columns=['total'], rows=[['101.50']], row_count=1)
        }[path])

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/v1/runs':
            self.server.query = body
            if body['question'] == 'hold':
                self.server.release.wait(15)
            rid = 'eng_q01' if body['question'] == 'clarify' and not body.get('answer') else 'eng_r02'
            self.reply(dict(run_id=rid))
        elif self.path == '/v1/projects':
            self.reply(dict(id='project'))
        elif self.path == '/v1/sources':
            self.reply(dict(source=dict(id='db'), job_id='job'))
        else:
            self.reply({})


def wait_for(signal, condition):
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)

    def check(*args):
        if condition():
            loop.quit()
    connection = signal.connect(check)
    try:
        if not condition():
            timer.start(10000)
            loop.exec()
        if not condition():
            raise AssertionError('Expected signal did not arrive')
    finally:
        QObject.disconnect(connection)


@unittest.skipUnless(HUB.is_dir(), 'Companion Hub unavailable')
class LiveHub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.engine = ThreadingHTTPServer(('127.0.0.1', 0), Engine)
        cls.engine.release = threading.Event()
        threading.Thread(target=cls.engine.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.engine.server_close)
        cls.addClassCleanup(cls.engine.shutdown)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        cls.url = f'http://127.0.0.1:{port}'
        cls.password = secrets.token_urlsafe(20)
        env = dict(os.environ, PYTHONPATH=str(HUB), PYTHONDONTWRITEBYTECODE='1',
                   HUB_SECRET_KEY=secrets.token_hex(32), SUPERADMIN_PASSWORD=cls.password,
                   ENGINE_URL=f'http://127.0.0.1:{cls.engine.server_port}', ENGINE_TOKEN=secrets.token_hex(),
                   HUB_IMPORT_DIR=tmp.name, NO_PROXY='127.0.0.1,localhost')
        proc = subprocess.Popen([os.getenv('UMEKO_TEAM_HUB_PYTHON', sys.executable),
                                 '-m', 'team_hub', 'serve', '--port', str(port), '--data-dir', tmp.name],
                                cwd=tmp.name, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        cls.addClassCleanup(proc.stderr.close)
        cls.addClassCleanup(proc.wait, 10)
        cls.addClassCleanup(proc.terminate)
        cls.addClassCleanup(cls.engine.release.set)
        for line in proc.stderr:
            if 'Uvicorn running on' in line:
                break
        else:
            raise RuntimeError('Could not start companion server')
        cls.admin = TeamBackend(cls.url)
        cls.admin.token = cls.admin.request('POST', '/auth/login',
            dict(username='superadmin', password=cls.password))['token']
        cls.admin.role = 'superadmin'
        project = cls.admin.request('POST', '/admin/projects', dict(name='Sales'))['id']
        path = cls.root / 'sales.csv'
        path.write_text('total\n101.50\n')
        cls.source = cls.admin.request('POST', '/admin/sources', dict(
            name='Sales', project_id=project, path=str(path), kind='csv'))['id']
        for kind, key, table in [('project', project, ''), ('source', cls.source, ''), ('table', cls.source, 'sales')]:
            cls.admin.request('POST', '/admin/acl/grants', dict(subject_type='everyone', effect='allow',
                resource_type=kind, resource_id=key, table_name=table))

    def setUp(self):
        name = secrets.token_hex(5)
        initial = self.admin.request('POST', '/admin/users', dict(username=name))['initial_password']
        self.assertRegex(initial, r'^\w{4}-\w{4}-\w{4}$')
        self.store = SimpleNamespace(data={}, save=lambda: None, directory=self.root)
        self.team = TeamWorkspaceManager(store=self.store)
        self.addCleanup(self.team.close)
        self.assertEqual(self.team.mode, 'personal')
        self.team.connectAndLogin(self.url, name, initial)
        wait_for(self.team.loginFinished, lambda: self.team.mustChangePassword)
        self.team.changeTeamPassword(initial, secrets.token_urlsafe(20))
        wait_for(self.team.loginFinished, lambda: self.team.mode == 'team')
        self.client = self.team.backend

    def database(self):
        db = TeamDatabase(SimpleNamespace(store=self.store, team=self.team, toast=self.team.toast,
                                          localCapabilities=None), self.client)
        self.addCleanup(db.close)
        wait_for(db.sourcesChanged, lambda: bool(db.sourcesFor('team', 'team')))
        return db

    def test_team_without_local_engine(self):
        with patch('app.database.SUPPORTED', False):
            db = self.database()
            self.assertFalse(db.localSupported)
            self.assertTrue(db.supported)
            self.assertEqual(db.readySourceCount, 1)
            self.assertFalse(db.sourcesFor('personal', 'me'))

    def test_revocation_then_expiry(self):
        db = self.database()
        changes, invalidations, notices = [], [], []
        self.team.workspaceChanged.connect(lambda: changes.append(self.team.aclRevision))
        self.team.workspaceInvalidated.connect(lambda: invalidations.append(True))
        self.team.toast.connect(notices.append)
        revision = self.admin.request('POST', '/admin/groups', dict(name=secrets.token_hex(6)))['acl_revision']
        db._finish(None, None, PermissionError())
        db._finish(None, None, PermissionError())
        self.assertEqual(invalidations, [True])
        self.assertFalse(changes)
        wait_for(self.team.workspaceChanged, lambda: bool(changes))
        self.assertEqual(changes, [revision])
        self.assertFalse(db.traceRows(''))
        self.assertFalse(db.sourcesFor('team', 'team'))
        self.database()._finish(None, None, HubError(401, 'unauthorized'))
        self.assertEqual(len(notices), 1)
        self.assertFalse(self.team.connected)
        self.assertFalse(self.team.hasSession)

    def test_expired_restore(self):
        self.client.request('POST', '/auth/logout')
        self.team.switchToPersonal()
        self.team.restoreTeam()
        wait_for(self.team.changed, lambda: not self.team.hasSession)
        self.assertFalse(self.team.connected)

    def test_refresh_and_progress(self):
        db = self.database()
        callbacks, views = [], []
        self.enterContext(patch.object(db, '_submit', lambda work, done: callbacks.append(done)))
        db.refresh_library()
        db.refresh_library()
        db.refresh_library()
        self.assertEqual(len(callbacks), 1)
        callbacks.pop()(None, None)
        self.assertEqual(len(callbacks), 1)
        callbacks.pop()(self.client.request('GET', '/library'), None)
        self.assertFalse(db._pending)
        db.viewRequested.connect(lambda *args: views.append(args))
        for revision in (1, 2):
            db._merge(db._current(), [dict(run_id='rid', answer=str(revision), revision=revision)])
        self.assertEqual(views, [('history', 'rid')])
        self.assertEqual(db.traceRows('')[0]['answer'], '2')

    def test_mandatory_password_logout(self):
        self.team._user['must_change_password'] = True
        self.assertEqual(self.team.mode, 'personal')
        self.assertTrue(self.team.connected)
        self.team.logoutTeam()
        self.assertFalse(self.team.connected or self.team.hasSession)

    def test_validation_preserves_session(self):
        events, auth = [], []
        self.team.loginFinished.connect(auth.append)
        self.team.proposalFinished.connect(lambda *args: events.append(args))
        self.team.submitTeamProposal('example', {}, 'bad')
        wait_for(self.team.proposalFinished, lambda: bool(events))
        self.assertEqual(events[0][:2], ('bad', False))
        self.assertTrue(events[0][2])
        self.assertEqual(self.team.syncStatus, 'connected')
        self.assertFalse(auth)

    def test_localized_errors(self):
        translations = (Path(__file__).resolve().parents[1] / 'app/qml/english.js').read_text('utf8')
        for code, message in HUB_MESSAGES.items():
            self.assertNotEqual(code, str(HubError(400, code)))
            self.assertIn('"' + message + '":', translations)

    def test_stream_abort(self):
        ready, release = threading.Event(), threading.Event()

        class Silent(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b': connected\n\n')
                ready.set()
                release.wait(5)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Silent)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(release.set)
        backend = TeamBackend(f'http://127.0.0.1:{server.server_port}')
        stream = DatabaseRunStream(backend, 's', 'r', lambda _: None)
        stream.start()
        self.assertTrue(ready.wait(3))
        before = time.monotonic()
        stream.stop()
        stream.join(1)
        self.assertFalse(stream.is_alive())
        self.assertLess(time.monotonic() - before, 1)

    def test_auth_and_isolation(self):
        self.assertFalse(self.team.isAdmin)
        self.team.loadAdminUsers()
        self.assertEqual(self.team.lastError, '没有权限执行此操作')
        self.assertFalse(self.client.scope_writable('team'))
        self.assertTrue(self.admin.scope_writable('team'))
        self.assertFalse(self.client.list_sources('global', 'global'))
        blob = self.store.data['team']['token']
        self.assertNotIn(self.client.token, json.dumps(self.store.data))
        self.assertEqual(protect(blob, True), self.client.token)
        self.team.switchToPersonal()
        self.assertIsNone(self.team.backend)
        self.team.restoreTeam()
        wait_for(self.team.changed, lambda: self.team.connected)
        self.team.logoutTeam()
        self.assertNotIn('team', self.store.data)

    def test_proposal_and_conflict(self):
        rule = dict(logical_source_id=self.source, title='Revenue', content='Use total')
        events = {}
        self.team.received.connect(lambda name, result: events.update({name: result}))
        self.team.submitTeamProposal('rule', rule)
        wait_for(self.team.received, lambda: 'submit' in events)
        proposal = events['submit']
        self.assertEqual(proposal['state'], 'pending_review')
        self.assertFalse(self.client.list_knowledge('team', 'team', 'rules')['items'])
        manager = TeamWorkspaceManager()
        self.addCleanup(manager.close)
        manager.connectAndLogin(self.url, 'superadmin', self.password)
        wait_for(manager.changed, lambda: manager.isSuperadmin)
        manager.received.connect(lambda name, result: events.update({name: result}))
        manager.approveProposal(proposal['id'])
        wait_for(manager.received, lambda: 'review' in events)
        self.assertEqual(self.client.list_knowledge('team', 'team', 'rules')['items'][0]['title'], 'Revenue')
        with self.assertRaisesRegex(HubError, '个人知识不能覆盖团队公共规则') as conflict:
            self.client.save_knowledge('personal', 'me', 'rules', rule)
        self.assertEqual(conflict.exception.status, 409)
        db = self.database()
        events = []
        db.knowledgeSaveFinished.connect(lambda *args: events.append(args))
        db.saveMaterial('personal', 'me', 'rule', '', rule, 'conflict')
        wait_for(db.knowledgeSaveFinished, lambda: bool(events))
        self.assertEqual(events, [('conflict', False, '个人知识不能覆盖团队公共规则')])

    def test_native_question_clarify_resume_frame_and_export(self):
        host = SimpleNamespace(store=self.store, team=self.team, toast=self.team.toast, localCapabilities=None)
        db = TeamDatabase(host, self.client)
        self.addCleanup(db.close)
        self.assertIsNone(db.daemon)
        self.assertTrue(db.ask('clarify'))
        wait_for(db.pendingClarificationChanged, lambda: bool(db.pendingClarification))
        self.assertEqual(db.pendingClarification['question'], 'Which?')
        rid = db.pendingClarification['run_id']
        self.assertTrue(db.submitClarification(rid, 'Orders', ''))
        wait_for(db.tracesChanged, lambda: any(r.get('answer') == 'Revenue' for r in db.traceRows('')))
        self.assertEqual(self.engine.query['answer']['choice'], 'Orders')
        self.assertEqual(self.client.get_frame(db.sessionId, rid, 'f', 0, 50)['rows'], [['101.50']])
        export = self.client.export_frame(db.sessionId, rid, 'f')
        self.assertIn(b'101.50', self.client.download_export(export['download_url']))
        self.assertEqual(self.client.list_history(db.sessionId, 0)['total'], 1)
        self.assertFalse((self.root / 'cowork').exists())

    def test_admin_group_deny_effective_tree_and_audit(self):
        admin = TeamWorkspaceManager()
        self.addCleanup(admin.close)
        admin.connectAndLogin(self.url, 'superadmin', self.password)
        wait_for(admin.changed, lambda: admin.isAdmin)
        events = {}
        admin.received.connect(lambda name, result: events.update({name: result}))

        def call(event, method, *args):
            events.pop(event, None)
            method(*args)
            wait_for(admin.received, lambda: event in events)
            return events[event]

        gid = call('groupChanged', admin.createTeamGroup, 'testers')['id']
        call('groupChanged', admin.setGroupMember, gid, self.team.userId, True)
        grant = call('grantChanged', admin.addAclGrant, dict(subject_type='group', subject_id=gid,
                     resource_type='source', resource_id=self.source, effect='deny'))
        tree = call('effective', admin.loadEffectivePermissions, self.team.userId)
        table = tree['projects'][0]['sources'][0]['tables'][0]
        self.assertFalse(table['allowed'])
        self.assertIn('ancestor:source:deny', table['reason'])
        call('grantChanged', admin.deleteAclGrant, grant['id'])
        call('groupChanged', admin.setGroupMember, gid, self.team.userId, False)
        call('groupChanged', admin.deleteTeamGroup, gid)
        audit = call('audit', admin.loadAuditLogs, 'grant_created', admin.userId)
        self.assertIn(grant['id'], [r['target_id'] for r in audit['items']])

    def test_stream_revocation(self):
        sid = secrets.token_hex(8)
        snap = self.client.start_run(sid, dict(question='hold', source_ids=[self.source], is_admin=True))
        rid = snap['run_id']
        started, revoked = threading.Event(), threading.Event()

        def receive(event):
            if event['type'] == 'stage.changed':
                started.set()
            if event['type'] == 'access_revoked':
                revoked.set()
        stream = DatabaseRunStream(self.client, sid, rid, receive)
        stream.start()
        self.addCleanup(stream.stop)
        self.addCleanup(self.engine.release.set)
        self.assertTrue(started.wait(5))
        self.admin.request('POST', '/admin/acl/grants', dict(subject_type='user', subject_id=self.team.userId,
            resource_type='table', resource_id=self.source, table_name='sales', effect='deny'))
        self.assertTrue(revoked.wait(5))
        self.assertFalse(self.client.list_sources('team', 'team'))
        for call in [lambda: self.client.get_frame(sid, rid, 'f', 0, 1),
                     lambda: self.client.export_frame(sid, rid, 'f'),
                     lambda: self.client.resume_run(sid, rid, dict(choice='Orders'))]:
            with self.assertRaises(PermissionError):
                call()


if __name__ == '__main__':
    unittest.main()
