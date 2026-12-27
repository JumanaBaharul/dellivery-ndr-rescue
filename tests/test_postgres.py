"""Run only against an empty disposable local database."""
import os
import unittest
import secrets
from unittest.mock import patch
from urllib.parse import urlsplit
from rescue import desk, guard

URL = os.getenv('TEST_POSTGRES_URL','')


@unittest.skipUnless(urlsplit(URL).hostname in ('localhost','127.0.0.1'), 'requires local test PostgreSQL')
class PostgresChecks(unittest.TestCase):
    def test_restart_and_retry(self):
        from rescue.postgres import connect
        with patch.object(desk,'pool',None), patch.object(guard,'cipher',None), patch.dict(
                os.environ, DATA_KEY=secrets.token_hex(32)):
            guard.enable_storage('', True)
            desk.pool=connect(URL)
            self.addCleanup(desk.pool.close)
            desk.init()
            scope='sample-'+secrets.token_hex(10)
            desk.demo(scope)
            self.assertEqual(desk.dashboard(scope)['total'],15)
            desk.purge(scope)
            self.assertEqual(desk.dashboard(scope)['total'],0)
            c=desk.create(dict(ndr_id=scope,awb='TEST',reason_code='COD_NOT_READY',
                               customer={},brand='Test',address={'city':'Test'}),'mock','eval')
            with patch('rescue.tms.call',side_effect=TimeoutError):
                desk.process(c,'pay online')
                desk.process(c,'yes')
            token=c['job'][2]
            desk.pool.close()
            desk.pool=connect(URL)
            self.addCleanup(desk.pool.close)
            desk.init()
            restored=desk.get(c['id'])
            self.assertEqual(restored['state'],'Writing')
            with patch('rescue.tms.call') as call:
                desk.maintain(restored,restored['retry']+1)
                self.assertEqual(call.call_args.args[-1],token)
            self.assertEqual(desk.get(c['id'])['state'],'Rescued')
            desk.maintenance()
            desk.purge()
