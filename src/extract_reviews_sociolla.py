import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from pymongo import MongoClient, UpdateOne

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "output"
load_dotenv(BASE_DIR / ".env")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "pbl_skincare_staging")

URL = "https://soco-api.sociolla.com/reviews"
HEADERS = {
    "User-Agent": "PBL-Skincare-Benchmark/1.0 (academic research)",
    "soc-platform": "sociolla-web-desktop",
}

CUTOFF_DATE = "2025-12-01"  # rentang 1 tahun ke belakang
TOP_N_PER_BRAND = 15        # 15 produk populer per brand (10 brand = max 150 produk)
MAX_PAGES_PER_PROD = 5      # max 100 ulasan per produk agar target >= 10.000 rows tercapai
LIMIT = 20


def get_target_products():
    """Ambil top N produk skincare Sociolla per brand dari hasil staging."""
    df = pd.read_csv(OUTPUT_DIR / "staging_merged_skincare.csv")
    latest_date = df["snapshot_date"].max()
    soc = df[(df["platform"] == "Sociolla") & (df["snapshot_date"] == latest_date) & (df["review_count"] > 0)].copy()

    # Prioritaskan produk yang matched_both dan punya banyak review
    soc["is_matched"] = (soc["match_status"] == "matched_both").astype(int)
    soc = soc.sort_values(["brand_name", "is_matched", "review_count"], ascending=[True, False, False])

    selected = soc.groupby("brand_name").head(TOP_N_PER_BRAND)
    return selected[["platform_product_id", "brand_name", "canonical_key", "raw_product_name"]].to_dict("records")


def extract_reviews_for_product(prod):
    pid = int(float(prod["platform_product_id"]))
    records = []
    latencies = []

    for page in range(MAX_PAGES_PER_PROD):
        skip = page * LIMIT
        params = {
            "filter": json.dumps({"product_id": pid}),
            "limit": LIMIT,
            "skip": skip,
            "sort": "-created_at",
        }

        t0 = time.perf_counter()
        resp = requests.get(URL, headers=HEADERS, params=params, timeout=15)
        lat_ms = round((time.perf_counter() - t0) * 1000, 2)
        latencies.append(lat_ms)

        if resp.status_code != 200:
            break

        items = resp.json().get("data", [])
        if not items:
            break

        reached_cutoff = False
        for r in items:
            created = (r.get("created_at") or "")[:10]
            if not created:
                continue
            if created < CUTOFF_DATE:
                reached_cutoff = True
                break

            rev_id = r.get("_id")
            records.append({
                "source_id": f"soc_rev_{rev_id}",
                "review_id": rev_id,
                "platform": "Sociolla",
                "platform_product_id": str(pid),
                "brand_name": prod["brand_name"],
                "canonical_key": prod["canonical_key"],
                "review_date": created,
                "average_rating": float(r.get("average_rating") or 0),
                "star_effectiveness": float(r.get("star_effectiveness") or 0),
                "star_value_for_money": float(r.get("star_value_for_money") or 0),
                "is_recommended": r.get("is_recommended"),
                "is_repurchase": r.get("is_repurchase"),
                "is_verified_purchase": bool(r.get("is_verified_purchase")),
                "ingestion_metadata": {
                    "method": "rest_api_json",
                    "latency_ms": lat_ms,
                    "ingested_at": datetime.now(timezone.utc).isoformat(),
                },
            })

        if reached_cutoff or len(items) < LIMIT:
            break
        time.sleep(0.35)

    return records, latencies


def save_to_mongo(records, metrics):
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]

    ins, upd = 0, 0
    if records:
        col = db["raw_sociolla_reviews"]
        col.create_index("source_id", unique=True)
        ops = [UpdateOne({"source_id": r["source_id"]}, {"$set": r}, upsert=True) for r in records]
        res = col.bulk_write(ops, ordered=False)
        ins, upd = res.upserted_count, res.modified_count

    db["etl_run_log"].insert_one(metrics)
    return ins, upd


if __name__ == "__main__":
    print("=== EXTRACT ULASAN 1 TAHUN SOCIOLLA -> MONGODB ===")
    t_start = time.perf_counter()

    products = get_target_products()
    n_brands = len({p["brand_name"] for p in products})
    print(f"Target produk populer lintas {n_brands} brand: {len(products)} produk (cutoff >= {CUTOFF_DATE})\n")

    all_revs = []
    all_lats = []
    for i, prod in enumerate(products, 1):
        revs, lats = extract_reviews_for_product(prod)
        all_revs.extend(revs)
        all_lats.extend(lats)
        if i % 10 == 0 or i == len(products):
            print(f"  Progress: {i:2d}/{len(products)} produk | Total ulasan terkumpul: {len(all_revs)}")

    dur = round(time.perf_counter() - t_start, 2)
    avg_lat = round(sum(all_lats) / len(all_lats), 2) if all_lats else 0
    throughput = round(len(all_revs) / dur, 2) if dur > 0 else 0

    metrics = {
        "stage": "extract_reviews",
        "source": "sociolla_reviews",
        "method": "rest_api_json",
        "run_at": datetime.now(timezone.utc).isoformat(),
        "total_requests": len(all_lats),
        "total_records": len(all_revs),
        "duration_sec": dur,
        "avg_latency_ms": avg_lat,
        "throughput_rec_per_sec": throughput,
    }
    ins, upd = save_to_mongo(all_revs, metrics)

    # Ringkasan rentang tanggal
    if all_revs:
        dates = [r["review_date"] for r in all_revs]
        print(f"\nRentang tanggal ulasan: {min(dates)} s.d. {max(dates)}")
    print(f"Selesai dalam {dur}s | Avg Latency: {avg_lat} ms | Throughput: {throughput} rec/s")
    print(f"MongoDB ({MONGO_DB}.raw_sociolla_reviews) -> Inserted: {ins}, Updated: {upd}")
