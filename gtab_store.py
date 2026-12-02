"""Local, exact-scope G-TAB snapshots. No credentials, no pickles."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def atomic_bytes(path, data):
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


def save_json(path, obj):
    atomic_bytes(path, json.dumps(obj, ensure_ascii=False, allow_nan=False).encode('utf-8'))


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))
