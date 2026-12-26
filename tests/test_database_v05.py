"""Offline run transport, controller, revision and knowledge contracts."""
import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock

from app.controller_runtime import PiControllerMixin
from app.database import DatabaseManager, DatabaseRequestError, diagnosis_text
from app.database_backend import DatabaseRunStream, csv_preview
from tests import test_database, test_database_knowledge


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        fixture = test_database.DatabaseManagerTests()
        self.addCleanup(fixture.doCleanups)
        self.host = fixture.make_backend(self.root)
        self.db = DatabaseManager(self.host)
        self.addCleanup(self.db.close)
        self.record = self.host._view
        self.record.data_qa_id = 'a' * 16
        self.db._disk = dict(bridge_version='0.5.0', capabilities=[
            'run_events_v1', 'run_snapshot_v1', 'frame_preview_v1', 'clarification_choice_v1',
            'answer_updates_v1', 'sqlite_snapshot_v1', 'knowledge_synonyms_v1',
            'knowledge_examples_v1', 'diagnosis_summary_v1'])

    def test_capability_intersection(self):
        names = ('RunEvents', 'FramePreview', 'ClarificationChoice', 'AnswerUpdates', 'SqliteSnapshot',
                 'Synonyms', 'Examples', 'DiagnosisSummary')
        self.assertTrue(all(getattr(self.db, 'supports' + name) for name in names))
        self.db.daemon.live = Mock(return_value=True)
        self.db.daemon.health_info = dict(bridge_version='0.4.0', capabilities=['documents_v1'])
        self.assertFalse(any(getattr(self.db, 'supports' + name) for name in names))

    def test_read_only_backend(self):
        backend = Mock(local=False, extra_scopes=[dict(scope='shared', scope_id='abc', title='Shared')])
        backend.scope_writable.return_value = False
        backend.capabilities.return_value = []
        db = DatabaseManager(self.host, backend)
        self.addCleanup(db.close)
        db._submit = lambda work, done: done(work(), None)
        backend.list_sources.return_value = [dict(source_id='logical')]
        self.assertEqual(db.sourcesFor('shared', 'abc')[0]['source_id'], 'logical')
        with self.assertRaises(ValueError):
            db._scope_key('shared', 'abc', True)
        db.saveSynonym('shared', 'abc', dict(synonym='alias', canonical='column'))
        backend.save_knowledge.assert_not_called()

    def test_stale_answers_cannot_restore_previous_export_or_badge(self):
        old = dict(run_id='r', revision=1, answer='one', main_frame_id='a', csv_path='old.csv',
                   number_check=dict(status='verified'), followups=['old'], chart={'kind': 'bar'})
        latest = dict(run_id='r', revision=2, answer='two', main_frame_id='b', number_check=None,
                      sql_frames=[dict(frame_id='b')], citations=[], warnings=[], export={'status': 'not_requested'})
        row, = self.db._reconcile([old], [latest, old, dict(run_id='r', csv_path='old.csv', status='ok')])
        self.assertEqual(row['answer'], 'two')
        for key in ('csv_path', 'number_check', 'chart', 'followups'):
            self.assertFalse(row.get(key))

    def test_csv_is_bounded_and_preserves_digits(self):
        file = self.root / 'preview.csv'
        file.write_text('id,amount\n' + '999999999999999999,10.50\n' * 105, encoding='utf-8-sig')
        result = csv_preview(dict(csv_path=str(file), row_count=105), 50)
        self.assertTrue(result['truncated'])
        self.assertEqual(len(result['rows']), 50)
        self.assertEqual(result['rows'][0], ['999999999999999999', '10.50'])

    def test_clarification_title_and_custom_text(self):
        controller = PiControllerMixin()
        sent = []
        def send(text):
            sent.append(controller._database_send_fields(self.record, text, [])[0]['databaseClarification'])
            return True
        self.host.send = send
        for status in ('suspended', 'clarify'):
            self.db.handle_event(self.record, dict(type='database_trace', phase='end', id='call',
                result=dict(run_id='r', status=status, clarification=dict(question='Which?', allow_custom=True,
                            options=[dict(title='Order date')], evidence_preview={'rows': [['sample']]}))))
            self.assertEqual(self.db.pendingClarification['evidence_preview']['rows'], [['sample']])
            self.assertFalse(self.db.submitClarification('r', 'A', ''))
            if status == 'suspended':
                self.assertTrue(self.db.submitClarification('r', 'Order date', ''))
            else:
                self.assertTrue(self.db.submitClarification('r', '', 'custom'))
            self.assertFalse(self.db.pendingClarification)
        self.assertEqual(sent, [dict(runId='r', choice='Order date', text=''), dict(runId='r', choice='', text='custom')])

    def test_progress_replaces_snapshot_before_and_after_tool_completion(self):
        with unittest.mock.patch.object(DatabaseRunStream, 'start'):
            self.db.handle_event(self.record, dict(type='database_trace', phase='start', id='call',
                                                   args=dict(question='Total?')))
            self.assertTrue(self.db.activeAsk['running'])
            self.db.handle_event(self.record, dict(type='database_progress', request_id='request',
                                                   run_id='r', stage='executing_sql'))
            self.assertEqual(self.db.activeAsk['stage'], 'executing_sql')
            stream = self.db._streams[self.record.key]
            first = dict(run_id='r', revision=1, status='done', auxiliary_pending=True, answer='initial',
                         main_frame_id='a', export=dict(status='ready', csv_path='old.csv'))
            self.db._run_event(self.record, stream, dict(type='answer.ready', payload=first))
            self.db.handle_event(self.record, dict(type='database_trace', phase='end', id='call', result=first))
            self.assertTrue(self.db.activeAsk['running'])
            self.db._run_event(self.record, stream, dict(type='answer.updated', payload=dict(
                run_id='r', revision=2, status='done', auxiliary_pending=False, answer='updated',
                main_frame_id='b', export=dict(status='not_requested', csv_path=None))))
            row, = self.db.traceRows('')
            self.assertEqual(row['answer'], 'updated')
            self.assertFalse(row.get('csv_path'))
            self.assertFalse(self.db.activeAsk)
            self.assertTrue(stream.stopped.is_set())

    def test_resume_skips_previous_clarification_event(self):
        with unittest.mock.patch.object(DatabaseRunStream, 'start'):
            for call in ('first', 'resumed'):
                self.db.handle_event(self.record, dict(type='database_trace', phase='start', id=call,
                                                       args=dict(question='Total?', run_id='r' if call == 'resumed' else '')))
                self.db._progress(self.record, dict(run_id='r' if call == 'first' else 'child'))
                stream = self.db._streams[self.record.key]
                if call == 'first':
                    self.db._run_event(self.record, stream, dict(type='clarification.required', seq=9,
                        payload=dict(clarification=dict(question='Which?'))))
                else:
                    self.assertEqual(stream.rid, 'child')
                    self.assertEqual(stream.after, 0)

    def test_live_knowledge_paths_and_explicit_review(self):
        example = dict(question='How many?', sql='select count(*) from sales', referenced_tables=['sales'])
        with self.assertRaises(ValueError):
            self.db._normalized_example(example)
        body = self.db._normalized_example(dict(example, verified_by_user=True))
        request = self.db.daemon.request = Mock(return_value={})
        backend = self.db.backend
        backend.save_knowledge('global', 'global', 'examples', body)
        request.assert_called_with('POST', '/admin/scopes/global/examples', body)
        update = dict(body, id='item', revision=1)
        backend.save_knowledge('global', 'global', 'examples', update)
        request.assert_called_with('PUT', '/admin/scopes/global/examples/item', update)
        backend.delete_knowledge('session', 's', 'synonyms', 'item')
        request.assert_called_with('DELETE', '/admin/sessions/s/synonyms/item')
        backend.delete_knowledge('session', 's', 'synonyms', 'item', revision=3)
        request.assert_called_with('DELETE', '/admin/sessions/s/synonyms/item?revision=3')

    def test_dormant_preview_diagnosis_cancel_and_export(self):
        with self.assertRaisesRegex(RuntimeError, '数据库服务未运行'):
            self.db.daemon.request('GET', '/health')
        self.db._submit = lambda work, done: done(work(), None)
        csv = self.root / 'result.csv'
        csv.write_text('amount\n42\n', encoding='utf8')
        self.db._merge(self.record, [dict(run_id='r', status='done', main_frame_id='f', csv_path=str(csv))])
        self.db.backend.get_frame = Mock(side_effect=OSError('offline'))
        self.db.backend.diagnosis = Mock()
        self.db.backend.cancel_run = Mock()
        self.db.daemon.ensure = Mock()
        previews = []
        self.db.framePreviewReady.connect(lambda rid, fid, result: previews.append(result))
        self.db.loadFramePreview('r', 'f')
        self.assertEqual(previews[0]['rows'], [['42']])
        self.db.backend.get_frame.assert_not_called()
        self.db._clarification(self.record, dict(status='suspended', run_id='r', clarification={'question': 'q'}))
        self.db.loadDiagnosis('r')
        self.db.cancelClarification('r')
        self.db.backend.cancel_run.assert_not_called()
        self.db.backend.diagnosis.assert_not_called()
        self.assertTrue(self.db.pendingClarification)
        self.db.daemon.ensure.assert_not_called()
        self.db._engine_paths = Mock(return_value=('engine', 'weights'))
        self.db.backend.export_frame = Mock(return_value={})
        self.db.exportFrame('r', 'f')
        self.db.daemon.ensure.assert_called_once_with('engine', 'weights')
        self.db.backend.export_frame.assert_called_once_with(self.db.sessionId, 'r', 'f')
        self.db._online = Mock(return_value=True)
        self.db.loadFramePreview('r', 'f')
        self.assertEqual(previews[-1]['rows'], [['42']])
        self.db.backend.get_frame.assert_called_once()

    def test_resume_discovers_child_with_capped_backoff_and_retires(self):
        self.db._submit = lambda work, done: done(work(), None)
        self.db.backend.active_run = Mock(side_effect=[{}, dict(run_id='parent'), {}, dict(run_id='child')])
        with unittest.mock.patch('app.database.QTimer.singleShot') as timer, \
                unittest.mock.patch.object(DatabaseRunStream, 'start') as start:
            self.db._capture(self.record, dict(phase='start', id='call',
                             args=dict(run_id='parent', request_id='req')))
            start.assert_not_called()
            for delay in (500, 1000, 2000, 2000):
                wait, _, callback = timer.call_args.args
                self.assertEqual(wait, delay)
                callback()
            self.assertEqual(self.db.activeAsk['run_id'], 'child')
            self.assertEqual(self.db._streams[self.record.key].rid, 'child')
            start.assert_called_once()
            self.db._capture(self.record, dict(phase='start', id='next', args={}))
            self.db.end_run(self.record)
            timer.call_args.args[-1]()
            self.assertEqual(self.db.backend.active_run.call_count, 4)

    def test_retire_stops_session_stream_and_discovery(self):
        from app.pi_sessions import PiSessionPool
        with unittest.mock.patch.object(DatabaseRunStream, 'start'):
            self.db._capture(self.record, dict(phase='start', id='ask', args={}))
            self.db._progress(self.record, dict(run_id='run'))
            stream = self.db._streams[self.record.key]
            PiSessionPool().retire(self.record)
            self.assertTrue(stream.stopped.is_set())
            self.assertNotIn(self.record.key, self.db._streams)
            self.assertFalse(self.record.database_ask)

    def test_terminal_without_revision_keeps_answer(self):
        for status in ('failed', 'cancelled'):
            original = dict(run_id='r', revision=2, answer='delivered', main_frame_id='f')
            row, = self.db._reconcile([original], [dict(run_id='r', status=status, error='reason')])
            self.assertEqual(row, dict(original, status=status, error='reason', auxiliary_pending=False))

    def test_cold_bridge_cache_invalidates_on_change(self):
        path = self.db.daemon.home / 'bridge.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{}')
        with unittest.mock.patch.object(self.db, '_read', wraps=self.db._read) as read:
            self.db._cold('session', 's')
            self.db._cold('global', 'global')
            read.assert_called_once()
            stamp = path.stat().st_mtime_ns + 1000000000
            path.write_text(json.dumps(dict(sources=[dict(name='new')])))
            import os
            os.utime(path, ns=(stamp, stamp))
            self.assertEqual(self.db._cold('global', 'global')[0]['name'], 'new')

    def test_diagnosis_and_engine_errors(self):
        payload = dict(status='done', total_seconds=3.5, breakdown=dict(execution=2),
                       sql='SELECT 1', final_result_empty=True, database_connection_failure=True,
                       fallback_succeeded=True)
        for english, phrase in [(False, '备用查询成功'), (True, 'fallback query succeeded')]:
            summary = diagnosis_text(payload, english)
            self.assertIn(phrase, summary)
            self.assertIn('3.5', summary)
            self.assertIn('SELECT 1', summary)
            self.assertNotIn('{', summary)
        for code in ('knowledge_conflict', 'corrupt_sqlite', 'invalid_sqlite', 'empty_sqlite',
                     'sqlite_snapshot_unavailable'):
            self.assertRegex(str(DatabaseRequestError(400, dict(error=code))), '[一-龥]')

    def test_cancel_cleanup(self):
        self.db._online = Mock(return_value=True)
        self.record.database_turn_daemon = self.db.daemon
        self.db._clarification(self.record, dict(status='suspended', run_id='r', clarification={'question': 'q'}))
        self.db.backend.cancel_run = Mock(return_value=dict(run_id='r', status='cancelled'))
        self.db._merge = Mock()
        self.db.daemon.cleanup_documents = Mock()
        self.db.cancelClarification('r')
        self.db.daemon.worker.submit(lambda: None).result(3)
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.processEvents()
        self.db._merge.assert_called_once_with(self.record, [dict(run_id='r', status='cancelled')])
        self.db.backend.cancel_run.assert_called_once_with(self.db.sessionId, 'r')
        self.db.daemon.cleanup_documents.assert_called_once_with(self.db.sessionId)
        self.assertFalse(self.db.pendingClarification)

    def test_saved_questions_survive_restart(self):
        self.db.saveQuestion('global', 'global', dict(question='总计', source_id='s'))
        other = DatabaseManager(self.host)
        self.addCleanup(other.close)
        row, = other.listSavedQuestions('global', 'global')
        self.assertEqual(row['question'], '总计')
        self.assertFalse(other.listSavedQuestions('project', self.db.workspaceScopeId))
        other.deleteSavedQuestion('global', 'global', row['id'])
        self.assertFalse(other.listSavedQuestions('global', 'global'))

    def test_cold_knowledge(self):
        fixture = test_database_knowledge.KnowledgeColdReadTests()
        fixture.home = self.db.daemon.home
        fixture.home.mkdir(parents=True, exist_ok=True)
        fixture._db()
        db = sqlite3.connect(fixture.home / 'knowledge.sqlite3')
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE synonyms(id TEXT, scope TEXT, scope_id TEXT, synonym TEXT, canonical TEXT, enabled INTEGER);
            INSERT INTO synonyms VALUES ('1','global','global','GMV','Sales',1);
            INSERT INTO synonyms VALUES ('2','project','private','A','B',1);
            CREATE TABLE examples(id TEXT, scope TEXT, scope_id TEXT, question TEXT, sql TEXT,
                                  referenced_tables_json TEXT, verified_by_user INTEGER, enabled INTEGER);
            INSERT INTO examples VALUES ('1','global','global','Count','SELECT COUNT(*) FROM t','["t"]',1,1);
        """)
        values = self.db._cold_knowledge('global', 'global')
        self.assertEqual([r['synonym'] for r in values['synonyms']], ['GMV'])
        self.assertEqual(values['examples'][0]['referenced_tables'], ['t'])

    def test_sse_recovery_does_not_block_admin_worker(self):
        requests, events = [], []
        connected, release = threading.Event(), threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                requests.append(self.path)
                self.send_response(200)
                self.end_headers()
                if 'after=0' in self.path:
                    connected.set()
                    release.wait(3)
                    data = dict(seq=1, run_id='r', type='stage.changed', payload={'stage': 'analyzing'})
                elif 'after=2' in self.path:
                    data = dict(seq=3, run_id='r', type='answer.updated',
                                payload=dict(status='done', revision=2, answer='ready'))
                else:
                    self.wfile.write(b'{"run_id":"r","last_seq":2,"revision":1,"status":"running"}')
                    return
                self.wfile.write(b'data: ' + json.dumps(data).encode() + b'\n\n')

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.db.daemon.port = server.server_port
        self.db.daemon.admin = 'fixture'
        stream = DatabaseRunStream(self.db.backend, 's', 'r', events.append)
        stream.start()
        self.assertTrue(connected.wait(3))
        self.assertEqual(self.db.daemon.worker.submit(self.db.backend.get_run, 's', 'r').result(2)['last_seq'], 2)
        release.set()
        stream.join(4)
        self.assertFalse(stream.is_alive())
        self.assertEqual([e['type'] for e in events], ['stage.changed', 'snapshot', 'answer.updated'])
        self.assertEqual(requests[-1], '/admin/sessions/s/runs/r/events?after=2')

    def test_mcp_text_wrapper_preserves_clarification_and_auxiliary_stream(self):
        with unittest.mock.patch.object(DatabaseRunStream, 'start'):
            # 1) Text-only JSON MCP wrapper for clarification preserves card & sanitizes dict preview
            clar_payload = dict(run_id='r-clar', status='clarify', auxiliary_pending=False,
                                answer_preview="{'question': '按哪个日期汇总？', 'options': []}",
                                clarification=dict(question='按哪个日期汇总？', allow_custom=True,
                                                   options=[dict(title='下单日期')]))
            self.db.handle_event(self.record, dict(type='database_trace', phase='start', id='c1',
                                                   args=dict(question='统计销售')))
            self.db.handle_event(self.record, dict(type='database_trace', phase='end', id='c1',
                                                   result=dict(content=[dict(type='text', text=json.dumps(clar_payload))],
                                                               isError=False)))
            self.assertEqual(self.db.pendingClarification.get('run_id'), 'r-clar')
            self.assertEqual(self.db.pendingClarification.get('question'), '按哪个日期汇总？')
            clar_row = next(r for r in self.db.traceRows('') if r.get('run_id') == 'r-clar')
            self.assertEqual(clar_row['answer_preview'], '按哪个日期汇总？')
            # Empty wrapper without payload must NOT wipe an active clarification
            self.db.handle_event(self.record, dict(type='database_trace', phase='end', id='c1b',
                                                   result=dict(content=[], isError=False)))
            self.assertEqual(self.db.pendingClarification.get('run_id'), 'r-clar')

            # 2) Text-only JSON MCP wrapper with auxiliary_pending=True keeps SSE alive until answer.updated
            self.db.handle_event(self.record, dict(type='database_trace', phase='start', id='c2',
                                                   args=dict(question='大区销售')))
            self.db.handle_event(self.record, dict(type='database_progress', request_id='req2',
                                                   run_id='r-aux', stage='executing_sql'))
            stream = self.db._streams[self.record.key]
            ready = dict(run_id='r-aux', revision=1, status='done', auxiliary_pending=True, last_seq=62,
                         answer='West 1000000.00 / East 500000.00', main_frame_id='f1')
            self.db._run_event(self.record, stream, dict(type='answer.ready', seq=62, payload=ready))
            self.db.handle_event(self.record, dict(type='database_trace', phase='end', id='c2',
                                                   result=dict(content=[dict(type='text', text=json.dumps(ready))],
                                                               isError=False)))
            self.assertFalse(stream.stopped.is_set())
            self.assertTrue(self.db.activeAsk.get('running'))
            updated = dict(run_id='r-aux', revision=2, status='done', auxiliary_pending=False, last_seq=65,
                           answer='West 725457.82 / East 678781.24', main_frame_id='f1',
                           number_check=dict(status='corrected', mismatch_count=2),
                           followups=['按季度拆分各区销售额'])
            self.db._run_event(self.record, stream, dict(type='answer.updated', seq=65, payload=updated))
            aux_row = next(r for r in self.db.traceRows('') if r.get('run_id') == 'r-aux')
            self.assertEqual(aux_row['answer'], 'West 725457.82 / East 678781.24')
            self.assertEqual(aux_row['number_check']['mismatch_count'], 2)
            self.assertTrue(stream.stopped.is_set())
            self.assertFalse(self.db.activeAsk)
