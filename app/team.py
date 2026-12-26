"""Controller-owned team session. No network or credential access on personal startup."""
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

from PySide6.QtCore import QObject, Property, Signal, Slot

from .database_backend import segment
from .storage import protect
from .team_backend import HUB_MESSAGES, TeamBackend, knowledge_body, select_fields


class TeamWorkspaceManager(QObject):
    changed = Signal()
    workspaceChanged = Signal()
    workspaceInvalidated = Signal()
    proposalFinished = Signal(str, bool, str)
    libraryChanged = Signal()
    loginFinished = Signal(bool)
    toast = Signal(str)
    received = Signal(str, 'QVariantMap')
    _completed = Signal(int, object, object, object, bool, str)

    def __init__(self, controller=None, store=None):
        super().__init__(controller if isinstance(controller, QObject) else None)
        self.store = store or getattr(controller, 'store', None)
        self.backend = None
        self._user = {}
        self._team = {}
        self._url = ''
        self._pending = 0
        self._error = ''
        self._status = 'offline'
        self._epoch = 0
        self._revoking = False
        self._worker = ThreadPoolExecutor(1, thread_name_prefix='TeamHub')
        self._completed.connect(self._finish)

    mode = Property(str, lambda s: 'team' if s.connected and not s.mustChangePassword else 'personal', notify=changed)
    hasSession = Property(bool, lambda s: bool(s.store and s.store.data.get('team')), notify=changed)
    connected = Property(bool, lambda s: s.backend is not None, notify=changed)
    serverUrl = Property(str, lambda s: s._url, notify=changed)
    teamName = Property(str, lambda s: s._team.get('name', ''), notify=changed)
    userId = Property(str, lambda s: s._user.get('id', ''), notify=changed)
    username = Property(str, lambda s: s._user.get('username', ''), notify=changed)
    displayName = Property(str, lambda s: s._user.get('display_name', ''), notify=changed)
    role = Property(str, lambda s: s._user.get('role', ''), notify=changed)
    isAdmin = Property(bool, lambda s: s.mode == 'team' and s.role in ('admin', 'superadmin'), notify=changed)
    isSuperadmin = Property(bool, lambda s: s.isAdmin and s.role == 'superadmin', notify=changed)
    mustChangePassword = Property(bool, lambda s: s._user.get('must_change_password', False), notify=changed)
    aclRevision = Property(int, lambda s: s._team.get('acl_revision', 0), notify=changed)
    syncStatus = Property(str, lambda s: s._status, notify=changed)
    pendingProposalCount = Property(int, lambda s: s._pending, notify=changed)
    lastError = Property(str, lambda s: s._error, notify=changed)

    def _submit(self, work, done, *, auth=False, proposal_token=''):
        epoch = self._epoch

        def completed(task):
            if task.cancelled() or epoch != self._epoch:
                return
            error = task.exception()
            self._completed.emit(epoch, done, None if error else task.result(), error, auth, proposal_token)

        self._worker.submit(work).add_done_callback(completed)

    @Slot(int, object, object, object, bool, str)
    def _finish(self, epoch, done, result, error, auth=False, proposal_token=''):
        if epoch != self._epoch:
            return
        try:
            if error:
                raise error
            done(result)
            if proposal_token:
                self.proposalFinished.emit(proposal_token, True, '')
        except Exception as exc:
            if proposal_token:
                self.proposalFinished.emit(proposal_token, False, str(exc))
            if getattr(exc, 'status', None) == 401:
                self.expireSession()
            elif self._revoking and auth:
                self.switchToPersonal()
            elif isinstance(exc, PermissionError):
                self.revoke()
                return
            self._error = str(exc)
            if auth:
                self._status = 'error'
            self.changed.emit()
            self.toast.emit(self._error)
            if auth:
                self.loginFinished.emit(False)

    def _authenticate(self, url, work, login=True):
        self._status = 'syncing'
        self._error = ''
        self.changed.emit()

        def fetch():
            client, result = work()
            user = result['user']
            client.role = user['role']
            if not user['must_change_password']:
                client.capabilities()
            return client, result

        def apply(pair):
            client, result = pair
            if login and self.store:
                self.store.data['team'] = dict(serverUrl=url, token=protect(client.token, account='team-session'))
                self.store.save()
            old = (self.backend, self.aclRevision, self.role, self.mustChangePassword)
            self.backend, self._url = client, url
            self._user, self._team = result['user'], result['team']
            self._status, self._error = 'connected', ''
            rebuild = self._revoking
            self._revoking = False
            if rebuild or old != (client, self.aclRevision, self.role, self.mustChangePassword):
                self.workspaceChanged.emit()
            else:
                self.libraryChanged.emit()
            self.changed.emit()
            if login:
                self.loginFinished.emit(True)
            if self.mode == 'team':
                self._proposals()
        self._submit(fetch, apply, auth=True)

    @Slot(str, str, str)
    def connectAndLogin(self, server_url, username, password):
        self._epoch += 1

        def login():
            client = TeamBackend(server_url)
            result = client.request('POST', '/auth/login', dict(username=username, password=password))
            client.token = result.pop('token')
            return client, result
        self._authenticate(server_url, login)

    @Slot()
    def restoreTeam(self):
        saved = self.store.data.get('team') if self.store else None
        if not saved:
            self.loginFinished.emit(False)
            return

        def restore():
            client = TeamBackend(saved['serverUrl'], protect(saved['token'], True, account='team-session'))
            return client, client.request('GET', '/auth/me')
        self._authenticate(saved['serverUrl'], restore, login=False)

    @Slot(str, str)
    def changeTeamPassword(self, old_pw, new_pw):
        client = self.backend
        if not client:
            return
        url = self._url

        def change():
            result = client.request('POST', '/auth/change-password',
                                    dict(old_password=old_pw, new_password=new_pw))
            return TeamBackend(url, result.pop('token')), result
        self._authenticate(url, change)

    @Slot()
    def refreshTeamState(self):
        client = self.backend
        if client:
            self._authenticate(self._url, lambda: (client, client.request('GET', '/auth/me')), False)

    def revoke(self):
        if self._revoking or not self.connected:
            return
        self._epoch += 1
        self._revoking = True
        self.workspaceInvalidated.emit()
        self.toast.emit('你的访问权限已变更，请重新提问或联系管理员。')
        self.refreshTeamState()

    def expireSession(self):
        if self.store and self.store.data.pop('team', None):
            self.store.save()
        self.switchToPersonal()

    @Slot()
    def switchToPersonal(self):
        self._revoking = False
        self._epoch += 1
        self.backend = None
        self._team, self._user = {}, {}
        self._url, self._error, self._status, self._pending = '', '', 'offline', 0
        self.workspaceChanged.emit()
        self.changed.emit()

    @Slot()
    def logoutTeam(self):
        client = self.backend
        self.switchToPersonal()
        if self.store and self.store.data.pop('team', None):
            self.store.save()
            self.changed.emit()
        if client:
            self._worker.submit(client.request, 'POST', '/auth/logout')

    def close(self):
        self._epoch += 1
        self._worker.shutdown(wait=False, cancel_futures=True)

    def _call(self, name, method, path, body=None, proposal_token=''):
        if self.mode != 'team' or path.startswith('/admin/') and not self.isAdmin:
            self._error = HUB_MESSAGES['forbidden']
            if proposal_token:
                self.proposalFinished.emit(proposal_token, False, self._error)
            self.changed.emit()
            return
        client = self.backend

        def done(result):
            self._error = ''
            if name == 'proposals':
                self._pending = sum(r['state'] == 'pending_review' for r in result['items'])
            if method != 'GET':
                if name in ('review', 'submit'):
                    self._proposals()
                if name == 'submit':
                    self.toast.emit('已提交团队审核')
                if result.get('acl_revision', self.aclRevision) != self.aclRevision:
                    self._team['acl_revision'] = result['acl_revision']
                    self.workspaceChanged.emit()
                elif name in ('review', 'knowledgeSaved', 'sourceCreated'):
                    self.libraryChanged.emit()
                if name == 'roleChanged':
                    self.refreshTeamState()
            self.changed.emit()
            if name == 'password' and path == '/admin/users':
                self.received.emit('userCreated', result)
            elif name == 'groupChanged' and path == '/admin/groups':
                self.received.emit('groupCreated', result)
            self.received.emit(name, result)
        self._submit(lambda: client.request(method, path, body), done, proposal_token=proposal_token)

    def _proposals(self):
        self._call('proposals', 'GET', '/admin/proposals' if self.isAdmin else '/proposals/mine')

    @Slot(str, 'QVariantMap')
    @Slot(str, 'QVariantMap', str)
    def submitTeamProposal(self, kind, payload, token=''):
        self._call('submit', 'POST', '/proposals', knowledge_body(kind, payload), token)

    @Slot()
    def loadAdminUsers(self):
        self._call('users', 'GET', '/admin/users')

    @Slot('QVariantMap')
    def createTeamUser(self, body):
        self._call('password', 'POST', '/admin/users', select_fields(body, 'username email display_name role'))

    @Slot(str)
    def resetUserPassword(self, uid):
        self._call('password', 'POST', f'/admin/users/{segment(uid)}/reset-password')

    @Slot(str, str)
    def updateUserRole(self, uid, role):
        if self.isSuperadmin:
            self._call('roleChanged', 'PATCH', '/admin/users/' + segment(uid), dict(role=role))

    @Slot()
    def loadAdminGroups(self):
        self._call('groups', 'GET', '/admin/groups')

    @Slot(str)
    def createTeamGroup(self, name):
        self._call('groupChanged', 'POST', '/admin/groups', dict(name=name))

    @Slot(str)
    def deleteTeamGroup(self, gid):
        self._call('groupChanged', 'DELETE', '/admin/groups/' + segment(gid))

    @Slot(str, str, bool)
    def setGroupMember(self, gid, uid, add):
        self._call('groupChanged', 'POST' if add else 'DELETE',
                   f'/admin/groups/{segment(gid)}/members', dict(user_id=uid))

    @Slot()
    def loadAclGrants(self):
        self._call('grants', 'GET', '/admin/acl/grants')

    @Slot('QVariantMap')
    def addAclGrant(self, body):
        self._call('grantChanged', 'POST', '/admin/acl/grants', select_fields(
            body, 'subject_type subject_id resource_type resource_id table_name effect'))

    @Slot(str)
    def deleteAclGrant(self, gid):
        self._call('grantChanged', 'DELETE', '/admin/acl/grants/' + segment(gid))

    @Slot(str)
    def loadEffectivePermissions(self, uid):
        self._call('effective', 'GET', '/admin/acl/effective/' + segment(uid))

    @Slot()
    def loadAdminProjects(self):
        self._call('projects', 'GET', '/admin/projects')

    @Slot(str)
    def createTeamProject(self, name):
        self._call('projectCreated', 'POST', '/admin/projects', dict(name=name))

    @Slot()
    def loadAdminSources(self):
        self._call('sources', 'GET', '/admin/sources')

    @Slot('QVariantMap')
    def onboardTeamSource(self, body):
        self._call('sourceCreated', 'POST', '/admin/sources', select_fields(body, 'project_id name kind path'))

    @Slot()
    def loadAdminKnowledge(self):
        self._call('knowledge', 'GET', '/admin/knowledge')

    @Slot('QVariantMap')
    def saveAdminKnowledge(self, body):
        uid = body.get('id')
        self._call('knowledgeSaved', 'PUT' if uid else 'POST',
                   '/admin/knowledge' + ('/' + segment(uid) if uid else ''), knowledge_body(body['kind'], body))

    @Slot(str)
    def deleteAdminKnowledge(self, uid):
        self._call('knowledgeSaved', 'DELETE', '/admin/knowledge/' + segment(uid))

    @Slot()
    def loadAdminProposals(self):
        self._call('proposals', 'GET', '/admin/proposals')

    @Slot(str)
    def approveProposal(self, pid):
        self._call('review', 'POST', f'/admin/proposals/{segment(pid)}/approve')

    @Slot(str, str)
    def rejectProposal(self, pid, reason):
        self._call('review', 'POST', f'/admin/proposals/{segment(pid)}/reject', dict(reason=reason))

    @Slot()
    @Slot(str, str)
    def loadAuditLogs(self, action='', actor=''):
        params = urlencode({k: v for k, v in dict(action=action, actor=actor).items() if v})
        self._call('audit', 'GET', '/admin/audit?' + params)
