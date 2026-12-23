-- ============================================================================
-- PBL Big Data (Group 1) — Star Schema Data Warehouse (PostgreSQL 18)
-- Studi Kasus: Competitor Benchmarking Skincare (Sociolla vs Beautyhaul)
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS dim;
CREATE SCHEMA IF NOT EXISTS fact;
CREATE SCHEMA IF NOT EXISTS etl;

-- ----------------------------------------------------------------------------
-- 1. DIMENSION TABLES (4 Dimensi)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS dim.dim_date (
    date_key    INT PRIMARY KEY,          -- Format YYYYMMDD, misal 20261222
    full_date   DATE NOT NULL UNIQUE,
    year        SMALLINT NOT NULL,
    quarter     SMALLINT NOT NULL,
    month       SMALLINT NOT NULL,
    month_name  VARCHAR(20) NOT NULL,
    day         SMALLINT NOT NULL,
    day_of_week SMALLINT NOT NULL,        -- 1 = Senin .. 7 = Minggu (ISO)
    is_weekend  BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS dim.dim_brand (
    brand_key   SERIAL PRIMARY KEY,
    brand_name  VARCHAR(120) NOT NULL UNIQUE,
    brand_tier  VARCHAR(40) NOT NULL DEFAULT 'Popular Skincare'
);

CREATE TABLE IF NOT EXISTS dim.dim_platform (
    platform_key     SERIAL PRIMARY KEY,
    platform_name    VARCHAR(50) NOT NULL UNIQUE,
    ingestion_method VARCHAR(60) NOT NULL,
    base_url         TEXT
);

CREATE TABLE IF NOT EXISTS dim.dim_product (
    product_key          SERIAL PRIMARY KEY,
    canonical_key        VARCHAR(255) NOT NULL UNIQUE,
    brand_key            INT NOT NULL REFERENCES dim.dim_brand(brand_key),
    skincare_category    VARCHAR(80) NOT NULL,
    product_name_clean   TEXT NOT NULL,
    product_name_display TEXT NOT NULL,
    match_status         VARCHAR(30) NOT NULL DEFAULT 'single_platform'
);

CREATE INDEX IF NOT EXISTS idx_dim_product_brand ON dim.dim_product(brand_key);
CREATE INDEX IF NOT EXISTS idx_dim_product_cat   ON dim.dim_product(skincare_category);

-- ----------------------------------------------------------------------------
-- 2. FACT TABLES (2 Fakta)
-- ----------------------------------------------------------------------------

-- Grain: 1 produk per platform per tanggal snapshot (Periodic Snapshot Fact)
CREATE TABLE IF NOT EXISTS fact.fact_product_price_snapshot (
    snapshot_id         BIGSERIAL PRIMARY KEY,
    source_id           VARCHAR(150) NOT NULL UNIQUE,
    date_key            INT NOT NULL REFERENCES dim.dim_date(date_key),
    platform_key        INT NOT NULL REFERENCES dim.dim_platform(platform_key),
    brand_key           INT NOT NULL REFERENCES dim.dim_brand(brand_key),
    product_key         INT NOT NULL REFERENCES dim.dim_product(product_key),
    platform_product_id VARCHAR(80),
    price_original_idr  NUMERIC(14, 2) NOT NULL CHECK (price_original_idr >= 0),
    price_final_idr     NUMERIC(14, 2) NOT NULL CHECK (price_final_idr > 0),
    discount_pct        NUMERIC(6, 2) NOT NULL DEFAULT 0 CHECK (discount_pct >= 0 AND discount_pct <= 100),
    is_in_stock         SMALLINT NOT NULL CHECK (is_in_stock IN (0, 1)),
    is_flashsale        SMALLINT NOT NULL CHECK (is_flashsale IN (0, 1)),
    rating              NUMERIC(4, 2) NOT NULL DEFAULT 0,
    review_count        INT NOT NULL DEFAULT 0,
    variant_count       INT NOT NULL DEFAULT 1,
    match_status        VARCHAR(30) NOT NULL DEFAULT 'single_platform',
    match_score         NUMERIC(5, 3) NOT NULL DEFAULT 0,
    product_url         TEXT,
    loaded_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_fact_snap_date     ON fact.fact_product_price_snapshot(date_key);
CREATE INDEX IF NOT EXISTS idx_fact_snap_platform ON fact.fact_product_price_snapshot(platform_key);
CREATE INDEX IF NOT EXISTS idx_fact_snap_brand    ON fact.fact_product_price_snapshot(brand_key);
CREATE INDEX IF NOT EXISTS idx_fact_snap_product  ON fact.fact_product_price_snapshot(product_key);

-- Grain: 1 ulasan unik per produk per tanggal ulasan (Transaction Fact)
CREATE TABLE IF NOT EXISTS fact.fact_product_review (
    review_fact_id       BIGSERIAL PRIMARY KEY,
    source_id            VARCHAR(150) NOT NULL UNIQUE,
    review_id            VARCHAR(100),
    date_key             INT NOT NULL REFERENCES dim.dim_date(date_key),
    platform_key         INT NOT NULL REFERENCES dim.dim_platform(platform_key),
    brand_key            INT NOT NULL REFERENCES dim.dim_brand(brand_key),
    product_key          INT NOT NULL REFERENCES dim.dim_product(product_key),
    average_rating       NUMERIC(4, 2) NOT NULL DEFAULT 0,
    star_effectiveness   NUMERIC(4, 2) NOT NULL DEFAULT 0,
    star_value_for_money NUMERIC(4, 2) NOT NULL DEFAULT 0,
    is_recommended       VARCHAR(30),
    is_repurchase        VARCHAR(30),
    is_verified_purchase BOOLEAN NOT NULL DEFAULT FALSE,
    loaded_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_fact_rev_date    ON fact.fact_product_review(date_key);
CREATE INDEX IF NOT EXISTS idx_fact_rev_brand   ON fact.fact_product_review(brand_key);
CREATE INDEX IF NOT EXISTS idx_fact_rev_product ON fact.fact_product_review(product_key);

-- ----------------------------------------------------------------------------
-- 3. ETL MONITORING / METADATA LOG TABLE
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS etl.run_log (
    run_id                 BIGSERIAL PRIMARY KEY,
    mongo_log_id           VARCHAR(64) UNIQUE,
    stage                  VARCHAR(50) NOT NULL,
    source                 VARCHAR(80) NOT NULL,
    method                 VARCHAR(80),
    run_at                 TIMESTAMPTZ NOT NULL,
    total_requests         INT NOT NULL DEFAULT 0,
    total_records          INT NOT NULL DEFAULT 0,
    duration_sec           NUMERIC(10, 2) NOT NULL DEFAULT 0,
    avg_latency_ms         NUMERIC(10, 2) NOT NULL DEFAULT 0,
    throughput_rec_per_sec NUMERIC(10, 2) NOT NULL DEFAULT 0,
    status                 VARCHAR(30) NOT NULL DEFAULT 'SUCCESS',
    notes                  TEXT
);
