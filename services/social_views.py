"""Social feature panels rendered inside the main Streamlit application."""
import json
import pandas as pd
import streamlit as st
from config import INDUSTRIES
from services.social_trends import instagram, tiktok, hashtag_counts, classify, SocialTrendsError

def render_instagram():
    st.subheader('Instagram Trends')
    st.caption('Public Explore snapshot via Apify · no keyword required')
    st.warning('Country is a localization setting, not proof of post origin. This is a sample, not an official nationwide ranking or a fixed date-range report.')
    country = st.selectbox('Country', ['Saudi Arabia','United Arab Emirates'], key='ig_country')
    limit = st.slider('Maximum posts per run',1,50,5,key='ig_limit')
    st.caption('Each fetch starts a potentially billable run. Start with a small sample.')
    key = ('instagram',country,limit)
    if 'social_snapshots' not in st.session_state:
        st.session_state.social_snapshots = {}
    if st.button('Discover / refresh Instagram trends',type='primary'):
        with st.spinner('Collecting public Explore posts…'):
            try:
                st.session_state.social_snapshots[key] = instagram(country,limit)
            except SocialTrendsError as exc:
                st.error(str(exc))
    snapshot = st.session_state.social_snapshots.get(key)
    if snapshot is not None:
        rows, fetched = snapshot
        st.caption(f'Collected {fetched} UTC · {len(rows)} returned rows')
        valid = [r for r in rows if r.get('post_id') or r.get('post_url') or r.get('shortcode')]
        if not valid:
            st.warning('No usable posts returned. Check the actor run in Apify Console.')
        else:
            df = pd.DataFrame(valid)
            st.metric('Posts in sample',len(valid))
            st.subheader('Most frequent hashtags in sample')
            tags = hashtag_counts(valid)
            if not tags.empty:
                st.bar_chart(tags.head(15).set_index('hashtag')['posts_in_sample'])
                st.dataframe(tags,hide_index=True)
            else:
                st.info('No hashtags available.')
            st.subheader('Industry signals — keyword-based estimates')
            st.caption('Uses the same keyword baskets as Google Trends. Posts can match multiple industries; unmatched posts remain unclassified.')
            st.bar_chart(classify(valid,INDUSTRIES).set_index('industry')['matching_posts'])
            st.subheader('Explore posts and Reels')
            fields = ['post_type','owner_username','explore_section','explore_topic','caption','view_count','play_count','like_count','comment_count','published_at','post_url']
            table = df[[c for c in fields if c in df]].copy()
            if 'play_count' in table:
                table['play_count'] = pd.to_numeric(table['play_count'],errors='coerce')
                table = table.sort_values('play_count',ascending=False,na_position='last')
            st.dataframe(table,hide_index=True,use_container_width=True)
            st.download_button('Download posts CSV',df.to_csv(index=False).encode('utf-8-sig'),'instagram_posts.csv','text/csv')
        st.download_button('Download raw JSON',json.dumps({'country':country,'fetched_at':fetched,'items':rows},ensure_ascii=False,indent=2,default=str),'instagram_snapshot.json','application/json')


def render_tiktok():
    st.subheader('TikTok Trends')
    st.caption('TikTok Creative Center hashtag rankings via Apify · no keyword required')
    markets = {'SA':'Saudi Arabia','AE':'United Arab Emirates','EG':'Egypt'}
    country = st.selectbox('Country',list(markets),format_func=markets.get,key='tt_country')
    period = st.selectbox('Period (days)',[7,30,90],key='tt_period')
    limit = st.slider('Maximum returned results',1,50,10,key='tt_limit')
    st.info('This provider supports hashtag rankings in these markets, not top-video rankings. Public results may be limited to only a few hashtags.')
    st.caption('Each fetch starts a potentially billable run.')
    key = ('tiktok',country,period,limit)
    if 'social_snapshots' not in st.session_state:
        st.session_state.social_snapshots = {}
    if st.button('Discover / refresh TikTok trends',type='primary'):
        with st.spinner('Collecting TikTok hashtags…'):
            try:
                st.session_state.social_snapshots[key] = tiktok(country,period,limit)
            except SocialTrendsError as exc:
                st.error(str(exc))
    snapshot = st.session_state.social_snapshots.get(key)
    if snapshot is not None:
        rows, fetched = snapshot
        st.caption(f'Collected {fetched} UTC · {len(rows)} returned rows')
        if not rows:
            st.warning('No results. Check the run in Apify Console.')
        else:
            df = pd.json_normalize(rows)
            st.subheader('Returned hashtag rankings and metrics')
            # Preserve provider fields and ranks rather than inventing values.
            if 'rank' in df:
                df = df.assign(rank=pd.to_numeric(df['rank'],errors='coerce')).sort_values('rank',na_position='last')
            st.dataframe(df,hide_index=True,use_container_width=True)
            st.download_button('Download CSV',df.to_csv(index=False).encode('utf-8-sig'),'tiktok_hashtags.csv','text/csv')
            st.download_button('Download raw JSON',json.dumps({'country':country,'period':period,'fetched_at':fetched,'items':rows},ensure_ascii=False,indent=2,default=str),'tiktok_snapshot.json','application/json')


