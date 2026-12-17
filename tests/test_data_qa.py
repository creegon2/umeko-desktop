"""Deterministic, offline tests for the data-qa role and the pinned host contract."""
import http.client
import os
import subprocess
import sys
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import socket
import tempfile
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from app.gateway import Gateway, LocalServer
from app import gateway as gateway_module
import importlib
from app.model_groups import GROUP_MODEL
from app.local_capabilities import LocalCapabilities

ROOT = Path(__file__).resolve().parents[1]


class DataQA(unittest.TestCase):
    def setUp(self):
        global data_qa
        if self._testMethodName not in ('test_release_pair','test_revoke_interrupts_silent_upstream_and_preserves_other_session','test_queued_import_keeps_files'):
            data_qa = importlib.import_module('app.data_qa')

    def test_release_pair(self):
        catalog = json.loads((ROOT/'native/local-capabilities/catalog.json').read_text('utf8'))
        pair = [a for a in catalog['assets'] if a['capability']=='data-qa']
        self.assertEqual([a['id'] for a in pair], ['data-qa-engine', 'data-qa-bge-base-zh'])
        self.assertEqual([next(iter(a['variants'].values()))['bytes'] for a in pair],[125897280,77244262])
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
            if not hasattr(server, 'data_grants'):
                server.close()
                self.fail('No scoped grants')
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
            root=Path(td).resolve()
            (root/'workspace').mkdir()
            manager=Mock()
            manager.paths.return_value={}
            manager._request.return_value={"engine":"rubik.exe","weights":"weights"}
            store=NS(data={'agent':{},'sessionMeta':{}},default_workspace=root/'workspace',save=Mock())
            server=NS(port=1,data_grants=gateway_module.ConversationGrants())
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
            self.assertEqual(env['UMEKO_STAGE_EXPORT'],'0')
            self.assertEqual(Path(env['RUBIK_HB_HOME']),root/'cowork'/'data-private'/'hb')
            self.assertNotIn('USERPROFILE',env)
            self.assertNotIn('HOME',env)
            self.assertEqual(env['RUBIK_EMBED_MODEL'],'bge-base-zh-v1.5')
            self.assertTrue(env['RUBIK_CHAT_URL'].endswith('/v1'))
            self.assertFalse(Path(env['RUBIK_HOME']).is_relative_to(store.default_workspace))
            self.assertTrue(Path(env['RUBIK_EXPORT_DIR']).parent.parent.samefile(store.default_workspace))
            self.assertEqual(Path(env['RUBIK_EXPORT_DIR']).name, env['UMEKO_DATA_SESSION_ID'])
            self.assertEqual(role.paths(r)[1],Path(env['RUBIK_HOME']))
            data_qa.release(r)
            self.assertIsNone(server.data_grants.resolve(env['RUBIK_CHAT_KEY']))
            r.id='second'
            self.assertEqual(role.paths(r)[1],Path(env['RUBIK_HOME']))
            self.assertNotEqual(role.paths(r)[0], env['UMEKO_DATA_SESSION_ID'])
            self.assertEqual(env['RUBIK_SHARED_MODE'], '1')
            with patch('app.data_qa.EXPORT_LIMIT',1):
                fallback=role.descriptor(r)['env']
                self.assertEqual(fallback['UMEKO_STAGE_EXPORT'],'1')
                self.assertEqual(fallback['RUBIK_HB_HOME'],env['RUBIK_HB_HOME'])

    def test_queued_import_keeps_files(self):
        manager=NS(busy=True,_download_queue={},_import_files={},downloadsChanged=Mock())
        manager.perform=lambda *args:LocalCapabilities.perform(manager,*args)
        LocalCapabilities.importDataFiles(manager,['file:///D:/second.zip','file:///D:/first.zip'])
        self.assertEqual(manager._download_queue,{'data-qa':'import'})
        self.assertTrue(manager._import_files['data-qa'][0].endswith('second.zip'))

    def test_order_and_retained_exclusions(self):
        from app.cowork_catalog import BUILTINS
        from copy import deepcopy
        defaults = {r['id']:deepcopy(r) for r in BUILTINS}
        defaults['data']['tools'].remove('bash')
        with patch.object(data_qa,'SUPPORTED',False):
            self.assertEqual(list(data_qa.configure(defaults)),[r['id'] for r in BUILTINS])
        with patch.object(data_qa,'SUPPORTED',True):
            items=data_qa.configure(defaults)
            self.assertEqual(next(iter(items)),'data')
            self.assertNotIn('bash',items['data']['tools'])
            self.assertIn('office-artifacts',items['data']['skills'])
            self.assertTrue({'read','write','powershell'} <= set(items['data']['tools']))

    def test_route_and_cancel_belong_to_one_job(self):
        from threading import Event
        route=Mock(return_value={'ok': True})
        network=NS(route=route,scope='test',coding_scope='coding')
        def start(key, action, **kwargs):
            return action('root',Mock())
        manager=NS(_pending=None,_rows={},_start=start,prepare=Mock(),b=NS(cowork=NS(webNetwork=network),store=NS(data={'desktop':{'coworkEnabled':True}})),
                   _download_active='data-qa',_cancel_transfer=Event())
        LocalCapabilities.enqueue(manager,'download','data-qa')
        manager.prepare.call_args.kwargs['route']('https://github.com/example/release')
        route.assert_called_once_with({'scope':'test','url':'https://github.com/example/release'})
        manager.b.store.data['desktop']['coworkEnabled']=False
        LocalCapabilities.enqueue(manager,'download','data-qa')
        manager.prepare.call_args.kwargs['route']('https://github.com/example/release')
        self.assertEqual(route.call_args.args[0]['scope'],'coding')
        LocalCapabilities.cancelDataDownload(manager)
        self.assertTrue(manager._cancel_transfer.is_set())

    def test_switch_rotates_without_moving_data(self):
        grants=gateway_module.ConversationGrants()
        key=grants.issue('first','a','same')
        replacement=grants.issue('first','b','same')
        self.assertIsNone(grants.resolve(key))
        self.assertEqual(grants.resolve(replacement),('first','b','same'))

    def test_asset_page_hides_unsupported_pair(self):
        rows=[dict(id=asset, capability='data-qa',kind='engines', state='missing') for asset in data_qa.ASSETS]
        obj=NS(rows=rows,_deployment=NS(is_voice=lambda r:False))
        self.assertEqual(len(LocalCapabilities.displayAssets.fget(obj)),2)
        rows[0]['state']='unsupported'
        self.assertFalse(LocalCapabilities.displayAssets.fget(obj))

    def test_managed_native_preflight(self):
        from app.local_capabilities import request_assets
        binary = Path(os.environ.get('QA_ASSET_TEST_BIN', ROOT/'build/local-capabilities/umeko-local-capabilities.exe'))
        if not binary.is_file():
            self.skipTest('Requires built Windows asset helper')
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            def check(file):
                return request_assets(ROOT,root,'table-check',binary=binary,path=str(root/'home'),paths=[str(file)])
            if sys.platform == 'win32':
                planned=request_assets(ROOT,root,'data-qa-paths',binary=binary)
                self.assertEqual(Path(planned['engine']).name,'rubik.exe')
                self.assertEqual(Path(planned['weights']).name,'bge-base-zh-v1.5')
                self.assertFalse(Path(planned['engine']).exists())
            required=request_assets(ROOT,root,'data-qa-space',binary=binary)['required']
            self.assertEqual(required, (203141542*33+9)//10)
            csv=root/'input.csv'
            csv.write_bytes(b'region,amount\nA,9\n')
            self.assertTrue(check(csv)['ok'])
            sheet=root/'book.xlsx'
            for bad in [root/'absent.xlsx', sheet]:
                if bad == sheet:
                    bad.write_bytes(b'not a workbook')
                with self.assertRaises(ValueError) as exc:
                    check(bad)
                self.assertEqual(str(exc.exception),'这个文件读取不了，可能已损坏。请在 Excel 里打开并另存一份后再试。')
            for xml, valid in [(b'<sheetData/>',False),(b'<sheetData><row><c><v>1</v></c></row></sheetData>',True)]:
                with zipfile.ZipFile(sheet,'w') as book:
                    book.writestr('xl/workbook.xml','<workbook/>')
                    book.writestr('XL/Worksheets/Regional.XML',xml)
                if valid:
                    self.assertTrue(check(sheet)['ok'])
                else:
                    with self.assertRaisesRegex(ValueError,"这个文件里没有数据，请换一个有内容的文件。"):
                        check(sheet)

    def test_progress_wait_uses_silence_not_operation_duration(self):
        from app.local_capabilities import _read_download
        class FakeProcess:
            def __init__(self):
                from io import StringIO
                self.stdout=StringIO('{"progress":{"bytes":1}}\n{"ok":true}\n')
                self.stdin=StringIO()
                self.returncode=0
                self.waits=[]
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def wait(self,timeout=None):
                self.waits.append(timeout)
                return 0
            def poll(self):return None if not self.waits else 0
        fake=FakeProcess()
        progress=[]
        with patch('app.local_capabilities.subprocess.Popen',return_value=fake),patch('app.local_capabilities.assign_subprocess'):
            result,_=_read_download('fixture',{},120,progress.append)
        self.assertEqual(progress,[{'bytes':1}])
        self.assertTrue(result['ok'])
        self.assertNotIn(120,fake.waits)

    def test_no_untranslated_markers_in_tree(self):
        marker = 'TODO' + '-TEXT'
        check = subprocess.run(['git','grep','-l','-F',marker,'--','.'],cwd=ROOT,
                               capture_output=True, text=True, encoding='utf8')
        self.assertEqual(check.returncode, 1, check.stdout or check.stderr)

        slots = [r'data\.(queued|busy|path_too_long|confirm\.(title|detail|button))', r'docs\.data-qa(\.(link|consent))?']
        for pattern, path in [(r'(^|[^[:alnum:]_])(' + '|'.join(slots) + r')([^[:alnum:]_]|$)', '.'),
                              (r'\.en"', 'app/qml/english.js')]:
            scan = subprocess.run(['git','grep','-n','-E',pattern,'--',path],cwd=ROOT,
                                  capture_output=True,text=True,encoding='utf8')
            self.assertEqual(scan.returncode, 1, scan.stdout or scan.stderr)


class ReviewRegressions(unittest.TestCase):
    def test_upgrade_saved_category(self):
        from app import data_qa
        from app.cowork import Cowork
        from app.cowork_catalog import BUILTINS
        from copy import deepcopy
        with tempfile.TemporaryDirectory() as td, patch.object(data_qa,'SUPPORTED',True):
            cow=Cowork.__new__(Cowork)
            cow.registry=Path(td)/'roles.json'
            cow.b=NS(_sessions=[])
            cow._error=''
            cow._skills=[]
            cow._bundled_skill_ids=set()
            cow.profiles={}
            initial={r['id']:deepcopy(r) for r in BUILTINS}
            old=deepcopy(initial['data'])
            old.update(name=old['name'][0],description=old['description'][0],prompt='custom prompt',
                       tools=['read','write'],skills=['office-artifacts'])
            cow.registry.write_text(json.dumps({'types':[old],'instances':[],'publicCapabilities':True}),encoding='utf8')
            cow.defaults=data_qa.configure(initial)
            cow.categories=dict(cow.defaults)
            cow._load()
            self.assertEqual(cow._error,'')
            data=cow.categories['data']
            self.assertEqual(data['name'],('问数','Data Q&A'))
            self.assertEqual(data['tools'],['read','write'])
            self.assertEqual(data['prompt'],'custom prompt')
            self.assertIn('office-artifacts',data['skills'])

    def test_pending_promotion_and_finished_resend(self):
        from app.controller_runtime import PiControllerMixin
        from app.pi_sessions import SessionState
        from app import data_qa
        r=SessionState()
        r.id='pending-'+r.key
        r.cowork='profile'
        r.draft='question'
        r.attachments=[{'path':'x.csv'}]
        key='1'*32
        store=NS(data={'sessionMeta':{r.id:{'dataQaId':key}}},save=Mock())
        backend=NS(store=store,_sessions=[],_closing=False,_view=r,send=Mock(),_index_record=Mock())
        PiControllerMixin._record_info(backend,r,{'id':'durable'})
        store.save.assert_called_once()
        self.assertEqual(store.data['sessionMeta']['durable']['dataQaId'],key)
        backend.localCapabilities=Mock()
        backend.localCapabilities.paths.return_value={'entry':'installed'}
        with patch.object(data_qa,'SUPPORTED',True), patch.object(data_qa.QTimer,'singleShot',side_effect=lambda delay,fn:fn()):
            qa=data_qa.DataQA(NS(b=backend,profiles={'profile':{'typeId':'data'}}))
            qa.waiting[r.key]=(r,'question',('x.csv',))
            qa.finished('prepare',{'ok':True,'value':{}})
            qa.finished('prepare',{'ok':True,'value':{}})
            backend.send.assert_called_once_with('question')

    def test_active_data_removal_hint_before_generic_task_hint(self):
        pool = NS(records={})
        host = NS(_pool=pool, _models_busy=lambda: True)
        manager = NS(b=host, _managed_accounts=lambda: {})
        pool.protected = lambda r: r.busy
        activity = lambda: LocalCapabilities.activity.fget(manager)
        unrelated = NS(busy=True, process=object())
        pool.records["other"] = unrelated
        self.assertFalse(activity()["dataQaBusy"])
        session = NS(busy=True, data_requested=True, process=object(), data_lease=None)
        pool.records["qa"] = session
        self.assertTrue(activity()["dataQaBusy"])
        session.busy = False
        self.assertFalse(activity()["dataQaBusy"])
        qml = (ROOT / "app/qml/LocalCapabilitiesDialog.qml").read_text(encoding="utf-8")
        self.assertLess(qml.index('packageId === "data-qa" && activity.dataQaBusy'),
                        qml.index("if (activity.modelsBusy)"))
        self.assertIn('I18n.t("问数正在运行，请先停止相关对话再删除。")', qml)

    def test_removal_retirement(self):
        from app.data_qa import retire_idle
        live=NS(busy=False,data_requested=True,data_lease=None,process=object())
        busy=NS(busy=True,data_lease=object(),process=None)
        pool=NS(records={'live':live,'busy':busy},retire=Mock())
        with self.assertRaisesRegex(ValueError,'问数正在运行'):
            retire_idle(pool)
        pool.retire.assert_not_called()
        busy.busy=False
        retire_idle(pool)
        self.assertEqual(pool.retire.call_count,2)
        self.assertFalse(live.data_requested)

    def test_overview_without_session(self):
        from app import data_qa
        with tempfile.TemporaryDirectory() as td, patch.object(data_qa,'SUPPORTED',True):
            b=NS(store=NS(data={'agent':{},'selectedProvider':'a','selectedModel':'x','sessionMeta':{}}),
                 modelGroupSelected=False,localCapabilities=Mock(),gateway=Mock())
            cow=NS(active=True,activeRole='',_launch_type='data',root=Path(td),b=b,profiles={})
            b.localCapabilities.paths.return_value={'engine':'rubik.exe','weights':'weights'}
            data_qa.DataQA(cow).dropped(NS(key='one',cowork='',attachments=[{'path':'x.csv'}]))
            self.assertFalse(b.store.data['sessionMeta'])
            self.assertEqual(b.localCapabilities._request.call_args.kwargs['path'],str(Path(td)/'data-private'))

class TicketRegressions(unittest.TestCase):
    def test_live_request_renews_and_stop_does_not_revoke(self):
        grants=gateway_module.ConversationGrants()
        with patch('app.gateway.time.monotonic',return_value=0) as clock:
            token=grants.issue('a','provider','model')
            clock.return_value=890
            active=threading.Event()
            grants.attach('a',token,active)
            clock.return_value=910
            self.assertTrue(grants.resolve(token))
            grants.cancel('a')
            self.assertTrue(active.is_set())
            self.assertTrue(grants.renew('a',token))
            grants.detach('a',active)
            clock.return_value=1811
            self.assertFalse(grants.renew('a',token))
            self.assertIsNone(grants.resolve(token))

    def test_reselection_replaces_queued_import(self):
        m=NS(busy=True,_download_queue={},_import_files={},downloadsChanged=Mock())
        m.perform=lambda *args:LocalCapabilities.perform(m,*args)
        for f in ['mistake','correct']:
            LocalCapabilities.importDataFiles(m,['file:///D:/'+f])
        self.assertEqual(len(m._import_files['data-qa']),1)
        self.assertTrue(m._import_files['data-qa'][0].endswith('correct'))

    def test_stale_with_background_work_keeps_draft(self):
        from app.data_qa import DataQA
        b=NS(store=NS(data={'agent':{}}),gateway=Mock(),localCapabilities=Mock(),toast=Mock())
        b.localCapabilities.paths.return_value={'engine':'rubik.exe','weights':'weights'}
        qa=DataQA(NS(b=b,root=Path.cwd()))
        qa.paths=Mock(return_value=('x',Path('x'),Path('out')))
        rec=NS(key='a',busy=False,stale=True,process=object(),background_jobs_active=True)
        self.assertFalse(qa.guard(rec,[],'a','model','draft'))
        b.toast.emit.assert_called_once()

    def test_blocked_message_is_sent_once(self):
        from app.data_qa import DataQA
        rec=NS(key='one',busy=False,process=object(),stale=True,background_jobs_active=True,
               subagents_active=False,draft='question',attachments=[])
        backend=NS(_view=rec,_closing=False,store=NS(data={'agent':{}}),gateway=Mock(),
                   localCapabilities=Mock(),toast=Mock(),send=Mock())
        backend.localCapabilities.paths.return_value={'engine':'rubik.exe','weights':'weights'}
        qa=DataQA(NS(b=backend,root=Path.cwd()))
        qa.active=lambda r: True
        qa.paths=lambda r: ('id',Path('home'),Path('exports'))
        with patch('app.data_qa.QTimer.singleShot',side_effect=lambda _,fn:fn()):
            self.assertFalse(qa.guard(rec,[],'provider','model',rec.draft))
            qa.resume_blocked(rec)
            backend.send.assert_not_called()
            rec.background_jobs_active=False
            qa.resume_blocked(rec)
            qa.resume_blocked(rec)
            backend.send.assert_called_once_with('question')

    def test_running_input_uses_active_pair(self):
        from app.controller_runtime import PiControllerMixin
        for steer in (True,False):
            rec=NS(attachments=[],phase='running',busy=True,workspace='here',model='current',
                   provider='first',data_generation='gen',task_attempt=None,reasoning_effort=None)
            qa=Mock()
            qa.guard.return_value=False
            b=NS(_view=rec,_cowork=NS(active=False,data_qa=qa,image_paths_only=lambda r:False),
                 desktopPlugins=NS(),_kernel_busy=False,_repair_model_group_selection=Mock(),
                 store=NS(data=dict(selectedModel='next',selectedProvider='second')))
            PiControllerMixin._send(b,'input',steering=steer)
            qa.guard.assert_called_once_with(rec,[],'first','current','input')
            qa.before_turn.assert_not_called()

    def test_stop_preserves_learning_gateway(self):
        from app.controller_runtime import PiControllerMixin
        server=Mock()
        rec=NS(key='one',phase='running',cancelled=False,data_lease=(server,'key','token'),
               approval={},messages=[],body_dirty=False)
        b=Mock()
        b._view=rec
        with patch('app.controller_runtime._clear_network_activity',return_value=None), patch('app.controller_runtime.QTimer.singleShot'):
            PiControllerMixin._stop(b,rec)
        b._pool.write.assert_called_once_with(rec,{'type':'abort'})
        server.data_grants.cancel.assert_not_called()

    def test_learning_survives_stop_and_idle_eviction(self):
        from app.pi_sessions import PiSessionPool
        from app import data_qa
        server=Mock()
        rec=NS(key='one',busy=False,subagents_active=False,background_jobs_active=False,
               side_running=False,async_compaction_running=False,approval={},cancelled=True,
               data_lease=(server,'one','token'),process=object())
        for name in ('a.xlsx','b.xlsx'):
            data_qa.learning_status(rec,dict(file=name,state='received'))
        for state in ('reading','learning','rebuilding','resuming'):
            data_qa.learning_status(rec,dict(file='a.xlsx',state=state))
            self.assertTrue(PiSessionPool.protected(rec))
        qa=data_qa.DataQA(NS(b=NS(localCapabilities=Mock(),_pool=NS(records={'one':rec}))))
        qa.renew_running()
        server.data_grants.renew.assert_called_once_with('one','token')
        data_qa.learning_status(rec,dict(file='a.xlsx',state='ready'))
        self.assertTrue(data_qa.data_busy([rec]))
        data_qa.learning_status(rec,dict(file='b.xlsx',state='failed'))
        self.assertFalse(PiSessionPool.protected(rec))

    def test_short_home_collision_and_legacy_id(self):
        from app.data_qa import DataQA
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            meta={'other':{'dataQaId':'0'*12},'old':{'dataQaId':'a'*32}}
            store=NS(data={'sessionMeta':meta},save=Mock(),default_workspace=root/'work')
            b=NS(store=store,localCapabilities=Mock(),_pool=NS(records={}))
            qa=DataQA(NS(b=b,root=root/'cowork'))
            (root/'cowork'/'data-private'/('1'*12)).mkdir(parents=True)
            with patch('app.data_qa.uuid4',side_effect=[NS(hex=n*32) for n in '012']):
                rec=NS(id='new',workspace='')
                key,home,exports=qa.paths(rec)
                self.assertEqual(key,'2'*12)
                self.assertEqual((home.name,exports.name),('shared',key))
                self.assertEqual(qa.paths(rec)[0],key)
                self.assertEqual(qa.paths(NS(id='old',workspace=''))[0],'a'*32)
                store.save.assert_called_once()

    def test_windows_path_budget_is_utf16_and_resolved(self):
        from app.data_qa import path_fits, HOME_LIMIT, ENGINE_LIMIT, WEIGHTS_LIMIT, EXPORT_LIMIT
        self.assertEqual((HOME_LIMIT,ENGINE_LIMIT,WEIGHTS_LIMIT,EXPORT_LIMIT),(104,157,244,200))
        root=Path(tempfile.gettempdir()).anchor
        for limit in (HOME_LIMIT,ENGINE_LIMIT,WEIGHTS_LIMIT,EXPORT_LIMIT):
            exact=Path(root)/('a'*(limit-len(root)-2)+'😀')
            self.assertTrue(path_fits(exact,limit))
            self.assertFalse(path_fits(Path(str(exact)+'中'),limit))

    def test_too_long_prevents_first_download(self):
        from app.data_qa import DataQA
        with tempfile.TemporaryDirectory() as td:
            store=NS(data={'sessionMeta':{},'agent':{}},default_workspace=Path(td)/'work',save=Mock())
            manager=Mock()
            manager.paths.return_value={}
            manager._request.return_value={'engine':'rubik.exe','weights':'weights'}
            b=NS(store=store,localCapabilities=manager,toast=Mock(),gateway=Mock(),_pool=NS(records={}))
            qa=DataQA(NS(b=b,root=Path(td)/('q'*104)))
            r=NS(id='one',key='x',workspace='',draft='ask')
            self.assertFalse(qa.guard(r,[],'p','m',r.draft))
            self.assertEqual(r.data_refusal,'path_too_long')
            manager.perform.assert_not_called()
            self.assertEqual(r.draft,'ask')
            qa.cowork.root=Path(td)
            for key in ('engine','weights'):
                manager._request.return_value={'engine':'rubik.exe','weights':'weights',key:str(Path(td)/('d'*245)/'part')}
                self.assertFalse(qa.guard(r,[],'p','m',r.draft))
                self.assertEqual(r.data_refusal,'path_too_long')
                manager.perform.assert_not_called()

    def test_shared_home_excluded_from_conversation_lifecycle(self):
        from app.data_qa import DataQA, retire_idle, release
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            hb=root/'data-private'/'hb'
            hb.mkdir(parents=True)
            marker=hb/'system.db'
            marker.write_bytes(b'fixture')
            meta={'one':{'dataQaId':'hb'}}
            r=NS(id='one',key='a',workspace='',busy=False,data_requested=True,process=object())
            pool=NS(records={'a':r},retire=release)
            store=NS(data={'sessionMeta':meta},save=Mock(),default_workspace=root/'work')
            qa=DataQA(NS(root=root,b=NS(localCapabilities=Mock(),store=store,_pool=pool)))
            self.assertNotEqual(qa.paths(r)[1],hb)
            with patch('app.data_qa.HB_HOME_LIMIT',1):
                self.assertEqual(qa.path_problem(r),'path_too_long')
            retire_idle(pool)
            self.assertEqual(marker.read_bytes(),b'fixture')

    def test_readonly_cleanup_preserves_shared_home_and_survivors(self):
        from app import data_qa
        import stat
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'data-private'
            keys=['a'*12,'b'*32,'hb','c'*12]
            for key in keys:
                (root/key/'nested').mkdir(parents=True)
                (root/key/'nested'/'module').write_text('fixture')
            folder=root/keys[0]/'nested'
            (folder/'module').chmod(stat.S_IREAD)
            folder.chmod(stat.S_IREAD|stat.S_IEXEC)
            try:
                data_qa.remove_deleted_homes(root,dict(enumerate(keys)),{0,1,2})
                self.assertEqual(sorted(p.name for p in root.iterdir()),sorted(keys[2:]))
            finally:
                if folder.exists():
                    folder.chmod(stat.S_IRWXU)
                    (folder/'module').chmod(stat.S_IWRITE)



class ActivationRegressions(unittest.TestCase):
    def make_session(self, folder):
        from app.data_qa import DataQA
        root=Path(folder)
        work=root/'work'
        work.mkdir()
        rec=NS(id='main', key='key', cowork='', model='same', provider='one', process=object(),
               workspace=str(work), busy=True, phase='running', cancelled=False, stale=False)
        store=NS(data={'sessionMeta':{},'agent':{}},save=Mock())
        server=NS(port=1,data_grants=gateway_module.ConversationGrants())
        b=NS(store=store, gateway=Mock(), localCapabilities=Mock(), private_server=server,root=root,
             _pool=NS(records={'key':rec}), toast=Mock(), _write_pi=Mock())
        qa=DataQA(NS(root=root/'cowork',b=b,profiles={}))
        qa.manager.paths.side_effect=lambda name:{'engine':'engine','weights':'weights'}
        return qa,rec

    def test_unsupported_enable(self):
        with tempfile.TemporaryDirectory() as td, patch('app.data_qa.SUPPORTED',False):
            qa,r=self.make_session(td)
            self.assertEqual(qa.enable(r,'id'),{'reason':'unsupported_platform'})
            self.assertFalse(qa.b.store.data['sessionMeta'])

    def test_activation_scope_reset_and_reopen(self):
        with tempfile.TemporaryDirectory() as td, patch('app.data_qa.SUPPORTED',True):
            qa,r=self.make_session(td)
            self.assertIsNone(qa.descriptor(r))
            qa.b.store.data['agent']['safeMode']=True
            self.assertEqual(qa.enable(r,'id')['reason'],'safe_mode')
            qa.b.store.data['agent']['safeMode']=False
            first=qa.enable(r,'a')['descriptor']['env']
            self.assertTrue(qa.reset(r))
            self.assertIsNone(qa.b.private_server.data_grants.resolve(first['RUBIK_CHAT_KEY']))
            self.assertIsNone(qa.descriptor(r))
            self.assertIsNotNone(r.process)
            qa.b._write_pi.assert_called_once()
            second=qa.enable(r,'b')['descriptor']['env']
            self.assertEqual(first['RUBIK_HOME'],second['RUBIK_HOME'])
            self.assertNotEqual(first['RUBIK_CHAT_KEY'],second['RUBIK_CHAT_KEY'])

    def test_missing_never_auto_downloads(self):
        with tempfile.TemporaryDirectory() as td, patch('app.data_qa.SUPPORTED',True):
            qa,r=self.make_session(td)
            qa.manager.paths.side_effect=None
            qa.manager.paths.return_value={}
            qa.manager._request.return_value={'engine':'rubik.exe','weights':'weights'}
            self.assertEqual(qa.enable(r,'a')['reason'],'missing_components')
            qa.manager.perform.assert_not_called()
            self.assertFalse(qa.b.store.data['sessionMeta'])

    def test_one_click_one_operation(self):
        from app.umeko_control import UmekoControl
        with tempfile.TemporaryDirectory() as td, patch('app.data_qa.SUPPORTED',True):
            qa,r=self.make_session(td)
            control=NS(b=qa.b, _dispatch=Mock(return_value={'ok':True}))
            req={'operation':'localCapabilities.download','arguments':{'id':'data-qa-engine'}}
            for call in (req,{'operation':'batch','arguments':{'operations':[req]}}):
                self.assertFalse(UmekoControl.execute(control,call,r)['ok'])
                r.data_download_grant='click'
                self.assertTrue(UmekoControl.execute(control,call,r)['ok'])
                self.assertFalse(UmekoControl.execute(control,call,r)['ok'])
            self.assertEqual(control._dispatch.call_count,2)

    def test_group_switch_restarts_dynamic_in_both_directions(self):
        from app.controller import Controller
        from app.model_groups import GROUP_PROVIDER
        for source,target in [(('one','alias'),(GROUP_PROVIDER,GROUP_MODEL)),
                              ((GROUP_PROVIDER,GROUP_MODEL),('one','alias'))]:
            r=NS(model=source[1],provider=source[0],busy=False,subagents_active=False,
                 data_generation='active',process=object(),id='chat',stale=False)
            b=Mock(_view=r,modelGroupSelected=source[0]==GROUP_PROVIDER,modelGroupReady=True)
            Controller.selectModel(b,*target)
            self.assertTrue(r.stale)
            b._cowork.data_qa.reset.assert_called_once_with(r)

    def test_progress_tracks_only_the_requesting_view(self):
        from app.cowork import Cowork
        a,b=NS(key='a',cowork=''),NS(key='b',cowork='')
        job={'assetSelector':'data-qa','assetCaller':'a','status':'queued'}
        host=NS(_view=a,_umeko_control=NS(jobs={'asset':job}))
        cow=NS(b=host,active=False,activeRole='',_empty_view=None,changed=Mock())
        for old,new,expected in [(a,b,''),(b,a,'queued')]:
            host._view=new
            Cowork.view_changed(cow,old)
            cow.changed.emit.assert_called_once()
            cow.changed.emit.reset_mock()
            self.assertEqual(Cowork.dataDownloadState.fget(cow),expected)

    def test_guard_failure_is_structured_only(self):
        with tempfile.TemporaryDirectory() as td, patch('app.data_qa.SUPPORTED',True):
            qa,r=self.make_session(td)
            qa.manager._request.side_effect=ValueError('invalid')
            self.assertEqual(qa.enable(r,'one'),{'reason':'disabled'})
            qa.b.toast.emit.assert_not_called()

    def test_unrelated_refusal_and_new_request_discard_download_grant(self):
        from app.controller import Controller
        from app.controller_runtime import PiControllerMixin
        r=NS(messages=[],approval={'id':'b','method':'confirm'},data_download_grant='a')
        b=Mock(_view=r,_closing=False,_desktop_plugins=None)
        Controller.respondApproval(b,False)
        self.assertIsNone(r.data_download_grant)
        r.data_download_grant='a'
        PiControllerMixin._handle_pi_event(b,r,dict(type='ui_request',id='b',dataQaDownload=True,subagent=True))
        self.assertIsNone(r.data_download_grant)
        self.assertEqual(r.approval,{})

    def test_long_shared_home_refused_before_download_or_descriptor(self):
        with tempfile.TemporaryDirectory() as td, patch('app.data_qa.SUPPORTED',True):
            qa,r=self.make_session(td)
            old='c'*32
            qa.b.store.data['sessionMeta'][r.id]={'dataQaId':old}
            qa.cowork.root=Path(td)/('x'*(90-len(str(Path(td)))-1))
            for installed in (False,True):
                qa.manager.paths.side_effect=None
                qa.manager.paths.return_value={'engine':'rubik.exe','weights':'weights'} if installed else {}
                self.assertEqual(qa.enable(r,'gen'),{'reason':'path_too_long'})
                self.assertEqual(qa.b.store.data['sessionMeta'][r.id]['dataQaId'],old)
                qa.manager.perform.assert_not_called()
