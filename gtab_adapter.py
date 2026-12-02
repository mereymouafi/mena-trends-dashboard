"""SerpApi transport for the unmodified EPFL gtab 0.8 package."""
import pandas as pd
from gtab_store import digest, save_json, read_json, exists
from trends import request_data, TrendsError


class AdapterError(ValueError):
    """ValueError is intentional: G-TAB re-raises this instead of swallowing it."""


class RequestBudget:
    def __init__(self, limit, refresh=False, snapshot=None):
        self.limit = int(limit)
        self.used = 0
        self.refresh = refresh
        self.memo = {}
        self.stamps = []
        self.snapshot = snapshot
        self.cache_hits = 0

    def consume(self):
        if self.used >= self.limit:
            raise AdapterError(f'Request budget reached ({self.limit} HTTP attempts). Re-run with the same dates and cache enabled to resume.')
        self.used += 1

    def fetch(self, params):
        key = tuple(sorted(params.items()))
        if key not in self.memo:
            path = self.snapshot / 'responses' / (digest(params) + '.json') if self.snapshot is not None else None
            if path is not None and exists(path):
                saved = read_json(path)
                payload, stamp = saved['payload'], saved['stamp']
                self.cache_hits += 1
            else:
                before = self.used
                try:
                    payload, stamp = request_data(params, ttl=7*86400, refresh=self.refresh, before_http=self.consume)
                except TrendsError as exc:
                    raise AdapterError(str(exc)) from None
                if self.used == before:
                    self.cache_hits += 1
                if path is not None:
                    save_json(path, {'payload': payload, 'stamp': stamp})
            self.memo[key] = payload
            self.stamps.append(stamp)
        else:
            self.cache_hits += 1
        return self.memo[key]


def integer_frame(payload, keywords):
    """Return pytrends-style integers; keep a separate mask of censored <1 values."""
    rows, masks = [], []
    for point in payload.get('interest_over_time', {}).get('timeline_data', []):
        try:
            stamp = pd.to_datetime(int(point['timestamp']), unit='s', utc=True).tz_convert(None).normalize()
        except (KeyError, ValueError, TypeError, OverflowError):
            raise AdapterError('Invalid timestamp in Google Trends response.') from None
        row, mask = {'date': stamp}, {'date': stamp}
        for item in point.get('values', []):
            idx = item.get('query_index')
            name = keywords[idx] if isinstance(idx, int) and 0 <= idx < len(keywords) else item.get('query')
            if name not in keywords or name in row:
                raise AdapterError('Unexpected or duplicate query in Google Trends response.')
            censored = str(item.get('value', '')).strip() in ('<1', '< 1')
            val = 0 if censored else pd.to_numeric(item.get('extracted_value', item.get('value')), errors='coerce')
            if pd.isna(val) or not 0 <= val <= 100 or int(val) != val:
                raise AdapterError('Expected integer Google Trends scores in 0–100.')
            row[name], mask[name] = int(val), censored
        if any(k not in row for k in keywords):
            raise AdapterError('Missing query in timeline.')
        rows.append(row)
        masks.append(mask)
    if not rows:
        raise AdapterError('No Google Trends timeline returned.')
    frame = pd.DataFrame(rows).set_index('date').sort_index()[keywords]
    flags = pd.DataFrame(masks).set_index('date').sort_index()[keywords]
    if frame.index.has_duplicates:
        raise AdapterError('Duplicate dates in timeline.')
    if frame.max().max() not in (0,100):
        raise AdapterError('Unexpected Google Trends normalization: no peak of 100.')
    return frame, flags


class SerpApiTrendReq:
    def __init__(self, budget, **kwargs):
        self.budget = budget
        self.last_frame = None
        self.last_censored = None

    def build_payload(self, kw_list, cat=0, timeframe='', geo='', gprop=''):
        if str(cat) != '0' or gprop:
            raise AdapterError('Only standard web searches are supported.')
        self.keywords = list(kw_list)
        if not 1 <= len(self.keywords) <= 5 or len(set(self.keywords)) != len(self.keywords):
            raise AdapterError('Expected one to five distinct query groups.')
        self.params = dict(engine='google_trends', data_type='TIMESERIES', geo=geo, date=timeframe,
                           q=','.join(self.keywords), hl='en', tz=0)

    def interest_over_time(self):
        self.last_frame, self.last_censored = integer_frame(self.budget.fetch(self.params), self.keywords)
        return self.last_frame.copy()
