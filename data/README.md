# Data

Datasets are **not committed** to this repository. Download scripts will live here.

| Dataset | Source | Used for |
| --- | --- | --- |
| BPI Challenge 2019 | https://research.tue.nl/en/datasets/bpi-challenge-2019/ | Payment delay and invoice matching patterns |
| UCI Online Retail II | https://archive.ics.uci.edu/dataset/502/online+retail+ii | Demand forecasting and customer behaviour |

Downloaded files go into `data/raw/`, which is ignored by Git.

### Online Retail II (used now)

1. Open https://archive.ics.uci.edu/dataset/502/online+retail+ii and click **Download** (a zip, about 45 MB).
2. Unzip it and put `online_retail_II.xlsx` in `data/raw/`.
3. Run `python scripts/dev/generate_demo_companies.py` (see `scripts/dev/README.md`).

The first run reads the Excel file once and keeps a smaller copy of the last months in `data/processed/` (also ignored).
Licence: CC BY 4.0 — credit "Chen, D. (2012). Online Retail II. UCI Machine Learning Repository" in the report.
