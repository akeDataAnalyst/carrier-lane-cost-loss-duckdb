CREATE OR REPLACE TABLE kpi_dow_summary AS
SELECT
    EXTRACT(DOW FROM s.ship_date) AS dow_num,
    CASE EXTRACT(DOW FROM s.ship_date)
        WHEN 0 THEN 'Sun'
        WHEN 1 THEN 'Mon'
        WHEN 2 THEN 'Tue'
        WHEN 3 THEN 'Wed'
        WHEN 4 THEN 'Thu'
        WHEN 5 THEN 'Fri'
        WHEN 6 THEN 'Sat'
    END AS dow_name,
    COUNT(*) AS shipments,
    100.0 * AVG(CASE WHEN s.tender_accepted THEN 1.0 ELSE 0.0 END) AS tender_acceptance_pct,
    100.0 * AVG(CASE WHEN s.actual_delivery_ts <= s.promised_delivery_ts THEN 1.0 ELSE 0.0 END) AS otd_pct,
    AVG(s.billed_cost) AS cost_per_shipment,
    SUM(s.billed_cost) / NULLIF(SUM(s.weight_kg), 0) AS cost_per_kg,
    AVG(s.load_factor) AS avg_load_factor,
    PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY v.dwell_minutes) AS dwell_p50_min,
    PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY v.dwell_minutes) AS dwell_p90_min
FROM shipments s
LEFT JOIN v_shipment_scans v
    ON s.shipment_id = v.shipment_id
   AND v.scan_type = 'HUB_IN'
GROUP BY 1, 2
ORDER BY 1;
