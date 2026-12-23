from __future__ import annotations

import argparse
from pathlib import Path

import duckdb
import pandas as pd


def run_pipeline(
    raw_dir: Path,
    sql_dir: Path,
    out_dir: Path,
    shift_share: float = 0.30,
) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = out_dir / "carrier_analytics.duckdb"

    con = duckdb.connect(str(db_path))
    try:
        for table in ["carriers", "lanes", "rate_cards", "shipments", "scan_events", "claims"]:
            pq_path = (raw_dir / f"{table}.parquet").as_posix()
            con.execute(
                f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM read_parquet('{pq_path}');"
            )

        for sql_file in [
            "00_schema_views.sql",
            "01_qa_anomalies.sql",
            "02_kpis_and_dwell.sql",
            "03_scorecard_and_reallocation.sql",
        ]:
            sql_text = (sql_dir / sql_file).read_text(encoding="utf-8")
            con.execute(sql_text)

        scorecard = con.execute("SELECT * FROM carrier_lane_scorecard").df()

        # Simple what-if: shift `shift_share` of worst carrier's volume to best carrier per lane
        scenarios = []
        for lane_id, grp in scorecard.groupby("lane_id", sort=False):
            if len(grp) < 2:
                continue
            best = grp.sort_values(["composite_score", "otd_pct"], ascending=[False, False]).iloc[0]
            worst = grp.sort_values(["composite_score", "otd_pct"], ascending=[True, True]).iloc[0]
            if best["carrier_id"] == worst["carrier_id"]:
                continue

            shifted_shipments = worst["shipments"] * shift_share
            shifted_kg = worst["total_kg"] * shift_share
            shifted_spend = worst["freight_spend"] * shift_share
            shifted_loss = worst["loss_cost"] * shift_share

            target_cost_per_kg = best["cost_per_kg"]
            target_loss_rate = best["loss_pct_of_spend"] / 100.0

            new_spend = shifted_kg * target_cost_per_kg
            new_loss = new_spend * target_loss_rate

            scenarios.append(
                {
                    "lane_id": lane_id,
                    "from_carrier": worst["carrier_id"],
                    "to_carrier": best["carrier_id"],
                    "shift_share": shift_share,
                    "shifted_shipments": round(shifted_shipments, 1),
                    "freight_savings": round(shifted_spend - new_spend, 2),
                    "loss_savings": round(shifted_loss - new_loss, 2),
                    "total_est_savings": round((shifted_spend - new_spend) + (shifted_loss - new_loss), 2),
                    "otd_gain_pp": round(best["otd_pct"] - worst["otd_pct"], 2),
                }
            )

        realloc_df = pd.DataFrame(scenarios).sort_values("total_est_savings", ascending=False)

        qa_path = out_dir / "qa_summary.parquet"
        kpi_path = out_dir / "kpi_dow_summary.parquet"
        sc_path = out_dir / "carrier_lane_scorecard.parquet"
        realloc_path = out_dir / "reallocation_what_if.parquet"

        con.execute("COPY qa_summary TO ? (FORMAT PARQUET)", [str(qa_path)])
        con.execute("COPY kpi_dow_summary TO ? (FORMAT PARQUET)", [str(kpi_path)])
        con.execute("COPY carrier_lane_scorecard TO ? (FORMAT PARQUET)", [str(sc_path)])
        realloc_df.to_parquet(realloc_path, index=False)

        return {
            "db": db_path,
            "qa_summary": qa_path,
            "kpi_dow_summary": kpi_path,
            "carrier_lane_scorecard": sc_path,
            "reallocation_what_if": realloc_path,
        }
    finally:
        con.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--sql-dir", type=Path, default=Path("sql"))
    parser.add_argument("--out-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--shift-share", type=float, default=0.30)
    args = parser.parse_args()
    outputs = run_pipeline(args.raw_dir, args.sql_dir, args.out_dir, args.shift_share)
    for k, v in outputs.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()