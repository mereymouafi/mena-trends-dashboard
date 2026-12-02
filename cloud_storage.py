"""Private Supabase persistence, using the existing requests dependency.
No credentials are sent to the browser, stored in cache, or included in errors.
"""
import os
import re
from pathlib import Path
from urllib.parse import quote
import requests

BUCKET = 'gtab-data'

class CloudStorageError(ValueError):
    pass


def cloud_deployment():
    return os.getenv('MENA_CLOUD_DEPLOYMENT', '').strip().lower() in ('1', 'true', 'yes')


def configured():
    url = os.getenv('SUPABASE_URL', '').strip().rstrip('/')
    key = os.getenv('SUPABASE_SECRET_KEY', '').strip()
    if not url and not key and not cloud_deployment():
        return False
    if not re.fullmatch(r'https://[a-z0-9-]+\.supabase\.co', url) or not key.startswith('sb_secret_'):
        raise CloudStorageError('Set SUPABASE_URL and the server-side sb_secret_ key in your environment or Streamlit Secrets.')
    return True


def request(method, path, *, headers=None, **kwargs):
    if not configured():
        raise CloudStorageError('Supabase is not configured.')
    url = os.environ['SUPABASE_URL'].strip().rstrip('/')
    try:
        response = requests.request(method, url + path,
            headers={'apikey': os.environ['SUPABASE_SECRET_KEY'].strip(), **(headers or {})},
            timeout=(10, 45), allow_redirects=False, **kwargs)
    except requests.RequestException as exc:
        raise CloudStorageError(f'Supabase connection failed ({type(exc).__name__}).') from None
    return response


def require_ok(response, operation):
    if not 200 <= response.status_code < 300:
        raise CloudStorageError(f'Supabase {operation} failed (HTTP {response.status_code}). Check credentials, table, private bucket and project status.')
    return response


def json_body(response):
    try:
        return response.json()
    except ValueError:
        raise CloudStorageError('Supabase returned invalid JSON.') from None


def cache_get(key):
    r = require_ok(request('GET', '/rest/v1/trends_cache', params={'key': 'eq.' + key, 'select': 'fetched,body', 'limit': 1}), 'cache read')
    rows = json_body(r)
    if not isinstance(rows, list):
        raise CloudStorageError('Invalid cache response.')
    if not rows:
        return None
    try:
        return float(rows[0]['fetched']), rows[0]['body']
    except (KeyError, ValueError, TypeError):
        raise CloudStorageError('Invalid cached record.') from None


def cache_put(key, fetched, body):
    require_ok(request('POST', '/rest/v1/trends_cache', params={'on_conflict': 'key'},
        headers={'Prefer': 'resolution=merge-duplicates,return=minimal'},
        json={'key': key, 'fetched': fetched, 'body': body}), 'cache write')


def object_name(path):
    parts = Path(path).parts
    if 'gtab_data' not in parts:
        raise CloudStorageError('Invalid G-TAB storage path.')
    rel = parts[parts.index('gtab_data')+1:]
    if len(rel) < 2 or any(p in ('.', '..') for p in rel):
        raise CloudStorageError('Invalid G-TAB storage path.')
    if not (rel[-1] in ('active.json','settings.json','bank.json','anchorbank.tsv') or
            (len(rel) == 4 and rel[-2] in ('responses','calibrated') and re.fullmatch(r'[a-f0-9]{64}\.json', rel[-1]))):
        raise CloudStorageError('Unexpected G-TAB file; upload blocked.')
    return '/'.join(rel)


def object_url(name, authenticated=False):
    prefix = '/storage/v1/object/' + ('authenticated/' if authenticated else '')
    return prefix + BUCKET + '/' + quote(name, safe='/')


def object_get(name):
    r = request('GET', object_url(name, authenticated=True), headers={'Cache-Control': 'no-cache'})
    if r.status_code in (400, 404):
        err = json_body(r)
        if isinstance(err, dict):
            code = str(err.get('code', err.get('error', ''))).lower().replace('_','').replace(' ','')
            msg = str(err.get('message','')).strip().lower()
            # Recognize only explicit object-not-found errors, never bucket/auth failures.
            if code in ('nosuchkey','objectnotfound') or msg in ('object not found','the specified key does not exist.'):
                return None
    return require_ok(r, 'storage download').content


def object_put(name, data):
    require_ok(request('POST', object_url(name), headers={'x-upsert': 'true', 'Content-Type': 'application/octet-stream', 'Cache-Control': 'no-cache'}, data=data), 'storage upload')


def check_connection():
    if not configured():
        raise CloudStorageError('Set both Supabase credentials first.')
    require_ok(request('GET', '/rest/v1/trends_cache', params={'select':'key','limit':1}), 'table check')
    bucket = json_body(require_ok(request('GET','/storage/v1/bucket/' + BUCKET), 'bucket check'))
    if not isinstance(bucket, dict) or bucket.get('public') is not False:
        raise CloudStorageError('The gtab-data bucket must be private.')
