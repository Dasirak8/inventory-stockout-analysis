-- DuckDB list offsets are one-based: hour 06 is item 7.
CREATE OR REPLACE TEMP VIEW days AS
SELECT split, city_id, store_id, product_id, management_group_id, first_category_id,
       CAST(dt AS DATE) AS day, stock_hour6_22_cnt AS flagged, hours_stock_status
FROM source;

CREATE OR REPLACE TEMP VIEW summary AS
SELECT coalesce(split, 'all') AS period, count(DISTINCT day) AS dates,
       count(*) AS product_days, count(*) * 16 AS observed_hours,
       sum(flagged)::BIGINT AS stockout_hours,
       count(*) FILTER (WHERE flagged > 0) AS affected_days,
       count(*) FILTER (WHERE flagged = 16) AS full_window_days
FROM days GROUP BY GROUPING SETS ((), (split));

CREATE OR REPLACE TEMP VIEW daily AS
SELECT day, split, count(*) AS product_days, count(*) * 16 AS observed_hours,
       sum(flagged)::BIGINT AS stockout_hours
FROM days GROUP BY day, split;

CREATE OR REPLACE TEMP VIEW by_category AS
SELECT management_group_id, first_category_id, count(*) AS product_days,
       count(*) * 16 AS observed_hours, sum(flagged)::BIGINT AS stockout_hours
FROM days GROUP BY 1, 2;

-- Aggregate the 16 positions before expanding them, rather than materializing
-- one row per store-product-hour. Index 1 below holds the hour 06 total.
CREATE OR REPLACE TEMP VIEW by_weekday_hour AS
WITH grouped AS (
    SELECT isodow(day) AS weekday, count(*) AS observed_hours,
           [sum(hours_stock_status[7]), sum(hours_stock_status[8]),
            sum(hours_stock_status[9]), sum(hours_stock_status[10]),
            sum(hours_stock_status[11]), sum(hours_stock_status[12]),
            sum(hours_stock_status[13]), sum(hours_stock_status[14]),
            sum(hours_stock_status[15]), sum(hours_stock_status[16]),
            sum(hours_stock_status[17]), sum(hours_stock_status[18]),
            sum(hours_stock_status[19]), sum(hours_stock_status[20]),
            sum(hours_stock_status[21]), sum(hours_stock_status[22])] AS totals
    FROM days GROUP BY 1
)
SELECT weekday, hour, observed_hours, totals[hour - 5]::BIGINT AS stockout_hours
FROM grouped CROSS JOIN range(6, 22) AS h(hour);

CREATE OR REPLACE TEMP VIEW by_hour AS
SELECT hour, sum(observed_hours)::BIGINT AS observed_hours,
       sum(stockout_hours)::BIGINT AS stockout_hours
FROM by_weekday_hour GROUP BY hour;
