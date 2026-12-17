"""Host bindings for the Windows data card and its per-conversation MCP lease."""
import os
import json
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException
import re
import shutil
import stat
import sys
import sysconfig
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QTimer

from .model_groups import GROUP_MODEL, GROUP_PROVIDER

SUPPORTED = sys.platform == 'win32' and sysconfig.get_platform() == 'win-amd64'
# measured by the engine side, 2026-12-16; the bridge's START_ERROR is the final guard
HOME_LIMIT, ENGINE_LIMIT, WEIGHTS_LIMIT, EXPORT_LIMIT = 104, 157, 244, 200
HB_HOME_LIMIT = 94
PATH_ERROR = '问数的数据或组件文件夹路径太长，Windows 无法创建需要的文件。请在 Umeko Desktop 设置的「Umeko 数据缓存目录」里把数据目录迁移到路径更短的文件夹（例如 C:\\Umeko）；如果另行设置过「本地能力管理 → 存储位置」，请一并迁移到路径更短的文件夹，然后再试。'
ASSETS = ('data-qa-engine', 'data-qa-bge-base-zh')
SELECTORS = ('data-qa', *ASSETS)
TOOLS = tuple('mcp__data_qa__' + name for name in ('add_data_file', 'data_status', 'list_data', 'ask'))
PROMPT = """Act as a data specialist. For table lookups, totals, filters and detail exports, proactively use the built-in data_qa tools. Submit every attached table by absolute path
to add_data_file. An acknowledgement is not readiness. Wait for data_status to report readiness before ask.
For existing sources consult list_data. Resolve ambiguous source choices with the user. Never invent results.
Include the exact SQL and deliver the full returned CSV with submit_to_chatbox, passing a concise descriptive title (e.g. 各地区销售额明细). Use Office skills for charts
and workbook deliverables. Never open the private engine state or print its settings."""


def path_fits(path, limit):
    return len(str(Path(path).resolve()).encode('utf-16-le')) <= limit * 2


def download_request(request):
    if not isinstance(request, dict) or not isinstance(request.get('arguments'), dict):
        return False
    args = request['arguments']
    if request.get('operation') == 'batch':
        items = args.get('operations')
        return isinstance(items, list) and any(
            download_request(item) for item in items
            if isinstance(item, dict) and item.get('operation') != 'batch')
    return request.get('operation') == 'localCapabilities.download' and args.get('id') in SELECTORS


def configure(defaults):
    if not SUPPORTED:
        return defaults
    defaults['data'].update(name=('问数', 'Data Q&A'),
        description=('拖入 Excel 或 CSV，直接提问，查数、汇总和导出明细。', 'Drop in Excel or CSV files and ask questions to look up, total and export your data.'), starters=[('看看这份表格能回答哪些问题', 'What can I ask about this spreadsheet?')])
    return {'data': defaults['data'], **defaults}


def learning_status(record, event):
    if not getattr(record, 'data_lease', None):
        return
    pending = getattr(record, 'data_learning', set())
    name = event.get('file') or getattr(record, 'data_latest', '')
    if event.get('state') in ('ready', 'failed'):
        pending.discard(name)
    elif event.get('state') in ('received', 'reading', 'learning', 'rebuilding', 'resuming'):
        pending.add(name)
        record.data_latest = name
    record.data_learning = pending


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
        if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{12}(?:[0-9a-f]{20})?', key):
            continue
        if daemon and key not in retained:
            daemon.worker.submit(daemon.purge, key).result()
        folder = root / key
        if key in retained or not folder.exists() or folder.is_symlink() or folder.is_junction():
            continue
        if folder.resolve().parent == root.resolve():
            shutil.rmtree(folder, onexc=writable_retry)


def release(record):
    grant = getattr(record, 'data_grant', None)
    if grant:
        daemon, key, generation, _, _ = grant
        record.data_grant = None
        daemon.worker.submit(daemon.revoke, key, generation)
    record.data_learning = set()
    lease = getattr(record, 'data_lease', None)
    if lease:
        server, session, _ = lease
        server.data_grants.revoke(session)
        record.data_lease = None
        if getattr(record, 'data_generation', None):
            record.data_generation = None
            record.data_starting = record.data_requested = False
        else:
            record.stale = bool(record.process)


def data_records(pool):
    return [r for r in tuple(pool.records.values()) if getattr(r, 'data_lease', None) or getattr(r, 'data_grant', None)
            or (getattr(r, 'data_requested', False) and r.process)]


def data_busy(records):
    return any(r.busy or getattr(r, "data_learning", None) or getattr(r, 'subagents_active', False) or getattr(r, 'background_jobs_active', False)
               for r in records)


def retire_idle(pool):
    records = data_records(pool)
    if data_busy(records):
        raise ValueError('问数正在运行，请先停止相关对话再删除。')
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
    def __init__(self, home):
        self.home = home
        self.worker = ThreadPoolExecutor(1, thread_name_prefix='data-daemon')
        self.active_tokens = {}
        self.proc = self.job = self.port = self.admin = None
        self.config = None
        self.closed = threading.Event()

    def request(self, method, path, body=None, timeout=5):
        client = HTTPConnection('127.0.0.1', self.port, timeout=timeout)
        try:
            client.request(method, path, json.dumps(body) if body else None,
                           {'Authorization': 'Bearer ' + self.admin, 'Content-Type': 'application/json'})
            response = client.getresponse()
            response.read()
            if not 200 <= response.status < 300:
                raise RuntimeError('问数服务请求失败')
        finally:
            client.close()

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
                raise RuntimeError('问数服务未能完全退出')
        finally:
            close_handle(self.job)
            self.proc = self.job = self.port = self.admin = None

    def retire(self):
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
            self.ensure(*self.config)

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
            idle = int(env.get('UMEKO_DATA_QA_EMBED_IDLE_SECONDS', '180'))
        except ValueError:
            idle = 180
        env.update(RUBIK_HOME=str(self.home), RUBIK_HB_HOME=str(self.home.parent / 'hb'),
                   RUBIK_WEIGHTS=str(weights), RUBIK_EMBED_MODEL='bge-base-zh-v1.5',
                   OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', NUMEXPR_NUM_THREADS='1',
                   RUBIK_EMBED_IDLE_SECONDS=str(idle if idle > 0 else 180), RUBIK_DISABLE_STARTUP_WARM='1',
                   RUBIK_KNOWLEDGE_CACHE_BUDGET_BYTES='134217728', RUBIK_KNOWLEDGE_CACHE_IDLE_S='300',
                   RUBIK_KNOWLEDGE_CACHE_CAPACITY='4', RUBIK_STRICT_SOURCE_CHAT_MODEL='1',
                   RUBIK_DISABLE_ASSIST_BACKFILL='1')
        self.admin = secrets.token_urlsafe(32)
        self.job = create_kill_on_close_job()
        try:
            self.proc = DaemonProcess(self.job, Path(engine), self.home, env, self.admin)
            deadline = time.monotonic() + 45
            while self.live() and not self.closed.is_set() and time.monotonic() < deadline:
                try:
                    info = json.loads((self.home / 'service.json').read_text('utf8'))
                    if info.get('pid') == self.proc.pid and info.get('shared') and 30000 <= info['port'] < 40000:
                        self.port = info['port']
                        if not (self.home / 'pending-deletes.json').exists():
                            self.request('GET', '/health', timeout=2)
                            break
                except (OSError, ValueError, KeyError, HTTPException):
                    pass
                self.proc.done.wait(.075)
            else:
                raise RuntimeError('问数服务启动失败')
            for key, grant in self.active_tokens.items():
                self.register(key, grant)
            threading.Thread(target=self.monitor, args=(self.proc,), daemon=True).start()
        except Exception:
            self.stop()
            raise

    def register(self, key, grant):
        gen, token, exports = grant
        self.request('POST', '/admin/sessions', dict(session_id=key, token=token, export_dir=str(exports)), 30)
        self.active_tokens[key] = grant

    def activate(self, engine, weights, key, grant):
        self.ensure(engine, weights)
        self.register(key, grant)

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
                self.request('DELETE', f'/admin/sessions/{key}')
                return
            except (OSError, RuntimeError, HTTPException):
                self.stop()
        if self.home.exists():
            path = self.home / 'pending-deletes.json'
            queue = json.loads(path.read_text('utf8')) if path.exists() else []
            if key not in queue:
                queue.append(key)
                tmp = path.with_suffix('.tmp')
                tmp.write_text(json.dumps(queue), encoding='utf8')
                tmp.replace(path)
        self.recover()

    def close(self):
        self.closed.set()
        try:
            self.worker.submit(self.retire).result()
        finally:
            self.worker.shutdown()


class DataQA:
    def __init__(self, cowork):
        self.cowork = cowork
        self.b = cowork.b
        self.manager = self.b.localCapabilities
        self._daemon = SharedDataDaemon(cowork.root / 'data-private' / 'shared') if hasattr(cowork, 'root') else None
        self.waiting = {}
        if SUPPORTED:
            self.manager.operationFinished.connect(self.finished)
            if isinstance(cowork, QObject):
                self.renewal = QTimer(cowork)
                self.renewal.timeout.connect(self.renew_running)
                self.renewal.start(300_000)

    @property
    def daemon(self):
        return self._daemon

    def close(self):
        if self._daemon:
            self._daemon.close()

    def retire_daemon(self):
        self.daemon.worker.submit(self.daemon.retire).result()

    def warm(self):
        engine, weights = (self.manager.paths(a) for a in ASSETS)
        return self.daemon.worker.submit(self.daemon.ensure, engine['engine'], weights['weights'])

    def prepare_session(self, record):
        key, _, exports = self.paths(record)
        current = getattr(record, 'data_grant', None)
        if current and current[1] == key:
            return current
        engine, weights = (self.manager.paths(a) for a in ASSETS)
        gen, token = secrets.token_hex(16), secrets.token_urlsafe(32)
        future = self.daemon.worker.submit(self.daemon.activate, engine['engine'], weights['weights'],
                                           key, (gen, token, exports))
        record.data_grant = self.daemon, key, gen, token, future
        return record.data_grant

    def ready_for_send(self, record, text, files):
        if getattr(record, 'data_lease', None):
            return True
        # Retiring a speculative Pi releases its grants. Retire before minting
        # the new one so the start path cannot revoke it before MCP connects.
        if record.process and record.stale:
            self.b._pool.retire(record)
            record.data_requested = True
        grant = self.prepare_session(record)
        future = grant[-1]
        if future.done():
            if future.exception():
                release(record)
                self.b.toast.emit('问数服务启动失败')
                return False
            return True
        paths = tuple(item['path'] for item in files)
        def resume():
            if self.b._closing or getattr(record, 'data_grant', None) is not grant:
                return
            if future.exception():
                release(record)
                self.b.toast.emit('问数服务启动失败')
            elif (record is self.b._view and record.draft.strip() == text
                  and tuple(item['path'] for item in record.attachments) == paths):
                self.b.send(text)
            else:
                release(record)
        future.add_done_callback(lambda _: QTimer.singleShot(0, self.cowork, resume))
        return False

    def renew_running(self):
        if self._daemon:
            if self.b.store.data['agent'].get('safeMode') and not data_busy(data_records(self.b._pool)):
                retire_idle(self.b._pool)
                self.daemon.worker.submit(self.daemon.retire)
                return
            self.daemon.worker.submit(self.daemon.recover)
        for record in data_records(self.b._pool):
            lease = getattr(record, 'data_lease', None)
            if lease and data_busy([record]):
                lease[0].data_grants.renew(lease[1], lease[2])

    def active(self, record):
        return SUPPORTED and self.cowork.profiles.get(record.cowork, {}).get('typeId') == 'data'

    def respond(self, record, generation, *, check_only):
        process = record.process
        response = self.enable(record, generation, check_only=check_only)

        def reply(value):
            self.b._write_pi({'type': 'data_qa_response', 'id': generation, **value}, record)

        if 'descriptor' not in response:
            reply(response)
            return
        grant = record.data_grant
        def complete():
            if self.b._closing or record.data_grant is not grant or record.data_generation != generation:
                return
            if record.process is not process or record.cancelled or record.phase != 'running':
                release(record)
                return
            if grant[-1].exception():
                self.reset(record)
                reply({'reason': 'unavailable'})
                return
            reply(response)
        grant[-1].add_done_callback(lambda _: QTimer.singleShot(0, self.cowork, complete))

    def enable(self, record, generation, *, check_only=False):
        if not SUPPORTED:
            return {'reason': 'unsupported_platform'}
        if self.b.store.data['agent'].get('safeMode'):
            return {'reason': 'safe_mode'}
        if (not generation or record.phase != 'running' or record.cancelled
                or getattr(record, 'global_agent', '') or getattr(record, 'terminal_owned', False)
                or self.b.store.data['sessionMeta'].get(record.id, {}).get('pluginSession')
                or (record.cowork and not self.cowork.allows_desktop_control(record))):
            return {'reason': 'disabled'}
        try:
            reason = self.path_problem(record)
        except (ValueError, OSError, RuntimeError):
            return {'reason': 'unavailable'}
        if reason:
            return {'reason': reason}
        if check_only:
            return {'available': True}
        if getattr(record, 'data_lease', None):
            return {'reason': 'busy'}
        if not record.provider or not record.model:
            return {'reason': 'no_model'}
        if not self.installed():
            return {'reason': 'missing_components'}
        tables = [item for item in getattr(record, 'attachments', [])
                  if Path(item['path']).suffix.lower() in ('.csv', '.xlsx', '.xls')]
        if not self.guard(record, tables, record.provider, record.model, automatic=False):
            return {'reason': 'disabled'}
        record.data_generation = generation
        record.data_starting = record.data_requested = True
        try:
            descriptor = self.descriptor(record)
            if descriptor:
                return {'descriptor': descriptor}
        except (OSError, RuntimeError, ValueError):
            pass
        self.reset(record)
        return {'reason': 'unavailable'}

    def reset(self, record):
        generation = getattr(record, 'data_generation', None)
        if not generation:
            return False
        release(record)
        record.data_generation = None
        record.data_requested = record.data_starting = False
        if record.process:
            self.b._write_pi({'type': 'data_qa_reset', 'id': generation}, record)
        return True

    def before_turn(self, record, provider, model):
        if self._daemon:
            self.daemon.worker.submit(self.daemon.recover)
        lease = getattr(record, 'data_lease', None)
        if (not lease or self.b.store.data['agent'].get('safeMode') or
                (record.provider, record.model) != (provider, model) or
                not lease[0].data_grants.renew(lease[1], lease[2])):
            self.reset(record)

    def installed(self):
        return all(self.manager.paths(asset) for asset in ASSETS)

    def path_problem(self, record, *, overview=False):
        root = self.cowork.root / 'data-private'
        if not path_fits(root / "shared", HOME_LIMIT) or not path_fits(root / 'hb', HB_HOME_LIMIT):
            return 'path_too_long'
        engine, weights = (self.manager.paths(a) for a in ASSETS)
        if not (engine and weights):
            planned = self.manager._request(self.manager._root, 'data-qa-paths')
            engine = engine or planned
            weights = weights or planned
        if (not path_fits(Path(engine['engine']).parent, ENGINE_LIMIT)
                or not path_fits(weights['weights'], WEIGHTS_LIMIT)):
            return 'path_too_long'
        return None

    def paths(self, record):
        meta = self.b.store.data['sessionMeta'].setdefault(record.id or 'pending-' + record.key, {})
        key = meta.get('dataQaId')
        if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{12}(?:[0-9a-f]{20})?', key):
            # Keep room for the engine's nested index files. Existing homes keep their full IDs.
            used = {item.get('dataQaId') for item in self.b.store.data['sessionMeta'].values()
                    if isinstance(item, dict) and isinstance(item.get('dataQaId'), str)}
            while True:
                key = uuid4().hex[:12]
                if key not in used and not (self.cowork.root / 'data-private' / key).exists():
                    break
            meta['dataQaId'] = key
            self.b.store.save()
        home = self.daemon.home
        work = Path(record.workspace or self.b.store.default_workspace).resolve()
        projects = self.b.store.data.get('projects', [])
        workspaces = [work, *(r.workspace for r in self.b._pool.records.values() if r.workspace),
                      *(p['path'] for p in projects if p.get('path')),
                      *(p['workspace'] for p in getattr(self.cowork, 'profiles', {}).values() if p.get('workspace'))]
        if any(home.resolve().is_relative_to(Path(p).resolve()) for p in workspaces):
            raise ValueError('当前工作区包含问数的内部数据目录，请换一个工作区。')
        return key, home, work / 'exports' / key

    def guard(self, record, files, provider, model, intent=None, *, overview=False, automatic=True):
        try:
            if self.b.store.data['agent'].get('safeMode'):
                release(record)
                raise ValueError('安全模式下问数暂停使用，刚才的内容已保留。关闭安全模式后即可继续。')
            if not model or not provider or (provider == GROUP_PROVIDER and
                    (model != GROUP_MODEL or not self.b.gateway.model_group_descriptor())):
                raise ValueError('请先选择模型再发送，刚才的内容已保留。')
            if provider != GROUP_PROVIDER:
                try:
                    self.b.gateway.resolve(model, provider)
                except ValueError:
                    raise ValueError('请先选择模型再发送，刚才的内容已保留。') from None
            record.data_refusal = self.path_problem(record, overview=overview)
            if record.data_refusal:
                raise ValueError(PATH_ERROR)
            home = self.cowork.root / 'data-private' if overview else self.paths(record)[1]
            self.manager._request(self.manager._root, 'table-check', path=str(home),
                                  paths=[item['path'] for item in files])
            if (self.manager.activeOperation in ('remove', 'moveRoot', 'setRoot')
                    or getattr(self.manager, '_migration', {}).get('state') in ('waiting', 'scanning', 'copying', 'cleaning')):
                raise ValueError('问数正在运行，请先停止相关对话再删除。')
            if not self.installed():
                if not automatic:
                    return False
                if intent is not None:
                    self.waiting[record.key] = (record, intent, tuple(item['path'] for item in files))
                self.manager.perform('download', 'data-qa')
                return False
            if intent is not None:
                record.data_blocked = None
                self.waiting.pop(record.key, None)
                lease = getattr(record, 'data_lease', None)
                if lease and (not lease[0].data_grants.renew(lease[1], lease[2]) or
                              (provider, model) != (record.provider, record.model)):
                    release(record)
                if record.process and not getattr(record, 'data_lease', None):
                    record.stale = True
                if record.process and record.stale and not getattr(record, 'data_lease', None):
                    if getattr(record, 'background_jobs_active', False) or getattr(record, 'subagents_active', False):
                        record.data_blocked = (intent, tuple(item['path'] for item in files))
                        raise ValueError('后台任务还在运行，结束后会自动发送这条消息。')
                    if record.busy:
                        return False
                record.data_requested = True
            if isinstance(self.cowork, QObject):
                self.warm()
            return True
        except (ValueError, RuntimeError, OSError) as error:
            if automatic:
                self.b.toast.emit(str(error))
            return False

    def resume_blocked(self, record):
        pending = getattr(record, 'data_blocked', None)
        if not pending or data_busy([record]) or record is not self.b._view:
            return

        def deliver():
            if (self.b._closing or record is not self.b._view or data_busy([record])
                    or record.data_blocked is not pending):
                return
            record.data_blocked = None
            text, files = pending
            if (self.active(record) and record.draft.strip() == text
                    and tuple(item['path'] for item in record.attachments) == files):
                self.b.send(text)

        QTimer.singleShot(0, deliver)

    def dropped(self, record):
        overview = (SUPPORTED and self.cowork.active and not self.cowork.activeRole
                    and self.cowork._launch_type == 'data')
        if not (self.active(record) or overview) or not record.attachments:
            return
        selected = self.b.store.data
        pair = (GROUP_PROVIDER, GROUP_MODEL) if self.b.modelGroupSelected else (
            selected.get('selectedProvider'), selected.get('selectedModel'))
        self.guard(record, record.attachments, *pair, overview=overview)

    def finished(self, _name, result):
        if not self.waiting or not self.installed() or not result.get('ok') or (result.get('value') or {}).get('state') in ('error', 'paused'):
            return
        waiting, self.waiting = self.waiting, {}
        for record, text, files in waiting.values():
            def resume(r=record, draft=text, paths=files):
                if (not self.b._closing and r is self.b._view and self.active(r) and not r.busy
                        and r.draft.strip() == draft and tuple(i['path'] for i in r.attachments) == paths):
                    self.b.send(draft)
            QTimer.singleShot(0, resume)

    def descriptor(self, record):
        if not getattr(record, 'data_requested', False) or not self.installed():
            return None
        if self.path_problem(record):
            raise ValueError(PATH_ERROR)
        key, home, exports = self.paths(record)
        engine, weights = (self.manager.paths(a) for a in ASSETS)
        folder = Path(sys._MEIPASS) if hasattr(sys, '_MEIPASS') else self.b.root / 'build'
        launcher = folder / 'local-capabilities' / 'umeko-data-launcher.exe'
        session_token = self.prepare_session(record)[3]
        server = self.b.private_server
        token = server.data_grants.issue(key, record.provider, record.model)
        record.data_lease = (server, key, token)
        return {'launcher': str(launcher), 'engine': engine['engine'], 'workspace': str(exports.parent.parent),
                'env': {'RUBIK_SHARED_MODE': '1', 'UMEKO_DATA_SESSION_ID': key, 'RUBIK_SESSION_TOKEN': session_token,
                        'RUBIK_HOME': str(home), 'RUBIK_HB_HOME': str(home.parent / 'hb'),
                        'RUBIK_EXPORT_DIR': str(exports),
                        'UMEKO_STAGE_EXPORT': '1' if not path_fits(exports, EXPORT_LIMIT) else '0',
                        'RUBIK_WEIGHTS': weights['weights'], 'RUBIK_EMBED_MODEL': 'bge-base-zh-v1.5',
                        'RUBIK_CHAT_URL': f'http://127.0.0.1:{server.port}/v1',
                        'RUBIK_CHAT_KEY': token, 'RUBIK_CHAT_MODEL': record.model}}
