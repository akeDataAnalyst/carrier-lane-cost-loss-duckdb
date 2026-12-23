# **Carrier, Lane, and Cost-Loss Analysis**
 [![Live Demo](https://img.shields.io/badge/Streamlit-Live%20Demo-brightgreen)](https://carrier-lane-cost-loss-duckdb-dsbrguharxkja3egmgpdd4.streamlit.app/)
 
---
## **Problem**

Regional freight networks often lose margin silently across three fault lines:
* **Scan and data blind spots:** Missing hub scans (`~3.99%` missing `HUB_IN` in this dataset) hide custody handoffs and delay root-cause accountability.
* **Weekend and corridor bottlenecks:** Friday and Saturday dispatches experience sharp dwell spikes (`p50` ~`584.5 min`, `p90` ~`818.0-820.5 min` vs. weekday `p50` ~`277.4-280.9 min`) and OTD drops (`52.88%-53.17%` vs. `82.25%-83.10%` Sun-Thu).
* **Unpriced carrier-lane leakage:** Chronic underperformers (`CAR-03` / `DesertLine` on `DXB-RUH-03`, ranking `4/4` with `38.06%` OTD, `$7.12/kg`, and `4.48%` loss of spend) and low-load, high-cost lanes (`DXB-JED-04` at `~0.52` load factor) inflate freight spend and claim exposure when volume is not reallocated.

---
## **Solution**

An end-to-end, Parquet-backed DuckDB analytics pipeline and control tower modeling a `500,000`-shipment synthetic GCC network (`shipments`, `scan_events`, `carriers`, `lanes`, `rate_cards`, `claims`):
* **Deterministic generator (`src/generate_data.py`):** Produces `data/raw/*.parquet` from `config/network_gcc.yml` with realistic lognormal/weekend/peak dwell jitter, ~`4%` missing `HUB_IN` scans, and seeded carrier-lane faults.
* **Four-stage SQL pipeline (`sql/00-03`):** Builds scan-dwell views (`00_schema_views.sql`), QA anomaly tables (`01_qa_anomalies.sql`), day-of-week KPIs and percentiles (`02_kpis_and_dwell.sql`), and composite carrier-lane scorecards (`03_scorecard_and_reallocation.sql`).
* **Orchestration and marts (`src/run_analytics.py`):** Persists `data/processed/carrier_analytics.duckdb` plus `qa_summary.parquet`, `kpi_dow_summary.parquet`, `carrier_lane_scorecard.parquet`, and `reallocation_what_if.parquet`.
* **Verification, notebooks, and UI:** Locks invariants with `pytest` (`tests/test_generator.py`, `tests/test_sql_kpis.py`), documents findings across `notebooks/01-03`, and exposes interactive filtering and shift-share simulation in `app.py`.

---
## **Tech Stack Used**

* **Languages & Data:** `Python 3.12`, `SQL` (DuckDB dialect), `Apache Parquet` (`pyarrow`), `YAML` (`PyYAML`)
* **Analytics & Compute:** `DuckDB`, `pandas`, `NumPy`
* **Visualization & App:** `Streamlit`, `Plotly` (`plotly.express`), `Jupyter` notebooks
* **Testing & Tooling:** `pytest`, `Git` / `GitHub`, Windows `cmd`

---
## **Repository Layout**

```text
carrier-lane-cost-loss-duckdb/
|-- config/network_gcc.yml
|-- data/
|   |-- raw/
|   `-- processed/
|-- notebooks/
|   |-- 01_data_quality_audit.ipynb
|   |-- 02_carrier_lane_scorecard.ipynb
|   `-- 03_reallocation_what_if.ipynb
|-- sql/
|   |-- 00_schema_views.sql
|   |-- 01_qa_anomalies.sql
|   |-- 02_kpis_and_dwell.sql
|   `-- 03_scorecard_and_reallocation.sql
|-- src/
|   |-- generate_data.py
|   `-- run_analytics.py
|-- tests/
|   |-- test_generator.py
|   `-- test_sql_kpis.py
|-- app.py
|-- requirements.txt
`-- README.md
```

---
## **Quickstart**
    
```cmd
python -m src.generate_data
python -m src.run_analytics --shift-share 0.30
python -m pytest -v --import-mode=importlib tests\test_generator.py tests\test_sql_kpis.py
streamlit run app.py
```

---
## **Recommendations**

* **Quarantine and remediate `CAR-03` on `DXB-RUH-03`:** Require a corrective action plan on claims handling and transit SLA compliance before awarding additional long-haul tenders; at a `30%` shift to `CAR-04`, modeled savings reach `$1,163,008.77` with `+61.46 pp` OTD gain.
* **Apply guardrails to volume reallocation:** Gate automated shifts on `otd_gain_pp > 0`, `loss_savings >= 0`, and destination-carrier capacity caps so lanes with near-zero OTD spread (such as `DXB-DMM-05` or `DXB-JED-04` in the baseline `30%` run) are not shifted blindly.
* **Decouple Friday/Saturday dispatch waves:** Stagger cut-offs, pre-clear hub documentation, and add weekend linehaul buffers to compress the `584.5 min` `p50` / `~820 min` `p90` hub dwell spike.
* **Raise `DXB-JED-04` load factors:** Pair consolidation rules, backhaul matching, or rate-card renegotiation to address the `~0.52` load factor and `$7.75-$8.99/kg` cost structure.
* **Enforce mandatory `HUB_IN` scan gates:** Block invoice settlement or trigger automated exception alerts when scan completeness drops below SLA thresholds (currently `~96.01%`).

---
## **Developed by Aklilu Abera | Supply Chain Data Analyst**
