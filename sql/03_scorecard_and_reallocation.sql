CREATE OR REPLACE TABLE carrier_lane_scorecard AS
WITH base_ship AS (
    SELECT
        s.carrier_id,
        s.lane_id,
        COUNT(*) AS shipments,
        SUM(s.weight_kg) AS total_kg,
        SUM(s.billed_cost) AS freight_spend,
        AVG(s.load_factor) AS avg_load_factor,
        100.0 * AVG(CASE WHEN s.tender_accepted THEN 1.0 ELSE 0.0 END) AS tender_acceptance_pct,
        100.0 * AVG(CASE WHEN s.actual_delivery_ts <= s.promised_delivery_ts THEN 1.0 ELSE 0.0 END) AS otd_pct
    FROM shipments s
    GROUP BY 1, 2
),
scan_rates AS (
    SELECT
        s.carrier_id,
        s.lane_id,
        100.0 * AVG(CASE WHEN h.has_hub_in = 0 THEN 1.0 ELSE 0.0 END) AS missing_scan_pct
    FROM shipments s
    LEFT JOIN (
        SELECT
            shipment_id,
            MAX(CASE WHEN scan_type = 'HUB_IN' THEN 1 ELSE 0 END) AS has_hub_in
        FROM scan_events
        GROUP BY 1
    ) h ON s.shipment_id = h.shipment_id
    GROUP BY 1, 2
),
claim_totals AS (
    SELECT
        s.carrier_id,
        s.lane_id,
        COALESCE(SUM(c.claim_amount), 0.0) AS loss_cost,
        COUNT(c.claim_id) AS claim_count
    FROM shipments s
    LEFT JOIN claims c ON s.shipment_id = c.shipment_id
    GROUP BY 1, 2
),
joined AS (
    SELECT
        b.carrier_id,
        c.name AS carrier_name,
        b.lane_id,
        l.distance_km,
        l.is_long_haul,
        b.shipments,
        b.total_kg,
        b.freight_spend,
        b.freight_spend / NULLIF(b.shipments, 0) AS cost_per_shipment,
        b.freight_spend / NULLIF(b.total_kg, 0) AS cost_per_kg,
        b.avg_load_factor,
        b.tender_acceptance_pct,
        b.otd_pct,
        sr.missing_scan_pct,
        ct.loss_cost,
        ct.claim_count,
        100.0 * ct.loss_cost / NULLIF(b.freight_spend, 0) AS loss_pct_of_spend
    FROM base_ship b
    JOIN carriers c ON b.carrier_id = c.id
    JOIN lanes l ON b.lane_id = l.id
    JOIN scan_rates sr USING (carrier_id, lane_id)
    JOIN claim_totals ct USING (carrier_id, lane_id)
)
SELECT
    *,
    (0.45 * (otd_pct / 100.0))
      + (0.35 * (1.0 - LEAST(cost_per_kg / NULLIF(MAX(cost_per_kg) OVER (PARTITION BY lane_id), 0), 1.0)))
      + (0.20 * (1.0 - LEAST(loss_pct_of_spend / 10.0, 1.0))) AS composite_score,
    RANK() OVER (PARTITION BY lane_id ORDER BY otd_pct DESC, cost_per_kg ASC) AS lane_rank
FROM joined;
