import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv
from pymongo import MongoClient, UpdateOne

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "pbl_skincare_staging")
ALL_BRANDS = [
    "skintific", "cetaphil", "avoskin", "wardah", "kahf",
    "azarine", "npure", "scarlett", "senka", "hada labo",
]
TARGET_BRANDS = ALL_BRANDS

URL = "https://soco-api.sociolla.com/global-search"
HEADERS = {
    "User-Agent": "PBL-Skincare-Benchmark/1.0 (academic research)",
    "soc-platform": "sociolla-web-desktop",
}


def extract_brand(brand_keyword, limit=20):
    records = []
    latencies = []
    snapshot_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    skip = 0

    while True:
        params = {
            "filter": json.dumps({
                "keyword": brand_keyword,
                "types": ["add-review", "brand"],
                "is_old_request": True,
                "is_old_response": False,
                "skip_counts": True,
                "classification": {
                    "$nin": ["gwp_non_sellable", "bundle_non_sellable", "testers"]
                },
            }),
            "limit": limit,
            "skip": skip,
        }

        t0 = time.perf_counter()
        resp = requests.get(URL, headers=HEADERS, params=params, timeout=15)
        lat_ms = round((time.perf_counter() - t0) * 1000, 2)
        latencies.append(lat_ms)

        if resp.status_code != 200:
            print(f"[ERROR] Brand: {brand_keyword} | skip={skip} | HTTP {resp.status_code}")
            print(f"Response: {resp.text[:500]}")
            print(f"Retry-After: {resp.headers.get('Retry-After', '-')}")
            if resp.status_code == 403:
                raise SystemExit("Akses ditolak oleh Sociolla.")
            raise SystemExit("Ekstraksi gagal. Data belum disimpan ke MongoDB.")

        items = resp.json().get("data", {}).get("add-review", [])
        if not items:
            break

        for item in items:
            b_name = (item.get("brand") or {}).get("name", "")
            if brand_keyword.lower() not in b_name.lower():
                continue

            prod_id = item.get("id") or item.get("_id")
            records.append({
                "source_id": f"sociolla_{prod_id}_{snapshot_date}",
                "platform": "sociolla",
                "snapshot_date": snapshot_date,
                "brand_query": brand_keyword,
                "raw_data": item,
                "ingestion_metadata": {
                    "method": "rest_api_json",
                    "source_url": resp.url,
                    "latency_ms": lat_ms,
                    "ingested_at": datetime.now(timezone.utc).isoformat(),
                },
            })

        if len(items) < limit:
            break

        skip += limit
        time.sleep(0.5)

    avg_lat = round(sum(latencies) / len(latencies), 2) if latencies else 0
    return records, latencies, avg_lat


def save_to_mongo(records, metrics):
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]

    ins, upd = 0, 0
    if records:
        col = db["raw_sociolla"]
        col.create_index("source_id", unique=True)
        ops = [UpdateOne({"source_id": r["source_id"]}, {"$set": r}, upsert=True) for r in records]
        res = col.bulk_write(ops, ordered=False)
        ins, upd = res.upserted_count, res.modified_count

    db["etl_run_log"].insert_one(metrics)
    return ins, upd


if __name__ == "__main__":
    print(f"=== EXTRACT SOCIOLLA ({len(TARGET_BRANDS)} BRAND) -> MONGODB ===")
    t_start = time.perf_counter()
    all_recs = []
    all_latencies = []

    for brand in TARGET_BRANDS:
        recs, lats, avg_lat = extract_brand(brand)
        print(f"[OK] {brand:12s} | {len(lats):2d} req | {len(recs):3d} produk | avg latency: {avg_lat} ms")
        all_recs.extend(recs)
        all_latencies.extend(lats)

    dur = round(time.perf_counter() - t_start, 2)
    avg_all = round(sum(all_latencies) / len(all_latencies), 2) if all_latencies else 0
    throughput = round(len(all_recs) / dur, 2) if dur > 0 else 0

    metrics = {
        "stage": "extract",
        "source": "sociolla",
        "method": "rest_api_json",
        "run_at": datetime.now(timezone.utc).isoformat(),
        "total_requests": len(all_latencies),
        "total_records": len(all_recs),
        "duration_sec": dur,
        "avg_latency_ms": avg_all,
        "throughput_rec_per_sec": throughput,
    }
    ins, upd = save_to_mongo(all_recs, metrics)
    print(f"\nSelesai dalam {dur}s | Avg Latency: {avg_all} ms | Throughput: {throughput} rec/s")
    print(f"MongoDB ({MONGO_DB}.raw_sociolla) -> Inserted: {ins}, Updated: {upd}")
