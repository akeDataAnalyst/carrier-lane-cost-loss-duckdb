from pathlib import Path
import duckdb

DB_PATH = Path("data/processed/carrier_analytics.duckdb")


def test_qa_and_missing_scan_rate():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        qa = con.execute("SELECT * FROM qa_summary").df().iloc[0]
        assert qa["duplicate_scan_groups"] == 0
        assert qa["out_of_order_scans"] == 0
        assert qa["orphan_claims"] == 0
        assert 3.0 <= qa["missing_hub_scan_pct"] <= 5.0
    finally:
        con.close()


def test_dwell_percentiles_and_weekend_spike():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        dow = con.execute("SELECT * FROM kpi_dow_summary").df().set_index("dow_name")
        assert (dow["dwell_p90_min"] > dow["dwell_p50_min"]).all()
        weekend_otd = dow.loc[["Fri", "Sat"], "otd_pct"].mean()
        weekday_otd = dow.loc[["Mon", "Tue", "Wed", "Thu"], "otd_pct"].mean()
        assert weekend_otd < weekday_otd - 15.0
    finally:
        con.close()


def test_seeded_long_haul_laggard():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        row = con.execute(
            """
            SELECT carrier_id, lane_rank
            FROM carrier_lane_scorecard
            WHERE lane_id = 'DXB-RUH-03'
            ORDER BY lane_rank DESC
            LIMIT 1
            """
        ).fetchone()
        assert row == ("CAR-03", 4)
    finally:
        con.close()
