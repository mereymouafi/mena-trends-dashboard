import os
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
import re
import pandas as pd
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / '.env')

class SocialTrendsError(Exception):
    pass


def fetch(actor, inputs, limit):
    token = os.getenv('APIFY_API_TOKEN', '').strip()
    if not token:
        raise SocialTrendsError('Set APIFY_API_TOKEN in your existing .env file.')
    try:
        from apify_client import ApifyClient
        client = ApifyClient(token)
        run = client.actor(actor).call(run_input=inputs, timeout_secs=180, wait_secs=190)
        if not run or run.get('status') != 'SUCCEEDED':
            raise SocialTrendsError('Actor did not complete successfully. Check Apify Console → Runs before retrying; a run may consume credits even if it fails.')
        rows = list(client.dataset(run['defaultDatasetId']).iterate_items(limit=limit))
    except SocialTrendsError:
        raise
    except ImportError:
        raise SocialTrendsError('Install apify-client in your virtual environment.') from None
    except Exception as exc:
        # Do not expose request URLs, tokens, or private headers in the UI.
        raise SocialTrendsError(f'Apify request failed ({type(exc).__name__}). Check your token, credits and Apify Console → Runs before retrying.') from None
    return rows, datetime.now(timezone.utc).isoformat(timespec='seconds')


def instagram(country, limit):
    return fetch('agentx/instagram-trending-scraper', {'country':country,'max_results':limit}, limit)


def tiktok(country, period, limit):
    return fetch('istmobot/tiktok-trends-scraper', {'type':'hashtags','countryCodes':[country],'period':str(period),'maxItems':limit}, limit)


def hashtag_counts(rows):
    counts = Counter()
    for row in rows:
        tags = row.get('hashtags') or []
        if isinstance(tags, str):
            tags = re.findall(r'#?([\w\u0300-\u036f]+)', tags)
        if not isinstance(tags, list):
            tags = []
        tags = [t for t in tags if isinstance(t, str)]
        tags += re.findall(r'#([\w\u0300-\u036f]+)', str(row.get('caption') or ''))
        unique = {t.strip().lstrip('#').casefold() for t in tags if t.strip().lstrip('#')}
        counts.update(unique)
    return pd.DataFrame([{'hashtag':'#'+t,'posts_in_sample':n} for t,n in counts.most_common()], columns=['hashtag','posts_in_sample'])


def classify(rows, industries):
    # Transparent baseline, not an AI model or platform-wide industry ranking.
    results = []
    for row in rows:
        text = ' '.join(str(row.get(k) or '') for k in ('caption','explore_section','explore_topic','hashtags')).casefold()
        matches = [name for name,basket in industries.items() if any(re.search(r'(?<!\w)'+re.escape(term.strip().casefold())+r'(?!\w)',text) for term in basket.split('+') if term.strip())]
        results.append(matches or ['Unclassified'])
    counts = Counter(name for labels in results for name in labels)
    return pd.DataFrame([{'industry':name,'matching_posts':counts[name]} for name in [*industries,'Unclassified']], columns=['industry','matching_posts']).sort_values('matching_posts',ascending=False)
