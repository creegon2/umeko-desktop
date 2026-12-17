"""Host bindings for the Windows data card and its per-conversation MCP lease."""
import os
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
Include the exact SQL and deliver the full returned CSV with submit_to_chatbox. Use Office skills for charts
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


def remove_deleted_homes(root, homes, deleted):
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
        folder = root / key
        if key in retained or not folder.exists() or folder.is_symlink() or folder.is_junction():
            continue
        if folder.resolve().parent == root.resolve():
            shutil.rmtree(folder, onexc=writable_retry)


def release(record):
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
    return [r for r in tuple(pool.records.values()) if getattr(r, 'data_lease', None)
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


class DataQA:
    def __init__(self, cowork):
        self.cowork = cowork
        self.b = cowork.b
        self.manager = self.b.localCapabilities
        self.waiting = {}
        if SUPPORTED:
            self.manager.operationFinished.connect(self.finished)
            if isinstance(cowork, QObject):
                self.renewal = QTimer(cowork)
                self.renewal.timeout.connect(self.renew_running)
                self.renewal.start(300_000)

    def renew_running(self):
        for record in data_records(self.b._pool):
            lease = getattr(record, 'data_lease', None)
            if lease and data_busy([record]):
                lease[0].data_grants.renew(lease[1], lease[2])

    def active(self, record):
        return SUPPORTED and self.cowork.profiles.get(record.cowork, {}).get('typeId') == 'data'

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
        lease = getattr(record, 'data_lease', None)
        if (not lease or self.b.store.data['agent'].get('safeMode') or
                (record.provider, record.model) != (provider, model) or
                not lease[0].data_grants.renew(lease[1], lease[2])):
            self.reset(record)

    def installed(self):
        return all(self.manager.paths(asset) for asset in ASSETS)

    def path_problem(self, record, *, overview=False):
        root = self.cowork.root / 'data-private'
        meta = self.b.store.data.get('sessionMeta', {}).get(
            getattr(record, 'id', '') or 'pending-' + record.key, {})
        key = meta.get('dataQaId')
        if overview or not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{12}(?:[0-9a-f]{20})?', key):
            key = '0' * 12
        if not path_fits(root / key, HOME_LIMIT) or not path_fits(root / 'hb', HB_HOME_LIMIT):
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
        home = self.cowork.root / 'data-private' / key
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
            if self.manager.activeOperation == 'remove' and self.manager.activeAsset in ASSETS:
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
        server = self.b.private_server
        token = server.data_grants.issue(key, record.provider, record.model)
        record.data_lease = (server, key, token)
        return {'launcher': str(launcher), 'engine': engine['engine'], 'workspace': str(exports.parent.parent),
                'env': {'RUBIK_HOME': str(home), 'RUBIK_HB_HOME': str(home.parent / 'hb'),
                        'RUBIK_EXPORT_DIR': str(exports),
                        'UMEKO_STAGE_EXPORT': '1' if not path_fits(exports, EXPORT_LIMIT) else '0',
                        'RUBIK_WEIGHTS': weights['weights'], 'RUBIK_EMBED_MODEL': 'bge-base-zh-v1.5',
                        'RUBIK_CHAT_URL': f'http://127.0.0.1:{server.port}/v1',
                        'RUBIK_CHAT_KEY': token, 'RUBIK_CHAT_MODEL': record.model}}
