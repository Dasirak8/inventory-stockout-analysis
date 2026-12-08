# Inventory Stockout Analysis

**Business question:** When should a fresh-retail operations team start investigating availability, and which categories contribute the most flagged hours?

![Inventory stockout dashboard preview](docs/dashboard.png)

The [offline dashboard](outputs/dashboard.html) includes a weekday-by-hour heatmap, category ranking and source-split comparison. Download or clone the project and open that HTML file in a browser; it has no external runtime dependencies.

## What the benchmark shows

| Metric | Count / denominator | Rate |
|---|---:|---:|
| Store–product–hours flagged out of stock | 15,325,567 / 77,600,000 | **19.75%** |
| Store–product–days with at least one flagged hour | 2,135,444 / 4,850,000 | **44.03%** |
| Store–product–days flagged for all 16 hours | 194,332 / 4,850,000 | **4.01%** |

- **Start with late-day availability.** The four hours starting at 18:00 through 21:00 account for **47.1%** of all flagged hours while making up **25.0%** of observed hours. The last observed hour (21:00) has a **40.72%** flag rate versus **4.93%** at 07:00.
- **Rank the workload by volume and keep rate visible.** The five highest-volume category codes account for **63.0%** of all flags. `MG 6 / Cat 4` leads by volume (3.43M flagged hours, **20.32%** rate); `MG 2 / Cat 29` has fewer flags (1.39M) but a higher rate (**25.61%**).
- **Check the pattern on a later date split.** The first 90 days averaged **19.88%** and the following seven days averaged **18.11%**, using the same store–product roster. The shorter split is a descriptive cross-check, not evidence of a lasting improvement.

**Operational next step:** Sample high-volume category codes in the late window and join them to replenishment, assortment and store-hour records before intervening. Track the same flagged-hour denominator before and after any pilot; this dataset alone cannot reveal the cause or quantify lost sales.

## Data and method

Dingdong’s FreshRetailNet-50K provides encoded store and product IDs and hourly stockout annotations.[1] The authors describe it as a benchmark for censored demand and forecasting, not a representative survey of retail.[2] This project pools both published splits for descriptive analysis: **2024-03-28 through 2024-07-02**, 18 cities, 898 stores, 50,000 store–product pairs. Those counts were checked from the pinned files.

- **Grain:** one recorded observation per city, store, product, date and hour. Use source-clock hours **06:00 inclusive to 22:00 exclusive**; do not assume a timezone. `1` in the stock-status array is a flagged hour. The 16 positions reconcile to the publisher’s daily out-of-stock counter on every row.[1]
- **Denominator:** pooled flagged hours divided by pooled observed hours. Every included store–product–day provides 16 opportunities. Days-with-flag and full-window metrics use days, not hours. The SQL exports counts so downstream dashboards can recompute weighted rates rather than averaging percentages.
- **Quality gates:** both file sizes and SHA-256 hashes; unique keys; valid dates; 24 non-null binary flags per row; row-level reconciliation; complete daily panels and shared roster across splits; independent rollup totals reconciled to the pooled headline.
- **Limits:** this is an observation-weighted analysis of a selected benchmark. IDs have no category names; no weighting for revenue, footfall or market share is used. A flag does not establish lost units, demand, store closures or the cause of unavailability. Zero recorded sales is not used as a proxy for a stockout. The hourly rates here come directly from the pinned files. They differ from the hourly figures in §3.3 of the technical report; the difference was not reconciled, so use these results only for the documented file scope and denominator.[2]

## Rebuild

Use Python 3.12 and a virtual environment. First run downloads about **115 MB** (~110 MiB) into `.cache/`; raw files are not included. Use `python stockout.py --offline` thereafter to require the same verified cached inputs.

```bash
python -m venv .venv
# Git Bash on Windows: source .venv/Scripts/activate
# macOS / Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python stockout.py
```

An empty-cache rebuild reproduced all seven generated files byte-for-byte. `--cache PATH` and `--out PATH` allow isolated replays. A cached file that differs from the lock is rejected rather than silently replaced.

| File | Purpose |
|---|---|
| [`analysis.sql`](analysis.sql) | DuckDB views for pooled, date, hour, weekday–hour and category cuts |
| [`stockout.py`](stockout.py), [`source.lock.json`](source.lock.json) | Download, integrity checks, panel validation and export |
| [`outputs/`](outputs/) | Five aggregate CSVs, audit JSON and offline HTML dashboard |
| [`tests/`](tests/) | Hour boundaries, malformed data, duplicate keys, input integrity and dashboard output |

**Data attribution:** FreshRetailNet-50K, Dingdong-Inc, CC BY 4.0. This project transforms the source into aggregate counts and graphics; no raw records are included. See the dataset card for the license link.[1]

## Sources

[1] https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K/blob/c374e85975c82816c495acfa904cc55ab14a47d3/README.md
[2] https://arxiv.org/abs/2505.16319
