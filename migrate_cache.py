"""Resume migration from local cache to private Supabase, with visible progress."""
import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from dotenv import load_dotenv
import cloud_storage as cloud

ROOT = Path(__file__).resolve().parent


def migrate_cache():
    db = ROOT / 'trends_cache.sqlite3'
    if not db.exists():
        print('No local SQLite cache found.', flush=True)
        return
    count = processed = 0
    with closing(sqlite3.connect(db)) as conn:
        total = conn.execute('SELECT COUNT(*) FROM cache').fetchone()[0]
        print(f'Checking {total} local API cache records...', flush=True)
        cursor = conn.execute('SELECT key, fetched, body FROM cache')
        while True:
            rows = cursor.fetchmany(25)
            if not rows:
                break
            if any(not re.fullmatch(r'[a-f0-9]{64}', key) for key, _, _ in rows):
                raise cloud.CloudStorageError('Unexpected local cache key. Migration stopped.')
            response = cloud.require_ok(cloud.request('GET', '/rest/v1/trends_cache', params={
                'key': 'in.(' + ','.join(key for key, _, _ in rows) + ')',
                'select': 'key,fetched', 'limit': len(rows),
            }), 'cache metadata read')
            remote = {row['key']: float(row['fetched']) for row in cloud.json_body(response)}
            for key, fetched, raw in rows:
                body = json.loads(raw)
                if not isinstance(body, dict) or not set(body).issubset({'interest_over_time', 'trending_searches'}):
                    raise cloud.CloudStorageError('Unexpected local cache payload. Migration stopped.')
                if key not in remote or remote[key] < fetched:
                    cloud.cache_put(key, fetched, body)
                    count += 1
                processed += 1
                if processed % 5 == 0 or processed == total:
                    print(f'API cache: {processed}/{total} checked; {count} copied.', flush=True)
    print(f'API cache records copied: {count}', flush=True)


def migrate_storage():
    root = ROOT / 'gtab_data'
    files = []
    if root.exists():
        for path in root.rglob('*'):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                name = cloud.object_name(path)
            except cloud.CloudStorageError:
                continue
            files.append((path, name))
    files.sort(key=lambda x: x[0].name == 'active.json')
    print(f'Checking {len(files)} eligible G-TAB snapshot files...', flush=True)
    copied = 0
    for i, (path, name) in enumerate(files, 1):
        if cloud.object_get(name) is None:
            cloud.object_put(name, path.read_bytes())
            copied += 1
        if i % 5 == 0 or i == len(files):
            print(f'G-TAB storage: {i}/{len(files)} checked; {copied} copied.', flush=True)
    print(f'G-TAB snapshot files copied: {copied}', flush=True)


def migrate(storage_only=False):
    load_dotenv(ROOT / '.env')
    cloud.check_connection()
    print('Supabase table and private bucket verified.', flush=True)
    if not storage_only:
        migrate_cache()
    migrate_storage()
    print('Migration complete. Local data preserved; no SerpApi requests made.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--storage-only', action='store_true')
    try:
        migrate(parser.parse_args().storage_only)
    except cloud.CloudStorageError as exc:
        raise SystemExit(str(exc)) from None
