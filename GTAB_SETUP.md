# MENA Trends — faster G-TAB

This update replaces the previous G-TAB integration in the same project. It does not change the 10 industries, 40 keyword baskets, 320 terms, date controls, fast method or live Google Trends feature.

Copy the extracted files into the existing project. Keep `.env`, `.venv`, `.git` and `trends_cache.sqlite3`. Add `gtab_data/` to `.gitignore` if it is not already present. The original experimental scripts may remain, but the dashboard does not use them.

```powershell
python -m unittest discover -s tests
$env:PYTHONUTF8 = "1"
python -m streamlit run app.py
```

## How it works

- Fast (fixed anchors) is now the default for everyday research (13 API requests for an uncached country/date range).
- Original G-TAB still calls the EPFL `create_anchorbank` and `new_query` algorithms with the same 24-candidate selection and threshold settings. The direct-pytrends sleep is disabled for this sequential SerpApi transport; HTTP and provider delays still apply.
- The exact country, dates, keyword configuration and calibration settings identify a saved snapshot. Successful raw responses are saved as JSON. A validated bank is saved as a TSV; each completed calibrated basket is saved with its bank hash and original rounding bounds. The global SQLite cache can also be reused during the first build.
- Repeating a fully completed scope without force refresh reuses the bank and all 40 successful calibrations. No additional HTTP calls are needed for that historical result. The first build still needs multiple requests. Changing the country, even one date, or the keyword configuration requires a new scope. As the default rolling end date moves, select the exact previous dates to reuse its snapshot.
- After an API error or quota interruption, keep the exact dates and leave force refresh unchecked. Successfully completed work is retained. If interrupted before bank construction completes, the algorithm rebuilds from the saved raw responses and requests only missing data. Uncalibrated baskets remain missing and are retried; no invented values or hybrid scores are used.
- Checking force refresh explicitly starts a new snapshot for that scope. Uncheck it before resuming a failed or budget-limited run. Older generations remain on disk, but the dashboard uses the current generation. Saved historical snapshots are reused without a time limit until explicitly refreshed; check the displayed earliest retrieval timestamp. Live trends retain their existing short cache policy.
- Cache data contains public trend responses, not API keys. Keep `gtab_data/` private/local and excluded from Git. Run a single Streamlit process against this cache directory.

## Validation and limitations

13 local tests passed, including mocked bank construction, checkpoint recovery, and zero new HTTP calls after a completed run. Python syntax passed. The actual G-TAB package and live SerpApi were not available in the test environment; the real first-time bank build and dashboard rendering need local verification. This is not a guarantee of speed or improved statistical accuracy on the first run. The original G-TAB rounding model does not cover sampling or keyword-selection uncertainty. Scores are relative search-interest composites, not market shares.

Reference: Robert West, Calibration of Google Trends Time Series, CIKM 2020, https://arxiv.org/abs/2007.13861 ; EPFL implementation: https://github.com/epfl-dlab/GoogleTrendsAnchorBank .
