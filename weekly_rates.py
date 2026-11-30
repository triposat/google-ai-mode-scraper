import duckdb

duckdb.sql("""
    WITH runs AS (
        SELECT date_trunc('week', ts::TIMESTAMP)::DATE AS week,
               prompt, country, brands
        FROM read_json_auto('data/ai_mode_runs*.jsonl')
    ),
    totals AS (
        SELECT week, prompt, country, count(*) AS answers
        FROM runs GROUP BY week, prompt, country
    )
    SELECT week, prompt, country, brand,
           count(*) AS mentioned, answers,
           round(count(*) / answers, 2) AS rate
    FROM (SELECT week, prompt, country, unnest(brands) AS brand FROM runs)
    JOIN totals USING (week, prompt, country)
    GROUP BY week, prompt, country, brand, answers
    ORDER BY prompt, country, rate DESC, brand
""").show(max_width=110)
