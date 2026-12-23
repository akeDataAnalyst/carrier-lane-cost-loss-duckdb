CREATE OR REPLACE VIEW v_shipment_scans AS
WITH ordered_scans AS (
    SELECT
        s.shipment_id,
        s.carrier_id,
        s.lane_id,
        s.ship_date,
        s.ship_ts,
        s.promised_delivery_ts,
        s.actual_delivery_ts,
        s.weight_kg,
        s.load_factor,
        s.billed_cost,
        s.tender_accepted,
        e.hub_id,
        e.scan_type,
        e.scan_seq,
        e.scan_ts,
        LAG(e.scan_ts) OVER (
            PARTITION BY s.shipment_id
            ORDER BY e.scan_ts, e.scan_seq
        ) AS prev_scan_ts,
        LAG(e.scan_type) OVER (
            PARTITION BY s.shipment_id
            ORDER BY e.scan_ts, e.scan_seq
        ) AS prev_scan_type,
        ROW_NUMBER() OVER (
            PARTITION BY s.shipment_id
            ORDER BY e.scan_ts DESC, e.scan_seq DESC
        ) AS rn_desc
    FROM shipments s
    LEFT JOIN scan_events e
        ON s.shipment_id = e.shipment_id
)
SELECT
    *,
    EPOCH(scan_ts - prev_scan_ts) / 60.0 AS dwell_minutes,
    CASE WHEN actual_delivery_ts <= promised_delivery_ts THEN 1 ELSE 0 END AS is_otd,
    CASE WHEN EXTRACT(DOW FROM ship_date) IN (5, 6) THEN 1 ELSE 0 END AS is_fri_sat
FROM ordered_scans;
