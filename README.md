# NEPSE Weinstein Trading System

Automated screening system implementing the Weinstein Stage Analysis retrace strategy for NEPSE.

## Structure

- `data/nepse_daily_panel.csv` — Daily OHLCV for all 512 tracked NEPSE instruments (Mar 2024–present), cleaned of duplicate non-trading-day rows, with bonus/rights-adjusted prices spliced in for 61 confirmed corporate-action stocks.
- `data/nepse_index.csv` — Daily NEPSE Index OHLC (2021–present), used for Mansfield RS calculation.
- `config/instrument_classification.csv` — Every symbol categorized as `ordinary_equity`, `debenture`, `preference_or_promoter`, `mutual_fund`, or `excluded_uncertain`. Only `ordinary_equity` (291 symbols) is used for signal generation. Edit this file directly to reclassify a symbol.
- `config/corporate_action_history.csv` — Log of stocks already corrected for bonus/rights adjustments, so future automated checks know these are already handled.

## Status

Phase 1 (data foundation) complete as of this commit. Phase 2 (daily ingestion automation) in progress.
