import json
import threading
import unittest
from unittest.mock import patch

from app.database_backend import DatabaseRunStream, PersonalBackend


class _Response:
    status = 200

    def __iter__(self):
        return iter((
            b'data: {"seq": 2, "run_id": "r", "type": "stage.changed", "payload": {}}\n',
            b'\n',
        ))


class _Connection:
    instances = []

    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout = host, port, timeout
        self.requests = []
        self.sock = None
        self.closed = False
        self.__class__.instances.append(self)

    def request(self, method, path, headers=None):
        self.requests.append((method, path, headers))

    def getresponse(self):
        return _Response()

    def close(self):
        self.closed = True


class _Daemon:
    def endpoint(self):
        return 28765, "admin-token"


class _Backend:
    def __init__(self, events=(), snapshot=None):
        self.events = tuple(events)
        self.snapshot = snapshot
        self._active_streams = {}

    def subscribe_events(self, sid, rid, after):
        return iter(self.events)

    def get_run(self, sid, rid):
        return self.snapshot or {}


class DatabaseStreamTests(unittest.TestCase):
    def test_personal_sse_uses_atomic_endpoint_last_event_id_and_long_timeout(self):
        backend = PersonalBackend(_Daemon(), lambda: {})
        stream = DatabaseRunStream(backend, "s", "r", lambda event: None, after=7)
        backend._active_streams = {}
        backend._active_streams[("s", "r")] = stream
        _Connection.instances.clear()
        with patch("app.database_backend.HTTPConnection", _Connection):
            events = list(backend.subscribe_events("s", "r", 7))
        self.assertEqual(events[0]["seq"], 2)
        connection = _Connection.instances[0]
        self.assertEqual(connection.timeout, 60)
        self.assertEqual(connection.requests[0][2]["Last-Event-ID"], "7")
        self.assertEqual(connection.requests[0][2]["Authorization"], "Bearer admin-token")
        self.assertTrue(connection.closed)

    def test_stop_interrupts_active_socket(self):
        class Socket:
            def __init__(self):
                self.shutdown_calls = []

            def shutdown(self, value):
                self.shutdown_calls.append(value)

        class Connection:
            def __init__(self):
                self.sock = Socket()
                self.closed = False

            def close(self):
                self.closed = True

        connection = Connection()
        stream = DatabaseRunStream(_Backend(), "s", "r", lambda event: None)
        stream._set_connection(connection)
        stream.stop()
        self.assertTrue(stream.stopped.is_set())
        self.assertTrue(connection.closed)
        self.assertEqual(len(connection.sock.shutdown_calls), 1)

    def test_resumed_snapshot_is_terminal_and_does_not_spin(self):
        published = []
        backend = _Backend(snapshot={
            "status": "resumed", "resumed_run_id": "child", "last_seq": 3,
        })
        stream = DatabaseRunStream(backend, "s", "old", published.append)
        stream.start()
        stream.join(2)
        self.assertFalse(stream.is_alive())
        self.assertTrue(published)
        self.assertEqual(published[-1]["payload"]["resumed_run_id"], "child")
        self.assertTrue(DatabaseRunStream.finished({"status": "resumed"}))

    def test_cold_daemon_endpoint_is_actionable(self):
        class Dormant:
            port = None
            admin = None

        backend = PersonalBackend(Dormant(), lambda: {})
        with self.assertRaisesRegex(RuntimeError, "数据库服务未运行"):
            list(backend.subscribe_events("s", "r", 0))


if __name__ == "__main__":
    unittest.main()
