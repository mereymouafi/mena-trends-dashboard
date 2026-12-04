from datetime import date, datetime, timezone, timedelta
import os
import cloud_storage as cloud
import pandas as pd
import plotly.express as px
import streamlit as st
from config import COUNTRIES, INDUSTRIES, START, END, MIN_DATE, BATCHES, QUERY_GROUPS, INDUSTRY_GROUPS
from trends import historical, live, TrendsError
from gtab_engine import historical_gtab
from serpapi_keys import configured_pool, save_primary_key, use_key_pool, account_diagnostics

st.set_page_config(page_title='MENA Trends Intelligence', page_icon='📊', layout='wide')
# Streamlit may load secrets lazily. Copy only the expected server-side settings.
try:
    for name in ('SUPABASE_URL', 'SUPABASE_SECRET_KEY', 'MENA_CLOUD_DEPLOYMENT', 'SERPAPI_API_KEY',
                 'SERPAPI_API_KEY_FALLBACK_1', 'SERPAPI_API_KEY_FALLBACK_2', 'SERPAPI_API_KEY_FALLBACK_3',
                 'SERPAPI_ALLOW_QUOTA_FAILOVER'):
        if name in st.secrets:
            os.environ[name] = str(st.secrets[name])
except FileNotFoundError:
    pass
st.title('MENA Trends Intelligence')
st.caption('Google Trends via SerpApi · Historical industry research and near-real-time search trends')
if 'history' not in st.session_state:
    st.session_state.history = {}
if 'live_data' not in st.session_state:
    st.session_state.live_data = {}

def csv_download(label, frame, name, key):
    st.download_button(label, frame.to_csv(index=False).encode('utf-8-sig'), name, 'text/csv', key=key)

def new_key_pool():
    return configured_pool()


def show_key_result(pool):
    if pool.events:
        st.caption('Automatic credential failover occurred during this operation.')


with st.sidebar:
    if cloud.cloud_deployment():
        with st.expander('SerpApi API key'):
            st.caption('Hosted app: change API keys in Streamlit Manage app → Settings → Secrets.')
            # MENA_SERPAPI_DIAGNOSTICS_V1
            st.caption(f'Configured unique key slots: {len(configured_pool().slots)}')
            st.caption('Monthly quota failover: ' + ('enabled' if configured_pool().allow_quota_failover else 'disabled'))
            if st.button('Check configured keys', key='serpapi_account_diagnostics'):
                with st.spinner('Checking SerpApi accounts…'):
                    rows = account_diagnostics()
                if rows:
                    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
                else:
                    st.warning('No SerpApi keys configured.')
    else:
        with st.expander('SerpApi API key'):
            with st.form('serpapi_primary_key_settings', clear_on_submit=True):
                entered = st.text_input('API key', type='password', placeholder='Enter your SerpApi key')
                submitted = st.form_submit_button('Save API key')
                if submitted:
                    try:
                        save_primary_key(entered)
                    except (ValueError, RuntimeError) as exc:
                        st.error(str(exc))
                    else:
                        st.success('Primary API key saved. New requests will use it.')
            st.caption('Updates the local .env file. For private, local use only. The saved key is not displayed.')
    st.header('Research controls')
    geo = st.selectbox('Country', list(COUNTRIES), format_func=COUNTRIES.get)
    latest = min(END, datetime.now(timezone.utc).date() - timedelta(days=1))
    start = st.date_input('Start date', START, min_value=MIN_DATE, max_value=latest)
    end = st.date_input('End date', latest, min_value=MIN_DATE, max_value=latest)
    refresh = st.checkbox('Force fresh API request (uses quota)', False)
    method = 'Fast (fixed anchors)'
    advanced = False
    budget = st.number_input('Maximum new HTTP requests per run', min_value=1, max_value=500, value=150, step=10) if advanced else 0
    if advanced:
        st.warning('First G-TAB run can be expensive. Saved banks and completed calibrations are reused for identical country, dates and keyword settings, even after restart. Leave force refresh off to resume. A forced refresh starts a new snapshot.')
    else:
        st.info(f'Fast historical: {len(BATCHES)} base requests per country ({10*len(BATCHES)} for all 10). Live: 1 per country/window. Credential failures may add attempts.')
    st.caption('Dates use UTC. Historical data is capped at yesterday; the current month is provisional.')

hist_tab, live_tab, method_tab = st.tabs(['Historical research', 'Trending now', 'Methodology'])
with hist_tab:
    st.subheader('Historical industry comparison')
    st.caption('Rankings are relative search-interest estimates for selected keyword baskets, not advertising spend or total industry size.')
    col1, col2 = st.columns(2)
    one = col1.button('Fetch selected country', type='primary')
    all_c = col2.button('Fetch all 10 countries', disabled=advanced, help='Use fast mode for bulk fetching.')
    if one or all_c:
        if start >= end:
            st.error('Start date must be before end date.')
        else:
            targets = list(COUNTRIES) if all_c else [geo]
            progress = st.progress(0)
            pool = new_key_pool()
            for i, code in enumerate(targets):
                with st.spinner(f'Loading {COUNTRIES[code]}…'):
                    try:
                        status = st.empty()
                        try:
                            with use_key_pool(pool):
                                if advanced:
                                    result = historical_gtab(code, start, end, refresh, int(budget), status.caption)
                                else:
                                    result = historical(code, start, end, refresh)
                            st.session_state.history[(code, start, end, method)] = result
                        finally:
                            status.empty()
                    except TrendsError as exc:
                        st.error(f'{COUNTRIES[code]}: {exc}')
                progress.progress((i+1)/len(targets))
            show_key_result(pool)
    result = st.session_state.history.get((geo, start, end, method))
    if result:
        monthly, ranks, quality = result
        completed = ranks[ranks.status == 'complete']
        valid_monthly = monthly.loc[monthly.index.strftime('%Y-%m').isin(completed.month)]
        c1, c2, c3 = st.columns(3)
        c1.metric('Complete ranked months', len(completed))
        c2.metric('Industries', len(INDUSTRIES))
        c3.metric('Most frequent #1', completed.top_1.mode().iloc[0] if not completed.empty else 'N/A')
        if advanced:
            st.caption(f"Original G-TAB 0.8 · {quality['bank_size']} anchors · {quality['calibrated']}/40 calibrated baskets · {quality['http_attempts']} new HTTP attempts · Earliest data: {quality['fetched_at']}")
            st.caption(f"Anchor bank: {'reused' if quality['bank_reused'] else 'newly built'} · Saved calibrated baskets reused: {quality['reused_queries']}/40 · Response cache hits: {quality['cache_hits']}")
            if quality['calibrated'] < len(QUERY_GROUPS):
                st.warning('Some baskets could not be calibrated. Missing industries are not assigned invented scores; complete ten-industry rankings are withheld.')
            with st.expander('G-TAB calibration report and rounding bounds', expanded=quality['calibrated'] < len(QUERY_GROUPS)):
                st.dataframe(quality['report'], hide_index=True, use_container_width=True)
                st.caption('Bounds cover the published rounding model (widened for explicit <1 values), not sampling or keyword-selection uncertainty. Upper bounds may exceed 100 after scaling.')
                csv_download('Download calibration report', quality['report'], f'{geo}_gtab_report.csv', 'gtab_report')
                for label, key in [('Industry lower','industry_lower'),('Industry upper','industry_upper'),('Subcategory lower','group_lower'),('Subcategory upper','group_upper')]:
                    csv_download(f'Download {label.lower()} rounding bounds', quality[key].reset_index(), f'{geo}_{key}.csv', key)
            if (ranks['leader_separated_by_rounding_bounds'] == False).any():
                st.warning('Some monthly leaders overlap another industry’s rounding bounds. Treat their order as uncertain.')
        else:
            st.caption(f"Earliest batch fetched: {quality['fetched_at']} · Anchor pairs: {quality['anchor_pairs']} · Worst batch median alignment deviation: {quality['relative_median_deviation']:.1%}")
            if quality['relative_median_deviation'] > .15:
                st.warning('Anchor observations disagree noticeably. Treat rankings as low confidence.')
        native = quality.get('industry_native')
        cadence = None
        if native is not None and len(native) >= 2:
            cadence = native.index.to_series().diff().dropna().dt.days.median()
        native_label = 'Daily' if cadence == 1 else 'Weekly' if cadence == 7 else None
        choices = ['Monthly'] + ([native_label] if native_label else [])
        resolution = st.radio('Chart time resolution', choices, horizontal=True,
                              key='historical_resolution_' + '_'.join(choices))
        if native_label != 'Daily':
            st.info('Daily data is not available in this response. Select a shorter date range (for example the last 90 days) and fetch that period to see daily points. Weekly or monthly points are never converted into fake daily observations.')
        if resolution == 'Monthly':
            plot_frame, xcol = monthly, 'month'
            date_format = '%b %Y'
        else:
            plot_frame, xcol = native, 'date'
            date_format = '%d %b %Y'
            st.caption('Native Google Trends observation intervals, calibrated within the selected country and period. ' + ('Dates are UTC days.' if resolution == 'Daily' else 'Dates identify the start of each weekly bucket, not a single day’s interest.'))
        if plot_frame.notna().any().any():
            fig = px.line(plot_frame.reset_index(), x=xcol, y=list(INDUSTRIES),
                          labels={'value':'Relative interest (0–100)', 'variable':'Industry', xcol:'Date' if xcol=='date' else 'Month'},
                          title=f'{COUNTRIES[geo]} — {resolution.lower()} search interest')
            fig.update_xaxes(hoverformat=date_format, tickformat=date_format)
            fig.update_traces(connectgaps=False)
            st.plotly_chart(fig, use_container_width=True)
        if resolution != 'Monthly':
            csv_download(f'Download {resolution.lower()} industry scores', plot_frame.reset_index(), f'{geo}_{resolution.lower()}_scores.csv', 'native_scores')
            if advanced:
                for label, key in [('Lower', 'industry_native_lower'), ('Upper', 'industry_native_upper')]:
                    csv_download(f'Download {resolution.lower()} {label.lower()} rounding bounds', quality[key].reset_index(), f'{geo}_{resolution.lower()}_{label.lower()}_bounds.csv', key)
        st.caption('The rankings and summary below remain monthly, regardless of chart resolution.')
        if not completed.empty:
            summary = pd.DataFrame({'industry':valid_monthly.columns, 'mean_interest':valid_monthly.mean().values, 'monthly_std':valid_monthly.std().values, 'months_ranked_first': [int((completed.top_1 == k).sum()) for k in valid_monthly.columns]})
            summary = summary.sort_values('mean_interest', ascending=False)
            a,b = st.columns(2)
            a.plotly_chart(px.bar(summary, x='mean_interest', y='industry', orientation='h', title='Average interest — complete months'), use_container_width=True)
            b.plotly_chart(px.bar(summary, x='months_ranked_first', y='industry', orientation='h', title='Months ranked first'), use_container_width=True)
            st.dataframe(summary.round(2), hide_index=True, use_container_width=True)
        if (ranks.status != 'complete').any():
            st.warning('Partial or insufficient months are labeled in the export. A partial month is excluded from annual summaries.')
        with st.expander('Detailed subcategory trends (40 keyword baskets)'):
            group_view = quality.get('group_monthly' if resolution == 'Monthly' else 'group_native')
            if group_view is not None:
                industry = st.selectbox('Industry to explore', list(INDUSTRIES), key='detail_industry')
                details = group_view[INDUSTRY_GROUPS[industry]].rename(columns=lambda c: c.split(' / ', 1)[1])
                st.caption('Subcategory scores share a separate 0–100 scale across all 40 baskets within the selected country and period.')
                detail_fig = px.line(details.reset_index(), x=xcol, y=list(details.columns), labels={'value':'Relative search interest','variable':'Subcategory'})
                detail_fig.update_xaxes(hoverformat=date_format, tickformat=date_format)
                detail_fig.update_traces(connectgaps=False)
                st.plotly_chart(detail_fig, use_container_width=True)
                st.dataframe(details.reset_index(), hide_index=True, use_container_width=True)
                csv_download(f'Export all 40 {resolution.lower()} subcategory scores', group_view.reset_index(), f'{geo}_{resolution.lower()}_subcategory_scores.csv', 'group_export')
        st.subheader('Top ten by month')
        st.dataframe(ranks, hide_index=True, use_container_width=True)
        csv_download('Download monthly rankings', ranks, f'{geo}_monthly_top10.csv', 'rank_one')
        csv_download('Download all monthly scores', monthly.reset_index(), f'{geo}_monthly_scores.csv', 'scores_one')
    else:
        st.info('Click Fetch selected country to load historical Google Trends data.')
    available = [(code,r) for key,r in st.session_state.history.items() if len(key)==4 for code,s,e,m in [key] if (s,e,m)==(start,end,method)]
    if available:
        st.divider()
        st.subheader(f'Combined export · {len(available)}/10 countries loaded')
        combined = pd.concat([r[1] for _,r in available], ignore_index=True)
        csv_download('Download all country-month rankings', combined, 'mena_monthly_top10.csv', 'rank_all')
        scores = pd.concat([r[0].reset_index().assign(geo=code, country=COUNTRIES[code]) for code,r in available], ignore_index=True)
        csv_download('Download all country-month scores', scores, 'mena_monthly_scores.csv', 'scores_all')
        complete = combined[combined.status == 'complete']
        if not complete.empty:
            wins = complete.groupby(['country','top_1']).size().rename('months_ranked_first').reset_index()
            st.plotly_chart(px.bar(wins, x='country', y='months_ranked_first', color='top_1', title='Frequency of #1 industry by country (complete months)', labels={'top_1':'Industry'}), use_container_width=True)
        st.caption('Do not compare raw 0–100 scores across countries: each country has an independent reference scale.')

with live_tab:
    st.subheader('Near-real-time trending searches')
    hours = st.selectbox('Time window', [4,24,48,168], index=1, format_func=lambda h:f'Last {h} hours')
    auto = st.checkbox('Automatically refresh this selected country every 10 minutes (uses API quota)', False)
    active = st.checkbox('Active trends only', True)
    @st.fragment(run_every='10m' if auto else None)
    def live_panel():
        key = (geo, hours)
        clicked = st.button('Load / refresh live trends', type='primary')
        if clicked or auto:
            pool = new_key_pool()
            try:
                with use_key_pool(pool):
                    st.session_state.live_data[key] = live(geo, hours, refresh=refresh if clicked else False)
            except TrendsError as exc:
                st.error(str(exc))
            show_key_result(pool)
        if key not in st.session_state.live_data:
            st.info('Load trending searches for the selected country.')
            return
        data, stamp = st.session_state.live_data[key]
        st.caption(f'Retrieved at {stamp} · Google Trends Trending Now, not historical industry demand.')
        shown = data[data.active == True] if active else data  # noqa: E712
        st.metric('Matching trending searches', len(shown))
        if shown.empty:
            st.info('No matching trends returned.')
        else:
            st.dataframe(shown.sort_values('search_volume', ascending=False, na_position='last'), hide_index=True, use_container_width=True)
            categories = shown.assign(category=shown.categories.str.split(', ')).explode('category')
            categories = categories[categories.category != '']
            if not categories.empty:
                counts = categories.groupby('category').size().rename('trending_queries').reset_index().sort_values('trending_queries', ascending=False)
                st.plotly_chart(px.bar(counts, x='category', y='trending_queries', title='Google categories among current trends (multi-label counts)'), use_container_width=True)
            csv_download('Export live trends', shown, f'{geo}_live_{hours}h.csv', 'live_export')
    live_panel()
    st.warning('Live search volumes are approximate. Auto refresh operates only while the dashboard session is open; turn it off to conserve quota.')

with method_tab:
    st.subheader('Source and methodology')
    st.markdown('Historical source: [SerpApi Interest Over Time](https://serpapi.com/google-trends-interest-over-time). Live source: [SerpApi Trending Now](https://serpapi.com/google-trends-trending-now). Both retrieve Google Trends data.')
    st.dataframe(pd.DataFrame(list(QUERY_GROUPS.items()), columns=['Industry / Subcategory','Search-term basket (OR)']), hide_index=True, use_container_width=True)
    st.markdown('''- Original G-TAB mode uses the installed EPFL gtab 0.8 package to construct an anchor bank and run its binary-search calibration. Our SerpApi transport and scope-specific candidate selection are adaptations. The fast method's initial 13 batches seed the candidate popularity order. Up to 24 candidates are selected from the 40 measured baskets. A completed bank and each successful calibration are saved locally for the exact scope; reuse preserves the original data snapshot until force refresh. First-time builds still require multiple requests. See Robert West, Calibration of Google Trends Time Series (CIKM 2020): https://arxiv.org/abs/2007.13861.
- In fast mode, forty keyword baskets (four per industry, eight terms per basket) are fetched in 13 requests, repeating Dining and Clothing as anchors.
- In fast mode, each subsequent batch is rescaled against the first using the median ratio of shared scores at least 5 in both batches, then the four aligned baskets for each industry are averaged equally. The ten composite series are rescaled together to a within-country maximum of 100. Overlapping searches may be represented in more than one basket, so the result is a composite index, not unique search volume. Alignment is approximate because Google Trends is sampled and rounded.
- The chart can display the original daily or weekly observation cadence when returned by Google Trends, without synthesizing daily points from weekly data. Monthly rankings remain unchanged.
- Daily/weekly intervals are allocated to calendar months by covered days; monthly intervals are kept. Gaps are not silently filled. In fast mode, <1 is approximated as 0.5. In G-TAB mode, <1 is passed as integer zero with its upper rounding bound widened. Neither is an exact observation.
- Top ten uses descending unrounded score; ties are flagged and resolved by configured order. Months missing any industry or all-zero months are not ranked. Current/edge months are marked partial.
- Scores measure selected search terms, not all activity in an industry. Averages do not prove stable demand, spending, or sponsorship willingness. Country indices are independently normalized.
- No sample or fabricated data is shown in the dashboard. A real API key is required for uncached data.''')
