-- Run with:  sqlite3 -header -column requests.db < analysis/queries.sql

-- 1. Requests, average latency and 95th-percentile latency per hour.
--    SQLite has no percentile function, so rank the rows inside each hour and
--    take the row at position ceil(0.95 * n).
WITH ranked AS (
    SELECT hour, latency_ms,
           ROW_NUMBER() OVER (PARTITION BY hour ORDER BY latency_ms) AS position,
           COUNT(*)     OVER (PARTITION BY hour)                     AS n
    FROM (SELECT strftime('%Y-%m-%d %H:00', ts) AS hour, latency_ms FROM requests)
)
SELECT hour,
       n                                                           AS requests,
       ROUND(AVG(latency_ms), 1)                                   AS avg_ms,
       MAX(CASE WHEN position = (95 * n + 99) / 100 THEN latency_ms END) AS p95_ms
FROM ranked
GROUP BY hour, n
ORDER BY hour;

-- 2. Latency by image size (bucketed by pixel count).
SELECT CASE
           WHEN image_w * image_h <= 256 * 256 THEN '1 small (up to 256x256)'
           WHEN image_w * image_h <= 640 * 640 THEN '2 medium (up to 640x640)'
           ELSE '3 large'
       END                       AS image_size,
       COUNT(*)                  AS requests,
       ROUND(AVG(latency_ms), 1) AS avg_ms,
       ROUND(MIN(latency_ms), 1) AS min_ms,
       ROUND(MAX(latency_ms), 1) AS max_ms
FROM requests
GROUP BY image_size
ORDER BY image_size;

-- 3. Most common question words.
--    SQLite has no split function, so a recursive query peels one word at a
--    time off the front of each question.
WITH RECURSIVE words(word, rest) AS (
    SELECT '', lower(replace(replace(replace(question, '?', ''), ',', ''), '.', '')) || ' '
    FROM requests
    UNION ALL
    SELECT substr(rest, 1, instr(rest, ' ') - 1), substr(rest, instr(rest, ' ') + 1)
    FROM words
    WHERE rest <> ''
)
SELECT word, COUNT(*) AS times
FROM words
WHERE length(word) > 3
GROUP BY word
ORDER BY times DESC, word
LIMIT 10;
