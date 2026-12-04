"""SerpApi client, persistent cache and historical ranking computation."""
from contextlib import closing
import hashlib
import json
import re
import sqlite3
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import requests
import cloud_storage as cloud
from dotenv import load_dotenv
from serpapi_keys import current_pool, quota_exhausted
from config import COUNTRIES, INDUSTRIES, BATCHES, ANCHORS, START, END, QUERY_GROUPS, INDUSTRY_GROUPS

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
DB = ROOT / 'trends_cache.sqlite3'
URL = 'https://serpapi.com/search.json'

class TrendsError(Exception):
    pass


# MENA_SERPAPI_DIAGNOSTICS_V1

def _error_summary(data):
    """Return only safe categories and a validated search ID, never raw provider text."""
    if not isinstance(data, dict):
        return 'Unexpected response format.'
    detail = str(data.get('error', '')).casefold()
    if quota_exhausted(data):
        reason = 'Account search quota exhausted.'
    elif any(s in detail for s in ('hourly', 'throughput', 'rate limit', 'too many requests')):
        reason = 'Rate limit reached; wait before retrying.'
    elif any(s in detail for s in ('no results', 'no data', 'not enough data', 'not enough search', 'no search results')):
        reason = 'Google Trends returned no results for this query.'
    elif 'invalid api key' in detail:
        reason = 'Invalid API key.'
    elif any(s in detail for s in ('invalid parameter', 'missing parameter', 'invalid date', 'invalid query')):
        reason = 'Invalid search parameters.'
    else:
        reason = 'Provider reported a search error; inspect its search history for details.'
    meta = data.get('search_metadata')
    search_id = meta.get('id') if isinstance(meta, dict) else None
    if isinstance(search_id, str) and re.fullmatch(r'[a-fA-F0-9]{24}', search_id):
        reason += f' Search ID: {search_id}.'
    return reason


def request_data(params, ttl, refresh=False, before_http=None):
    """Cache successful responses only, never store the API key."""
    key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
    with closing(sqlite3.connect(DB)) as conn, conn:
        conn.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, fetched REAL, body TEXT)')
        row = conn.execute('SELECT fetched, body FROM cache WHERE key=?', (key,)).fetchone()
    try:
        use_cloud = cloud.configured()
        if use_cloud:
            remote = cloud.cache_get(key)
            if remote is not None and (row is None or remote[0] >= row[0]):
                row = (remote[0], json.dumps(remote[1], ensure_ascii=False))
            elif row is not None:
                # Migrate a newer local record, including recovery after an upload failure.
                cloud.cache_put(key, row[0], json.loads(row[1]))
    except cloud.CloudStorageError as exc:
        raise TrendsError(str(exc)) from None
    if row and not refresh and time.time() - row[0] < ttl:
        return json.loads(row[1]), datetime.fromtimestamp(row[0], timezone.utc).isoformat()
    pool = current_pool()
    if not pool.slots:
        raise TrendsError('Configure a SerpApi key in the sidebar or .env first.')
    while True:
        slot = pool.current()
        if slot is None:
            raise TrendsError('No usable SerpApi keys remain for this run. ' + '; '.join(pool.events))
        label, api_key = slot
        # Count EVERY attempted HTTP request, including failed credentials.
        if before_http is not None:
            before_http()
        try:
            response = requests.get(URL, params={**params, 'api_key': api_key, 'no_cache': 'true' if refresh else 'false'}, timeout=(10, 120), allow_redirects=False)
        except requests.RequestException as exc:
            raise TrendsError(f'SerpApi connection error: {type(exc).__name__}') from None
        if response.status_code == 401:
            pool.reject('invalid or revoked API key (HTTP 401)')
            continue
        try:
            data = response.json()
        except ValueError:
            raise TrendsError(f'SerpApi returned invalid JSON (HTTP {response.status_code}).') from None
        status = response.status_code
        detail = str(data.get('error', '')).strip().casefold() if isinstance(data, dict) else ''
        # Recognize explicit credential errors even if embedded in an HTTP 200 response.
        if status == 200 and (detail == 'invalid api key' or detail.startswith('invalid api key.')):
            pool.reject('invalid API key (HTTP 200 error payload)')
            continue
        if status in (200, 429) and quota_exhausted(data):
            if pool.allow_quota_failover:
                pool.reject(f'account search quota exhausted (HTTP {status})')
                continue
            raise TrendsError(f'SerpApi {label} HTTP {status}: account search quota exhausted. Quota failover is disabled.')
        if status == 429:
            raise TrendsError(f'SerpApi {label} HTTP 429: rate limit or quota reached. Respect retry interval; no automatic rotation for hourly or ambiguous limits.')
        if not 200 <= status < 300 or not isinstance(data, dict) or data.get('error'):
            raise TrendsError(f'SerpApi {label} HTTP {status}: {_error_summary(data)} Configured key slots: {len(pool.slots)}.')
        break
    # Retain only public payload fields, not metadata URLs that may contain credentials.
    data = {k: data[k] for k in ('interest_over_time', 'trending_searches') if k in data}
    if not data:
        raise TrendsError('No trend results returned for these parameters.')
    pool.success()
    now = time.time()
    with closing(sqlite3.connect(DB)) as conn, conn:
        conn.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)', (key, now, json.dumps(data, ensure_ascii=False)))
    if use_cloud:
        try:
            cloud.cache_put(key, now, data)
        except cloud.CloudStorageError as exc:
            raise TrendsError(str(exc) + ' Paid API response retained locally; retry with cache enabled.') from None
    return data, datetime.fromtimestamp(now, timezone.utc).isoformat()


def parse_timeseries(payload, names):
    records = []
    query_names = {QUERY_GROUPS[n]: n for n in names}
    for point in payload.get('interest_over_time', {}).get('timeline_data', []):
        ts = pd.to_datetime(point.get('timestamp'), unit='s', utc=True, errors='coerce') if isinstance(point.get('timestamp'), (int,float)) else pd.to_datetime(pd.to_numeric(point.get('timestamp'), errors='coerce'), unit='s', utc=True, errors='coerce')
        if pd.isna(ts):
            continue
        row = {'date': ts.tz_convert(None).normalize()}
        for value in point.get('values', []):
            idx = value.get('query_index')
            name = names[idx] if isinstance(idx, int) and 0 <= idx < len(names) else query_names.get(value.get('query'))
            if not name:
                continue
            raw = str(value.get('value', ''))
            if raw.strip() == '<1':
                row[name] = 0.5  # midpoint approximation, not an observed exact value
            else:
                row[name] = pd.to_numeric(value.get('extracted_value', value.get('value')), errors='coerce')
        records.append(row)
    if not records:
        raise TrendsError('No historical timeline returned.')
    frame = pd.DataFrame(records).set_index('date').sort_index()
    if frame.index.has_duplicates or any(n not in frame for n in names):
        raise TrendsError('Unexpected timeline schema: duplicate dates or missing industries.')
    return frame[names].astype(float)


def align_batches(first, *others):
    """Calibrate each batch against the first using shared anchor observations."""
    parts = [first]
    diagnostics = []
    for batch in others:
        if not first.index.equals(batch.index):
            raise TrendsError('Historical batches returned different dates; cannot safely align.')
        ratios = []
        for anchor in ANCHORS:
            a, b = first[anchor], batch[anchor]
            mask = (a >= 5) & (b >= 5)
            ratios.extend((a[mask] / b[mask]).tolist())
        if len(ratios) < 6:
            raise TrendsError('Too little shared anchor data to compare batches reliably.')
        r = pd.Series(ratios)
        factor = float(r.median())
        spread = float((r - factor).abs().median() / factor)
        diagnostics.append({'scale_factor': factor, 'anchor_pairs': len(r), 'relative_median_deviation': spread})
        parts.append(batch.drop(columns=ANCHORS) * factor)
    combined = pd.concat(parts, axis=1)
    if combined.columns.has_duplicates or set(combined.columns) != set(QUERY_GROUPS):
        raise TrendsError('Aligned batches do not contain exactly the configured keyword groups.')
    combined = combined[list(QUERY_GROUPS)]
    peak = combined.max().max()
    if pd.isna(peak) or peak <= 0:
        raise TrendsError('All historical scores are zero or unavailable.')
    # Align all 40 baskets first. Equal-weight means form a composite, not a union of searches.
    group_scores = combined * (100 / peak)
    industry_scores = pd.DataFrame({industry: group_scores[groups].mean(axis=1, skipna=False) for industry, groups in INDUSTRY_GROUPS.items()})
    industry_peak = industry_scores.max().max()
    if pd.isna(industry_peak) or industry_peak <= 0:
        raise TrendsError('No usable composite industry scores.')
    return industry_scores * (100 / industry_peak), {
        'group_scores': group_scores,
        'batch_diagnostics': diagnostics,
        'anchor_pairs': sum(d['anchor_pairs'] for d in diagnostics),
        'relative_median_deviation': max((d['relative_median_deviation'] for d in diagnostics), default=0),
    }


def to_monthly(series, start, end):
    """Day-weight weekly buckets across calendar months; preserve monthly buckets."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    index = series.index
    if len(index) < 2:
        raise TrendsError('Insufficient timeline observations.')
    cadence = int(pd.Series(index).diff().dropna().dt.days.median())
    if cadence not in (1, 7) and not 27 <= cadence <= 32:
        raise TrendsError(f'Unexpected timeline cadence: {cadence} days.')
    chunks = []
    for i, ts in enumerate(index):
        natural_end = ts + (pd.DateOffset(months=1) if cadence >= 27 else pd.Timedelta(days=cadence))
        boundary = min(natural_end, index[i+1]) if i+1 < len(index) else natural_end
        lo, hi = max(ts, start), min(boundary - pd.Timedelta(days=1), end)
        if lo > hi:
            continue
        dates = pd.date_range(lo, hi, freq='D')
        chunks.append(pd.DataFrame([series.iloc[i].to_dict()] * len(dates), index=dates))
    if not chunks:
        raise TrendsError('No observations in requested date range.')
    daily = pd.concat(chunks).sort_index().reindex(pd.date_range(start, end, freq='D'))
    monthly = daily.resample('MS').mean()
    coverage = daily.notna().resample('MS').sum()
    expected = pd.Series(1, index=daily.index).resample('MS').sum()
    # Do not rank months with missing data for any industry. Zero is a reported low score.
    monthly = monthly.where(coverage.eq(expected, axis=0))
    return monthly


def rank_months(monthly, geo, start, end):
    rows = []
    for month, values in monthly.iterrows():
        partial = month < pd.Timestamp(start) or month + pd.offsets.MonthEnd(0) > pd.Timestamp(end)
        valid = values.notna().all() and values.max() > 0
        row = {'country': COUNTRIES[geo], 'geo': geo, 'month': month.strftime('%Y-%m'), 'status': ('partial' if partial else 'complete') if valid else 'insufficient data'}
        ranked = values.sort_values(ascending=False, kind='stable') if valid else pd.Series(dtype=float)
        # Round only for presentation; flag identical raw scores and report ordering convention.
        row['tied_scores'] = bool(ranked.duplicated().any()) if valid else False
        for i in range(len(INDUSTRIES)):
            row[f'top_{i+1}'] = ranked.index[i] if i < len(ranked) else None
            row[f'score_{i+1}'] = round(float(ranked.iloc[i]), 3) if i < len(ranked) else None
        rows.append(row)
    return pd.DataFrame(rows)


def historical(geo, start=START, end=END, refresh=False):
    end = min(end, datetime.now(timezone.utc).date() - pd.Timedelta(days=1).to_pytimedelta())
    if start >= end:
        raise TrendsError('Select a valid historical period ending no later than yesterday UTC.')
    frames, fetched = [], []
    for names in BATCHES:
        payload, stamp = request_data({'engine':'google_trends', 'data_type':'TIMESERIES', 'geo':geo, 'date':f'{start} {end}', 'q':','.join(QUERY_GROUPS[n] for n in names), 'hl':'en', 'tz':0}, 7*86400, refresh)
        frames.append(parse_timeseries(payload, names))
        fetched.append(stamp)
    series, quality = align_batches(*frames)
    group_native = quality.pop('group_scores').rename_axis('date')
    quality['group_native'] = group_native
    quality['industry_native'] = series.rename_axis('date')
    group_monthly = to_monthly(group_native, start, end)
    group_monthly.index.name = 'month'
    quality['group_monthly'] = group_monthly
    monthly = to_monthly(series, start, end)
    ranks = rank_months(monthly, geo, start, end)
    monthly.index.name = 'month'
    return monthly, ranks, {**quality, 'fetched_at': min(fetched), 'end': str(end)}


def live(geo, hours=24, refresh=False):
    payload, stamp = request_data({'engine':'google_trends_trending_now', 'geo':geo, 'hours':hours, 'hl':'en'}, 600, refresh)
    rows = []
    for item in payload.get('trending_searches', []):
        rows.append({'query':item.get('query'), 'search_volume':item.get('search_volume'), 'increase_percentage':item.get('increase_percentage'), 'active':item.get('active'), 'categories':', '.join(c.get('name','') for c in item.get('categories', [])), 'started_utc':pd.to_datetime(item.get('start_timestamp'), unit='s', utc=True, errors='coerce')})
    df = pd.DataFrame(rows, columns=['query','search_volume','increase_percentage','active','categories','started_utc'])
    return df, stamp
