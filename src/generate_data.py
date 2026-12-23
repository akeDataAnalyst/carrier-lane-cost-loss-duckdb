from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import yaml


def load_config(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def generate_dataset(cfg: dict, out_raw: Path, rows_override: int | None = None) -> None:
    out_raw.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(int(cfg["seed"]))

    n_shipments = int(rows_override or cfg["shipments_target"])
    carriers_df = pd.DataFrame(cfg["carriers"])
    lanes_df = pd.DataFrame(cfg["lanes"])
    rate_cards_df = lanes_df[["id", "sla_hours", "base_rate", "per_kg"]].rename(
        columns={"id": "lane_id"}
    )
    rate_cards_df["fuel_surcharge_pct"] = 0.14
    rate_cards_df["scan_sla_target"] = 0.96

    carrier_ids = carriers_df["id"].to_numpy()
    lane_ids = lanes_df["id"].to_numpy()
    lane_meta = lanes_df.set_index("id")
    carrier_meta = carriers_df.set_index("id")

    start_ts = pd.Timestamp(cfg["start_date"], tz="UTC")
    day_offsets = rng.integers(0, int(cfg["days"]), size=n_shipments)
    ship_ts = start_ts + pd.to_timedelta(day_offsets, unit="D") + pd.to_timedelta(
        rng.integers(0, 86400, size=n_shipments), unit="s"
    )
    ship_dow = ship_ts.dayofweek

    chosen_lanes = rng.choice(lane_ids, size=n_shipments)
    chosen_carriers = rng.choice(carrier_ids, size=n_shipments)

    faults = cfg["seeded_faults"]
    peak_start, peak_end = faults["peak_window_days"]
    in_peak = (day_offsets >= peak_start) & (day_offsets <= peak_end)
    is_weekend = np.isin(ship_dow, faults["weekend_days"])

    weights = np.clip(rng.lognormal(mean=4.6, sigma=0.65, size=n_shipments), 15.0, 2500.0)
    base_rates = lane_meta.loc[chosen_lanes, "base_rate"].to_numpy()
    per_kg = lane_meta.loc[chosen_lanes, "per_kg"].to_numpy()
    sla_hours = lane_meta.loc[chosen_lanes, "sla_hours"].to_numpy()
    target_load = lane_meta.loc[chosen_lanes, "target_load"].to_numpy()

    carrier_mult = carrier_meta.loc[chosen_carriers, "base_mult"].to_numpy()
    load_factor = np.clip(target_load + rng.normal(0.0, 0.08, size=n_shipments), 0.25, 0.99)
    peak_mult = np.where(in_peak, 1.18, 1.0)
    billed_cost = np.round((base_rates + weights * per_kg) * carrier_mult * peak_mult * 1.14, 2)

    bad_pair = (chosen_carriers == faults["bad_carrier_id"]) & (
        chosen_lanes == faults["bad_carrier_lane_id"]
    )
    delay_hours = (
        rng.exponential(scale=3.0, size=n_shipments)
        + np.where(is_weekend, 7.5, 0.0)
        + np.where(in_peak, 4.0, 0.0)
        + np.where(bad_pair, 18.0, 0.0)
    )
    promised_ts = ship_ts + pd.to_timedelta(sla_hours, unit="h")
    actual_ts = promised_ts + pd.to_timedelta(delay_hours - sla_hours * 0.45, unit="h")
    tender_accepted = rng.random(n_shipments) < np.where(bad_pair, 0.78, 0.95)

    shipment_ids = [f"SHP-{i:07d}" for i in range(n_shipments)]
    shipments_df = pd.DataFrame(
        {
            "shipment_id": shipment_ids,
            "carrier_id": chosen_carriers,
            "lane_id": chosen_lanes,
            "ship_date": ship_ts.normalize(),
            "ship_ts": ship_ts,
            "promised_delivery_ts": promised_ts,
            "actual_delivery_ts": actual_ts,
            "weight_kg": np.round(weights, 2),
            "load_factor": np.round(load_factor, 3),
            "billed_cost": billed_cost,
            "tender_accepted": tender_accepted,
        }
    )

    # Scan events (~4% missing HUB_IN scans, realistic skewed dwell times)
    hub_present = rng.random(n_shipments) >= float(faults["missing_scan_rate"])
    origin_ts = ship_ts + pd.to_timedelta(45, unit="m")

    base_dwell_min = rng.lognormal(mean=np.log(240.0), sigma=0.45, size=n_shipments)
    dwell_min = (
        base_dwell_min
        + np.where(is_weekend, rng.uniform(180.0, 420.0, size=n_shipments), 0.0)
        + np.where(in_peak, rng.uniform(60.0, 180.0, size=n_shipments), 0.0)
        + np.where(bad_pair, rng.uniform(150.0, 360.0, size=n_shipments), 0.0)
    )
    hub_ts = origin_ts + pd.to_timedelta(np.round(dwell_min, 1), unit="m")

    # Keep HUB_IN strictly prior to DELIVERED so out-of-order scans stay 0 unless explicitly seeded
    safe_delivered_ts = np.maximum(actual_ts, hub_ts + pd.to_timedelta(30, unit="m"))

    shipment_id_arr = shipments_df["shipment_id"].to_numpy()
    scan_rows = [
        pd.DataFrame(
            {
                "shipment_id": shipment_id_arr,
                "hub_id": "HUB-DXB",
                "scan_type": "ORIGIN_OUT",
                "scan_seq": 1,
                "scan_ts": origin_ts,
            }
        ),
        pd.DataFrame(
            {
                "shipment_id": shipment_id_arr[hub_present],
                "hub_id": "HUB-GCC",
                "scan_type": "HUB_IN",
                "scan_seq": 2,
                "scan_ts": hub_ts[hub_present],
            }
        ),
        pd.DataFrame(
            {
                "shipment_id": shipment_id_arr,
                "hub_id": "HUB-DST",
                "scan_type": "DELIVERED",
                "scan_seq": 3,
                "scan_ts": safe_delivered_ts,
            }
        ),
    ]
    scans_df = pd.concat(scan_rows, ignore_index=True)

    # Claims (elevated on bad_pair and late shipments)
    late_mask = actual_ts > promised_ts
    claim_prob = np.where(bad_pair, 0.09, np.where(late_mask, 0.025, 0.005))
    claimed = rng.random(n_shipments) < claim_prob
    claimed_ids = shipment_id_arr[claimed]
    claim_types = rng.choice(["DAMAGE", "LOSS"], size=len(claimed_ids), p=[0.65, 0.35])
    claim_amounts = np.round(
        billed_cost[claimed] * rng.uniform(0.15, 0.85, size=len(claimed_ids)), 2
    )
    claims_df = pd.DataFrame(
        {
            "claim_id": [f"CLM-{i:07d}" for i in range(len(claimed_ids))],
            "shipment_id": claimed_ids,
            "claim_type": claim_types,
            "claim_amount": claim_amounts,
        }
    )

    carriers_df.to_parquet(out_raw / "carriers.parquet", index=False)
    lanes_df.to_parquet(out_raw / "lanes.parquet", index=False)
    rate_cards_df.to_parquet(out_raw / "rate_cards.parquet", index=False)
    shipments_df.to_parquet(out_raw / "shipments.parquet", index=False)
    scans_df.to_parquet(out_raw / "scan_events.parquet", index=False)
    claims_df.to_parquet(out_raw / "claims.parquet", index=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path("config/network_gcc.yml"))
    parser.add_argument("--out-raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--rows", type=int, default=None)
    args = parser.parse_args()
    generate_dataset(load_config(args.config), args.out_raw, args.rows)


if __name__ == "__main__":
    main()
