"""Direct Hub transport. Never follow redirects or forward a token to a download host."""
import json
import re
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPSConnection
from urllib.parse import urlencode, urlsplit

from .database_backend import segment


HUB_MESSAGES = {
    "invalid_credentials": "用户名或密码错误",
    "unauthorized": "团队会话已过期，请重新登录",
    "forbidden": "没有权限执行此操作",
    "access_denied": "无权访问此资源",
    "access_revoked": "你的访问权限已变更，请重新提问或联系管理员。",
    "rate_limited": "请求过于频繁，请稍后再试",
    "knowledge_conflict": "个人知识不能覆盖团队公共规则",
    "invalid_example_sql": "范例中的SQL无效",
    "undeclared_table": "请列出SQL引用的所有数据表",
    "invalid_synonym": "请检查同义词和标准名称",
    "missing_policy": "缺少数据访问策略",
    "invalid_password": "密码无效，请检查后重试",
    "password_change_required": "请先修改团队密码",
    "must_change_password": "请先修改团队密码",
    "conflict": "数据冲突，请刷新后重试",
    "concurrency_limit": "并发查询已达上限，请稍后再试",
    "engine_import_failed": "数据引擎导入失败",
    "sensitive_content": "内容包含敏感信息",
    "engine_failure": "团队数据引擎请求失败",
    "not_found": "未找到请求的资源",
    "not_suspended": "当前查询无需澄清",
    "snapshot_changed": "数据快照已改变，请重新查询",
    "acl_unavailable": "暂时无法读取访问权限",
    "authorization_unavailable": "暂时无法验证权限",
    "invalid_request": "请求参数无效",
    "invalid_choice": "请选择有效的澄清选项",
    "invalid_import": "导入文件无效",
    "invalid_state": "当前状态不允许此操作",
    "invalid_table": "数据表无效",
    "missing_content": "请填写内容",
    "missing_id": "缺少资源标识",
    "unexpected_table": "引用了意外的数据表",
    "verified_example_required": "请先核实范例及引用表",
    "cancel_failed": "取消查询失败",
    "diagnosis_failed": "获取诊断信息失败",
    "export_failed": "导出结果失败",
    "frame_changed": "结果已变化，请刷新",
    "frame_not_found": "未找到查询结果"
}


class HubError(RuntimeError):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(HUB_MESSAGES.get(code, code))


def select_fields(body, fields):
    return {k: body[k] for k in fields.split() if k in body}


def knowledge_body(kind, payload):
    body = select_fields(payload, 'id revision logical_source_id table_name column_name title content '
                         'synonym canonical question sql referenced_tables notes origin_run_id '
                         'origin_frame_id verified_by_user enabled')
    for field in ('table_name', 'column_name', 'id'):
        if not body.get(field):
            body.pop(field, None)
    body['kind'] = kind.removesuffix('s')
    return body


class TeamBackend:
    local = False
    supports_stream_abort = True
    extra_scopes = [dict(id='team', scope='team', scope_id='team', title='团队共享资料'),
                    dict(id='personal', scope='personal', scope_id='me', title='个人覆盖')]

    def __init__(self, server_url, token='', role=''):
        url = urlsplit(server_url.strip().rstrip('/').removesuffix('/api/v1'))
        if (not url.hostname or url.username is not None or url.query or url.fragment or
                url.scheme not in ('https', 'http') or
                url.scheme == 'http' and url.hostname not in ('127.0.0.1', 'localhost', '::1')):
            raise ValueError('请使用 HTTPS 或本机回环地址')
        self._url = url
        self.token = token
        self.role = role
        self._caps = None

    @contextmanager
    def _response(self, method, path, body=None, accept='application/json', stream=None):
        url = self._url
        connection = HTTPSConnection if url.scheme == 'https' else HTTPConnection
        client = connection(url.hostname, url.port, timeout=300 if path == '/admin/sources' else 60)
        headers = {'Accept': accept, 'Content-Type': 'application/json'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        try:
            client.request(method, url.path + '/api/v1' + path,
                           None if body is None else json.dumps(body).encode(), headers)
            if stream is not None:
                stream._set_connection(client)
                if stream.stopped.is_set():
                    raise InterruptedError()
            response = client.getresponse()
            if not 200 <= response.status < 300:
                try:
                    code = json.loads(response.read()).get('error')
                except (ValueError, AttributeError):
                    code = None
                if response.status == 403 and code == 'access_revoked':
                    raise PermissionError(HUB_MESSAGES[code])
                raise HubError(response.status, code or f'HTTP {response.status}')
            yield response
        finally:
            if stream is not None:
                stream._clear_connection(client)
            client.close()

    def request(self, method, path, body=None):
        with self._response(method, path, body) as response:
            return json.load(response)

    def scope_writable(self, scope):
        return scope == 'personal' or scope == 'team' and self.role in ('admin', 'superadmin')

    def capabilities(self):
        if self._caps is None:
            self._caps = self.request('GET', '/capabilities')['capabilities']
        return self._caps.copy()

    @staticmethod
    def _run_path(sid, rid=None):
        base = "/sessions/" + segment(sid) + "/runs"
        return base if rid is None else base + "/" + segment(rid)

    def list_sources(self, scope, key):
        if scope not in ("team", "personal"):
            return []
        return self.request("GET", "/library").get("sources", [])

    def active_run(self, sid, request_id=None):
        path = self._run_path(sid) + "/active"
        if request_id:
            path += "?" + urlencode({"request_id": request_id})
        return self.request("GET", path)

    def get_run(self, sid, rid):
        return self.request("GET", self._run_path(sid, rid))

    def subscribe_events(self, sid, rid, after, stream=None):
        path = self._run_path(sid, rid) + f'/events?after={int(after)}'
        with self._response('GET', path, accept='text/event-stream', stream=stream) as response:
            data = []
            for line in response:
                if line.startswith(b'data:'):
                    data.append(line[5:].strip())
                elif not line.strip() and data:
                    yield json.loads(b'\n'.join(data))
                    data.clear()

    def start_run(self, sid, body):
        return self.request('POST', self._run_path(sid), select_fields(
            body, 'question request_id source_ids source_id tables table_name collection_ids'))

    def resume_run(self, sid, rid, body):
        return self.request('POST', self._run_path(sid, rid) + '/resume', select_fields(body, 'choice text request_id'))

    def cancel_run(self, sid, rid):
        return self.request("POST", self._run_path(sid, rid) + "/cancel")

    def get_frame(self, sid, rid, fid, offset=0, limit=50):
        path = self._run_path(sid, rid) + "/frames/" + segment(fid)
        return self.request("GET", path + "?" + urlencode({"offset": offset, "limit": limit}))

    def export_frame(self, sid, rid, fid):
        return self.request("POST", self._run_path(sid, rid) + "/frames/" + segment(fid) + "/export")

    def diagnosis(self, sid, rid):
        return self.request("GET", self._run_path(sid, rid) + "/diagnosis?summary=true")

    def download_export(self, url):
        if not re.fullmatch(r'/api/v1/exports/[\w-]+', url):
            raise ValueError('Invalid export URL')
        with self._response('GET', url.removeprefix('/api/v1'), accept='text/csv') as response:
            return response.read()

    def list_history(self, sid, offset):
        rows = self.request('GET', f'/sessions/{segment(sid)}/history')['items']
        return dict(items=rows[offset:], total=len(rows))

    def list_knowledge(self, scope, key, kind):
        library = self.request('GET', '/library')
        rows = [dict(r, scope=scope) for r in library['knowledge']
                if r['scope'] == ('team_published' if scope == 'team' else scope)]
        result = {k: [r for r in rows if r['kind'] == k[:-1]]
                  for k in ('rules', 'descriptions', 'synonyms', 'examples')}
        result['documents'] = library['documents'] if scope == 'team' else []
        return dict(result, items=result.get(kind, rows))

    def _knowledge_path(self, scope):
        if not self.scope_writable(scope):
            raise HubError(403, '当前资料范围为只读。')
        return '/admin/knowledge' if scope == 'team' else '/knowledge/personal'

    def save_knowledge(self, scope, key, kind, body):
        path = self._knowledge_path(scope)
        item = knowledge_body(kind, body)
        if item.get('id'):
            return self.request('PUT', path + '/' + segment(item['id']), item)
        return self.request('POST', path, item)

    def mutate(self, action, scope, key, value):
        raise HubError(403, '当前资料范围为只读。')

    def delete_knowledge(self, scope, key, kind, uid, revision=None):
        return self.request('DELETE', self._knowledge_path(scope) + '/' + segment(uid))
