-- Query analitik PBL Big Data Group 1
-- Sociolla vs Beautyhaul
-- Query 1-3 pakai data snapshot terakhir, query 4 pakai ulasan 12 bulan terakhir


-- 1. Pricing Benchmark
-- bandingin harga produk yang ada di kedua toko
-- selisih = harga Sociolla - harga Beautyhaul (plus berarti Beautyhaul lebih murah)
WITH latest AS (
    SELECT MAX(date_key) AS date_key
    FROM fact.fact_product_price_snapshot
),
harga AS (
    SELECT
        f.product_key,
        f.brand_key,
        MIN(f.price_original_idr) FILTER (WHERE pl.platform_name = 'Sociolla') AS soc_harga_normal,
        MIN(f.price_final_idr) FILTER (WHERE pl.platform_name = 'Sociolla') AS soc_harga_final,
        MAX(f.discount_pct) FILTER (WHERE pl.platform_name = 'Sociolla') AS soc_diskon_pct,
        MIN(f.price_original_idr) FILTER (WHERE pl.platform_name = 'Beautyhaul') AS bh_harga_normal,
        MIN(f.price_final_idr) FILTER (WHERE pl.platform_name = 'Beautyhaul') AS bh_harga_final,
        MAX(f.discount_pct) FILTER (WHERE pl.platform_name = 'Beautyhaul') AS bh_diskon_pct
    FROM fact.fact_product_price_snapshot f
    JOIN dim.dim_platform pl ON pl.platform_key = f.platform_key
    WHERE f.date_key = (SELECT date_key FROM latest)
      AND f.match_status = 'matched_both'
    GROUP BY f.product_key, f.brand_key
)
SELECT
    b.brand_name,
    p.skincare_category,
    p.product_name_display,
    h.soc_harga_normal,
    h.soc_harga_final,
    h.soc_diskon_pct,
    h.bh_harga_normal,
    h.bh_harga_final,
    h.bh_diskon_pct,
    h.soc_harga_final - h.bh_harga_final AS selisih_harga,
    ROUND((h.soc_harga_final - h.bh_harga_final) / h.bh_harga_final * 100, 2) AS selisih_persen,
    CASE
        WHEN h.soc_harga_final < h.bh_harga_final THEN 'Sociolla'
        WHEN h.soc_harga_final > h.bh_harga_final THEN 'Beautyhaul'
        ELSE 'Sama'
    END AS lebih_murah_di
FROM harga h
JOIN dim.dim_brand b ON b.brand_key = h.brand_key
JOIN dim.dim_product p ON p.product_key = h.product_key
WHERE h.soc_harga_final IS NOT NULL
  AND h.bh_harga_final IS NOT NULL
ORDER BY b.brand_name, ABS(h.soc_harga_final - h.bh_harga_final) DESC;


-- 2a. Assortment Gap
-- jumlah produk per brand dan kategori di tiap toko
WITH latest AS (
    SELECT MAX(date_key) AS date_key
    FROM fact.fact_product_price_snapshot
)
SELECT
    b.brand_name,
    p.skincare_category,
    COUNT(DISTINCT f.product_key) FILTER (WHERE pl.platform_name = 'Sociolla') AS jml_sociolla,
    COUNT(DISTINCT f.product_key) FILTER (WHERE pl.platform_name = 'Beautyhaul') AS jml_beautyhaul,
    COUNT(DISTINCT f.product_key) FILTER (WHERE f.match_status = 'matched_both') AS ada_di_keduanya,
    COUNT(DISTINCT f.product_key) FILTER (WHERE f.match_status = 'single_platform' AND pl.platform_name = 'Sociolla') AS cuma_sociolla,
    COUNT(DISTINCT f.product_key) FILTER (WHERE f.match_status = 'single_platform' AND pl.platform_name = 'Beautyhaul') AS cuma_beautyhaul
FROM fact.fact_product_price_snapshot f
JOIN dim.dim_platform pl ON pl.platform_key = f.platform_key
JOIN dim.dim_brand b ON b.brand_key = f.brand_key
JOIN dim.dim_product p ON p.product_key = f.product_key
WHERE f.date_key = (SELECT date_key FROM latest)
GROUP BY b.brand_name, p.skincare_category
ORDER BY b.brand_name, p.skincare_category;


-- 2b. Produk yang cuma ada di satu toko
WITH latest AS (
    SELECT MAX(date_key) AS date_key
    FROM fact.fact_product_price_snapshot
)
SELECT
    b.brand_name,
    p.skincare_category,
    p.product_name_display,
    pl.platform_name AS tersedia_di,
    MIN(f.price_final_idr) AS harga_final
FROM fact.fact_product_price_snapshot f
JOIN dim.dim_platform pl ON pl.platform_key = f.platform_key
JOIN dim.dim_brand b ON b.brand_key = f.brand_key
JOIN dim.dim_product p ON p.product_key = f.product_key
WHERE f.date_key = (SELECT date_key FROM latest)
  AND f.match_status = 'single_platform'
GROUP BY b.brand_name, p.skincare_category, p.product_name_display, pl.platform_name
ORDER BY b.brand_name, pl.platform_name, p.skincare_category, p.product_name_display;


-- 3a. Out of Stock
-- persentase produk yang habis per brand di tiap toko
WITH latest AS (
    SELECT MAX(date_key) AS date_key
    FROM fact.fact_product_price_snapshot
)
SELECT
    b.brand_name,
    pl.platform_name,
    COUNT(*) AS total_produk,
    COUNT(*) FILTER (WHERE f.is_in_stock = 0) AS jml_habis,
    ROUND(COUNT(*) FILTER (WHERE f.is_in_stock = 0) * 100.0 / COUNT(*), 2) AS persen_habis
FROM fact.fact_product_price_snapshot f
JOIN dim.dim_platform pl ON pl.platform_key = f.platform_key
JOIN dim.dim_brand b ON b.brand_key = f.brand_key
WHERE f.date_key = (SELECT date_key FROM latest)
GROUP BY b.brand_name, pl.platform_name
ORDER BY persen_habis DESC, b.brand_name, pl.platform_name;


-- 3b. Daftar produk yang habis
WITH latest AS (
    SELECT MAX(date_key) AS date_key
    FROM fact.fact_product_price_snapshot
)
SELECT
    b.brand_name,
    pl.platform_name,
    p.skincare_category,
    p.product_name_display,
    f.price_final_idr,
    f.product_url
FROM fact.fact_product_price_snapshot f
JOIN dim.dim_platform pl ON pl.platform_key = f.platform_key
JOIN dim.dim_brand b ON b.brand_key = f.brand_key
JOIN dim.dim_product p ON p.product_key = f.product_key
WHERE f.date_key = (SELECT date_key FROM latest)
  AND f.is_in_stock = 0
ORDER BY b.brand_name, pl.platform_name, p.skincare_category, p.product_name_display;


-- 4. Tren ulasan dan rating per bulan per brand (12 bulan terakhir)
-- rating 0 berarti tidak diisi, jadi tidak dihitung di rata-rata
WITH batas AS (
    SELECT DATE_TRUNC('month', MAX(d.full_date)) - INTERVAL '11 months' AS tgl_awal
    FROM fact.fact_product_review r
    JOIN dim.dim_date d ON d.date_key = r.date_key
)
SELECT
    b.brand_name,
    DATE_TRUNC('month', d.full_date)::DATE AS bulan,
    COUNT(*) AS jml_ulasan,
    ROUND(AVG(NULLIF(r.average_rating, 0)), 2) AS avg_rating,
    ROUND(AVG(NULLIF(r.star_effectiveness, 0)), 2) AS avg_efektivitas,
    ROUND(AVG(NULLIF(r.star_value_for_money, 0)), 2) AS avg_value_for_money
FROM fact.fact_product_review r
JOIN dim.dim_date d ON d.date_key = r.date_key
JOIN dim.dim_brand b ON b.brand_key = r.brand_key
WHERE d.full_date >= (SELECT tgl_awal FROM batas)
GROUP BY b.brand_name, DATE_TRUNC('month', d.full_date)
ORDER BY b.brand_name, bulan;
