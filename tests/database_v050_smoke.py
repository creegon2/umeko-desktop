"""Live v0.5 daemon with a scripted loopback model and isolated data."""
import base64
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4
import json
import os
import secrets
import sqlite3
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.database import DatabaseManager, diagnosis_text
from tests.test_database import DatabaseManagerTests


ROOT = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get("RUBIK_V050_EXE", ROOT.parent / "v050/rubik/rubik.exe"))


class Chat(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        tools = {t['function']['name']: t['function'] for t in req.get('tools', [])}
        if getattr(self.server, 'count', 0) > 7:
            self.send_error(400)
            return
        self.server.count = getattr(self.server, 'count', 0) + 1

        if 'ping' in tools:
            name, args = 'ping', dict(ok=True)
        elif getattr(self.server, 'resume', False):
            if getattr(self.server, 'submitted', False):
                name, args = 'finish', dict(answer_markdown='Total is 3.5')
            else:
                self.server.submitted = True
                if not self.server.streaming.wait(12):
                    self.send_error(400)
                    return
                name, args = 'submit_final_sql', dict(sql='SELECT SUM(amount) AS total FROM orders')
        else:
            name, args = 'ask_user', dict(question='Which date?', why_it_matters='Choose the date.',
                options=[dict(title='Order date', description='Placed'),dict(title='Ship date', description='Sent')])
        tool = dict(index=0, id='call_' + uuid4().hex, type='function',
                    function=dict(name=name, arguments=json.dumps(args)))
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        for delta, reason in [(dict(role='assistant', tool_calls=[tool]), None), ({}, 'tool_calls')]:
            event = dict(id='chatcmpl-test', model='offline', object='chat.completion.chunk',
                         choices=[dict(index=0, delta=delta, finish_reason=reason)])
            self.wfile.write(f'data: {json.dumps(event)}\n\n'.encode())
        self.wfile.write(b'data: [DONE]\n\n')


class LiveV050Smoke:
    def run(self):
        if not ENGINE.is_file():
            print(f"LIVE_V050_SKIPPED: missing {ENGINE}")
            return
        app = QCoreApplication.instance() or QCoreApplication([])

        with tempfile.TemporaryDirectory(prefix="v", dir=ROOT / "build") as folder:
            root = Path(folder)
            fixture = DatabaseManagerTests()
            backend = fixture.make_backend(root)
            backend.localCapabilities.paths.side_effect = lambda _: {
                "engine": str(ENGINE),
                # Use the existing BGE asset for the real source build.
                "weights": os.environ.get("UMEKO_BGE_WEIGHTS")
                or os.environ.get("RUBIK_WEIGHTS") or str(ROOT / "build/weights/bge-base-zh-v1.5"),
            }
            db = DatabaseManager(backend)
            record = backend._view
            key = db._key(record, True)
            exports = root / "exports"
            exports.mkdir()
            token = secrets.token_urlsafe(32)
            try:
                db.daemon.activate(*db._engine_paths(), key, (1, token, exports, []))
                self._knowledge_revision_roundtrip(db, key)
                with ThreadingHTTPServer(('127.0.0.1', 0), Chat) as chat:
                    threading.Thread(target=chat.serve_forever, daemon=True).start()
                    try:
                        result = self._run_source_and_clarification(db, key, root, token, chat)
                    finally:
                        chat.shutdown()
                self._cold_frame_preview(db, record, result)
            finally:
                db.close()
                fixture.doCleanups()
        print("LIVE_V050_OK: 6/6 checks passed")

    @staticmethod
    def _knowledge_revision_roundtrip(db, key):
        base = f"/admin/sessions/{key}"
        synonym = db.daemon.request(
            "POST", base + "/synonyms",
            {"synonym": "GMV", "canonical": "sales", "table_name": "orders", "enabled": True},
        )
        example = db.daemon.request(
            "POST", base + "/examples",
            {"question": "Total?", "sql": "SELECT 1", "referenced_tables": ["orders"],
             "verified_by_user": True},
        )
        updated_synonym = db.backend.save_knowledge('session', key, 'synonyms',
            db._normalized_synonym(dict(synonym, canonical='revenue')))
        updated_example = db.backend.save_knowledge('session', key, 'examples',
            db._normalized_example(dict(example, sql='SELECT COUNT(*) FROM orders', verified_by_user=True)))
        assert updated_synonym["revision"] == synonym["revision"] + 1
        assert updated_example["revision"] == example["revision"] + 1
        print("LIVE_V050: synonym/example PUT revision roundtrip OK")

    @staticmethod
    def _cold_frame_preview(db, record, result):
        rid, fid = result['run_id'], result['main_frame_id']
        export = db.backend.export_frame(db.sessionId, rid, fid)
        db._save_export(record, rid, fid, export.get('export') or export)
        db.daemon.stop()
        assert not db._online()
        received = []
        loop = QEventLoop()
        db.framePreviewReady.connect(lambda rid, fid, payload: (received.append(payload), loop.quit()))
        db.loadFramePreview(rid, fid)
        QTimer.singleShot(5000, loop, loop.quit)
        if not received:
            loop.exec()
        assert received[0]["columns"] == ["total"], received
        assert float(received[0]["rows"][0][0]) == 3.5
        print("LIVE_V050: dormant cold frame preview fell back to CSV OK")

    @staticmethod
    def _run_source_and_clarification(db, key, root, token, chat):
        """Exercise source snapshot, resume SSE and diagnosis with a local model."""
        sqlite_path = root / "orders.sqlite"
        with sqlite3.connect(sqlite_path) as conn:
            conn.execute("CREATE TABLE orders(id INTEGER, amount REAL)")
            conn.execute("INSERT INTO orders VALUES (1, 3.5)")
        conn.close()
        url = f'http://127.0.0.1:{chat.server_port}'
        model_headers = {
            "X-Rubik-URL": base64.b64encode((url + "/v1").encode()).decode(),
            "X-Rubik-KEY": base64.b64encode(b'offline').decode(),
            "X-Rubik-MODEL": base64.b64encode(b'offline').decode(),
        }
        base = f"/admin/sessions/{key}"
        source = db.daemon.request("POST", base + "/sources", {"path": str(sqlite_path)}, timeout=180,
                                    headers={})
        assert source.get("source_id")
        loop = QEventLoop()
        db.sourcesChanged.connect(lambda: loop.quit() if not db._building(
            db._rows.get(('session', key), [])) else None)
        QTimer.singleShot(60000, loop, loop.quit)
        db.refreshSources('session', key)
        loop.exec()
        row = db._rows[('session', key)][0]
        assert row['state'] == 'ready', row
        assert row['tables'][0]['name'] == 'orders'
        print('LIVE_V050: SQLite snapshot source import OK')
        request_headers = {"Authorization": "Bearer " + token,
                           "Accept": "application/json, text/event-stream",
                           "MCP-Protocol-Version": "2025-03-26", **model_headers}
        request_headers['X-Rubik-Call-Id'] = uuid4().hex
        result = db.daemon.request(
            "POST", "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "ask", "arguments": {"question": "Which table should I use?"}}},
            timeout=180, headers=request_headers,
        )

        if 'error' in result:
            result = json.loads(next(line[5:] for line in result['error'].splitlines() if line.startswith('data:')))
        payload = json.loads(result['result']['content'][0]['text'])

        clarification = payload.get("clarification") if isinstance(payload, dict) else None
        if not clarification:
            raise AssertionError("live v0.5 ask did not produce a clarification payload")
        run_id = payload.get("run_id") or clarification.get("run_id")
        chat.resume = True
        chat.streaming = threading.Event()
        request_id = uuid4().hex
        choice = clarification['options'][0]['title']
        record = db._current()
        db._capture(record, dict(phase='start', id='resume',
                                 args=dict(request_id=request_id, run_id=run_id, question=choice)))
        events = []
        loop = QEventLoop()

        def observe(owner, stream, event):
            events.append((stream.rid, event['type']))
            chat.streaming.set()
            if event['type'] in ('answer.ready', 'run.failed'):
                loop.quit()

        db._streamEvent.connect(observe)
        # Leave the daemon FIFO free for live child discovery.
        with ThreadPoolExecutor(1) as pool:
            task = pool.submit(db.daemon.request, 'POST', base + '/runs/' + run_id + '/resume',
                               dict(choice=choice, request_id=request_id), timeout=30, headers=model_headers)
            QTimer.singleShot(15000, loop, loop.quit)
            loop.exec()
            resumed = task.result()
        child = resumed.get('run_id') or resumed.get('resumed_run_id')
        assert resumed.get('answer') == 'Total is 3.5'
        assert child and child != run_id
        assert (child, 'answer.ready') in events and all(rid == child for rid, _ in events)
        diagnosis = db.backend.diagnosis(key, child)
        summary = diagnosis_text(diagnosis, english=True)
        assert 'Queries · 1' in summary and 'Total time' in summary and '{' not in summary
        print("LIVE_V050: clarification resume + live SSE + diagnosis OK")
        return resumed


if __name__ == "__main__":
    LiveV050Smoke().run()
