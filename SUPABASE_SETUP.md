# Supabase persistence update

This is an overlay for the last Streamlit single-key update. Copy these files into the root of your existing project. Keep config.py, serpapi_keys.py, requirements.txt, .env, .venv, .git, .streamlit/config.toml and all local cache data. No extra dependency is required (uses existing requests). The Supabase Python package can remain installed but is not used.

## Prerequisites

- `public.trends_cache(key text primary key, fetched double precision, body jsonb)` with RLS enabled, no anon/authenticated access, and SELECT/INSERT/UPDATE/DELETE granted to service_role.
- Private Storage bucket `gtab-data`.
- `.env` contains `SUPABASE_URL=https://<project>.supabase.co` and `SUPABASE_SECRET_KEY=sb_secret_...`, in addition to existing SerpApi keys. Never commit these values.

## Local migration

Stop all running Streamlit instances. Run `python migrate_cache.py` from the project root. The command checks table and private bucket access, uploads missing or newer cache rows, and copies recognized G-TAB generation files before active pointers. It makes no SerpApi requests and deletes no local data. Existing cloud snapshot files are not overwritten. Rerun after a transient network failure. Do not run simultaneously with cloud/local analysis jobs. Then start Streamlit and use the same country/dates/method with Force fresh unchecked.

## Deployment

Set the following top-level Streamlit Cloud secrets (preserve other existing keys and settings):

```toml
SUPABASE_URL = "https://your-project.supabase.co"
SUPABASE_SECRET_KEY = "sb_secret_..."
MENA_CLOUD_DEPLOYMENT = true
```

Keep the deployed app private. In hosted mode the existing API-key expander directs the user to Streamlit Secrets instead of writing a temporary local .env. Local key editing continues to work. The Supabase key is privileged and only used on the server. Never put secrets in Git, screenshots, or public pages.

Commit only the supplied source files, tests and guide. Do not commit `.env`, `.streamlit/secrets.toml`, `.venv`, `gtab_data/`, or SQLite cache files. Keep your existing theme config. After redeployment, select exactly the same dates and settings to verify cache reuse.

## Behavior and limits

API responses are read from and written to the database, with local SQLite retained as a secondary cache. Original TTLs still apply (historical 7 days, live 10 minutes). G-TAB generation pointers, anchor bank files, per-request snapshots and calibrated checkpoint files are stored in the private bucket and restored on demand. Same exact date range, country, query settings and method are required for bank reuse. A forced refresh creates a new snapshot. Cloud access failures stop new paid requests instead of silently switching to ephemeral-only storage; a successful SerpApi response whose cloud upload fails is retained locally for retry while the local disk survives. The private app is intended for single-instance, sequential analysis; distributed locking and automatic storage pruning are not implemented. Supabase limits and project pauses still apply. Separate named reports and permanent UI/session-state persistence are not included. Live deployment and credentials have not been tested here; automated tests mock network calls.
