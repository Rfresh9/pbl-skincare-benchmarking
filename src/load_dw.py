import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv
from pymongo import MongoClient

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "output"
SQL_DIR = BASE_DIR / "sql"
load_dotenv(BASE_DIR / ".env")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "pbl_skincare_staging")

PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASS = os.getenv("PG_PASS", "")
PG_DB = os.getenv("PG_DB", "pbl_skincare_dw")

PLATFORMS = [
    ("Sociolla", "rest_api_json", "https://www.sociolla.com"),
    ("Beautyhaul", "html_scraping_bs4", "https://www.beautyhaul.com"),
]


def ensure_database_exists():
    """Buat database target jika belum ada di PostgreSQL 18."""
    conn = psycopg2.connect(
        host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, dbname="postgres"
    )
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (PG_DB,))
        if not cur.fetchone():
            cur.execute(f'CREATE DATABASE "{PG_DB}"')
            print(f"[INFO] Database '{PG_DB}' berhasil dibuat.")
    conn.close()


def get_pg_conn():
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, dbname=PG_DB
    )


def apply_ddl(conn):
    ddl_path = SQL_DIR / "ddl_star_schema.sql"
    ddl_sql = ddl_path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(ddl_sql)
    conn.commit()
    print("[OK] DDL Star Schema berhasil diverifikasi.")


def quality_gate(df: pd.DataFrame) -> pd.DataFrame:
    """Quality Gate sebelum load ke Data Warehouse."""
    if df.empty:
        raise ValueError("Quality Gate GAGAL: staging_merged_skincare.csv kosong!")

    before = len(df)
    df = df.dropna(subset=["source_id", "snapshot_date", "platform", "brand_name", "canonical_key"]).copy()
    df = df[df["price_final_idr"] > 0].copy()
    df["discount_pct"] = df["discount_pct"].clip(lower=0, upper=100)
    df = df.drop_duplicates(subset=["source_id"])

    dropped = before - len(df)
    print(f"[QUALITY GATE] Passed: {len(df)} rows | Dropped invalid/duplikat: {dropped} rows")
    return df


def date_tuple(date_str: str):
    dt = datetime.strptime(date_str, "%Y-%m-%d").date()
    return (
        int(dt.strftime("%Y%m%d")),
        dt,
        dt.year,
        (dt.month - 1) // 3 + 1,
        dt.month,
        dt.strftime("%B"),
        dt.day,
        dt.isoweekday(),
        dt.isoweekday() >= 6,
    )


def load_dimensions(conn, df_snap: pd.DataFrame, review_docs: list):
    # 1. dim_date (gabungan semua tanggal snapshot & tanggal ulasan)
    all_dates = set(df_snap["snapshot_date"].dropna().astype(str).unique())
    for r in review_docs:
        d = r.get("review_date")
        if d and len(str(d)) == 10:
            all_dates.add(str(d))

    date_rows = [date_tuple(d) for d in sorted(all_dates)]
    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO dim.dim_date
                (date_key, full_date, year, quarter, month, month_name, day, day_of_week, is_weekend)
            VALUES %s
            ON CONFLICT (date_key) DO NOTHING
            """,
            date_rows,
        )

    # 2. dim_platform
    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO dim.dim_platform (platform_name, ingestion_method, base_url)
            VALUES %s
            ON CONFLICT (platform_name) DO UPDATE
            SET ingestion_method = EXCLUDED.ingestion_method,
                base_url = EXCLUDED.base_url
            """,
            PLATFORMS,
        )

    # 3. dim_brand
    all_brands = set(df_snap["brand_name"].dropna().astype(str).unique())
    for r in review_docs:
        b = r.get("brand_name")
        if b:
            all_brands.add(str(b))

    brand_rows = [(b,) for b in sorted(all_brands)]
    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO dim.dim_brand (brand_name)
            VALUES %s
            ON CONFLICT (brand_name) DO NOTHING
            """,
            brand_rows,
        )

    conn.commit()

    # Ambil lookup map brand & platform
    with conn.cursor() as cur:
        cur.execute("SELECT brand_name, brand_key FROM dim.dim_brand")
        brand_map = dict(cur.fetchall())
        cur.execute("SELECT platform_name, platform_key FROM dim.dim_platform")
        platform_map = dict(cur.fetchall())

    # 4. dim_product (1 baris per canonical_key)
    prod_df = (
        df_snap.sort_values(["match_status", "snapshot_date"], ascending=[True, False])
        .drop_duplicates(subset=["canonical_key"], keep="first")
    )

    prod_rows = []
    seen_ckeys = set()
    for _, row in prod_df.iterrows():
        ckey = str(row["canonical_key"])[:255]
        if ckey in seen_ckeys:
            continue
        seen_ckeys.add(ckey)
        prod_rows.append((
            ckey,
            brand_map[str(row["brand_name"])],
            str(row["skincare_category"]),
            str(row["clean_name"]),
            str(row["raw_product_name"]),
            str(row["match_status"]),
        ))

    # Pastikan canonical_key dari ulasan yang mungkin belum ada tetap masuk dim_product
    for r in review_docs:
        ckey = str(r.get("canonical_key") or "")[:255]
        bname = str(r.get("brand_name") or "")
        if ckey and bname in brand_map and ckey not in seen_ckeys:
            seen_ckeys.add(ckey)
            clean_fallback = ckey.split("::", 1)[-1]
            prod_rows.append((
                ckey,
                brand_map[bname],
                "Other Skincare",
                clean_fallback,
                clean_fallback.title(),
                "single_platform",
            ))

    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO dim.dim_product
                (canonical_key, brand_key, skincare_category, product_name_clean, product_name_display, match_status)
            VALUES %s
            ON CONFLICT (canonical_key) DO UPDATE
            SET skincare_category    = EXCLUDED.skincare_category,
                product_name_clean   = EXCLUDED.product_name_clean,
                product_name_display = EXCLUDED.product_name_display,
                match_status         = EXCLUDED.match_status
            """,
            prod_rows,
        )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute("SELECT canonical_key, product_key FROM dim.dim_product")
        product_map = dict(cur.fetchall())

    print(
        f"[OK] Dimensions loaded -> dim_date: {len(date_rows)}, dim_brand: {len(brand_map)}, "
        f"dim_platform: {len(platform_map)}, dim_product: {len(product_map)}"
    )
    return brand_map, platform_map, product_map


def load_fact_snapshots(conn, df_snap: pd.DataFrame, brand_map, platform_map, product_map):
    rows = []
    for _, r in df_snap.iterrows():
        ckey = str(r["canonical_key"])[:255]
        rows.append((
            str(r["source_id"]),
            int(str(r["snapshot_date"]).replace("-", "")),
            platform_map[str(r["platform"])],
            brand_map[str(r["brand_name"])],
            product_map[ckey],
            str(r.get("platform_product_id") or ""),
            float(r["price_original_idr"]),
            float(r["price_final_idr"]),
            float(r["discount_pct"]),
            int(r["is_in_stock"]),
            int(r["is_flashsale"]),
            float(r["rating"]),
            int(r["review_count"]),
            int(r["variant_count"]),
            str(r["match_status"]),
            float(r["match_score"]),
            str(r.get("product_url") or ""),
        ))

    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO fact.fact_product_price_snapshot (
                source_id, date_key, platform_key, brand_key, product_key,
                platform_product_id, price_original_idr, price_final_idr, discount_pct,
                is_in_stock, is_flashsale, rating, review_count, variant_count,
                match_status, match_score, product_url
            )
            VALUES %s
            ON CONFLICT (source_id) DO UPDATE SET
                product_key        = EXCLUDED.product_key,
                price_original_idr = EXCLUDED.price_original_idr,
                price_final_idr    = EXCLUDED.price_final_idr,
                discount_pct       = EXCLUDED.discount_pct,
                is_in_stock        = EXCLUDED.is_in_stock,
                is_flashsale       = EXCLUDED.is_flashsale,
                rating             = EXCLUDED.rating,
                review_count       = EXCLUDED.review_count,
                variant_count      = EXCLUDED.variant_count,
                match_status       = EXCLUDED.match_status,
                match_score        = EXCLUDED.match_score,
                product_url        = EXCLUDED.product_url,
                loaded_at          = NOW()
            """,
            rows,
            page_size=500,
        )
    conn.commit()
    print(f"[OK] fact_product_price_snapshot upserted: {len(rows)} rows")
    return len(rows)


def load_fact_reviews(conn, review_docs: list, brand_map, platform_map, product_map):
    rows = []
    seen = set()
    for r in review_docs:
        sid = str(r.get("source_id") or "")
        rdate = str(r.get("review_date") or "")
        plat = str(r.get("platform") or "Sociolla")
        bname = str(r.get("brand_name") or "")
        ckey = str(r.get("canonical_key") or "")[:255]

        if not sid or sid in seen or len(rdate) != 10:
            continue
        if plat not in platform_map or bname not in brand_map or ckey not in product_map:
            continue
        seen.add(sid)

        rows.append((
            sid,
            str(r.get("review_id") or ""),
            int(rdate.replace("-", "")),
            platform_map[plat],
            brand_map[bname],
            product_map[ckey],
            float(r.get("average_rating") or 0),
            float(r.get("star_effectiveness") or 0),
            float(r.get("star_value_for_money") or 0),
            str(r.get("is_recommended")) if r.get("is_recommended") is not None else None,
            str(r.get("is_repurchase")) if r.get("is_repurchase") is not None else None,
            bool(r.get("is_verified_purchase")),
        ))

    if rows:
        with conn.cursor() as cur:
            execute_values(
                cur,
                """
                INSERT INTO fact.fact_product_review (
                    source_id, review_id, date_key, platform_key, brand_key, product_key,
                    average_rating, star_effectiveness, star_value_for_money,
                    is_recommended, is_repurchase, is_verified_purchase
                )
                VALUES %s
                ON CONFLICT (source_id) DO UPDATE SET
                    average_rating       = EXCLUDED.average_rating,
                    star_effectiveness   = EXCLUDED.star_effectiveness,
                    star_value_for_money = EXCLUDED.star_value_for_money,
                    is_recommended       = EXCLUDED.is_recommended,
                    is_repurchase        = EXCLUDED.is_repurchase,
                    is_verified_purchase = EXCLUDED.is_verified_purchase,
                    loaded_at            = NOW()
                """,
                rows,
                page_size=500,
            )
        conn.commit()
    print(f"[OK] fact_product_review upserted: {len(rows)} rows")
    return len(rows)


def sync_etl_logs(conn, log_docs: list, load_metrics: dict):
    rows = []
    for doc in log_docs:
        recs = int(doc.get("total_records") or 0)
        status = "BLOCKED_403" if (doc.get("source") == "sociolla" and recs == 0) else "SUCCESS"
        rows.append((
            str(doc["_id"]),
            str(doc.get("stage") or "unknown"),
            str(doc.get("source") or "unknown"),
            str(doc.get("method") or ""),
            doc.get("run_at") or datetime.now(timezone.utc).isoformat(),
            int(doc.get("total_requests") or 0),
            recs,
            float(doc.get("duration_sec") or 0),
            float(doc.get("avg_latency_ms") or 0),
            float(doc.get("throughput_rec_per_sec") or 0),
            status,
            None,
        ))

    if rows:
        with conn.cursor() as cur:
            execute_values(
                cur,
                """
                INSERT INTO etl.run_log (
                    mongo_log_id, stage, source, method, run_at,
                    total_requests, total_records, duration_sec,
                    avg_latency_ms, throughput_rec_per_sec, status, notes
                )
                VALUES %s
                ON CONFLICT (mongo_log_id) DO NOTHING
                """,
                rows,
            )

    # Catat log tahap load_dw ini sendiri
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO etl.run_log (
                stage, source, method, run_at, total_requests, total_records,
                duration_sec, avg_latency_ms, throughput_rec_per_sec, status, notes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                load_metrics["stage"],
                load_metrics["source"],
                load_metrics["method"],
                load_metrics["run_at"],
                0,
                load_metrics["total_records"],
                load_metrics["duration_sec"],
                0,
                load_metrics["throughput_rec_per_sec"],
                "SUCCESS",
                load_metrics["notes"],
            ),
        )
    conn.commit()
    print(f"[OK] etl.run_log synced ({len(rows)} mongo logs + 1 load_dw log)")


def print_dw_summary(conn):
    print("\n=== RINGKASAN ISI DATA WAREHOUSE (PostgreSQL 18) ===")
    tables = [
        "dim.dim_date",
        "dim.dim_brand",
        "dim.dim_platform",
        "dim.dim_product",
        "fact.fact_product_price_snapshot",
        "fact.fact_product_review",
        "etl.run_log",
    ]
    total_facts = 0
    with conn.cursor() as cur:
        for tbl in tables:
            cur.execute(f"SELECT COUNT(*) FROM {tbl}")
            cnt = cur.fetchone()[0]
            if tbl.startswith("fact."):
                total_facts += cnt
            print(f"  {tbl:36s}: {cnt:,} rows")
    print(f"  {'TOTAL FACT ROWS':36s}: {total_facts:,} rows")


if __name__ == "__main__":
    print("=== LOAD STAR SCHEMA -> POSTGRESQL 18 ===")
    t0 = time.perf_counter()

    csv_path = OUTPUT_DIR / "staging_merged_skincare.csv"
    df_snap = quality_gate(pd.read_csv(csv_path))

    mongo_client = MongoClient(MONGO_URI)
    mdb = mongo_client[MONGO_DB]
    review_docs = list(mdb["raw_sociolla_reviews"].find())
    log_docs = list(mdb["etl_run_log"].find())
    print(f"[INFO] MongoDB -> reviews: {len(review_docs)}, etl_run_log: {len(log_docs)}")

    ensure_database_exists()
    conn = get_pg_conn()
    try:
        apply_ddl(conn)
        brand_map, platform_map, product_map = load_dimensions(conn, df_snap, review_docs)
        n_snap = load_fact_snapshots(conn, df_snap, brand_map, platform_map, product_map)
        n_rev = load_fact_reviews(conn, review_docs, brand_map, platform_map, product_map)

        dur = round(time.perf_counter() - t0, 2)
        total_loaded = n_snap + n_rev
        load_metrics = {
            "stage": "load_dw",
            "source": "postgresql_18",
            "method": "psycopg2_upsert",
            "run_at": datetime.now(timezone.utc).isoformat(),
            "total_records": total_loaded,
            "duration_sec": dur,
            "throughput_rec_per_sec": round(total_loaded / dur, 2) if dur > 0 else 0,
            "notes": f"snapshots={n_snap}, reviews={n_rev}",
        }
        sync_etl_logs(conn, log_docs, load_metrics)
        print_dw_summary(conn)
        print(f"\nSelesai dalam {dur} detik!")
    finally:
        conn.close()
