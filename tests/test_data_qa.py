"""Deterministic, offline tests for the data-qa role and the pinned host contract."""
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import socket
import tempfile
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from app import data_qa
from app.gateway import Gateway, LocalServer
from app.model_groups import GROUP_MODEL
from app.local_capabilities import LocalCapabilities

ROOT = Path(__file__).resolve().parents[1]


class DataQA(unittest.TestCase):
    def test_release_pair(self):
        catalog = json.loads((ROOT/'native/local-capabilities/catalog.json').read_text('utf8'))
        pair = [a for a in catalog['assets'] if a['capability']=='data-qa']
        self.assertEqual([a['id'] for a in pair], list(data_qa.ASSETS))
        self.assertEqual([next(iter(a['variants'].values()))['bytes'] for a in pair],[158591383,77244262])
        self.assertEqual(pair[0]['variants']['windows-x64']['paths']['engine'],'rubik/rubik.exe')
        self.assertEqual(pair[1]['variants']['all']['paths']['weights'],'bge-base-zh-v1.5')

    def test_revoke_interrupts_silent_upstream_and_preserves_other_session(self):
        entered, closed = threading.Event(), threading.Event()
        class Provider(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.connection.settimeout(5)
                entered.set()
                try:
                    if not self.connection.recv(1):
                        closed.set()
                except ConnectionError:
                    closed.set()

        with HTTPServer(('127.0.0.1',0),Provider) as upstream, tempfile.TemporaryDirectory() as td:
            provider = dict(id='selected',api='openai',name='fixture',key='',
                            baseUrl=f'http://127.0.0.1:{upstream.server_port}/v1',
                            models=[dict(alias='same',upstream='one')])
            store = NS(directory=Path(td),data={'providers':[dict(provider,id='other',baseUrl='http://127.0.0.1:1/v1'),provider]})
            server = LocalServer(Gateway(store,None),0,'fixture',private=True)
            worker = threading.Thread(target=upstream.handle_request,daemon=True)
            worker.start()
            grants = server.data_grants
            token = grants.issue('first','selected','same')
            group = grants.issue('second','group',GROUP_MODEL)
            conn = http.client.HTTPConnection('127.0.0.1',server.port,timeout=4)
            headers={'Authorization':'Bearer '+token}
            try:
                for path in ['/v1/models','/chat/completions','/umeko/study-tools','/v1/embeddings']:
                    conn.request('POST',path,'{}',headers)
                    response=conn.getresponse()
                    self.assertEqual(response.status,401)
                    response.read()
                    conn.close()
                body={'model':'invalid','_umeko_provider':'other','messages':[{'role':'user','content':'fixture'}]}
                conn.request('POST','/v1/chat/completions',json.dumps(body),headers)
                self.assertTrue(entered.wait(4))
                grants.revoke('first')
                self.assertTrue(closed.wait(3))
                self.assertIsNone(grants.resolve(token))
                self.assertEqual(grants.resolve(group)[2],GROUP_MODEL)
                with patch('app.gateway.time.monotonic',return_value=float('inf')):
                    self.assertIsNone(grants.resolve(group))
            finally:
                conn.close()
                server.close()
                worker.join(6)
            self.assertIsNone(grants.resolve(group))

    def test_draft_and_homes(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            manager=Mock()
            manager.paths.return_value={}
            store=NS(data={'agent':{},'sessionMeta':{}},default_workspace=root/'workspace',save=Mock())
            server=NS(port=1,data_grants=__import__('app.gateway',fromlist=['ConversationGrants']).ConversationGrants())
            backend=NS(localCapabilities=manager,store=store,root=root,toast=Mock(),private_server=server,
                       gateway=Mock(),_pool=NS(records={}))
            role=data_qa.DataQA(NS(root=root/'cowork',b=backend))
            r=NS(id='first',key='key',process=None,draft='fixture',workspace=str(store.default_workspace),
                 provider='p',model='m')
            for safe,model in [(True,'m'),(False,'')]:
                store.data['agent']['safeMode']=safe
                self.assertFalse(role.guard(r,[],r.provider,model,r.draft))
            manager.perform.assert_not_called()
            self.assertEqual(r.draft,'fixture')
            manager._request.side_effect=ValueError('invalid')
            self.assertFalse(role.guard(r,[{'path':'bad.xls'}],'p','m','draft'))
            manager.perform.assert_not_called()
            manager._request.side_effect=None
            self.assertFalse(role.guard(r,[],'p','m','draft'))
            manager.perform.assert_called_once_with('download','data-qa')
            manager.paths.side_effect=lambda a:{'engine':'engine','weights':'weights'}
            self.assertTrue(role.guard(r,[],'p','m','draft'))
            desc=role.descriptor(r)
            env=desc['env']
            self.assertEqual(env['RUBIK_EMBED_MODEL'],'bge-base-zh-v1.5')
            self.assertTrue(env['RUBIK_CHAT_URL'].endswith('/v1'))
            self.assertFalse(Path(env['RUBIK_HOME']).is_relative_to(store.default_workspace))
            self.assertTrue(Path(env['RUBIK_EXPORT_DIR']).is_relative_to(store.default_workspace))
            self.assertEqual(role.paths(r)[1],Path(env['RUBIK_HOME']))
            data_qa.release(r)
            self.assertIsNone(server.data_grants.resolve(env['RUBIK_CHAT_KEY']))
            r.id='second'
            self.assertNotEqual(role.paths(r)[1],Path(env['RUBIK_HOME']))

    def test_queued_import_keeps_files(self):
        manager=NS(busy=True,_download_queue={},_import_files={},downloadsChanged=Mock())
        manager.perform=lambda *args:LocalCapabilities.perform(manager,*args)
        LocalCapabilities.importDataFiles(manager,['file:///D:/second.zip','file:///D:/first.zip'])
        self.assertEqual(manager._download_queue,{'data-qa':'import'})
        self.assertTrue(manager._import_files['data-qa'][0].endswith('second.zip'))
