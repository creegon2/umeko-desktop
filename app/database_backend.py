"""Database transport boundary. Event readers never occupy the admin worker."""
import csv
import json
import threading
from http.client import HTTPConnection, HTTPException
from itertools import islice
from pathlib import Path
from typing import Iterator, Protocol
from urllib.parse import quote


class DatabaseBackend(Protocol):
    local: bool
    extra_scopes: list[dict]

    def scope_writable(self, scope: str) -> bool: ...
    def capabilities(self) -> list[str]: ...
    def list_sources(self, scope, key) -> list[dict]: ...
    def active_run(self, sid, request_id) -> dict: ...
    def get_run(self, sid, rid) -> dict: ...
    def subscribe_events(self, sid, rid, after) -> Iterator[dict]: ...
    def resume_run(self, sid, rid, body) -> dict: ...
    def cancel_run(self, sid, rid) -> dict: ...
    def get_frame(self, sid, rid, fid, offset, limit) -> dict: ...
    def export_frame(self, sid, rid, fid) -> dict: ...
    def diagnosis(self, sid, rid) -> dict: ...
    def list_history(self, sid, offset) -> dict: ...
    def list_knowledge(self, scope, key, kind) -> dict: ...
    def save_knowledge(self, scope, key, kind, body) -> dict: ...
    def delete_knowledge(self, scope, key, kind, uid) -> dict: ...


def segment(value):
    return quote(str(value), safe='')


def resource(scope, key, kind):
    group = 'sessions' if scope == 'session' else 'scopes'
    return f'/admin/{group}/{segment(key)}/{kind}'


def run_path(sid, rid):
    return resource('session', sid, 'runs') + '/' + segment(rid)


class PersonalBackend:
    local = True
    extra_scopes = ()

    def __init__(self, daemon, disk_info):
        self.daemon = daemon
        self.disk_info = disk_info

    def scope_writable(self, scope):
        return scope in ('session', 'project', 'global')

    def capabilities(self):
        info = self.disk_info()
        caps = list(info['capabilities'])
        health = self.daemon.health_info if self.daemon.live() else None
        if health is not None:
            online = health.get('capabilities', ['scopes_v3', 'schema_v1', 'lazy_stdio', 'history_v1'])
            caps = [cap for cap in caps if cap in (online or [])]
        return caps

    def list_sources(self, scope, key):
        return self.daemon.request('GET', resource(scope, key, 'sources'))['sources']

    def active_run(self, sid, request_id):
        result = self.daemon.request('GET', resource('session', sid, 'runs/active'))
        rows = result if isinstance(result, list) else result.get('runs', result.get('items', [result]))
        return next((row for row in rows if row.get('request_id') == request_id), {})

    def get_run(self, sid, rid):
        return self.daemon.request('GET', run_path(sid, rid))

    def subscribe_events(self, sid, rid, after):
        client = HTTPConnection('127.0.0.1', self.daemon.port, timeout=12)
        try:
            client.request('GET', run_path(sid, rid) + f'/events?after={after}',
                           headers={'Authorization': 'Bearer ' + self.daemon.admin,
                                    'Accept': 'text/event-stream'})
            response = client.getresponse()
            if response.status != 200:
                if response.status in (401, 403):
                    raise PermissionError()
                raise HTTPException(str(response.status))
            data = []
            for line in response:
                if line.startswith(b'data:'):
                    data.append(line[5:].strip())
                elif not line.strip() and data:
                    yield json.loads(b'\n'.join(data))
                    data.clear()
        finally:
            client.close()

    def resume_run(self, sid, rid, body):
        return self.daemon.request('POST', run_path(sid, rid) + '/resume', body, timeout=120)

    def cancel_run(self, sid, rid):
        return self.daemon.request('POST', run_path(sid, rid) + '/cancel')

    def get_frame(self, sid, rid, fid, offset, limit):
        return self.daemon.request('GET', run_path(sid, rid) +
                                   f'/frames/{segment(fid)}?offset={offset}&limit={limit}')

    def export_frame(self, sid, rid, fid):
        return self.daemon.request('POST', run_path(sid, rid) + f'/frames/{segment(fid)}/export',
                                   timeout=30)

    def diagnosis(self, sid, rid):
        return self.daemon.request('GET', run_path(sid, rid) + '/diagnosis?summary=true')

    def list_history(self, sid, offset):
        return self.daemon.request('GET', resource('session', sid, 'history') + f'?limit=50&offset={offset}')

    def list_knowledge(self, scope, key, kind):
        return self.daemon.request('GET', resource(scope, key, kind))

    def save_knowledge(self, scope, key, kind, body):
        route = resource(scope, key, kind)
        if body.get('id'):
            return self.daemon.request('PUT', route + '/' + segment(body['id']), body)
        return self.daemon.request('POST', route, body)

    def delete_knowledge(self, scope, key, kind, uid):
        return self.daemon.request('DELETE', resource(scope, key, kind) + '/' + segment(uid))


def csv_preview(row, limit):
    path = Path(row.get('csv_path') or row.get('csv') or '')
    if path.suffix.lower() != '.csv' or not path.is_file():
        raise ValueError('CSV unavailable')
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream)
        columns = next(reader, [])
        rows = list(islice(reader, limit))
    total = row.get('row_count')
    return dict(columns=columns, rows=rows, offset=0, limit=limit, row_count=total,
                preview_row_count=len(rows), truncated=total > len(rows) if total is not None else len(rows) == limit)


class DatabaseRunStream(threading.Thread):
    """One cancellable reader per active session. Recover gaps from the run snapshot."""

    def __init__(self, backend, sid, rid, publish, after=0):
        super().__init__(daemon=True, name='DatabaseRunStream')
        self.backend, self.sid, self.rid = backend, sid, rid
        self.publish, self.after = publish, after
        self.stopped = threading.Event()

    @staticmethod
    def finished(snapshot):
        return (snapshot.get('status') in ('failed', 'cancelled', 'suspended') or
                snapshot.get('status') == 'done' and not snapshot.get('auxiliary_pending'))

    def run(self):
        delay = 0.25
        while not self.stopped.is_set():
            try:
                for event in self.backend.subscribe_events(self.sid, self.rid, self.after):
                    if self.stopped.is_set():
                        return
                    if event.get('run_id') != self.rid or event['seq'] <= self.after:
                        continue
                    self.after = event['seq']
                    delay = 0.25
                    self.publish(event)
                    if event['type'] in ('run.failed', 'run.cancelled', 'clarification.required') or (
                            event['type'] in ('answer.ready', 'answer.updated') and self.finished(event['payload'])):
                        return
            except PermissionError:
                return
            except (OSError, HTTPException, ValueError, RuntimeError, KeyError) as exc:
                if getattr(exc, 'status', None) in (401, 403):
                    return
            if self.stopped.wait(delay):
                return
            try:
                snapshot = self.backend.get_run(self.sid, self.rid)
                self.after = max(self.after, snapshot['last_seq'])
                self.publish(dict(type='snapshot', run_id=self.rid, seq=self.after, payload=snapshot))
                if self.finished(snapshot):
                    return
            except (OSError, HTTPException, ValueError, RuntimeError, KeyError) as exc:
                if isinstance(exc, PermissionError) or getattr(exc, 'status', None) in (401, 403, 404):
                    return
            delay = min(5, delay * 2)
