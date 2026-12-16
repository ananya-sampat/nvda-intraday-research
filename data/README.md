# Market data and input specification

**Data provided by Databento; underlying source: Nasdaq TotalView-ITCH (`XNAS.ITCH`, MBP-1).** This is a Nasdaq venue feed, not consolidated NBBO or consolidated market-wide volume. See the [publication and licensing note](../docs/PUBLICATION.md) before reusing results.

The public repository does not include raw market data or processed caches. In the original research environment, `raw` and `processed` were local read-only links. For independent replay, supply licensed inputs in your own writable preparation directory and keep raw records out of Git.

The initial replay needs all 126 XNAS regular sessions, April 1–September 30, 2026, from licensed NVDA and CRWV Nasdaq ITCH MBP-1 data. MBP-1 is venue-specific top-of-book, not consolidated NBBO. See `configs/default.yaml` and `scripts/prepare_sessions.py --help` for the existing decoder and feature preparation. Supply DBN files plus symbology metadata independently; no API key is needed to read local files. The later evaluation additionally requires all 37 XNAS sessions from October 1 to November 20, 2026.

Set `data.processed_root` in `configs/final_strategy.json` to the parent of `run-YYYY-MM-DD-YYYY-MM-DD/` folders. Each folder contains `manifest.json`, `features/YYYY-MM-DD.parquet` and `events/YYYY-MM-DD/{NVDA,CRWV}.parquet`.

Features have a sorted UTC DatetimeIndex, one-second regular-session grid excluding exact open/close. Both `nvda_` and `crwv_` prefixes require: mid, bid, ask, bid_size, ask_size, quote_age_ms, quote_valid, quote_available, quote_ts_event, volume, volatility_percentile, ret_1s, spread_bps. Observable clocks cannot exceed decision times. NVDA event columns required: ts_event, ts_recv, action, quote_valid, bid, ask, bid_size, ask_size. Retain invalidation records; do not filter to future valid quotes. Availability uses the later of receive and exchange timestamps.

Private historical trade ledgers are required for exact archive comparison. Independently supplied data can be replayed explicitly with `python -m ai_hft.final_project --no-archive`; this skips only archive matching, not input, causal, accounting or liquidation checks. Summary results from different data must be regenerated and cannot be described as reconciled with the original archive.

Detailed fills, one-second caches, raw records and private audit outputs are excluded from Git. This release includes only grouped aggregate outputs. The account-specific permission for public redistribution of those aggregates has not been verified; do not treat the attribution as permission.
