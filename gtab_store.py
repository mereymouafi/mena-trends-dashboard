"""Local, exact-scope G-TAB snapshots. No credentials, no pickles."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import cloud_storage as cloud


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def local_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as f:
            name = f.name
            f.write(data)
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def atomic_bytes(path, data):
    if cloud.configured():
        cloud.object_put(cloud.object_name(path), data)
    local_bytes(path, data)


def exists(path):
    path = Path(path)
    if not cloud.configured():
        return path.exists()
    # Active generation is mutable: refresh it from cloud. Other objects are
    # immutable within a generation and can be served from the local cache.
    if path.name != 'active.json' and path.exists():
        return True
    data = cloud.object_get(cloud.object_name(path))
    if data is None:
        return False
    local_bytes(path, data)
    return True


def save_json(path, obj):
    atomic_bytes(path, json.dumps(obj, ensure_ascii=False, allow_nan=False).encode('utf-8'))


def read_json(path):
    path = Path(path)
    if not path.exists() and not exists(path):
        raise cloud.CloudStorageError('Required G-TAB snapshot file is missing. Restore it or start a fresh run.')
    return json.loads(path.read_text(encoding='utf-8'))
