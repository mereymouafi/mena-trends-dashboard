import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import cloud_storage as cloud
import gtab_store
import trends
from serpapi_keys import KeyPool, use_key_pool

class Response:
    def __init__(self, status, body=None, content=b''):
        self.status_code, self.body, self.content = status, body, content
    def json(self): return self.body

class CloudTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'SUPABASE_URL':'https://example.supabase.co', 'SUPABASE_SECRET_KEY':'sb_secret_test'}, clear=True)
        self.env.start(); self.addCleanup(self.env.stop)
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        p = patch.object(trends,'DB',self.root/'cache.db'); p.start(); self.addCleanup(p.stop)

    def test_auth_header_and_no_redirect(self):
        with patch.object(cloud.requests,'request',return_value=Response(200,[])) as r:
            self.assertIsNone(cloud.cache_get('a'))
            self.assertEqual(r.call_args.kwargs['headers'], {'apikey':'sb_secret_test'})
            self.assertFalse(r.call_args.kwargs['allow_redirects'])

    def test_cloud_hit_avoids_serpapi(self):
        import time
        payload={'interest_over_time':{'timeline_data':[]}}
        with patch.object(cloud,'cache_get',return_value=(time.time(),payload)), patch.object(trends.requests,'get',side_effect=AssertionError('no paid request')):
            self.assertEqual(trends.request_data({'q':'x'},60)[0], payload)

    def test_cloud_failure_stops_paid_request(self):
        with patch.object(cloud,'cache_get',side_effect=cloud.CloudStorageError('unavailable')), patch.object(trends.requests,'get',side_effect=AssertionError('no paid request')):
            with self.assertRaises(trends.TrendsError): trends.request_data({'q':'x'},60)

    def test_paid_response_persisted(self):
        payload={'interest_over_time':{'timeline_data':[]}}
        with patch.object(cloud,'cache_get',return_value=None), patch.object(cloud,'cache_put') as put, use_key_pool(KeyPool(['serp-test'])), patch.object(trends.requests,'get',return_value=Response(200,payload)):
            trends.request_data({'q':'x'},60)
            self.assertEqual(put.call_args.args[2],payload)
            self.assertNotIn('serp-test',str(put.call_args))

    def test_missing_object_vs_missing_bucket(self):
        with patch.object(cloud,'request',return_value=Response(400,{'message':'Object not found'})):
            self.assertIsNone(cloud.object_get('scope/active.json'))
        with patch.object(cloud,'request',return_value=Response(404,{'code':'NoSuchBucket','message':'Bucket not found'})):
            with self.assertRaises(cloud.CloudStorageError): cloud.object_get('scope/active.json')

    def test_recover_snapshot_after_local_loss(self):
        saved={}
        root=self.root/'gtab_data'/'scope'
        pointer=root/'active.json'; settings=root/'generation'/'settings.json'; bank=root/'generation'/'anchorbank.tsv'
        with patch.object(cloud,'object_put',side_effect=lambda name,data:saved.__setitem__(name,data)), patch.object(cloud,'object_get',side_effect=lambda name:saved.get(name)):
            gtab_store.save_json(settings,{'force_fresh':False})
            gtab_store.atomic_bytes(bank,b'bank contents')
            gtab_store.save_json(pointer,{'generation':'generation'})
            import shutil
            shutil.rmtree(root)
            self.assertTrue(gtab_store.exists(pointer))
            self.assertEqual(gtab_store.read_json(pointer),{'generation':'generation'})
            self.assertEqual(gtab_store.read_json(settings),{'force_fresh':False})
            self.assertTrue(gtab_store.exists(bank))
            self.assertEqual(bank.read_bytes(),b'bank contents')

    def test_cloud_write_failure_does_not_publish_pointer(self):
        pointer=self.root/'gtab_data'/'scope'/'active.json'
        with patch.object(cloud,'object_put',side_effect=cloud.CloudStorageError('failed')):
            with self.assertRaises(cloud.CloudStorageError): gtab_store.save_json(pointer,{'generation':'x'})
        self.assertFalse(pointer.exists())

    def test_bad_config_fails_closed(self):
        os.environ['SUPABASE_URL']='https://untrusted.example'
        with self.assertRaises(cloud.CloudStorageError): cloud.configured()

    def test_private_bucket_required(self):
        with patch.object(cloud,'request',side_effect=[Response(200,[]),Response(200,{'public':True})]):
            with self.assertRaises(cloud.CloudStorageError): cloud.check_connection()

if __name__=='__main__': unittest.main()
