"""Host bindings for the built-in Database widget and its session lease.

The manager deliberately keeps the engine dormant while the UI is reading
metadata.  ``bridge.json`` and the per-session trace sidecars are the cold
read format, so opening Settings after a restart does not allocate engine
processes or model memory.
"""
import ast
import os
import hashlib
from .database_backend import DatabaseBackend, PersonalBackend, DatabaseRunStream, csv_preview
from .database_sources import SOURCE_ERRORS, SourceOperations
from .database_knowledge import KnowledgeOperations
import json
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from http.client import HTTPConnection, HTTPException
import re
import shutil
import stat
import sys
import sysconfig
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QCoreApplication, QObject, QTimer, Signal, Property, Slot

from .model_groups import GROUP_MODEL, GROUP_PROVIDER

SUPPORTED = sys.platform == 'win32' and sysconfig.get_platform() == 'win-amd64'
SQLITE_SUFFIXES = ('.sqlite', '.sqlite3', '.db')
TABLE_SUFFIXES = ('.xlsx', '.xls', '.csv') + SQLITE_SUFFIXES
# measured by the engine side, 2026-12-16; the bridge's START_ERROR is the final guard
HOME_LIMIT, ENGINE_LIMIT, WEIGHTS_LIMIT, EXPORT_LIMIT = 104, 157, 244, 200
HB_HOME_LIMIT = 94
PATH_ERROR = '数据库的数据或组件文件夹路径太长，Windows 无法创建需要的文件。请在 Umeko Desktop 设置的「Umeko 数据缓存目录」里把数据目录迁移到路径更短的文件夹（例如 C:\\Umeko）；如果另行设置过「本地能力管理 → 存储位置」，请一并迁移到路径更短的文件夹，然后再试。'
ASSETS = ('data-qa-engine', 'data-qa-bge-base-zh')
SELECTORS = ('data-qa', *ASSETS)
TOOLS = tuple('mcp__umeko_database__' + name for name in ('add_data_file', 'data_status', 'list_data', 'ask'))
INTERNAL_SERVER = 'umeko_database'


def check_tables(database, record, tables):
    """Use one native check per drop/send, isolating bad files only on failure."""
    if not tables:
        return [], []
    try:
        database.preflight(record, tables)
        return [], []
    except ValueError as error:
        batch_error = str(error)

    def message(item, error):
        return f"{item.get('name') or Path(item['path']).name}：{error}"

    if len(tables) == 1:
        return tables, [message(tables[0], batch_error)]
    rejected, errors = [], []
    for item in tables:
        try:
            database.preflight(record, [item])
        except ValueError as error:
            rejected.append(item)
            errors.append(message(item, error))
    # Storage capacity is checked against the whole batch. A collection
    # may be too large even when every individual file fits.
    return (rejected, errors) if rejected else (tables, [batch_error])


def diagnosis_text(summary, english=False):
    if isinstance(summary, str):
        return summary
    if not isinstance(summary, dict):
        return ''

    def label(zh, en):
        return en if english else zh

    def seconds(value):
        return f'{round(value, 3):g}' + label(' 秒', 's')

    lines = []
    status = summary.get('status')
    if isinstance(status, str) and status:
        names = {
            'running': label('运行中', 'Running'), 'failed': label('失败', 'Failed'),
            'cancelled': label('已取消', 'Cancelled'), 'suspended': label('等待确认', 'Awaiting confirmation'),
            'resumed': label('已继续', 'Resumed'),
        }
        if status in ('ok', 'success', 'done', 'completed'):
            status = label('成功', 'Succeeded')
        lines.append(label('状态', 'Status') + ' · ' + names.get(status, status))
    total = summary.get('total_seconds')
    if isinstance(total, (int, float)):
        lines.append(label('总耗时', 'Total time') + ' · ' + seconds(total))
    breakdown = summary.get('breakdown')
    if isinstance(breakdown, dict):
        stages = {
            'sql': 'SQL', 'execution': label('执行查询', 'Query execution'),
            'retrieval': label('检索', 'Retrieval'), 'generation': label('生成回答', 'Answer generation'),
            'planning': label('规划查询', 'Planning'), 'other': label('其他', 'Other'),
            'model': label('模型处理', 'Model'), 'database': label('数据库', 'Database'),
            'waiting': label('等待', 'Waiting'),
        }
        for stage, duration in list(breakdown.items())[:6]:
            if isinstance(duration, dict):
                duration = duration.get('seconds')
            if isinstance(duration, (int, float)):
                name = stage.removesuffix('_seconds')
                lines.append(stages.get(name, name.replace('_', ' ')) + ' · ' + seconds(duration))
    sql = summary.get('sql')
    if isinstance(sql, str) and sql.strip():
        lines.append('SQL · ' + ' '.join(sql.split())[:240])
    elif isinstance(sql, list):
        lines.append(label('查询次数', 'Queries') + ' · ' + str(len(sql)))
    elif isinstance(sql, dict):
        for key, title in [('count', label('查询次数', 'Queries')), ('failed', label('失败次数', 'Failures'))]:
            if type(sql.get(key)) is int:
                lines.append(title + ' · ' + str(sql[key]))
    if summary.get('final_result_empty'):
        lines.append(label('查询结果为空。', 'The query returned no rows.'))
    if summary.get('database_connection_failure'):
        lines.append(label('数据库连接失败。', 'Database connection failed.'))
    if summary.get('fallback_succeeded'):
        lines.append(label('备用查询成功。', 'The fallback query succeeded.'))
    return '\n'.join(lines)


class DatabaseRequestError(RuntimeError):
    """HTTP failure preserving the engine's structured error payload."""
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload if isinstance(payload, dict) else {}
        error = self.payload.get('error')
        detail = error if isinstance(error, dict) else {}
        self.code = next((v for v in (self.payload.get('error_code'), detail.get('code'), error)
                          if isinstance(v, str) and v), '')
        messages = {
            'knowledge_conflict': '该条知识刚刚已被更新，请刷新后重试。',
            **SOURCE_ERRORS,
            'pdf_no_extractable_text': '该 PDF 未包含可提取的文字（可能是扫描图片），请先 OCR 处理后再导入。',
            'encrypted_document': '该文档已加密或受密码保护，请先取消密码后再导入。',
            'empty_document': '该文档是空的，没有可索引的文字内容。',
            'schema_changed': '原数据表结构已变更，请重新导入预览后再提交。',
            'preview_expired': '导入预览已过期，请重新选择文件生成预览。',
            'preview_not_found': '导入预览已过期，请重新选择文件生成预览。',
        }
        super().__init__(messages.get(self.code) or detail.get('message') or self.payload.get('message')
                         or self.code or '数据库服务请求失败')


LEGACY = dict(bridge_version='0.3.0', protocol_version=3, document_formats=[],
              capabilities=['scopes_v3', 'schema_v1', 'lazy_stdio', 'history_v1'])


def engine_info(engine):
    if engine:
        try:
            info = json.loads(Path(engine).with_name('capabilities.json').read_text('utf8'))
            if isinstance(info, dict) and isinstance(info.get('capabilities'), list):
                return {**LEGACY, **info}
        except (OSError, ValueError):
            pass
    return LEGACY.copy()


def path_fits(path, limit):
    return len(str(Path(path).resolve()).encode('utf-16-le')) <= limit * 2


def remove_deleted_homes(root, homes, deleted, daemon=None):
    # Snapshot metadata before deletion, then act only on successful deletions.
    def writable_retry(function, path, error):
        if not isinstance(error, PermissionError) or function not in (os.unlink, os.rmdir):
            raise error
        if os.name == 'nt':
            os.chmod(path, stat.S_IWRITE)
        else:
            os.chmod(Path(path).parent, stat.S_IRWXU)
        function(path)

    retained = {key for sid, key in homes.items() if sid not in deleted}
    for sid in deleted:
        key = homes.get(sid)
        if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{12,32}', key):
            continue
        if daemon and key not in retained:
            # A broken daemon must never block conversation deletion forever.
            # The purge journal is durable, so a later daemon wake can retry it.
            try:
                daemon.worker.submit(daemon.purge, key).result(timeout=getattr(daemon, 'PURGE_TIMEOUT', 2))
            except (FutureTimeout, OSError, RuntimeError):
                # Preserve the retry request even when purge itself failed
                # before it could append to the daemon journal.
                daemon.home.mkdir(parents=True, exist_ok=True)
                journal = daemon.home / 'pending-deletes.json'
                try:
                    queue = json.loads(journal.read_text('utf8')) if journal.exists() else []
                except (OSError, ValueError):
                    queue = []
                if key not in queue:
                    queue.append(key)
                    tmp = journal.with_suffix('.tmp')
                    tmp.write_text(json.dumps(queue), encoding='utf8')
                    tmp.replace(journal)
        if key not in retained:
            (root / f'session-{key}.origins.json').unlink(missing_ok=True)
        folder = root / key
        if key in retained or not folder.exists() or folder.is_symlink() or folder.is_junction():
            continue
        if folder.resolve().parent == root.resolve():
            shutil.rmtree(folder, onexc=writable_retry)


def release(record):
    grant = getattr(record, 'data_grant', None)
    if grant:
        daemon, key, generation, *_ = grant
        record.data_grant = None
        try:
            daemon.worker.submit(daemon.revoke, key, generation)
        except RuntimeError:
            pass
    record.data_learning = set()
    lease = getattr(record, 'data_lease', None)
    if lease:
        server, session, _ = lease
        server.data_grants.revoke(session)
        record.data_lease = None
    record.data_generation = None
    record.data_starting = False


def data_records(pool):
    return [r for r in tuple(pool.records.values()) if getattr(r, 'data_lease', None) or getattr(r, 'data_grant', None)
            or (getattr(r, 'data_requested', False) and r.process)]


def data_busy(records):
    return any(getattr(r, 'busy', False) or getattr(r, "data_learning", None) or getattr(r, 'subagents_active', False) or getattr(r, 'background_jobs_active', False)
               for r in records)


def retire_idle(pool):
    records = data_records(pool)
    if data_busy(records):
        raise ValueError('数据库正在运行，请先停止相关对话再卸载或迁移。')
    for record in records:
        pool.retire(record)
        record.data_requested = False



class DaemonProcess:
    """Keep the process handle until the exit watcher has finished."""
    def __init__(self, job, engine, home, env, secret):
        import msvcrt
        from .bash_job_windows import launch, environment_block
        from .windows_job import close_handle
        self.done = threading.Event()
        reader, writer = os.pipe()
        with os.fdopen(writer, 'wb') as pipe, os.fdopen(reader, 'rb'), open(os.devnull, 'wb') as sink:
            handles = [msvcrt.get_osfhandle(fd) for fd in (reader, sink.fileno())]
            for h in handles:
                os.set_handle_inheritable(h, True)
            info = launch({'args': [str(engine), 'daemon', '--host-managed', str(home)],
                           'cwd': str(engine.parent)}, job, *handles, env=environment_block(env))
            self.pid = info.pid

            def watch():
                from .bash_job_windows import wait_process
                wait_process(info.process, 0xffffffff)
                close_handle(info.process)
                self.done.set()

            threading.Thread(target=watch, daemon=True).start()
            pipe.write(json.dumps({'admin_token': secret}).encode() + b'\n')

    def poll(self):
        return 1 if self.done.is_set() else None


class SharedDataDaemon:
    """Only the FIFO worker touches process state, grants or the purge journal."""
    PURGE_TIMEOUT = 2.0

    def __init__(self, home):
        self.home = home
        self.worker = ThreadPoolExecutor(1, thread_name_prefix='data-daemon')
        self._endpoint_lock = threading.Lock()
        self.active_tokens = {}
        self.proc = self.job = self.port = self.admin = None
        self.config = None
        self.closed = threading.Event()
        self.on_restart = self.on_health = None
        self.health_info = None
        self.journal = home / 'ephemeral-docs.json'
        try:
            entries = json.loads(self.journal.read_text('utf8'))
            self.ephemeral = frozenset((k, d) for k, d in entries
                                       if re.fullmatch('[a-zA-Z0-9_-]+', k)
                                       and re.fullmatch('[a-zA-Z0-9_-]+', d))
        except (OSError, ValueError, TypeError):
            self.ephemeral = frozenset()
        self.stale = self.ephemeral

    def _save_documents(self, entries):
        tmp = self.journal.with_suffix('.tmp')
        tmp.write_text(json.dumps(sorted(entries)), 'utf8')
        tmp.replace(self.journal)
        self.ephemeral = entries

    def track_document(self, key, doc_id):
        try:
            self._save_documents(self.ephemeral | {(key, doc_id)})
        except OSError:
            self.request('DELETE', f'/admin/sessions/{key}/documents/{doc_id}', timeout=30)
            raise

    def cleanup_documents(self, key=None):
        if not self.live() or 'documents_v1' not in (self.health_info or {}).get('capabilities', []):
            self.stale |= {(k, d) for k, d in self.ephemeral if k == key}
            return
        for session, doc_id in self.ephemeral if key is not None else self.stale:
            if key is not None and session != key:
                continue
            try:
                self.request('DELETE', f'/admin/sessions/{session}/documents/{doc_id}', timeout=30)
            except DatabaseRequestError as exc:
                if exc.code not in ('document_not_found', 'doc_not_found', 'unknown_session'):
                    self.stale |= {(session, doc_id)}
                    continue
            except (OSError, HTTPException):
                self.stale |= {(session, doc_id)}
                continue
            self._save_documents(self.ephemeral - {(session, doc_id)})
            self.stale -= {(session, doc_id)}

    @staticmethod
    def _scopes(scopes):
        if scopes is None:
            return []
        if isinstance(scopes, dict):
            scopes = [scopes]
        if not isinstance(scopes, (list, tuple)) or len(scopes) > 8:
            raise ValueError('数据库服务请求失败')
        result = []
        seen = set()
        for row in scopes:
            if not isinstance(row, dict):
                raise ValueError('数据库服务请求失败')
            key, kind = row.get('id'), row.get('kind')
            if (not isinstance(key, str) or not re.fullmatch('global|[0-9a-f]{12,32}', key)
                    or kind not in ('global', 'project') or (kind == 'global') != (key == 'global')):
                raise ValueError('数据库服务请求失败')
            if key not in seen:
                seen.add(key)
                result.append(dict(id=key, kind=kind))
        return result

    def endpoint(self):
        with self._endpoint_lock:
            if self.port is None or self.admin is None:
                raise RuntimeError('数据库服务未运行')
            return self.port, self.admin

    def request(self, method, path, body=None, timeout=5, headers=None):
        port, admin = self.endpoint()
        client = HTTPConnection('127.0.0.1', port, timeout=timeout)
        try:
            request_headers = {'Authorization': 'Bearer ' + admin,
                               'Content-Type': 'application/json'}
            if headers:
                request_headers.update({str(key): str(value) for key, value in headers.items()})
            client.request(method, path, json.dumps(body) if body else None,
                           request_headers)
            response = client.getresponse()
            raw = response.read()
            try:
                payload = json.loads(raw.decode('utf-8')) if raw else {}
            except (UnicodeError, ValueError):
                payload = {'error': raw.decode('utf-8', errors='replace') if raw else ''}
            if not 200 <= response.status < 300:
                raise DatabaseRequestError(response.status, payload)
            return payload
        finally:
            client.close()

    def json_request(self, method, path, body=None, timeout=10, headers=None):
        return self.request(method, path, body, timeout, headers)

    def live(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        if self.job is None:
            return
        from .bash_job_windows import cleanup
        from .windows_job import close_handle
        try:
            if self.live() and self.port:
                try:
                    self.request('POST', '/retire', timeout=2)
                    self.proc.done.wait(2)
                except (OSError, RuntimeError, HTTPException):
                    pass
            if cleanup(self.job)['remaining']:
                raise RuntimeError('数据库服务未能完全退出')
        finally:
            close_handle(self.job)
            with self._endpoint_lock:
                self.proc = self.job = self.port = self.admin = None

    def retire(self):
        self.stale |= self.ephemeral
        self.cleanup_documents()
        self.active_tokens.clear()
        self.config = None
        self.stop()

    def monitor(self, proc):
        proc.done.wait()
        if not self.closed.is_set():
            try:
                self.worker.submit(self.recover, proc)
            except RuntimeError:
                pass

    def recover(self, proc=None):
        if (proc is None or proc is self.proc) and self.active_tokens and not self.live():
            config = self.config
            if not config:
                return
            self.ensure(*config)
            if self.on_restart:
                self.on_restart()

    def ensure(self, engine, weights):
        if self.live():
            return
        from .windows_job import create_kill_on_close_job
        self.stop()
        self.config = engine, weights
        self.home.mkdir(parents=True, exist_ok=True)
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith('RUBIK_')}
        bypass = ','.join(filter(None, [env.pop('NO_PROXY', ''), env.pop('no_proxy', ''), '127.0.0.1,localhost,::1']))
        env['NO_PROXY'] = bypass  # CreateProcessW resolves both spellings case-insensitively.
        try:
            idle = int(env.get('UMEKO_DATABASE_EMBED_IDLE_SECONDS', '180'))
        except ValueError:
            idle = 180
        env.update(RUBIK_HOME=str(self.home), RUBIK_HB_HOME=str(self.home.parent / 'hb'),
                   RUBIK_WEIGHTS=str(weights), RUBIK_EMBED_MODEL='bge-base-zh-v1.5',
                   OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', NUMEXPR_NUM_THREADS='1',
                   RUBIK_EMBED_IDLE_SECONDS=str(idle if idle > 0 else 180), RUBIK_DISABLE_STARTUP_WARM='1',
                   RUBIK_KNOWLEDGE_CACHE_BUDGET_BYTES='134217728', RUBIK_KNOWLEDGE_CACHE_IDLE_S='300',
                   RUBIK_KNOWLEDGE_CACHE_CAPACITY='4', RUBIK_STRICT_SOURCE_CHAT_MODEL='1',
                   RUBIK_ADMIN_ONLY='1',
                   RUBIK_DISABLE_ASSIST_BACKFILL='1')
        admin = secrets.token_urlsafe(32)
        self.job = create_kill_on_close_job()
        try:
            self.proc = DaemonProcess(self.job, Path(engine), self.home, env, admin)
            deadline = time.monotonic() + 45
            while self.live() and not self.closed.is_set() and time.monotonic() < deadline:
                try:
                    info = json.loads((self.home / 'service.json').read_text('utf8'))
                    if info.get('pid') == self.proc.pid and info.get('shared') and 30000 <= info['port'] < 40000:
                        with self._endpoint_lock:
                            self.port, self.admin = info['port'], admin
                        self.health_info = self.request('GET', '/health', timeout=2)
                        if self.on_health:
                            self.on_health()
                        break
                except (OSError, ValueError, KeyError, HTTPException):
                    pass
                self.proc.done.wait(.075)
            else:
                raise RuntimeError('数据库服务启动失败')
            self._drain_pending_journal()
            self.cleanup_documents()
            for key, grant in self.active_tokens.items():
                self.register(key, grant)
            threading.Thread(target=self.monitor, args=(self.proc,), daemon=True).start()
        except Exception:
            self.stop()
            raise

    def register(self, key, grant, headers=None):
        generation, token, exports, scopes = grant
        body = dict(session_id=key, token=token, export_dir=str(exports), read_scopes=self._scopes(scopes))
        self.request('POST', '/admin/sessions', body, 30, headers)
        self.active_tokens[key] = grant

    def activate(self, engine, weights, key, grant):
        self.ensure(engine, weights)
        self.register(key, grant)

    def _queue_pending_delete(self, key):
        self.home.mkdir(parents=True, exist_ok=True)
        path = self.home / 'pending-deletes.json'
        try:
            queue = json.loads(path.read_text('utf8')) if path.exists() else []
            if not isinstance(queue, list):
                queue = []
        except (OSError, UnicodeError, ValueError):
            queue = []
        if key not in queue:
            queue.append(key)
            tmp = path.with_suffix('.tmp')
            tmp.write_text(json.dumps(queue), encoding='utf8')
            tmp.replace(path)

    def _drain_pending_journal(self):
        path = self.home / 'pending-deletes.json'
        if not path.exists():
            return
        try:
            queue = json.loads(path.read_text('utf8'))
            queue = [key for key in queue if isinstance(key, str)] if isinstance(queue, list) else []
        except (OSError, UnicodeError, ValueError):
            queue = []
        remaining = []
        deadline = time.monotonic() + self.PURGE_TIMEOUT
        for key in queue:
            if not re.fullmatch('[0-9a-f]{12,32}', key):
                continue
            if time.monotonic() >= deadline:
                remaining.append(key)
                continue
            try:
                self.request('DELETE', f'/admin/sessions/{key}', timeout=self.PURGE_TIMEOUT)
            except (OSError, RuntimeError, HTTPException):
                remaining.append(key)
        if remaining:
            path.write_text(json.dumps(remaining), encoding='utf8')
        else:
            try:
                path.unlink()
            except OSError:
                pass

    def revoke(self, key, gen):
        if self.active_tokens.get(key, (None,))[0] != gen:
            return
        del self.active_tokens[key]
        if self.live():
            try:
                self.request('DELETE', f'/admin/sessions/{key}/token')
            except (OSError, RuntimeError, HTTPException):
                self.stop()
                self.recover()

    def purge(self, key):
        self.active_tokens.pop(key, None)
        if self.live():
            try:
                self.request('DELETE', f'/admin/sessions/{key}', timeout=self.PURGE_TIMEOUT)
                return
            except (OSError, RuntimeError, HTTPException):
                self.stop()
        self._queue_pending_delete(key)
        self.recover()

    def close(self):
        self.closed.set()
        try:
            self.worker.submit(self.retire).result(timeout=self.PURGE_TIMEOUT + 1)
        except FutureTimeout:
            # Keep the queued retirement alive while the last bounded request exits.
            pass
        finally:
            self.worker.shutdown(wait=False)


class DatabaseManager(KnowledgeOperations, SourceOperations):
    """Own the private engine and marshal worker completions back to Qt."""
    changed = Signal()
    installedChanged = Signal()
    sourcesChanged = Signal()
    historyCleared = Signal()
    viewRequested = Signal(str, str)
    tracesChanged = Signal()
    traceRowsReady = Signal(str, 'QVariantList')
    _completed = Signal(object, object, object)
    _restarted = Signal()

    activeAskChanged = Signal()
    pendingClarificationChanged = Signal()
    framePreviewReady = Signal(str, str, 'QVariantMap')
    diagnosisReady = Signal(str, str)
    _streamEvent = Signal(object, object, object)

    def __init__(self, backend, database_backend: DatabaseBackend | None = None, *, team=False):
        super().__init__(backend if isinstance(backend, QObject) else None)
        self.b = backend
        self.manager = backend.localCapabilities
        self.private_root = Path(backend.store.directory) / 'cowork' / 'data-private'
        self._team = team
        self.daemon = None if team else SharedDataDaemon(self.private_root / 'shared')
        self.backend = database_backend or PersonalBackend(self.daemon, lambda: self._disk)
        self._streams = {}
        self._cold_cache = (None, {})
        self._elapsed = QTimer(self)
        self._elapsed.setInterval(1000)
        self._elapsed.timeout.connect(self._tick_ask)
        self._streamEvent.connect(self._run_event)
        self.changed.connect(self.activeAskChanged.emit)
        self.changed.connect(self.pendingClarificationChanged.emit)
        self._completed.connect(self._finish)
        self._restarted.connect(self._restart)
        if not team:
            self.daemon.on_restart = self._restarted.emit
        self._rows = {}
        self._pending = set()
        self._build_grants = {}
        self._starter_deadlines = {}
        self._asks = {}
        self._trace_request = 0
        self._writes = 0
        self._closed = False
        self._daemon_epoch = 0
        self._start_operations = 0
        self._last_error = ''
        self._installed = self.installed
        self._init_knowledge()
        if not team:
            self._disk = self._engine_info()
            self.daemon.on_health = self.changed.emit
        if not team and hasattr(self.manager, 'assetsChanged'):
            self.manager.assetsChanged.connect(self._assets)
        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self._poll)
        self.renewal = QTimer(self)
        self.renewal.setInterval(300000)
        self.renewal.timeout.connect(self._renew)

    def _start_begin(self):
        self._start_operations += 1
        self.changed.emit()

    def _start_end(self, error=None):
        self._start_operations = max(0, self._start_operations - 1)
        if error:
            self._last_error = str(error)
        elif self._online():
            self._last_error = ''
        self.changed.emit()

    def _submit(self, fn, done):
        if self._closed:
            return

        def complete(task):
            if task.cancelled():
                return
            error = task.exception()
            if not self._closed:
                self._completed.emit(done, None if error else task.result(), error)
        worker = self._worker if self._team else self.daemon.worker
        worker.submit(fn).add_done_callback(complete)

    @Slot(object, object, object)
    def _finish(self, done, result, error):
        if not self._closed:
            done(result, error)

    def _current(self):
        return getattr(self.b, '_view', None)

    def _records(self):
        return tuple(getattr(getattr(self.b, '_pool', None), 'records', {}).values())

    def widget_changed(self):
        for record in self._records():
            enabled = self.enabled_for(record)
            if not enabled:
                release(record)
            self._send(record, 'database_set_enabled', enabled=enabled)
        self.changed.emit()

    def upload_documents_for_turn(self, key, items, workdir=None, workspace=None):
        """FIFO worker transaction. Publish attachments only after the whole batch succeeds."""
        if self.b.store.data['agent'].get('safeMode'):
            raise ValueError('安全模式下数据库暂停使用。关闭安全模式后即可继续。')
        if not key or not self.supportsDocuments:
            raise ValueError('当前本地数据引擎版本较旧，更新组件后可使用参考文档与业务规则功能。')
        endpoint = f'/admin/sessions/{key}/documents'
        uploaded = []
        name = ''
        try:
            for item in items:
                name = item.get('name') or Path(str(item.get('path') or '')).name
                path = self._local_path(item.get('path'))
                if item.get('databaseUsage') not in ('turn_ref', 'library'):
                    raise ValueError('数据库服务请求失败')
                self._knowledge_preflight('document-check', path)
                doc = self._admin_work('session', key, 'POST', endpoint,
                                       dict(path=path, display_name=name), timeout=180,
                                       workdir=workdir, workspace=workspace)
                doc_id = doc['id']
                if item['databaseUsage'] == 'turn_ref':
                    self.daemon.track_document(key, doc_id)
                uploaded.append((doc_id, name))
        except Exception as exc:
            self.rollback_documents(key, uploaded)
            raise ValueError(f'{name}：{exc}') from exc
        return uploaded

    def rollback_documents(self, key, uploaded):
        """Undo only this unsent batch, preserving earlier clarification references."""
        for doc_id, _ in reversed(uploaded):
            pair = (key, doc_id)
            try:
                self.daemon.request('DELETE', f'/admin/sessions/{key}/documents/{doc_id}', timeout=30)
                if pair in self.daemon.ephemeral:
                    self.daemon._save_documents(self.daemon.ephemeral - {pair})
                self.daemon.stale -= {pair}
            except (OSError, RuntimeError, HTTPException):
                self.daemon.stale |= {pair}
                if pair not in self.daemon.ephemeral:
                    self.daemon._save_documents(self.daemon.ephemeral | {pair})

    def cleanup_documents(self, record):
        key = self._key(record)
        record.database_turn_daemon = None
        if key:
            self.daemon.worker.submit(self.daemon.cleanup_documents, key)

    def _engine_info(self):
        return engine_info((self.manager.paths(ASSETS[0]) or {}).get('engine') if self.installed else None)

    @Property(bool, notify=changed)
    def engineVersionMismatch(self):
        if self._team:
            return False
        health = self.daemon.health_info if self.daemon.live() else None
        if health is None:
            return False
        version = health.get('bridge_version') or (health.get('versions') or {}).get('bridge') or '0.3.0'
        return version != self._disk['bridge_version']

    @Property('QStringList', notify=changed)
    def capabilities(self):
        return self.backend.capabilities()

    @Property(bool, notify=changed)
    def supportsRunEvents(self):
        return 'run_events_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsFramePreview(self):
        return 'frame_preview_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsClarificationChoice(self):
        return 'clarification_choice_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsAnswerUpdates(self):
        return 'answer_updates_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsSqliteSnapshot(self):
        return 'sqlite_snapshot_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsSynonyms(self):
        return 'knowledge_synonyms_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsExamples(self):
        return 'knowledge_examples_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsDiagnosisSummary(self):
        return 'diagnosis_summary_v1' in self.capabilities

    @Property('QVariantList', notify=changed)
    def extraScopes(self):
        return list(self.backend.extra_scopes)

    @Slot(str, result=bool)
    def scopeWritable(self, scope):
        return self.backend.scope_writable(scope)

    def _online(self):
        return not self.backend.local or self.daemon.live()

    @Property(bool, notify=changed)
    def supportsDocuments(self):
        return 'documents_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsKnowledge(self):
        return 'knowledge_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsKnowledgePreview(self):
        return 'knowledge_preview_v1' in self.capabilities

    @Property(bool, notify=changed)
    def supportsMultisourceAsk(self):
        return 'multisource_ask_v1' in self.capabilities

    def _assets(self):
        self._disk = self._engine_info()
        if self.installed != self._installed:
            self._installed = self.installed
            self.installedChanged.emit()
            self.widget_changed()
        else:
            self.changed.emit()

    @Property(bool, constant=True)
    def localSupported(self):
        return SUPPORTED

    @Property(bool, constant=True)
    def supported(self):
        return self._team or self.localSupported

    @Property(bool, notify=installedChanged)
    def installed(self):
        return not self.backend.local or self.supported and all(self.manager.paths(a) for a in ASSETS)

    @Property(str, notify=changed)
    def version(self):
        return ' · '.join(str(row.get('version', '')) for row in self.manager.displayAssets
                          if row.get('id') in ASSETS)

    @Property(bool, notify=changed)
    def defaultEnabled(self):
        return bool(self.b.store.data['desktop'].get('databaseDefaultEnabled', True))

    @Slot(bool)
    def setDefaultEnabled(self, enabled):
        self.b.store.data['desktop']['databaseDefaultEnabled'] = enabled
        self.b.store.save()
        self.changed.emit()

    def _meta(self, record):
        return self.b.store.data['sessionMeta'].get(record.id, {})

    def _remote_workspace(self, workspace):
        lookup = getattr(self.b, "_remote_project_for_workspace", None)
        return bool(lookup(workspace)) if callable(lookup) else False

    def _session_supported(self, record):
        return (record is not None and not getattr(record, "external_pi", False)
                and not self._remote_workspace(getattr(record, "workspace", "")))

    @Property(bool, notify=changed)
    def sessionSupported(self):
        return self._team or self._session_supported(self._current())

    @Property(str, notify=changed)
    def unavailableReason(self):
        if self._team:
            return ""
        return self._unavailable_reason(self._current())

    def _unavailable_reason(self, record):
        workspace = getattr(record, 'workspace', '') if record else ''
        if self._remote_workspace(workspace):
            return '远程工作区暂不支持本地数据库。'
        if record is not None and getattr(record, 'external_pi', False):
            return '外部 Pi 会话暂不支持本地数据库。'
        if self.b.store.data.get('agent', {}).get('safeMode'):
            return '安全模式下数据库暂停使用。关闭安全模式后即可继续。'
        return ''

    @Property(str, notify=changed)
    def lastError(self):
        return self._last_error

    @Property(bool, notify=changed)
    def guideDismissed(self):
        return bool(self.b.store.data.setdefault('desktop', {}).get('databaseGuideDismissed', False))

    @Property(bool, notify=changed)
    def firstQuerySucceeded(self):
        return bool(self.b.store.data.setdefault('desktop', {}).get('databaseFirstSuccess', False))

    @Slot(bool)
    def setGuideDismissed(self, dismissed):
        value = bool(dismissed)
        desktop = self.b.store.data.setdefault('desktop', {})
        if bool(desktop.get('databaseGuideDismissed', False)) != value:
            desktop['databaseGuideDismissed'] = value
            self.b.store.save()
            self.changed.emit()

    def enabled_for(self, record):
        if self._team or getattr(getattr(self.b, '_team', None), 'mode', None) == 'team':
            return False  # Local agent leases never cross the workspace boundary.
        if not self._session_supported(record):
            return False
        plugins = getattr(self.b, '_desktop_plugins', None)
        if plugins and not plugins.settings.get('enabled', {}).get('database', True):
            return False
        if (not record or not self.installed or self.b.store.data['agent'].get('safeMode')
                or self._meta(record).get('pluginSession') or getattr(record, 'global_agent', '')
                or getattr(record, 'terminal_owned', False)):
            return False
        if record.database_enabled is None:
            record.database_enabled = self._meta(record).get('databaseEnabled', self.defaultEnabled)
        return record.database_enabled

    @Property(bool, notify=changed)
    def sessionEnabled(self):
        return self._team or self.enabled_for(self._current())

    @Property(bool, notify=changed)
    def sessionExplicitlyEnabled(self):
        record = self._current()
        return record is not None and bool(getattr(record, 'database_explicitly_enabled', False) or
                    self._meta(record).get('databaseExplicitlyEnabled', False))

    def _send(self, record, kind, **fields):
        if getattr(record, 'process', None):
            self.b._write_pi(dict(type=kind, **fields), record)

    @Slot(bool)
    def setSessionEnabled(self, enabled):
        if self._team:
            return
        record = self._current()
        if not self._session_supported(record) or not self.installed:
            return
        previous = self.enabled_for(record)
        record.database_enabled = enabled
        record.database_explicitly_enabled = enabled
        if record.id:
            self.b.store.data['sessionMeta'].setdefault(record.id, {})['databaseExplicitlyEnabled'] = enabled
            self.b.store.data['sessionMeta'].setdefault(record.id, {})['databaseEnabled'] = enabled
            self.b.store.save()
        if not self.enabled_for(record):
            release(record)
        self._send(record, 'database_set_enabled', enabled=self.enabled_for(record))
        plugins = getattr(self.b, '_desktop_plugins', None)
        if previous != self.enabled_for(record) and getattr(plugins, 'widget_tools', None):
            plugins.widget_tools.session_tools_changed(record)
        self.changed.emit()

    @property
    def building(self):
        if self._writes or any(self._building(rows) for rows in self._rows.values()):
            return True
        for grant, (scope, key, source) in self._build_grants.items():
            if grant in self._starter_deadlines:
                continue
            if source is None:
                return True
            rows = self._rows.get((scope, key), ())
            row = next((item for item in rows if item.get('source_id') == source), None)
            if row is None or row.get('state') not in ('ready', 'failed', 'paused'):
                return True
        return False

    @Property(str, notify=changed)
    def status(self):
        if self._team:
            return "running"
        if self._start_operations:
            return 'starting'
        if self.building:
            return 'learning'
        if self._online():
            return 'running'
        if self._last_error:
            return 'error'
        return 'ready'

    def scope_id(self, workspace=None):
        path = Path(workspace or self.b.store.default_workspace).resolve()
        return hashlib.sha256(os.path.normcase(str(path)).encode('utf-8')).hexdigest()[:16]

    @Property(str, notify=changed)
    def workspaceScopeId(self):
        if self._team:
            return ""
        workspace = getattr(self._current(), 'workspace', '')
        return '' if self._remote_workspace(workspace) else self.scope_id(workspace)

    @Property('QVariantList', notify=changed)
    def projects(self):
        if self._team:
            return []
        active = getattr(self._current(), 'workspace', '') or self.b.store.default_workspace
        projects = {}
        for item in [dict(path=str(active)), *self.b.store.data.get('projects', [])]:
            if (path := item.get('path')) and not self._remote_workspace(path):
                key = self.scope_id(path)
                projects[key] = dict(id=key, workspace=str(path), name=item.get('name') or Path(path).name or str(path))
        return list(projects.values())

    def _key(self, record, create=False):
        if not record:
            return ''
        key = getattr(record, 'data_qa_id', '') or self._meta(record).get('dataQaId', '')
        if not re.fullmatch('[0-9a-f]{12,32}', str(key)):
            if not create:
                return ''
            key = uuid4().hex[:16]
            if record.id:
                self.b.store.data['sessionMeta'].setdefault(record.id, {})['dataQaId'] = key
                self.b.store.save()
        record.data_qa_id = key
        return key

    @Property(str, notify=changed)
    def sessionId(self):
        return self._key(self._current())

    def _scope_key(self, scope, scope_id, create=False):
        if create and not self.scopeWritable(scope):
            raise ValueError('当前资料范围为只读。')
        for entry in self.extraScopes:
            if scope == entry['scope'] and scope_id == entry['scope_id']:
                return scope_id
        if scope == 'session':
            record = self._current()
            if scope_id and scope_id != self._key(record):
                if create:
                    raise ValueError('当前会话已切换，请重新选择资料。')
                return ''
            return self._key(record, create)
        if scope == 'global':
            return 'global'
        if scope == 'project':
            if scope_id and any(p['id'] == scope_id for p in self.projects):
                return scope_id
            if not create:
                return ''
        raise ValueError('数据库服务请求失败')

    @staticmethod
    def _read(path, default):
        try:
            return json.loads(path.read_text('utf8'))
        except (OSError, ValueError):
            return default

    def _origins_path(self, scope, key):
        # Older engines expose only the display name after import. Keep the
        # original location separately from engine-managed copies and indexes.
        return self.private_root / f'{scope}-{key}.origins.json'

    def remember_source(self, scope, key, kind, uid, filename=None):
        if not uid or not re.fullmatch('[a-zA-Z0-9_-]+', key):
            return
        path = self._origins_path(scope, key)
        origins = self._read(path, {})
        if not isinstance(origins, dict):
            origins = {}
        ref = f'{kind}:{uid}'
        try:
            if filename:
                source = Path(filename).resolve()
                stat = source.stat()
                origins[ref] = dict(path=str(source), size=stat.st_size, modified=stat.st_mtime_ns)
            else:
                origins.pop(ref, None)
            if not origins:
                path.unlink(missing_ok=True)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.tmp')
            tmp.write_text(json.dumps(origins, ensure_ascii=False), 'utf8')
            tmp.replace(path)
        except (OSError, RuntimeError, ValueError):
            # Losing the optional locator must not turn an accepted import into a retry.
            return

    def remember_table_import(self, record, event):
        """MCP imports bypass the widget's addSource route. Match only a returned ID."""
        key = self._key(record)
        args = event.get('args')
        if not key or not isinstance(args, dict) or not isinstance(args.get('path'), str):
            return
        filename = Path(args['path'])
        if not filename.is_absolute() or filename.suffix.lower() not in TABLE_SUFFIXES:
            return
        result = event.get('result')
        try:
            if isinstance(result, str):
                result = json.loads(result)
            if isinstance(result, dict) and isinstance(result.get('result'), str):
                result = json.loads(result['result'])
        except (ValueError, RecursionError):
            return
        if isinstance(result, dict) and isinstance(result.get('source_id'), str):
            self.remember_source('session', key, 'table', result['source_id'], filename)

    def _source_locations(self, scope, key, kind):
        if not key or self._scope_key(scope, key) != key:
            return
        rows = self.documentsFor(scope, key) if kind == 'document' else self.sourcesFor(scope, key)
        origins = self._read(self._origins_path(scope, key), {})
        cold = None
        for row in rows:
            uid = row.get('source_id')
            if kind == 'document':
                uid = row.get('id') or row.get('document_id') or row.get('doc_id')
            origin = origins.get(f'{kind}:{uid}', {}) if isinstance(origins, dict) else {}
            if not isinstance(origin, dict):
                origin = {}
            raw = (origin.get('path') or row.get('original_path') or row.get('source_path')
                   or row.get('file_path') or row.get('path') or row.get('file'))
            if kind == 'table' and self.daemon.live() and not (isinstance(raw, str) and Path(raw).is_absolute()):
                if cold is None:
                    cold = {r.get('source_id'): r for r in self._cold(scope, key)}
                cached = cold.get(uid, {})
                raw = cached.get('original_path') or cached.get('source_path') or cached.get('path')
            if uid and isinstance(raw, str) and Path(raw).is_absolute():
                yield uid, Path(raw), origin

    def existing_document(self, filename):
        try:
            location = Path(filename).resolve(strict=True)
            stat = location.stat()
            for scope, key in (('session', self.sessionId), ('project', self.workspaceScopeId), ('global', 'global')):
                for _, path, origin in self._source_locations(scope, key, 'document'):
                    if (path == location and origin.get('size', stat.st_size) == stat.st_size
                            and origin.get('modified', stat.st_mtime_ns) == stat.st_mtime_ns):
                        return True
        except (OSError, RuntimeError, ValueError):
            pass
        return False

    def _source_file(self, scope, key, kind, uid):
        if kind in ('table', 'document'):
            for identifier, path, _ in self._source_locations(scope, key, kind):
                if identifier != uid:
                    continue
                try:
                    if path.is_file() and not path.resolve().is_relative_to(self.private_root.resolve()):
                        return path
                except (OSError, RuntimeError, ValueError):
                    pass
        return None

    def _reveal_file(self, path):
        from .plugin_file_actions import reveal_file
        try:
            if path and reveal_file(path):
                return True
        except (OSError, RuntimeError, ValueError):
            pass
        self.b.toast.emit("无法定位原文件，请检查文件是否已移动或重新添加资料。")
        return False

    @Slot(str, str, str, str, result=bool)
    def revealSource(self, scope, key, kind, uid):
        return self._reveal_file(self._source_file(scope, key, kind, uid))

    @Slot(str, str, str, str, result='QVariantMap')
    def previewSource(self, scope, key, kind, uid):
        from .document_preview import document_kind
        path = self._source_file(scope, key, kind, uid)
        if path:
            suffix = path.suffix.lower()
            preview = document_kind(path, suffix[1:] if suffix in ('.xlsx', '.pdf') else 'file')
            if preview and (preview != 'pdf' or self.b.webviewAvailable):
                return dict(path=str(path), kind=preview)
        self._reveal_file(path)
        return {}

    def _cold(self, scope, key):
        path = self.daemon.home / 'bridge.json'
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            self._cold_cache = (None, {})
            return []
        cached, doc = self._cold_cache
        if cached != stamp:
            doc = self._read(path, {})
            self._cold_cache = (stamp, doc)
        if not isinstance(doc, dict):
            return []
        bucket = doc.get('sessions' if scope == 'session' else 'scopes', {})
        rows = bucket.get(key, {}) if isinstance(bucket, dict) else {}
        rows = rows.get('sources', rows.get('files', rows)) if isinstance(rows, dict) else rows
        flat = False
        if not rows:
            rows = doc.get('sources', {})
            flat = isinstance(rows, list)
            if isinstance(rows, dict):
                flat = key not in rows
                rows = rows.get(key, rows)
        if isinstance(rows, dict):
            rows = [dict(v, source_id=v.get('source_id') or v.get('source') or k,
                         progress=v.get('progress', v.get('progress_pct', 0)),
                         state=v.get('state') or ('ready' if v.get('ready') else 'failed' if v.get('error') else 'paused')) for k, v in rows.items()
                    if isinstance(v, dict) and ('scope_id' in v or 'name' in v)]
        if not isinstance(rows, list):
            return []
        result = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            if row.get('scope_id', row.get('session_id', 'global' if flat else key)) != key:
                continue
            if row.get('scope', scope) != scope:
                continue
            result.append(self._normalize_source(row))
        return result

    @staticmethod
    def _building(rows):
        return any(r.get('pending_rebuild') or r.get('state') in ('received', 'reading', 'learning', 'rebuilding', 'resuming') for r in rows)

    @staticmethod
    def _normalize_source(row):
        if 'starters' not in row and 'suggested_questions' not in row:
            return row
        values = row.get('starters') or row.get('suggested_questions') or []
        questions = [s for s in values if isinstance(s, str) and s.strip()] if isinstance(values, (list, tuple)) else []
        return dict(row, starters=questions[:5])

    def refresh_session_sources(self, record):
        # A completed import changes bridge metadata before the next chat turn.
        # Read the owning session even if another chat is now selected.
        key = self._key(record)
        if key:
            self._refresh('session', key)

    def _refresh(self, scope, key, *, tables_only=False):
        pair = (scope, key)
        if not key or pair in self._pending or not self._online():
            return
        if not tables_only and (self.supportsDocuments or self.supportsKnowledge):
            self._refresh_knowledge(scope, key)
        epoch = self._daemon_epoch
        self._pending.add(pair)
        def fetch():
            return self.backend.list_sources(scope, key)
        def done(rows, error):
            if epoch != self._daemon_epoch:
                return
            self._pending.discard(pair)
            if error:
                self.finish_builds(scope, key, [])
                return
            old = self._rows.get(pair)
            rows = [self._normalize_source(row) for row in rows if isinstance(row, dict)]
            self._rows[pair] = rows
            self.finish_builds(scope, key, rows)
            if tables_only and self._building(old or []) and not self._building(rows) and self.supportsKnowledge:
                # A changed schema can invalidate field descriptions.
                self._refresh_knowledge(scope, key)
            if self._building(rows):
                self.timer.start()
            if rows != old:
                self.sourcesChanged.emit()
                self.changed.emit()
        self._submit(fetch, done)

    def _poll(self):
        now = time.monotonic()
        for grant, deadline in tuple(self._starter_deadlines.items()):
            if now >= deadline:
                self._release_build(grant)
        active = {(scope, key) for scope, key, _ in self._build_grants.values()}
        active.update(pair for pair, rows in self._rows.items() if self._building(rows))
        if not self._online():
            self.close_builds()
            active.clear()
        if not active:
            self.timer.stop()
        # Waiting for starter questions does not change library documents
        # or rules. Avoid two extra admin calls per scope on every timer tick.
        for scope, key in active:
            if (scope, key) in self._rows:
                self._refresh(scope, key, tables_only=True)
            else:
                self._refresh(scope, key)

    @Slot(str, str, result='QVariantList')
    def sourcesFor(self, scope, scope_id):
        key = self._scope_key(scope, scope_id)
        if not key:
            return []
        if not self._online():
            return self._cold(scope, key)
        if (scope, key) not in self._rows:
            self._refresh(scope, key)
        return self._rows.get((scope, key), [])

    @Property(int, notify=sourcesChanged)
    def globalSourceCount(self):
        return len(self.sourcesFor('global', 'global'))

    @Property(int, notify=changed)
    def projectSourceCount(self):
        return len(self.sourcesFor('project', self.workspaceScopeId))

    @Property(int, notify=changed)
    def readySourceCount(self):
        total = 0
        for scope, scope_id in (('session', self.sessionId),
                                ('project', self.workspaceScopeId),
                                ('global', 'global'),
                                *((s['scope'], s['scope_id']) for s in self.extraScopes)):
            total += sum(1 for row in self.sourcesFor(scope, scope_id)
                         if isinstance(row, dict) and row.get('state') == 'ready')
            if self.supportsDocuments:
                total += len(self.documentsFor(scope, scope_id))
        return total

    @Slot(str, str, str)
    def addSource(self, path, scope, scope_id):
        self.mutate('add', scope, scope_id, path)

    @Slot(str, str, str)
    def rebuildSource(self, source_id, scope, scope_id):
        self.mutate('rebuild', scope, scope_id, source_id)

    @Slot(str, str, str)
    def deleteSource(self, source_id, scope, scope_id):
        self.mutate('delete', scope, scope_id, source_id)

    @Slot(str, str, str)
    def stageStarter(self, question, source_id, scope):
        record = self._current()
        if not record:
            return
        record.staged_starter = (str(question), str(source_id), str(scope))


    @Slot(str, str)
    def refreshSources(self, scope, scope_id):
        if key := self._scope_key(scope, scope_id):
            self._refresh(scope, key)

    def _engine_paths(self):
        if self.manager.activeOperation in ('remove', 'moveRoot', 'setRoot') or getattr(
                self.manager, '_migration', {}).get('state') in ('waiting', 'scanning', 'copying', 'cleaning'):
            raise ValueError('本地组件库正在迁移或清理，请稍后再试。')
        if not self.installed:
            raise ValueError('未安装')
        engine = self.manager.paths(ASSETS[0])['engine']
        weights = self.manager.paths(ASSETS[1])['weights']
        if not all(path_fits(p, limit) for p, limit in (
                (self.daemon.home, HOME_LIMIT), (self.private_root / 'hb', HB_HOME_LIMIT),
                (Path(engine).parent, ENGINE_LIMIT), (weights, WEIGHTS_LIMIT))):
            raise ValueError(PATH_ERROR)
        return engine, weights

    def _activate(self, record, generation):
        if not self.enabled_for(record):
            raise ValueError((self.unavailableReason if record is self._current() else self._unavailable_reason(record))
                             or '当前对话已关闭数据库，打开上方开关即可继续查数。')
        engine, weights = self._engine_paths()
        work = Path(record.workspace or self.b.store.default_workspace).resolve()
        priv = self.private_root.resolve()
        if priv.is_relative_to(work) or work.is_relative_to(priv):
            raise ValueError('当前工作区包含数据库的内部数据目录，请换一个工作区。')
        release(record)
        key = self._key(record, True)
        exports = work / 'exports' / key
        session_token = secrets.token_urlsafe(32)
        scopes = [dict(id='global', kind='global'), dict(id=self.scope_id(work), kind='project')]
        record.data_generation = generation
        record.data_grant = (self.daemon, key, generation, session_token, exports)
        self._start_begin()
        def activate():
            self.daemon.activate(engine, weights, key, (generation, session_token, exports, scopes))
        def ready(_, error):
            self._start_end(error)
            if getattr(record, 'data_generation', None) != generation:
                return
            try:
                if error:
                    raise RuntimeError('数据库服务启动失败')
                server = self.b.private_server
                token = server.data_grants.issue(key, record.provider, record.model)
                record.data_lease = (server, key, token)
                if not self.renewal.isActive():
                    self.renewal.start()
                folder = Path(sys._MEIPASS) if hasattr(sys, '_MEIPASS') else self.b.root / 'build'
                launcher = folder / 'local-capabilities' / 'umeko-data-launcher.exe'
                env = dict(RUBIK_SHARED_MODE='1', UMEKO_DATA_SESSION_ID=key, RUBIK_SESSION_TOKEN=session_token,
                           RUBIK_HOME=str(self.daemon.home), RUBIK_HB_HOME=str(self.private_root / 'hb'),
                           RUBIK_EXPORT_DIR=str(exports), UMEKO_STAGE_EXPORT='0' if path_fits(exports, EXPORT_LIMIT) else '1',
                           RUBIK_WEIGHTS=str(weights), RUBIK_EMBED_MODEL='bge-base-zh-v1.5',
                           RUBIK_CHAT_URL=f'http://127.0.0.1:{server.port}/v1',
                           RUBIK_CHAT_KEY=token, RUBIK_CHAT_MODEL=record.model)
                self._send(record, 'database_activate_response', id=generation,
                           launcher=str(launcher), engine=str(engine), workspace=str(work), env=env)
                self.changed.emit()
                self._history(record)
            except (RuntimeError, ValueError, OSError) as exc:
                self._last_error = str(error or exc)
                self.changed.emit()
                release(record)
                self._send(record, 'database_activate_response', id=generation, error=str(exc))
        self._submit(activate, ready)

    def handle_event(self, record, event):
        kind = event['type']
        if kind == 'database_activate':
            try:
                self._activate(record, event['id'])
            except (ValueError, RuntimeError, OSError) as exc:
                self._last_error = str(exc)
                self.changed.emit()
                self._send(record, 'database_activate_response', id=event['id'], error=str(exc))
        elif kind == 'database_rollback':
            if event.get('id') == getattr(record, 'data_generation', None):
                release(record)
        elif kind == 'database_progress':
            self._progress(record, event)
        elif kind == 'database_trace':
            self._capture(record, event)
        elif kind == 'database_reset_transport':
            release(record)
        elif kind == 'database_set_enabled' and record is self._current():
            self.setSessionEnabled(bool(event.get('enabled')))

    def _renew(self):
        for r in self._records():
            lease = getattr(r, 'data_lease', None)
            if lease and not lease[0].data_grants.renew(*lease[1:]):
                self.reset(r)

    def reset(self, record):
        self.end_run(record)
        release(record)
        self._send(record, 'database_reset_transport')

    def _restart(self):
        self._rows.clear()
        self._knowledge_rows.clear()
        self.knowledgeChanged.emit()
        for record in self._records():
            if getattr(record, 'data_lease', None):
                self.reset(record)
        self._last_error = ''
        self.changed.emit()
        self.sourcesChanged.emit()

    def workspace_changed(self, identifier, workspace):
        for r in self._records():
            if r.id == identifier:
                r.workspace = workspace
                self.reset(r)
        self.changed.emit()
        self.sourcesChanged.emit()

    def purge_session(self, identifier, key):
        if key and re.fullmatch('[0-9a-f]{12,32}', key):
            homes = {sid: meta.get('dataQaId') for sid, meta in self.b.store.data['sessionMeta'].items()
                     if isinstance(meta, dict) and isinstance(meta.get('dataQaId'), str)}
            homes[identifier] = key
            remove_deleted_homes(self.private_root, homes, {identifier}, self.daemon)
        if re.fullmatch('[a-zA-Z0-9_-]+', identifier or ''):
            (self.private_root / (identifier + '.database-traces.json')).unlink(missing_ok=True)

    @Slot(str)
    def copySql(self, sql):
        from PySide6.QtGui import QGuiApplication
        self.b._copy_request += 1
        QGuiApplication.clipboard().setText(sql)
        self.b.toast.emit('已复制 SQL')

    def _trace_path(self, record):
        if getattr(record, 'file', ''):
            path = Path(record.file)
            return path.with_name(path.stem + '.database-traces.json')
        return self.private_root / ((record.id or record.key) + '.database-traces.json')

    def _traces(self, path):
        rows = self._read(path, [])
        return rows.get('items', []) if isinstance(rows, dict) else rows if isinstance(rows, list) else []

    def _cold_history(self, record):
        return self._read_history(self._key(record))

    def _read_history(self, key):
        """Read v0.3.0 engine history without waking the daemon.

        The promoted bridge stores one JSON object per line in
        ``shared/history/<session-id>.jsonl`` and returns newest-first pages
        from the admin endpoint.  A cold UI follows the same ordering.
        """
        if not key:
            return []
        path = self.daemon.home / 'history' / (key + '.jsonl')
        try:
            lines = path.read_bytes().splitlines()
        except OSError:
            return []
        rows = []
        for line in reversed(lines):
            if not line.strip():
                continue
            try:
                row = json.loads(line.decode('utf8'))
            except (UnicodeError, ValueError, RecursionError):
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows

    @staticmethod
    def _reconcile(rows, incoming):
        # Bridge events use milliseconds. The engine persists Unix seconds.
        merged = {}
        for row in [*rows, *incoming]:
            if not isinstance(row, dict):
                continue
            stamp = row.get('timestamp')
            if isinstance(stamp, (float, int)) and stamp < 100_000_000_000:
                stamp = int(stamp * 1000)
            # Engine errors prior to SQL execution have no run_id. Re-reading
            # the same history page must not add a second copy of that event.
            identity = row.get('run_id') or (stamp, row.get('scope_id'), row.get('source_id'),
                                              row.get('question'), row.get('status'), str(row.get('error')))
            item = merged.setdefault(identity, {})
            revision = row.get('revision')
            if ('revision' in item and row.get('status') in ('failed', 'cancelled')
                    and (revision is None or revision >= item['revision'])):
                for field in ('status', 'error', 'revision'):
                    if row.get(field) is not None:
                        item[field] = row[field]
                item['auxiliary_pending'] = False
                continue
            if revision is not None and ('revision' not in item or revision > item['revision'] or
                                         revision == item['revision'] and item.get('status') == 'running'
                                         and row.get('status') != 'running'):
                # Replace the whole answer, including explicit nulls. Keep only desktop
                # metadata when a new frame invalidates previous export handles.
                previous = item.get('main_frame_id')
                for field in ('answer', 'answer_preview', 'sql', 'sql_frames', 'main_frame_id', 'row_count',
                              'citations', 'followups', 'chart', 'number_check', 'warnings', 'diagnosis_summary',
                              'rule_proposal', 'description_proposal', 'clarification', 'export', 'csv', 'csv_path'):
                    item.pop(field, None)
                item.update(row)
                export = row.get('export') or {}
                if previous and previous != row.get('main_frame_id'):
                    item.pop('csv', None)
                    item.pop('csv_path', None)
                if export.get('csv_path'):
                    item['csv_path'] = export['csv_path']
            elif 'revision' in item:
                for field in ('proposal_state', 'source_id', 'source_name', 'scope', 'scope_id', 'question'):
                    if row.get(field) and (field == 'proposal_state' or not item.get(field)):
                        item[field] = row[field]
                if revision is None and set(row) <= {'run_id', 'export', 'csv_path'}:
                    item.update(row)
                continue
            else:
                item.update({k: v for k, v in row.items() if v is not None})
            if stamp is not None:
                item['timestamp'] = stamp
            if item.get('status') in ('clarify', 'clarification', 'suspended'):
                clar = item.get('clarification')
                preview = item.get('answer_preview')
                if isinstance(clar, dict) and clar.get('question'):
                    if not preview or str(preview).lstrip().startswith('{'):
                        item['answer_preview'] = str(clar['question'])
                elif isinstance(preview, str) and preview.lstrip().startswith('{'):
                    try:
                        parsed = ast.literal_eval(preview.strip())
                    except (ValueError, SyntaxError):
                        parsed = None
                    if isinstance(parsed, dict) and parsed.get('question'):
                        item['answer_preview'] = str(parsed['question'])
        # A transport without a structured result can only identify the call.
        # Ignore those empty provisional entries left by earlier desktop builds.
        result = [r for r in merged.values() if not (str(r.get('run_id', '')).startswith('call_')
                  and r.get('mode') != 'documents' and not r.get('citations') and not r.get('answer_preview')
                  and not r.get('sql') and not r.get('source_id') and not r.get('error'))]
        return sorted(result, key=lambda r: r.get('timestamp') or 0, reverse=True)

    @Slot(str, result='QVariantList')
    def traceRows(self, session_id):
        if self._team:
            return self._history_rows
        record = self._current()
        if not record:
            return []
        rows = self._traces(self._trace_path(record))
        return self._reconcile(rows, [] if self._online() else self._cold_history(record))

    @Property(str, notify=changed)
    def traceSession(self):
        # A new chat has no engine session ID until its first database write.
        return getattr(self._current(), 'key', '')

    @Slot(result=bool)
    def clearHistory(self):
        if self._team:
            return False
        record = self._current()
        if not record:
            return False
        # Only the two logs belong to this action. Leave exports, indexes,
        # saved rules and the chat transcript alone.
        key = self._key(record)
        record.database_history_epoch = getattr(record, 'database_history_epoch', 0) + 1
        self._trace_request += 1
        try:
            if key:
                (self.daemon.home / 'history' / (key + '.jsonl')).unlink(missing_ok=True)
            self._trace_path(record).unlink(missing_ok=True)
        except OSError:
            self.b.toast.emit("无法清空查询记录，请稍后重试。")
            self.tracesChanged.emit()
            return False
        self.historyCleared.emit()
        self.tracesChanged.emit()
        return True

    @Slot()
    def loadTraceRows(self):
        if self._team:
            self.traceRowsReady.emit(self.traceSession, self._history_rows)
            return
        record = self._current()
        if not record:
            return
        self._trace_request += 1
        request = self._trace_request
        session = self.traceSession
        path = self._trace_path(record)
        cold_key = '' if self._online() else self._key(record)
        if not self.backend.local:
            self._history(record)

        def read():
            return self._reconcile(self._traces(path), self._read_history(cold_key))

        def done(rows, error):
            if request == self._trace_request and record is self._current():
                self.traceRowsReady.emit(session, rows or [])

        self._submit(read, done)

    def _merge(self, record, incoming):
        path = self._trace_path(record)
        previous = self._traces(path)
        rows = self._reconcile(previous, incoming)
        if rows == previous:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(rows, ensure_ascii=False), 'utf8')
        tmp.replace(path)
        if not self.firstQuerySucceeded and any(isinstance(r, dict) and r.get('status') in ('success', 'ok', 'done') for r in incoming):
            self.b.store.data.setdefault('desktop', {})['databaseFirstSuccess'] = True
            self.b.store.save()
            self.changed.emit()
        if record is self._current():
            self.tracesChanged.emit()

    def _tick_ask(self):
        if not any(getattr(record, 'database_ask', None) for record in (*self._records(), self._current())):
            self._elapsed.stop()
        elif getattr(self._current(), 'database_ask', None):
            self.activeAskChanged.emit()

    @Property('QVariantMap', notify=activeAskChanged)
    def activeAsk(self):
        active = getattr(self._current(), 'database_ask', None)
        if not active:
            return {}
        return dict(active, elapsed_ms=max(0, int(time.time() * 1000) - active['started_at']))

    @Property('QVariantMap', notify=pendingClarificationChanged)
    def pendingClarification(self):
        record = self._current()
        if not self.supportsClarificationChoice or not getattr(record, 'database_clarification', ''):
            return {}
        return getattr(record, 'database_clarification_payload', {}) or {}

    @Slot(str, str, str, result=bool)
    def submitClarification(self, run_id, choice, text):
        pending = self.pendingClarification
        if not run_id or pending.get('run_id') != run_id:
            return False
        if choice:
            if not any(option.get('title') == choice for option in pending.get('options', [])):
                return False
            text = ''
        elif not text.strip() or not pending.get('allow_custom'):
            return False
        record = self._current()
        if self._team:
            return self.ask(choice or text, run_id, choice)
        reply = dict(runId=run_id, choice=choice, text=text)
        record.database_choice = reply
        try:
            sent = self.b.send(choice or text)
        finally:
            # Deferred sends own a copy. Never leak this choice into a later turn.
            if record.database_choice is reply:
                record.database_choice = None
        if sent and not getattr(record, '_database_upload_lock', False):
            self.end_run(record)
        return sent

    @Slot(str)
    def cancelClarification(self, run_id):
        if not self._online():
            return
        if not run_id or self.pendingClarification.get('run_id') != run_id:
            return
        record, sid = self._current(), self.sessionId
        self.end_run(record)

        def cancelled(snapshot, error):
            if error:
                self.b.toast.emit(str(error))
            elif snapshot:
                self._merge(record, [dict(snapshot, run_id=run_id)])

        self._submit(lambda: self.backend.cancel_run(sid, run_id), cancelled)
        if getattr(record, 'database_turn_daemon', None):
            self.cleanup_documents(record)

    def _stop_stream(self, record):
        stream = self._streams.pop(record.key, None)
        if stream:
            stream.stop()

    def end_run(self, record):
        self._stop_stream(record)
        record.database_ask = {}
        record.database_clarification = ''
        record.database_clarification_payload = {}
        self.activeAskChanged.emit()
        self.pendingClarificationChanged.emit()

    def _progress(self, record, data):
        active = getattr(record, 'database_ask', None)
        if not active:
            return
        for name in ('request_id', 'run_id', 'stage', 'stage_message'):
            if name == 'run_id' and data.get(name) == active.get('parent_run_id'):
                continue
            if data.get(name):
                active[name] = data[name]
        if data.get('stage') and not data.get('stage_message'):
            active['stage_message'] = ''
        if data.get('message') and not data.get('stage_message'):
            active['stage_message'] = data['message']
        self.activeAskChanged.emit()
        rid = active['run_id']
        if not rid and data.get('request_id') and self.supportsRunEvents and 'run_snapshot_v1' in self.capabilities:
            sid, request = self._key(record), active['request_id']
            def discover(delay=500):
                if (self._closed or getattr(record, 'database_ask', None) is not active
                        or active['run_id'] or active['request_id'] != request):
                    return
                def found(snapshot, error):
                    if (self._closed or getattr(record, 'database_ask', None) is not active
                            or active['run_id'] or active['request_id'] != request):
                        return
                    if snapshot and snapshot.get('run_id') and snapshot['run_id'] != active.get('parent_run_id'):
                        self._progress(record, snapshot)
                    else:
                        wait = min(delay * 2, 2000)
                        QTimer.singleShot(wait, self, lambda: discover(wait))
                self._submit(lambda: self.backend.active_run(sid, request), found)
            if sid and getattr(record, 'database_discovery', None) != request:
                record.database_discovery = request
                QTimer.singleShot(500, self, discover)
        if rid and self.supportsRunEvents and self._key(record):
            old = self._streams.get(record.key)
            if old and old.rid == rid:
                return
            self._stop_stream(record)
            def publish(event):
                if not self._closed and not stream.stopped.is_set():
                    self._streamEvent.emit(record, stream, event)
            last_run, last_seq = getattr(record, 'database_event_cursor', ('', 0))
            stream = DatabaseRunStream(self.backend, self._key(record), rid, publish,
                                       after=last_seq if last_run == rid else 0)
            self._streams[record.key] = stream
            stream.start()

    def _clarification(self, record, row):
        suspended = row.get('status') in ('clarify', 'clarification', 'suspended')
        rid = row.get('run_id') if suspended else ''
        payload = row.get('clarification')
        record.database_clarification = rid
        record.database_clarification_payload = (dict(payload, run_id=rid)
                                                  if rid and isinstance(payload, dict) else {})
        self.pendingClarificationChanged.emit()

    @Slot(object, object, object)
    def _run_event(self, record, stream, event):
        if self._closed or self._streams.get(record.key) is not stream:
            return
        kind, payload = event['type'], event.get('payload') or {}
        if kind == 'access_revoked':
            self.end_run(record)
            if self._team:
                if payload.get('status') == 401:
                    self.b.team.expireSession()
                else:
                    self.b.team.revoke()
            return
        if event.get('seq'):
            record.database_event_cursor = (stream.rid, event['seq'])
        if kind in ('stage.changed', 'run.started'):
            self._progress(record, payload)
            return
        if kind == 'export.ready':
            self._save_export(record, stream.rid, payload.get('frame_id'), payload)
            return
        row = dict(payload, run_id=stream.rid)
        if kind in ('run.failed', 'run.cancelled', 'clarification.required'):
            row['status'] = {'run.failed': 'failed', 'run.cancelled': 'cancelled',
                             'clarification.required': 'suspended'}[kind]
        elif kind not in ('answer.ready', 'answer.updated', 'snapshot'):
            return
        self._progress(record, row)
        active = getattr(record, 'database_ask', {})
        row.setdefault('question', active.get('question', ''))
        row.setdefault('timestamp', active.get('started_at'))
        if row.get('status') != 'running' or row.get('answer'):
            self._merge(record, [row])
        if DatabaseRunStream.finished(row):
            self._stop_stream(record)
            self._clarification(record, row)
            record.database_ask = {}
            self.activeAskChanged.emit()

    @Slot(str, str)
    @Slot(str, str, int, int)
    def loadFramePreview(self, run_id, frame_id, offset=0, limit=50):
        record, sid = self._current(), self.sessionId
        limit = max(1, min(limit, 50))
        remote = self.supportsFramePreview and frame_id
        path = self._trace_path(record)
        def read():
            failure = None
            if remote and self._online():
                try:
                    return self.backend.get_frame(sid, run_id, frame_id, max(offset, 0), limit)
                except (OSError, HTTPException, RuntimeError, ValueError) as exc:
                    if not self.backend.local:
                        raise
                    failure = exc
            if not self.backend.local:
                raise ValueError('Preview unavailable')
            rows = self._traces(path)
            row = next((r for r in rows if r.get('run_id') == run_id), None)
            if row is None:
                row = next((r for r in self._read_history(sid) if r.get('run_id') == run_id), {})
            if frame_id and row.get('main_frame_id') and frame_id != row.get('main_frame_id'):
                row = next((f for f in row.get('sql_frames') or [] if f.get('frame_id') == frame_id), {})
            try:
                return csv_preview(row, limit)
            except (OSError, ValueError):
                if failure:
                    raise failure
                raise
        def done(value, error):
            if record is self._current():
                self.framePreviewReady.emit(run_id, frame_id, {'error': str(error)} if error else value)
        self._submit(read, done)

    @Slot(str)
    def loadDiagnosis(self, run_id):
        if not self._online() or not self.supportsDiagnosisSummary:
            return
        record, sid = self._current(), self.sessionId
        def done(value, error):
            if record is self._current():
                summary = (value.get('diagnosis_summary', value.get('summary', value))
                           if isinstance(value, dict) else value)
                self.diagnosisReady.emit(run_id, '' if error or not summary else
                                         diagnosis_text(summary, getattr(self.b, 'language', '') == 'en'))
        self._submit(lambda: self.backend.diagnosis(sid, run_id), done)

    def _save_export(self, record, run_id, frame_id, value):
        row = next((r for r in self._traces(self._trace_path(record)) if r.get('run_id') == run_id), {})
        if row.get('main_frame_id') == frame_id:
            self._merge(record, [dict(run_id=run_id, export=value, csv_path=value.get('csv_path'))])

    @Slot(str, str)
    def exportFrame(self, run_id, frame_id):
        if self._team:
            self.download(run_id, frame_id)
            return
        if not self.supportsFramePreview or not frame_id:
            return
        record, sid = self._current(), self.sessionId
        def done(value, error):
            if record is not self._current():
                return
            if error:
                self.b.toast.emit(str(error))
                return
            export = value.get('export') or value
            self._save_export(record, run_id, frame_id, export)
            if self.backend.local and export.get('csv_path'):
                self.b.openChatboxPath(export['csv_path'], True)
            elif export.get('download_url'):
                self.b.openConversationUrl(export['download_url'])
        try:
            paths = self._engine_paths() if self.backend.local and not self._online() else None
        except ValueError as error:
            self.b.toast.emit(str(error))
            return

        def export_frame():
            if paths:
                self.daemon.ensure(*paths)
            return self.backend.export_frame(sid, run_id, frame_id)
        self._submit(export_frame, done)

    @staticmethod
    def _unwrap_result(data):
        if not isinstance(data, dict):
            return {}
        if isinstance(data.get('structuredContent'), dict):
            inner = data['structuredContent']
            if not isinstance(inner.get('content'), list) or any(
                k in inner for k in ('run_id', 'status', 'answer', 'clarification', 'sql', 'error')
            ):
                data = inner
        if isinstance(data.get('content'), list) and not any(
            k in data for k in ('run_id', 'status', 'answer', 'clarification', 'sql', 'error')
        ):
            text = '\n'.join(
                block.get('text', '') for block in data['content']
                if isinstance(block, dict) and block.get('type') == 'text' and isinstance(block.get('text'), str)
            ).strip()
            if text.startswith('{'):
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, dict):
                        data = parsed
                except ValueError:
                    pass
        if isinstance(data.get('data'), dict):
            data = {**data, **data['data']}
        return data

    def _capture(self, record, event):
        key = (record.key, event['id'])
        if event.get('phase') == 'start':
            args = self._asks[key] = event.get('args') or {}
            self._stop_stream(record)
            record.database_manager = self
            record.database_discovery = None
            record.database_ask = dict(running=True, run_id='', parent_run_id=args.get('run_id') or '',
                                       request_id=args.get('request_id') or event['id'],
                                       question=args.get('question') or '', stage='', stage_message='',
                                       started_at=event.get('timestamp') or int(time.time() * 1000))
            if not self._elapsed.isActive() and QCoreApplication.instance() is not None:
                self._elapsed.start()
            self._progress(record, record.database_ask)
            return
        args = self._asks.pop(key, {}) or event.get('args') or {}
        data = self._unwrap_result(event.get('result') or {})
        has_payload = any(k in data for k in ('run_id', 'status', 'answer', 'answer_preview', 'clarification',
                                              'sql', 'error', 'citations', 'mode', 'auxiliary_pending'))
        row = {k: data[k] for k in ('source_id', 'scope', 'scope_id', 'sql', 'row_count', 'duration_ms', 'error',
                                    'mode', 'used_sources', 'source_ids', 'sql_frames', 'citations',
                                    'applied_rules', 'rule_proposal', 'description_proposal', 'answer_preview',
                                    'answer', 'main_frame_id', 'revision', 'followups', 'chart', 'number_check',
                                    'warnings', 'export', 'diagnosis_summary', 'clarification', 'auxiliary_pending',
                                    'request_id', 'last_seq')
               if k in data}
        row.update(run_id=data.get('run_id') or event['id'], timestamp=event.get('timestamp'),
                   question=data.get('question') or args.get('question', ''), source_name=data.get('source_name') or data.get('source'),
                   csv_path=data.get('csv_path') or data.get('csv') or (data.get('export') or {}).get('csv_path'),
                   status=data.get('status') or ('failed' if event.get('isError') else
                           'clarification' if data.get('clarification') else 'success'))
        if row['status'] in ('success', 'ok', 'done') and has_payload and not self.firstQuerySucceeded:
            self.b.store.data.setdefault('desktop', {})['databaseFirstSuccess'] = True
            self.b.store.save()
            self.changed.emit()
        if data.get('last_seq'):
            previous, cursor = getattr(record, 'database_event_cursor', ('', 0))
            record.database_event_cursor = (row['run_id'], max(cursor if previous == row['run_id'] else 0,
                                                               data['last_seq']))
        if has_payload or event.get('isError'):
            self._clarification(record, row)
            if data.get('auxiliary_pending') and self.supportsRunEvents:
                if not getattr(record, 'database_ask', None):
                    record.database_ask = dict(running=True, run_id=row['run_id'], parent_run_id='',
                                               request_id=data.get('request_id') or event['id'],
                                               question=row['question'], stage='updating', stage_message='',
                                               started_at=event.get('timestamp') or int(time.time() * 1000))
                self._progress(record, data)
            else:
                self._stop_stream(record)
                record.database_ask = {}
                self.activeAskChanged.emit()
        elif record.key not in self._streams:
            record.database_ask = {}
            self.activeAskChanged.emit()
        if (data.get('run_id') or data.get('sql') or data.get('error') or data.get('mode') == 'documents'
                or data.get('citations') or data.get('answer_preview') or data.get('clarification')):
            self._merge(record, [row])
        self._history(record)
        for scope, scope_id in [('session', self._key(record)), ('project', self.scope_id(record.workspace)), ('global', 'global')]:
            self._refresh(scope, scope_id)

    def _history(self, record):
        key = self._key(record)
        if not key or not self._online():
            return
        generation = getattr(record, 'data_generation', None)
        epoch = getattr(record, 'database_history_epoch', 0)
        def fetch():
            rows = []
            while True:
                page = self.backend.list_history(key, len(rows))
                items = page.get('items') or []
                rows.extend(items)
                if not items or len(rows) >= page['total']:
                    return rows
        def done(rows, error):
            if (rows and generation == getattr(record, 'data_generation', None)
                    and epoch == getattr(record, 'database_history_epoch', 0)):
                self._merge(record, rows)
        self._submit(fetch, done)

    def retire_daemon(self):
        for record in self._records():
            self.end_run(record)
        self._daemon_epoch += 1
        self._pending.clear()
        self._rows.clear()
        self.close_previews()
        self.close_builds()
        self.timer.stop()
        self.daemon.worker.submit(self.daemon.retire).result(timeout=10)
        self.sourcesChanged.emit()
        self.changed.emit()

    def close(self):
        if self._closed:
            return
        self._closed = True
        for stream in self._streams.values():
            stream.stop()
        self._streams.clear()
        self._elapsed.stop()
        self.timer.stop()
        self.renewal.stop()
        if self._team:
            self._worker.shutdown(wait=False, cancel_futures=True)
            self._history_rows.clear()
            self._knowledge_rows.clear()
            self._rows.clear()
            self.historyCleared.emit()
            return
        self.close_previews()
        self.close_builds()
        for record in self._records():
            release(record)
        self.daemon.close()
