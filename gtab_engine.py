"""Original G-TAB bank building + binary search, integrated with the existing dashboard.
See Robert West, Calibration of Google Trends Time Series, CIKM 2020.
https://github.com/epfl-dlab/GoogleTrendsAnchorBank
"""
import hashlib
import shutil
import uuid
from gtab_store import digest, atomic_bytes, save_json, read_json, exists
from cloud_storage import CloudStorageError
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from unittest.mock import patch

import numpy as np
import pandas as pd
from config import BATCHES, COUNTRIES, INDUSTRY_GROUPS, QUERY_GROUPS, START, END
from trends import TrendsError, parse_timeseries, align_batches, to_monthly, rank_months
from gtab_adapter import RequestBudget, SerpApiTrendReq, AdapterError

ROOT = Path(__file__).resolve().parent / 'gtab_data'
LOCK = RLock()  # original library patch is process-global; serialize calls


def choose_candidates(peaks, count=24):
    """Scope-specific pilot candidates ordered by measured popularity, not industry names."""
    peaks = peaks.dropna()
    peaks = peaks[peaks > 0].sort_values(ascending=False)
    if len(peaks) < 9:
        raise AdapterError('Too few nonzero keyword baskets to build a G-TAB bank.')
    # Pick log-spaced levels, retaining the high/low extremes and filling duplicate slots.
    count = min(count, len(peaks))
    logs = np.log(peaks.to_numpy())
    chosen = {int(np.argmin(abs(logs - x))) for x in np.linspace(logs[0], logs[-1], count)}
    for idx in np.linspace(0, len(peaks)-1, len(peaks)).astype(int):
        if len(chosen) >= count:
            break
        chosen.add(int(idx))
    return [peaks.index[i] for i in sorted(chosen)]


def candidate_names(budget, geo, start, end):
    frames = []
    for names in BATCHES:
        payload = budget.fetch(dict(engine='google_trends', data_type='TIMESERIES', geo=geo,
                                    date=f'{start} {end}', q=','.join(QUERY_GROUPS[n] for n in names), hl='en', tz=0))
        frames.append(parse_timeseries(payload, names))
    _, quality = align_batches(*frames)
    return choose_candidates(quality['group_scores'].max())


def validate_bank(engine):
    bank = engine.anchor_bank_full
    required = ['max_ratio','max_ratio_lo','max_ratio_hi']
    if len(bank) < 2 or not bank.index.is_unique or any(c not in bank for c in required):
        raise AdapterError('Original G-TAB returned an incomplete anchor bank.')
    values = bank[required].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values <= 0).any():
        raise AdapterError('G-TAB anchor ratios are invalid or disconnected.')
    if (bank.max_ratio_lo > bank.max_ratio + 1e-10).any() or (bank.max_ratio_hi < bank.max_ratio - 1e-10).any():
        raise AdapterError('G-TAB anchor bounds are inconsistent.')
    if not bank.max_ratio.is_monotonic_decreasing:
        raise AdapterError('G-TAB anchor bank is not ordered for binary search.')


def unpack_result(output, transport, query):
    if not isinstance(output, dict) or 'ts_timestamp' not in output:
        return None
    frame = pd.DataFrame({'estimate':output['ts_max_ratio'], 'lower':output['ts_max_ratio_lo'],
                          'upper':output['ts_max_ratio_hi']}, index=pd.to_datetime(output['ts_timestamp'])).sort_index()
    # Upstream treats integer zero as <0.5. A displayed <1 has wider censoring.
    # Widen that observation's upper bound to cover 0–1, leaving point estimate unchanged.
    flags = transport.last_censored
    if flags is not None and query in flags:
        censored = flags[query].reindex(frame.index)
        if censored.isna().any():
            raise AdapterError('Censoring flags do not match calibrated dates.')
        frame.loc[censored, 'upper'] *= 2
    if frame.index.has_duplicates or not np.isfinite(frame.to_numpy()).all() or (frame < 0).any().any():
        raise AdapterError('Invalid calibrated time series.')
    if (frame.lower > frame.estimate + 1e-10).any() or (frame.upper < frame.estimate - 1e-10).any():
        raise AdapterError('Invalid G-TAB rounding bounds.')
    return frame


def summarize(series, geo, start, end):
    if not series:
        raise TrendsError('No baskets could be calibrated. Use the fast method or another period.')
    idx = next(iter(series.values())).index
    for frame in series.values():
        if not idx.equals(frame.index):
            raise TrendsError('Calibrated timelines have different dates.')
    groups = {k:pd.DataFrame({name:series[name][k] if name in series else pd.Series(np.nan,index=idx)
                              for name in QUERY_GROUPS}, index=idx) for k in ['estimate','lower','upper']}
    industries = {k:pd.DataFrame({name:frame[baskets].mean(axis=1,skipna=False)
                  for name,baskets in INDUSTRY_GROUPS.items()}) for k,frame in groups.items()}
    group_peak = groups['estimate'].max().max()
    industry_peak = industries['estimate'].max().max()
    if not np.isfinite(industry_peak) or industry_peak <= 0 or group_peak <= 0:
        raise TrendsError('No complete industry has usable calibrated search interest.')
    gn = {k:(frame*100/group_peak).rename_axis('date') for k,frame in groups.items()}
    inn = {k:(frame*100/industry_peak).rename_axis('date') for k,frame in industries.items()}
    gm = {k:to_monthly(frame,start,end) for k,frame in gn.items()}
    im = {k:to_monthly(frame,start,end) for k,frame in inn.items()}
    monthly = im['estimate']
    ranks = rank_months(monthly,geo,start,end)
    # Suppress a claim of a clear #1 when rounding ranges overlap.
    flags = []
    for m,row in monthly.iterrows():
        if row.isna().any() or row.max() <= 0:
            flags.append(None)
            continue
        leader = row.idxmax()
        flags.append(bool(im['lower'].loc[m,leader] > im['upper'].loc[m].drop(leader).max()))
    ranks['leader_separated_by_rounding_bounds'] = flags
    for frame in [*gm.values(),*im.values()]:
        frame.index.name = 'month'
    return monthly,ranks,dict(group_monthly=gm['estimate'],group_lower=gm['lower'],group_upper=gm['upper'],
                              industry_lower=im['lower'],industry_upper=im['upper'],
                              industry_native=inn['estimate'],group_native=gn['estimate'],
                              industry_native_lower=inn['lower'],industry_native_upper=inn['upper'],
                              group_native_lower=gn['lower'],group_native_upper=gn['upper'])


def scope_snapshot(geo, start, end, refresh):
    # A bank is only valid for identical geography, time window, query baskets and settings.
    scope = digest({'schema': 2, 'gtab': '0.8', 'geo': geo, 'start': str(start), 'end': str(end),
                    'queries': QUERY_GROUPS, 'batches': BATCHES, 'candidate_count': 24,
                    'threshold': 10, 'search': 'web', 'hl': 'en', 'tz': 0})
    folder = ROOT / f'{geo}_{start}_{end}_{scope[:16]}'
    pointer = folder / 'active.json'
    if refresh or not exists(pointer):
        # A refresh starts a new generation, without destroying an older completed snapshot.
        generation = uuid.uuid4().hex
        snapshot = folder / generation
        snapshot.mkdir(parents=True)
        save_json(snapshot / 'settings.json', {'force_fresh': bool(refresh)})
        save_json(pointer, {'generation': generation})
    else:
        generation = read_json(pointer)['generation']
        if len(generation) != 32 or any(c not in '0123456789abcdef' for c in generation):
            raise AdapterError('Invalid snapshot pointer. Force a fresh run to rebuild.')
        snapshot = folder / generation
    settings = read_json(snapshot / 'settings.json')
    return snapshot, settings['force_fresh']


def save_checkpoint(path, frame, stamp, bank_hash):
    if frame is None:
        return  # Failed calibration can be retried; don't freeze a missing result.
    save_json(path, {'bank_hash': bank_hash, 'stamp': stamp,
                     'dates': [d.isoformat() for d in frame.index],
                     'values': frame[['estimate','lower','upper']].to_numpy().tolist()})


def load_checkpoint(path, bank_hash):
    if not exists(path):
        return None, None
    record = read_json(path)
    if record['bank_hash'] != bank_hash:
        return None, None
    frame = pd.DataFrame(record['values'], index=pd.to_datetime(record['dates']),
                         columns=['estimate','lower','upper'], dtype=float)
    if (frame.empty or frame.index.has_duplicates or not frame.index.is_monotonic_increasing
        or not np.isfinite(frame.to_numpy()).all() or (frame < 0).any().any()
        or (frame.lower > frame.estimate + 1e-10).any()
        or (frame.upper < frame.estimate - 1e-10).any()):
        raise AdapterError('Invalid saved calibration. Force a fresh run to rebuild.')
    return frame, record['stamp']


def historical_gtab(geo, start=START, end=END, refresh=False, max_requests=150, progress=None):
    if geo not in COUNTRIES or start >= end or end > END:
        raise TrendsError('Select a valid historical date range and country.')
    try:
        import gtab
    except ImportError:
        raise TrendsError('Install gtab==0.8 using requirements.txt.') from None
    results, report = {}, []
    ROOT.mkdir(exist_ok=True)
    try:
        with LOCK:
            snapshot, force_fresh = scope_snapshot(geo,start,end,refresh)
            budget = RequestBudget(max_requests, force_fresh, snapshot=snapshot)
            manifest = snapshot / 'bank.json'
            bank_file = snapshot / 'anchorbank.tsv'
            reused_bank = exists(manifest) and exists(bank_file)
            if reused_bank:
                meta = read_json(manifest)
                if hashlib.sha256(bank_file.read_bytes()).hexdigest() != meta['sha256']:
                    raise AdapterError('Saved bank failed integrity check. Force a fresh run to rebuild.')
                candidates = meta['candidates']
                budget.stamps.append(meta['stamp'])
                if progress: progress('Loading saved anchor bank — no new bank requests')
            else:
                if progress: progress('Selecting reference candidates (resuming cached requests where available)')
                candidates = [QUERY_GROUPS[n] for n in candidate_names(budget,geo,start,end)]
            with TemporaryDirectory(dir=ROOT) as tmp, pd.option_context('mode.copy_on_write',False), patch('gtab.core.TrendReq',lambda **kw:SerpApiTrendReq(budget,**kw)):
                engine = gtab.GTAB(dir_path=str(Path(tmp)/'bank'),from_cli=True)
                candidate_file = Path(engine.dir_path)/'data'/'mena_candidates.txt'
                candidate_file.write_text('\n'.join(candidates)+'\n',encoding='utf-8')
                engine.ANCHOR_CANDIDATES = candidates
                engine.set_hitraffic([])
                engine.HITRAFFIC = []
                engine.set_options(pytrends_config={'geo':geo,'timeframe':f'{start} {end}'},
                                   gtab_config={'anchor_candidates_file':candidate_file.name,
                                                'num_anchor_candidates':len(candidates),'num_anchors':len(candidates), 'sleep':0})
                try:
                    filename = 'google_anchorbank_'+engine._make_file_suffix()+'.tsv'
                    upstream_file = Path(engine.dir_path)/'output'/'google_anchorbanks'/filename
                    if reused_bank:
                        shutil.copyfile(bank_file,upstream_file)
                    else:
                        if progress: progress(f'Building original G-TAB bank ({len(candidates)} candidates; first run can be slow)')
                        engine.create_anchorbank(verbose=False)
                        if getattr(engine,'_error_flag',False):
                            raise AdapterError('G-TAB flagged an inconsistent anchor bank.')
                    engine.set_active_gtab(filename)
                    validate_bank(engine)
                    # Loading an upstream bank also loads its stored options. Keep transport delay disabled.
                    engine.CONFIG['GTAB']['sleep'] = 0
                    bank_size = len(engine.anchor_bank_full)
                    bank_hash = hashlib.sha256(upstream_file.read_bytes()).hexdigest()
                    if not reused_bank:
                        atomic_bytes(bank_file,upstream_file.read_bytes())
                        save_json(manifest, {'sha256':bank_hash,'candidates':candidates,
                                              'stamp':min(budget.stamps) if budget.stamps else 'unknown'})
                    reused_queries = 0
                    for i,(name,query) in enumerate(QUERY_GROUPS.items(),1):
                        if progress: progress(f'Calibrating {i}/40: {name} ({budget.used}/{budget.limit} new HTTP attempts)')
                        path = snapshot / 'calibrated' / (digest(query)+'.json')
                        frame, stamp = load_checkpoint(path,bank_hash)
                        if frame is not None:
                            reused_queries += 1
                            budget.stamps.append(stamp)
                        else:
                            output = engine.new_query(query,thresh=10,verbose=False,complete=False)
                            frame = unpack_result(output,engine.pytrends,query)
                            if frame is not None:
                                save_checkpoint(path,frame,min(budget.stamps) if budget.stamps else 'unknown',bank_hash)
                        if frame is not None:
                            results[name] = frame
                        report.append({'subcategory':name,'status':'calibrated' if frame is not None else 'not calibrated',
                                       'mean_ratio':frame.estimate.mean() if frame is not None else np.nan})
                finally:
                    log = getattr(engine,'_log_con',None)
                    if log is not None and not log.closed:
                        log.close()
    except (AdapterError, CloudStorageError) as exc:
        raise TrendsError(str(exc)) from None
    except TrendsError:
        raise
    except Exception as exc:
        raise TrendsError(f'Original G-TAB could not finish ({type(exc).__name__}). Saved responses and completed calibrations are retained. Keep the same dates and turn off force refresh to resume.') from None
    monthly,ranks,quality = summarize(results,geo,start,end)
    quality.update(method='Original G-TAB 0.8',report=pd.DataFrame(report),bank_size=bank_size,
                   calibrated=len(results),http_attempts=budget.used,cache_hits=budget.cache_hits,
                   bank_reused=reused_bank,reused_queries=reused_queries,
                   fetched_at=min(budget.stamps) if budget.stamps else 'unknown',end=str(end))
    return monthly,ranks,quality
