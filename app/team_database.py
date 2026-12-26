"""One memory-only native Database view per authenticated workspace."""
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from PySide6.QtCore import QStandardPaths, Slot

from .database import DatabaseManager


class TeamDatabase(DatabaseManager):
    def __init__(self, controller, backend):
        self._session = SimpleNamespace(id='', key=uuid4().hex, database_ask={})
        self._history_rows = []
        self._refresh_queued = False
        self._shown_run = ''
        self._worker = ThreadPoolExecutor(2, thread_name_prefix='TeamDatabase')
        super().__init__(controller, backend, team=True)
        controller.team.workspaceInvalidated.connect(self._invalidate)
        self.refresh_library()

    @Slot()
    def _invalidate(self):
        # Keep a cleared team view bound until /auth/me completes. A transient
        # switch to the personal manager would expose the wrong workspace.
        self.end_run(self._session)
        self.close()
        self.sourcesChanged.emit()
        self.knowledgeChanged.emit()
        self.tracesChanged.emit()
        self.changed.emit()

    def _current(self):
        return self._session

    def _records(self):
        return ()

    def _key(self, record, create=False):
        return self._session.key if record is self._session else ''

    def _scope_key(self, scope, scope_id, create=False):
        if (scope, scope_id) in (('team', 'team'), ('personal', 'me')):
            if not create or self.scopeWritable(scope):
                return scope_id
        if create:
            raise ValueError('当前资料范围为只读。')
        return ''

    def _source_file(self, *args):
        return None

    def _engine_paths(self):
        raise ValueError('当前资料范围为只读。')

    def mutate(self, *args, **kwargs):
        self.b.toast.emit('当前资料范围为只读。')

    def handle_event(self, record, event):
        # Local agent events have no authority over the team session.
        if event['type'] == 'database_activate':
            self._send(record, 'database_activate_response', id=event['id'], error='Database disabled')

    @Slot(object, object, object)
    def _finish(self, done, result, error):
        if self._closed:
            return
        if getattr(error, 'status', None) == 401:
            self.b.team.expireSession()
            return
        if isinstance(error, PermissionError) or getattr(error, 'code', None) == 'access_revoked':
            self.b.team.revoke()
            return
        done(result, error)

    def refresh_library(self):
        if not self._closed:
            self._refresh('team', 'team')

    def _refresh(self, scope, key, **kwargs):
        if not key or self._closed:
            return
        if self._pending:
            self._refresh_queued = True
            return
        self._pending.add('library')

        def done(library, error):
            self._pending.clear()
            if self._refresh_queued:
                self._refresh_queued = False
                self.refresh_library()
                return
            if error:
                self._last_error = str(error)
                self.b.toast.emit(str(error))
                return
            if library['acl_revision'] != self.b.team.aclRevision:
                self.b.team.refreshTeamState()
                return
            self._last_error = ''
            for name, sid in [('team', 'team'), ('personal', 'me')]:
                pair = name, sid
                self._rows[pair] = [
                    dict(s, state='ready', scope=name, scope_id=sid)
                    for s in library['sources']
                ] if name == 'team' else []
                self._knowledge_rows[pair] = {
                    k: [dict(r, scope=name) for r in library[k] if r['scope_id'] == sid]
                    for k in ('rules', 'descriptions', 'synonyms', 'examples')}
                self._knowledge_rows[pair]['documents'] = library['documents'] if name == 'team' else []
            self.sourcesChanged.emit()
            self.knowledgeChanged.emit()
            self.changed.emit()

        self._submit(lambda: self.backend.request('GET', '/library'), done)

    def _refresh_knowledge(self, scope, key):
        self._refresh(scope, key)

    def _merge(self, record, incoming):
        if record is self._session and not self._closed:
            for row in incoming:
                if 'status' in row:
                    row.update(scope='team', scope_id='team')
                    if row.get('sql_frames'):
                        row.setdefault('source_id', row['sql_frames'][0].get('source_id'))
            self._history_rows = self._reconcile(self._history_rows, incoming)
            self.tracesChanged.emit()
            if incoming and incoming[0].get('answer') and incoming[0]['run_id'] != self._shown_run:
                self._shown_run = incoming[0]['run_id']
                self.viewRequested.emit('history', self._shown_run)

    def _save_export(self, record, run_id, frame_id, value):
        if any(r.get('run_id') == run_id and r.get('main_frame_id') == frame_id for r in self._history_rows):
            self._merge(record, [dict(run_id=run_id, export=value)])

    def download(self, rid, fid):
        # Only the explicit Export action can materialize a team result.
        sid = self.sessionId
        directory = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)

        def fetch():
            export = self.backend.export_frame(sid, rid, fid)
            data = self.backend.download_export(export['download_url'])
            self.backend.get_run(sid, rid)  # Hub closes a revoked CSV stream at a batch boundary.
            return data

        def save(data, error):
            if error:
                self.b.toast.emit(str(error))
                return
            try:
                folder = Path(directory) if directory else Path.home() / 'Downloads'
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / ('Umeko-' + uuid4().hex[:12] + '.csv')
                with path.open('xb') as file:
                    file.write(data)
                self.b.toast.emit(str(path))
            except OSError as exc:
                self.b.toast.emit(str(exc))
        self._submit(fetch, save)

    def ask(self, question, rid='', choice=''):
        record = self._session
        if self._closed or record.database_ask or not question.strip():
            return False
        if not rid and self.pendingClarification:
            return self.submitClarification(self.pendingClarification['run_id'], '', question)
        sid = record.key
        request = uuid4().hex
        record.database_ask = dict(running=True, question=question, run_id=rid, request_id=request,
                                   stage='analyzing', started_at=int(time.time() * 1000))
        self.viewRequested.emit('history', '')
        self.activeAskChanged.emit()
        self._elapsed.start()

        revision = self.b.team.aclRevision

        def start():
            library = self.backend.request('GET', '/library')
            if library['acl_revision'] != revision:
                return None
            if rid:
                return self.backend.resume_run(sid, rid, dict(request_id=request, choice=choice or None,
                                                               text=None if choice else question))
            return self.backend.start_run(sid, dict(question=question, request_id=request,
                source_ids=[s['id'] for s in library['sources']],
                collection_ids=[s['id'] for s in library['documents']]))

        def started(snapshot, error):
            if not error and snapshot is None:
                self.end_run(record)
                self.b.team.revoke()
                return
            if error:
                record.database_ask = {}
                self.activeAskChanged.emit()
                self.b.toast.emit(str(error))
                return
            self._clarification(record, snapshot)
            record.database_ask['question'] = snapshot['question']
            record.database_event_cursor = snapshot['run_id'], snapshot['last_seq']
            self._progress(record, snapshot)

        self._submit(start, started)
        return True
