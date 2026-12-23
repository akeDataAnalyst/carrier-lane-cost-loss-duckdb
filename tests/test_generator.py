from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.generate_data import generate_dataset, load_config

EXPECTED_TABLES = [
    "carriers.parquet",
    "lanes.parquet",
    "rate_cards.parquet",
    "shipments.parquet",
    "scan_events.parquet",
    "claims.parquet",
]


def test_generate_dataset_schema_and_counts(tmp_path: Path) -> None:
    cfg = load_config(Path("config/network_gcc.yml"))
    n_rows = 2_500
    generate_dataset(cfg, tmp_path, rows_override=n_rows)

    for name in EXPECTED_TABLES:
        path = tmp_path / name
        assert path.exists(), f"Missing generated artifact: {name}"

    carriers = pd.read_parquet(tmp_path / "carriers.parquet")
    lanes = pd.read_parquet(tmp_path / "lanes.parquet")
    rate_cards = pd.read_parquet(tmp_path / "rate_cards.parquet")
    shipments = pd.read_parquet(tmp_path / "shipments.parquet")
    scans = pd.read_parquet(tmp_path / "scan_events.parquet")
    claims = pd.read_parquet(tmp_path / "claims.parquet")

    assert len(shipments) == n_rows
    assert shipments["shipment_id"].is_unique
    assert not shipments[["carrier_id", "lane_id", "billed_cost", "weight_kg"]].isna().any().any()
    assert (shipments["weight_kg"] > 0).all()
    assert (shipments["billed_cost"] > 0).all()
    assert shipments["load_factor"].between(0.0, 1.0).all()

    assert set(shipments["carrier_id"]).issubset(set(carriers["id"]))
    assert set(shipments["lane_id"]).issubset(set(lanes["id"]))
    assert set(rate_cards["lane_id"]) == set(lanes["id"])
    assert set(scans["shipment_id"]).issubset(set(shipments["shipment_id"]))
    assert set(claims["shipment_id"]).issubset(set(shipments["shipment_id"]))


def test_generate_dataset_determinism(tmp_path: Path) -> None:
    cfg = load_config(Path("config/network_gcc.yml"))
    run_a = tmp_path / "run_a"
    run_b = tmp_path / "run_b"

    generate_dataset(cfg, run_a, rows_override=1_000)
    generate_dataset(cfg, run_b, rows_override=1_000)

    ship_a = pd.read_parquet(run_a / "shipments.parquet")
    ship_b = pd.read_parquet(run_b / "shipments.parquet")
    pd.testing.assert_frame_equal(ship_a, ship_b)


def test_seeded_fault_patterns(tmp_path: Path) -> None:
    cfg = load_config(Path("config/network_gcc.yml"))
    faults = cfg["seeded_faults"]
    generate_dataset(cfg, tmp_path, rows_override=20_000)

    shipments = pd.read_parquet(tmp_path / "shipments.parquet")
    scans = pd.read_parquet(tmp_path / "scan_events.parquet")
    claims = pd.read_parquet(tmp_path / "claims.parquet")

    # ~4% missing HUB_IN scans
    hub_ids = set(scans.loc[scans["scan_type"] == "HUB_IN", "shipment_id"])
    missing_hub_pct = 100.0 * (1.0 - shipments["shipment_id"].isin(hub_ids).mean())
    target_missing = float(faults["missing_scan_rate"]) * 100.0
    assert abs(missing_hub_pct - target_missing) <= 1.0

    # Friday/Saturday OTD drop
    ship_ts = pd.to_datetime(shipments["ship_ts"], utc=True)
    is_weekend = ship_ts.dt.dayofweek.isin(faults["weekend_days"])
    is_otd = shipments["actual_delivery_ts"] <= shipments["promised_delivery_ts"]
    weekend_otd = is_otd[is_weekend].mean()
    weekday_otd = is_otd[~is_weekend].mean()
    assert weekend_otd < weekday_otd - 0.15

    # Elevated claim rate on seeded bad carrier-lane pair
    claimed_ids = set(claims["shipment_id"])
    shipments = shipments.assign(has_claim=shipments["shipment_id"].isin(claimed_ids))
    bad_mask = (shipments["carrier_id"] == faults["bad_carrier_id"]) & (
        shipments["lane_id"] == faults["bad_carrier_lane_id"]
    )
    assert shipments.loc[bad_mask, "has_claim"].mean() > shipments.loc[~bad_mask, "has_claim"].mean() * 2.0
