"""Opt-in live checks for the published v0.5.0 database engine.

The test deliberately uses the real daemon executable.  It does not select a
paid model.  Knowledge CRUD and the cold frame preview path run with an empty
model configuration.  Source indexing, clarification and diagnosis are
enabled only when the caller supplies a localhost OpenAI-compatible endpoint
through ``UMEKO_LIVE_MODEL_URL``.
"""
import base64
import json
import os
import secrets
import sqlite3
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.database import DatabaseManager
from tests.test_database import DatabaseManagerTests


ROOT = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get("RUBIK_V050_EXE", r"C:\DSRuns\umeko-database\v050\rubik\rubik.exe"))


def _wait(predicate, timeout=30):
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout * 1000)
    while not predicate() and timer.isActive():
        loop.exec()
    timer.stop()
    if not predicate():
        raise AssertionError("timed out waiting for the live v0.5 engine")


class LiveV050Smoke:
    def run(self):
        if not ENGINE.is_file():
            print(f"LIVE_V050_SKIPPED: missing {ENGINE}")
            return
        app = QCoreApplication.instance() or QCoreApplication([])
        del app
        with tempfile.TemporaryDirectory(prefix="umeko-v050-live-") as folder:
            root = Path(folder)
            fixture = DatabaseManagerTests()
            backend = fixture.make_backend(root)
            backend.localCapabilities.paths.side_effect = lambda _: {
                "engine": str(ENGINE),
                # The engine does not load embeddings until a source build
                # needs them.  Keep the default live check free of downloads.
                "weights": os.environ.get("UMEKO_BGE_WEIGHTS")
                or os.environ.get("RUBIK_WEIGHTS") or str(root / "weights"),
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
                self._cold_frame_preview(db, record, root)
                if os.environ.get("UMEKO_LIVE_MODEL_URL", "").startswith(
                    ("http://127.0.0.1", "http://localhost")
                ):
                    self._run_source_and_clarification(db, key, root, token)
                else:
                    print("LIVE_V050_PARTIAL: source/clarification/diagnosis require localhost model endpoint")
            finally:
                db.close()
                fixture.doCleanups()
        print("LIVE_V050_OK: knowledge revisions + cold frame preview")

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
        updated_synonym = db.daemon.request(
            "PUT", base + "/synonyms/" + synonym["id"],
            {**synonym, "canonical": "revenue", "revision": synonym["revision"]},
        )
        updated_example = db.daemon.request(
            "PUT", base + "/examples/" + example["id"],
            {**example, "sql": "SELECT COUNT(*) FROM orders", "revision": example["revision"]},
        )
        assert updated_synonym["revision"] == synonym["revision"] + 1
        assert updated_example["revision"] == example["revision"] + 1
        print("LIVE_V050: synonym/example PUT revision roundtrip OK")

    @staticmethod
    def _cold_frame_preview(db, record, root):
        csv = root / "frame.csv"
        csv.write_text("name,total\norders,3\n", encoding="utf-8")
        db._trace_path(record).write_text(json.dumps({"items": [{
            "run_id": "cold-run", "main_frame_id": "cold-frame", "csv_path": str(csv),
            "row_count": 1,
        }]}), encoding="utf-8")
        db.daemon.stop()
        received = []
        db.framePreviewReady.connect(lambda rid, fid, payload: received.append(payload))
        db.loadFramePreview("cold-run", "cold-frame")
        _wait(lambda: bool(received))
        assert received[0]["columns"] == ["name", "total"]
        assert received[0]["rows"] == [["orders", "3"]]
        print("LIVE_V050: dormant cold frame preview fell back to CSV OK")

    @staticmethod
    def _run_source_and_clarification(db, key, root, token):
        """Exercise source snapshot, resume SSE and diagnosis with a local model."""
        sqlite_path = root / "orders.sqlite"
        with sqlite3.connect(sqlite_path) as conn:
            conn.execute("CREATE TABLE orders(id INTEGER, amount REAL)")
            conn.execute("INSERT INTO orders VALUES (1, 3.5)")
        url = os.environ["UMEKO_LIVE_MODEL_URL"].rstrip("/")
        model_headers = {
            "X-Rubik-URL": base64.b64encode((url + "/v1").encode()).decode(),
            "X-Rubik-KEY": base64.b64encode(os.environ.get("UMEKO_LIVE_MODEL_KEY", "offline").encode()).decode(),
            "X-Rubik-MODEL": base64.b64encode(os.environ.get("UMEKO_LIVE_MODEL_ID", "offline").encode()).decode(),
        }
        base = f"/admin/sessions/{key}"
        source = db.daemon.request("POST", base + "/sources", {"path": str(sqlite_path)}, timeout=180,
                                    headers=model_headers)
        assert source.get("source_id")
        print("LIVE_V050: SQLite snapshot source import OK")
        request_headers = {"Authorization": "Bearer " + token,
                           "Accept": "application/json, text/event-stream",
                           "MCP-Protocol-Version": "2025-03-26", **model_headers}
        result = db.daemon.request(
            "POST", "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "ask", "arguments": {"question": "Which table should I use?"}}},
            timeout=180, headers=request_headers,
        )
        payload = result.get("result", result) if isinstance(result, dict) else {}
        clarification = payload.get("clarification") if isinstance(payload, dict) else None
        if not clarification:
            raise AssertionError("live v0.5 ask did not produce a clarification payload")
        run_id = payload.get("run_id") or clarification.get("run_id")
        resumed = db.daemon.request("POST", base + "/runs/" + str(run_id) + "/resume",
                                    {"choice": clarification["options"][0]["title"]}, timeout=180,
                                    headers=model_headers)
        child = resumed.get("run_id") or resumed.get("resumed_run_id")
        assert child and child != run_id
        events = list(db.backend.subscribe_events(key, child, 0))
        assert events and any(event.get("type") in ("answer.ready", "snapshot") for event in events)
        diagnosis = db.backend.diagnosis(key, child)
        assert isinstance(diagnosis, dict)
        print("LIVE_V050: clarification resume + live SSE + diagnosis OK", sorted(diagnosis))


if __name__ == "__main__":
    LiveV050Smoke().run()
