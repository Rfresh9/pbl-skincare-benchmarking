import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from pymongo import MongoClient, UpdateOne

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "pbl_skincare_staging")
TARGET_BRANDS = [
    "skintific", "cetaphil", "avoskin", "wardah", "kahf",
    "azarine", "npure", "scarlett", "senka", "hada labo",
]

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def extract_brand(brand_keyword, max_pages=20):
    records = []
    latencies = []
    seen_ids = set()
    snapshot_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for page in range(1, max_pages + 1):
        url = f"https://www.beautyhaul.com/search/{page}"

        t0 = time.perf_counter()
        resp = requests.get(url, headers=HEADERS, params={"q": brand_keyword}, timeout=15)
        lat_ms = round((time.perf_counter() - t0) * 1000, 2)
        latencies.append(lat_ms)

        if resp.status_code != 200:
            print(f"  [WARN] {brand_keyword} page={page} status={resp.status_code}")
            break

        soup = BeautifulSoup(resp.text, "html.parser")
        cards = []
        for tag in soup.find_all("div", attrs={"x-data": True}):
            val = tag.get("x-data", "").strip()
            if val.startswith("productCard(") and val.endswith(")"):
                cards.append(json.loads(val[len("productCard("):-1]))

        if not cards:
            break  # halaman kosong, berhenti

        new_on_page = 0
        for item in cards:
            prod_id = item.get("id")
            if prod_id in seen_ids:
                continue
            seen_ids.add(prod_id)
            new_on_page += 1

            b_name = (item.get("brand_name") or "").lower()
            if brand_keyword.lower() not in b_name:
                continue

            records.append({
                "source_id": f"beautyhaul_{prod_id}_{snapshot_date}",
                "platform": "beautyhaul",
                "snapshot_date": snapshot_date,
                "brand_query": brand_keyword,
                "raw_data": item,
                "ingestion_metadata": {
                    "method": "html_scraping_bs4",
                    "source_url": resp.url,
                    "latency_ms": lat_ms,
                    "ingested_at": datetime.now(timezone.utc).isoformat(),
                },
            })

        if new_on_page == 0 or len(cards) < 16:
            break  # sudah halaman terakhir

        time.sleep(0.6)  # jeda sopan

    avg_lat = round(sum(latencies) / len(latencies), 2) if latencies else 0
    return records, latencies, avg_lat


def save_to_mongo(records, metrics):
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]

    ins, upd = 0, 0
    if records:
        col = db["raw_beautyhaul"]
        col.create_index("source_id", unique=True)
        ops = [UpdateOne({"source_id": r["source_id"]}, {"$set": r}, upsert=True) for r in records]
        res = col.bulk_write(ops, ordered=False)
        ins, upd = res.upserted_count, res.modified_count

    db["etl_run_log"].insert_one(metrics)
    return ins, upd


if __name__ == "__main__":
    print(f"=== EXTRACT BEAUTYHAUL ({len(TARGET_BRANDS)} BRAND, HTML BS4) -> MONGODB ===")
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
        "source": "beautyhaul",
        "method": "html_scraping_bs4",
        "run_at": datetime.now(timezone.utc).isoformat(),
        "total_requests": len(all_latencies),
        "total_records": len(all_recs),
        "duration_sec": dur,
        "avg_latency_ms": avg_all,
        "throughput_rec_per_sec": throughput,
    }
    ins, upd = save_to_mongo(all_recs, metrics)
    print(f"\nSelesai dalam {dur}s | Avg Latency: {avg_all} ms | Throughput: {throughput} rec/s")
    print(f"MongoDB ({MONGO_DB}.raw_beautyhaul) -> Inserted: {ins}, Updated: {upd}")