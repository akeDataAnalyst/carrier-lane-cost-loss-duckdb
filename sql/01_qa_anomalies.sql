CREATE OR REPLACE TABLE qa_summary AS
WITH dup_scans AS (
    SELECT COUNT(*) AS duplicate_scan_groups
    FROM (
        SELECT shipment_id, hub_id, scan_type, scan_ts
        FROM scan_events
        GROUP BY 1, 2, 3, 4
        HAVING COUNT(*) > 1
    )
),
ooo_scans AS (
    SELECT COUNT(*) AS out_of_order_scans
    FROM v_shipment_scans
    WHERE prev_scan_ts IS NOT NULL AND scan_ts < prev_scan_ts
),
scan_coverage AS (
    SELECT
        100.0 * AVG(CASE WHEN has_hub_in = 0 THEN 1.0 ELSE 0.0 END) AS missing_hub_scan_pct,
        100.0 * AVG(CASE WHEN has_delivered = 0 THEN 1.0 ELSE 0.0 END) AS missing_delivered_scan_pct
    FROM (
        SELECT
            s.shipment_id,
            MAX(CASE WHEN e.scan_type = 'HUB_IN' THEN 1 ELSE 0 END) AS has_hub_in,
            MAX(CASE WHEN e.scan_type = 'DELIVERED' THEN 1 ELSE 0 END) AS has_delivered
        FROM shipments s
        LEFT JOIN scan_events e ON s.shipment_id = e.shipment_id
        GROUP BY 1
    )
),
claim_orphans AS (
    SELECT COUNT(*) AS orphan_claims
    FROM claims c
    LEFT JOIN shipments s ON c.shipment_id = s.shipment_id
    WHERE s.shipment_id IS NULL
)
SELECT
    d.duplicate_scan_groups,
    o.out_of_order_scans,
    sc.missing_hub_scan_pct,
    sc.missing_delivered_scan_pct,
    co.orphan_claims
FROM dup_scans d
CROSS JOIN ooo_scans o
CROSS JOIN scan_coverage sc
CROSS JOIN claim_orphans co;
