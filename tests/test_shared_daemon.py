import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

from app.data_qa import SharedDataDaemon, remove_deleted_homes
from app.local_capabilities import LocalCapabilities
from app.umeko_control import UmekoControl


class SharedTests(unittest.TestCase):
    def test_switch_via_control(self):
        backend = Mock()
        control = NS(b=backend, operations={'models.select': {
            'target': 'session', 'args': [('model', 'string'), ('provider', 'string')]}})
        server = Mock()
        record = NS(id='a', busy=False, provider='p', model='first', process=object(),
                    data_lease=(server, 'a', 'old'))
        UmekoControl._execute(control, 'models.select', dict(model='second', provider='p'), record, False)
        server.data_grants.revoke.assert_called_once_with('a')
        self.assertEqual(record.model, 'second')
        backend._pool.retire.assert_called_once_with(record)

    def test_stale_revoke_and_delete_timeout(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            daemon = SharedDataDaemon(root / 'shared')
            self.addCleanup(daemon.close)
            daemon.home.mkdir()
            key = 'a' * 12
            daemon.active_tokens[key] = (2, 'new', temp)
            daemon.request = Mock(side_effect=TimeoutError)
            daemon.live = lambda: True
            daemon.revoke(key, 1)
            daemon.request.assert_not_called()
            remove_deleted_homes(root, {'a': key, 'b': key}, {'a'}, daemon)
            self.assertIn(key, daemon.active_tokens)
            remove_deleted_homes(root, {'a': key}, {'a'}, daemon)
            self.assertEqual(json.loads((daemon.home / 'pending-deletes.json').read_text()), [key])
            self.assertNotIn(key, daemon.active_tokens)

    def test_system_proxy_remembers_direct(self):
        calls = []
        def request(root, action, **options):
            if action == 'list':
                return {'assets': [dict(id=name, capability='data-qa', state='missing',
                                         source={'url':'https://github.com/asset'}) for name in ('a','b')]}
            if action == 'download':
                calls.append(options)
                return {'downloadRoute': 'direct'}
        manager = NS(_lock=threading.Lock(), _request=request)
        LocalCapabilities.prepare(manager, 'data-qa', 'root', publish=False, route=lambda url: {
            'mode':'system', 'proxy':'http://127.0.0.1:1', 'ok':True, 'caFile':'custom.pem'})
        self.assertEqual([row['preferDirect'] for row in calls], [False, True])
        for row in calls:
            self.assertNotIn('proxy', row)
            self.assertEqual(row['caFile'], 'custom.pem')
            self.assertEqual(row['systemProxy'], 'http://127.0.0.1:1')
