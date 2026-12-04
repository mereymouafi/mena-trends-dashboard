"""Session-scoped SerpApi credential failover. No credentials are logged or cached."""
from contextlib import contextmanager
from contextvars import ContextVar
import os
import re
from pathlib import Path
from threading import RLock
from dotenv import set_key

ENV_NAMES = ('SERPAPI_API_KEY', *(f'SERPAPI_API_KEY_FALLBACK_{i}' for i in range(1, 4)))
LABELS = ('Primary', 'Fallback 1', 'Fallback 2', 'Fallback 3')
ENV_PATH = Path(__file__).resolve().parent / '.env'
_WRITE_LOCK = RLock()
_CURRENT = ContextVar('serpapi_key_pool', default=None)


def environment_keys():
    with _WRITE_LOCK:
        return tuple(os.getenv(name, '').strip() for name in ENV_NAMES)


def save_primary_key(value):
    """Persist only the primary credential and activate it for future requests."""
    value = value.strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,256}', value):
        raise ValueError('Enter a nonempty API key without spaces or special characters.')
    with _WRITE_LOCK:
        try:
            success, _, _ = set_key(ENV_PATH, ENV_NAMES[0], value, quote_mode='always', encoding='utf-8')
        except (OSError, ValueError):
            raise RuntimeError('Could not update the local .env file. Check file permissions.') from None
        if not success:
            raise RuntimeError('Could not save the API key.')
        os.environ[ENV_NAMES[0]] = value


def configured_pool():
    # Optional for separately authorized capacity; never bypass hourly limits.
    allow_quota = os.getenv('SERPAPI_ALLOW_QUOTA_FAILOVER', '').strip().lower() in ('1', 'true', 'yes')
    return KeyPool(environment_keys(), allow_quota)


class KeyPool:
    def __init__(self, keys, allow_quota_failover=False):
        self.slots = []
        seen = set()
        for label, value in zip(LABELS, keys):
            value = (value or '').strip()
            if value and value not in seen:
                self.slots.append((label, value))
                seen.add(value)
        self.index = 0
        self.allow_quota_failover = bool(allow_quota_failover)
        self.last_success = None
        self.events = []

    def current(self):
        return self.slots[self.index] if self.index < len(self.slots) else None

    def reject(self, reason):
        if self.current() is not None:
            self.events.append(f'{self.current()[0]}: {reason}')
            self.index += 1

    def success(self):
        if self.current() is not None:
            self.last_success = self.current()[0]

    def __repr__(self):
        return f'KeyPool(configured={len(self.slots)})'


@contextmanager
def use_key_pool(pool):
    token = _CURRENT.set(pool)
    try:
        yield pool
    finally:
        _CURRENT.reset(token)


def current_pool():
    pool = _CURRENT.get()
    return pool if pool is not None else configured_pool()


def quota_exhausted(response_data):
    """Only explicit account exhaustion, not generic hourly rate limiting."""
    if not isinstance(response_data, dict):
        return False
    detail = str(response_data.get('error', '')).casefold()
    if any(s in detail for s in ('hourly', 'throughput', 'per hour', 'rate limit', 'too many requests', 'retry after')):
        return False
    return any(s in detail for s in ('run out of searches', 'ran out of searches', 'out of searches', 'no searches left', 'no searches remaining', 'monthly search limit', 'monthly quota exhausted', 'search credits exhausted'))


# MENA_SERPAPI_DIAGNOSTICS_V1

def account_diagnostics():
    """Check configured slots using SerpApi's free Account API; return no secrets."""
    import requests
    pool = configured_pool()
    rows = []
    for label, key in pool.slots:
        try:
            response = requests.get('https://serpapi.com/account.json', params={'api_key': key}, timeout=(5, 10), allow_redirects=False)
            data = response.json()
            if response.status_code != 200 or not isinstance(data, dict) or data.get('error'):
                rows.append({'Key': label, 'Status': f'Account check failed (HTTP {response.status_code})', 'Searches left': None})
                continue
            status = data.get('account_status')
            safe_status = 'Active' if isinstance(status, str) and status.casefold() == 'active' else 'Account status not confirmed'
            remaining = data.get('total_searches_left', data.get('plan_searches_left'))
            if not isinstance(remaining, int) or isinstance(remaining, bool):
                remaining = None
            rows.append({'Key': label, 'Status': safe_status, 'Searches left': remaining})
        except (requests.RequestException, ValueError):
            rows.append({'Key': label, 'Status': 'Account check unavailable', 'Searches left': None})
    return rows
