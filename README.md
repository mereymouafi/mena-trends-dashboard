# MENA Trends Intelligence

Python + Streamlit dashboard using SerpApi to retrieve Google Trends data. No GPU needed.

## Run on Windows (PowerShell)

Install Python 3.11 or 3.12, unzip this folder, open it in VS Code, then run:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Get a SerpApi key at https://serpapi.com/manage-api-key and set `SERPAPI_API_KEY=YOUR_KEY` in `.env`. Never commit or share the key.

```powershell
.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local URL displayed by Streamlit (usually http://localhost:8501). On macOS/Linux use `python3 -m venv .venv`, `.venv/bin/python` instead of the Windows path, and `cp .env.example .env`.

## Use

1. Select Saudi Arabia. Fetch selected country (2 historical API requests).
2. Inspect monthly rankings, historical charts, mean and variability, anchor alignment diagnostics.
3. Fetch all 10 countries (up to 20 historical requests; cached requests are reused). Download the combined rankings or all scores CSVs.
4. Open Trending now and load the selected country for 4, 24, 48 or 168 hours. Optional 10-minute refresh while the page is open uses quota. Leave auto refresh off on a limited plan.

Defaults: Jan 1, 2022 through Dec 31, 2026, bounded by yesterday UTC. Once the entire period has elapsed, there are 600 country-months in scope, subject to available data. Until then the current month is partial and future months are not invented. Data can be delayed by Google. The end of a returned bucket is assumed from its cadence, so even complete calendar months may still be revised by Google.

## Files

- `app.py`: Streamlit UI, charts, downloads.
- `config.py`: ten countries, eight editable multilingual search-term baskets.
- `trends.py`: HTTP API integration, SQLite disk cache, parsing, normalization, monthly rankings.
- `tests/test_trends.py`: synthetic unit tests for the processing logic (not real Google data).
- `.env.example`: API key template.

## Important limits

SerpApi is a third-party service, not Google's official API. See https://serpapi.com/google-trends-api and https://serpapi.com/google-trends-trending-now. The maximum five comparisons per request requires two batches; two shared anchor terms align their scales approximately. Search indices are relative and cannot be used as absolute volumes or directly compared across countries. The keyword baskets are research choices, not official industry classifications. Low signal or missing values can prevent ranking; no data is fabricated. Weekly-to-monthly conversion is a day-weighted approximation, not an official monthly series. The current month is excluded from complete-month summaries. Live search volumes are approximate and not market sizes. API availability, country support, pricing and quota can change. A real API key is needed to verify the end-to-end integration; offline tests are not live API tests.

Cache is local SQLite (`trends_cache.sqlite3`), seven-day TTL for historical requests, ten minutes for live. Forced refresh bypasses cache and uses quota. Historical cache keys include the date range, so changing the end date can require new requests. Automatic live refresh is session-based, not a background server job. The app is meant for local single-user use; production deployment should add authentication, central secret management, request limits and a scheduled collector.

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```
