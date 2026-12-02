import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import requests
import trends
import serpapi_keys
from dotenv import dotenv_values
from serpapi_keys import KeyPool, use_key_pool, current_pool
from gtab_adapter import RequestBudget, AdapterError

class Response:
    def __init__(self, status, data):
        self.status_code, self.data = status, data
        self.ok = 200 <= status < 300
    def json(self): return self.data

SUCCESS = Response(200, {'interest_over_time': {'timeline_data': []}})

class KeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db = patch.object(trends, 'DB', Path(self.tmp.name) / 'cache.db')
        db.start(); self.addCleanup(db.stop)

    def test_order_and_sticky_key(self):
        p = KeyPool(['a','b','c','d'])
        with use_key_pool(p), patch.object(trends.requests, 'get', side_effect=[Response(401,{}), Response(401,{}), Response(401,{}), SUCCESS, SUCCESS]) as req:
            trends.request_data({'q':'x'}, 60)
            trends.request_data({'q':'y'}, 60)
        self.assertEqual([c.kwargs['params']['api_key'] for c in req.call_args_list], list('abcdd'))
        self.assertEqual(p.last_success,'Fallback 3')
        self.assertNotIn('api_key', str(p.events))

    def test_quota_opt_in(self):
        p = KeyPool(['a','b'], True)
        with use_key_pool(p), patch.object(trends.requests,'get',side_effect=[Response(429,{'error':'Your account has run out of searches.'}),SUCCESS]) as req:
            trends.request_data({'q':'x'},60)
        self.assertEqual(req.call_count,2)

    def test_hourly_limit_and_default_stop(self):
        for enabled,error in [(True,'Hourly throughput limit'),(False,'Your account has run out of searches')]:
            with use_key_pool(KeyPool(['a','b'], enabled)), patch.object(trends.requests,'get',return_value=Response(429,{'error':error})) as req:
                with self.assertRaises(trends.TrendsError): trends.request_data({'q':'x'},60)
                self.assertEqual(req.call_count,1)

    def test_budget_counts_fallback(self):
        with use_key_pool(KeyPool(['a','b'])), patch.object(trends.requests,'get',return_value=Response(401,{})) as req:
            b=RequestBudget(1)
            with self.assertRaises(AdapterError): b.fetch({'q':'x'})
            self.assertEqual(req.call_count,1)
            self.assertEqual(b.used,1)

    def test_cache_shared_no_key_needed(self):
        with use_key_pool(KeyPool(['a'])), patch.object(trends.requests,'get',return_value=SUCCESS):
            trends.request_data({'q':'x'},60)
        with use_key_pool(KeyPool([])), patch.object(trends.requests,'get',side_effect=AssertionError):
            self.assertEqual(trends.request_data({'q':'x'},60)[0], SUCCESS.data)

    def test_non_key_failure_no_rotation_or_leak(self):
        for resp in [Response(400,{'error':'secret-url a-secret'}),Response(503,{'error':'a-secret'})]:
            with use_key_pool(KeyPool(['a-secret','b-secret'])), patch.object(trends.requests,'get',return_value=resp) as req:
                with self.assertRaises(trends.TrendsError) as exc: trends.request_data({'q':'x'},60)
                self.assertNotIn('a-secret',str(exc.exception)); self.assertEqual(req.call_count,1)
        with use_key_pool(KeyPool(['a-secret','b-secret'])), patch.object(trends.requests,'get',side_effect=requests.Timeout('a-secret')) as req:
            with self.assertRaises(trends.TrendsError) as exc: trends.request_data({'q':'x'},60)
            self.assertNotIn('a-secret',str(exc.exception)); self.assertEqual(req.call_count,1)

    def test_no_duplicates_and_scope(self):
        a=KeyPool(['a','a','','b']); b=KeyPool(['c'])
        with use_key_pool(a):
            self.assertEqual(len(a.slots),2)
            with use_key_pool(b): self.assertIs(current_pool(),b)
            self.assertIs(current_pool(),a)

    def test_save_primary_preserves_backups_and_other_settings(self):
        env = Path(self.tmp.name) / '.env'
        env.write_text('SERPAPI_API_KEY=old\nSERPAPI_API_KEY_FALLBACK_1=backup\nOTHER_SETTING=keep\n', encoding='utf-8')
        with patch.object(serpapi_keys, 'ENV_PATH', env), patch.dict(os.environ, {'SERPAPI_API_KEY':'old', 'SERPAPI_API_KEY_FALLBACK_1':'backup'}, clear=True):
            serpapi_keys.save_primary_key('new-key')
            self.assertEqual(serpapi_keys.configured_pool().current(), ('Primary','new-key'))
            self.assertEqual(serpapi_keys.environment_keys()[1], 'backup')
        vals = dotenv_values(env)
        self.assertEqual(vals['SERPAPI_API_KEY'], 'new-key')
        self.assertEqual(vals['SERPAPI_API_KEY_FALLBACK_1'], 'backup')
        self.assertEqual(vals['OTHER_SETTING'], 'keep')

    def test_invalid_primary_does_not_write(self):
        env = Path(self.tmp.name) / '.env'
        with patch.object(serpapi_keys, 'ENV_PATH', env):
            for key in ('', 'one\nOTHER=two', 'has space'):
                with self.assertRaises(ValueError): serpapi_keys.save_primary_key(key)
            self.assertFalse(env.exists())

    def test_configured_quota_setting(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(serpapi_keys.configured_pool().allow_quota_failover)
            os.environ['SERPAPI_ALLOW_QUOTA_FAILOVER'] = 'true'
            self.assertTrue(serpapi_keys.configured_pool().allow_quota_failover)

    def test_write_failure_does_not_replace_active_key(self):
        with patch.dict(os.environ, {'SERPAPI_API_KEY':'old'}, clear=True), patch.object(serpapi_keys, 'set_key', side_effect=PermissionError('secret')):
            with self.assertRaises(RuntimeError) as exc: serpapi_keys.save_primary_key('new-key')
            self.assertNotIn('secret', str(exc.exception))
            self.assertEqual(os.environ['SERPAPI_API_KEY'], 'old')

if __name__=='__main__': unittest.main()
