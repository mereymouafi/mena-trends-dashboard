# MENA Trends — single API key input

This update is based on the latest daily/weekly G-TAB dashboard. It does not replace config.py, requirements.txt, .env, .gitignore, or calibration data. It assumes the expanded 40-basket configuration and gtab==0.8 are already installed.

## Install (PowerShell, inside your existing project)

Stop Streamlit first (Ctrl+C).

```powershell
Expand-Archive -Path "$HOME\Downloads\mena_single_key_update.zip" -DestinationPath "$HOME\Downloads\mena_single_key_update" -Force
Copy-Item -Path "$HOME\Downloads\mena_single_key_update\*" -Destination . -Recurse -Force
python -m py_compile app.py trends.py gtab_engine.py gtab_adapter.py gtab_store.py serpapi_keys.py
python -m streamlit run app.py --server.port 8503
```

## Single input

Open the sidebar expander **SerpApi API key**, enter a new key, and click **Save API key**. The field is masked and clears on submit. It writes only SERPAPI_API_KEY in the project's local `.env` file, updates the running process, and preserves the remaining settings. New requests use the replacement key immediately. A successfully saved key is not necessarily a valid SerpApi credential until an API request succeeds.

Keep this app private/local. This is not an authentication mechanism. The saved key is shared by all sessions of the local server. Do not deploy a public app with this writable credential control.

## Backend fallback configuration (set once)

Edit your existing `.env` locally:

```dotenv
SERPAPI_API_KEY=your_primary_key
SERPAPI_API_KEY_FALLBACK_1=your_first_backup
SERPAPI_API_KEY_FALLBACK_2=your_second_backup
SERPAPI_API_KEY_FALLBACK_3=your_third_backup
SERPAPI_ALLOW_QUOTA_FAILOVER=false
```

Never hardcode real credentials in committed Python code. Restart the server after manually changing backup keys or the quota setting. Blank or duplicate keys are skipped. HTTP 401 invalid/revoked credentials automatically fall back to the next configured key. The successful key stays active for the rest of that operation. The next operation starts from the primary. Optional `SERPAPI_ALLOW_QUOTA_FAILOVER=true` enables fallback on explicit account quota exhaustion only if you have separately authorized capacity and your provider permits that usage. Hourly limits, generic 429s, network errors, and other request failures stop rather than rotating keys. Keys from the same account may share quota. See https://serpapi.com/api-status-and-error-codes.

The app does not show backup fields, key values, or a list of keys. It only indicates whether failover occurred. Data caches remain independent of the credential. All HTTP attempts count against the G-TAB budget. Existing saved historical and daily/weekly analysis features remain unchanged.

## Verification

```powershell
Select-String -Path app.py -Pattern "Save API key","Chart time resolution"
git check-ignore .env
python -m unittest discover -s tests -p "test_serpapi_keys.py" -v
```

Ensure `.env` is ignored and not already tracked by Git. Local tests use simulated HTTP responses. Live SerpApi and browser tests must still be run on your computer. No real keys are included in this update.
