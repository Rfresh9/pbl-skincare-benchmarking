import os
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from pymongo import MongoClient

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "output"
load_dotenv(BASE_DIR / ".env")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "pbl_skincare_staging")

NON_SKINCARE_PAT = re.compile(
    r"\b(lip|lipstick|lipstik|liptint|lip\s*cream|lip\s*gloss|lip\s*balm|cushion|foundation|"
    r"concealer|powder|bedak|blush|mascara|eyeliner|eyebrow|eyeshadow|bronzer|highlighter|"
    r"parfum|perfume|eau\s*de|cologne|body\s*mist|deodorant|deo|shampoo|conditioner|pomade|"
    r"hair|body\s*wash|body\s*lotion|hand\s*cream|toothpaste|beard|edt|edp|fragrance|setting\s*spray|primer|tint|cheek|brow)\b",
    re.IGNORECASE,
)

SKINCARE_RULES = [
    ("Sunscreen", r"\b(sunscreen|sunblock|sun\s*serum|sun\s*gel|uv\s*shield|spf)\b"),
    ("Cleanser", r"\b(cleanser|facial\s*wash|face\s*wash|micellar|cleansing|foam|scrub|peeling|exfoliat)\b"),
    ("Toner", r"\b(toner|essence|mist)\b"),
    ("Serum", r"\b(serum|ampoule|booster|concentrate|elixir|retinol|niacinamide|vitamin\s*c|salicylic)\b"),
    ("Moisturizer", r"\b(moisturizer|moisturiser|cream|gel|lotion|emulsion|barrier|balm|night\s*cream|day\s*cream)\b"),
    ("Mask", r"\b(mask|masker|clay\s*stick|sheet\s*mask|sleeping\s*mask|mud)\b"),
    ("Eye & Spot Care", r"\b(eye\s*cream|eye\s*serum|acne\s*spot|spot\s*treatment|patch)\b"),
]


def classify_skincare(name: str) -> str:
    if not name or NON_SKINCARE_PAT.search(name):
        return "Non-Skincare"
    for cat, pat in SKINCARE_RULES:
        if re.search(pat, name, re.IGNORECASE):
            return cat
    return "Other Skincare"


def clean_product_name(name: str, brand: str = "") -> str:
    if not name:
        return ""
    text = name.lower()
    text = re.sub(r"\[.*?\]|\(.*?\)", " ", text)
    if brand:
        text = re.sub(rf"\b{re.escape(brand.lower())}\b", " ", text)
    text = re.sub(r"\b(\d+)\s*(gr|gram)\b", r"\1g", text)
    text = re.sub(r"\b(\d+)\s*(ml)\b", r"\1ml", text)
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_sociolla(docs):
    rows = []
    for d in docs:
        raw = d.get("raw_data", {})
        brand = (raw.get("brand") or {}).get("name", "").strip()
        name = (raw.get("name") or "").strip()
        stats = raw.get("review_stats") or {}
        combos = raw.get("combinations") or []

        orig_price = raw.get("min_price") or 0
        final_price = orig_price
        if combos and isinstance(combos, list):
            prices = [c.get("price") for c in combos if c.get("price")]
            disc_prices = [c.get("price_after_discount") or c.get("price") for c in combos if c.get("price")]
            if prices:
                orig_price = min(prices)
            if disc_prices:
                final_price = min(disc_prices)

        discount_pct = round((orig_price - final_price) / orig_price * 100, 2) if orig_price > 0 and final_price < orig_price else 0.0

        rows.append({
            "source_id": d.get("source_id"),
            "platform_product_id": str(raw.get("id") or raw.get("_id") or ""),
            "platform": "Sociolla",
            "snapshot_date": d.get("snapshot_date"),
            "brand_name": brand.title(),
            "skincare_category": classify_skincare(name),
            "raw_product_name": name,
            "clean_name": clean_product_name(name, brand),
            "price_original_idr": float(orig_price),
            "price_final_idr": float(final_price),
            "discount_pct": float(discount_pct),
            "is_in_stock": 1 if raw.get("is_in_stock_sociolla") else 0,
            "is_flashsale": 1 if raw.get("is_flashsale") else 0,
            "rating": float(stats.get("average_rating") or 0),
            "review_count": int(stats.get("total_reviews") or 0),
            "variant_count": len(combos) if combos else 1,
            "product_url": raw.get("url_sociolla") or "",
        })
    return rows


def normalize_beautyhaul(docs):
    rows = []
    for d in docs:
        raw = d.get("raw_data", {})
        brand = (raw.get("brand_name") or "").strip()
        name = (raw.get("title") or "").strip()

        orig_price = raw.get("price_normal_low") or raw.get("min_price") or 0
        final_price = raw.get("min_price") or orig_price
        if raw.get("is_flash_sale") and raw.get("fs_price_low"):
            final_price = min(final_price, raw.get("fs_price_low"))

        discount_pct = float(raw.get("discount_percentage") or 0)
        if discount_pct == 0 and orig_price > 0 and final_price < orig_price:
            discount_pct = round((orig_price - final_price) / orig_price * 100, 2)

        slug = raw.get("slug") or ""
        rows.append({
            "source_id": d.get("source_id"),
            "platform_product_id": str(raw.get("id") or ""),
            "platform": "Beautyhaul",
            "snapshot_date": d.get("snapshot_date"),
            "brand_name": brand.title(),
            "skincare_category": classify_skincare(name),
            "raw_product_name": name,
            "clean_name": clean_product_name(name, brand),
            "price_original_idr": float(orig_price),
            "price_final_idr": float(final_price),
            "discount_pct": float(discount_pct),
            "is_in_stock": 0 if raw.get("stock_oos") else 1,
            "is_flashsale": 1 if raw.get("is_flash_sale") else 0,
            "rating": float(raw.get("review_rated") or 0),
            "review_count": int(raw.get("review_count") or 0),
            "variant_count": int(raw.get("variant_count") or 1),
            "product_url": f"https://www.beautyhaul.com/product/detail/{slug}" if slug else "",
        })
    return rows


def merge_products(df: pd.DataFrame, threshold: float = 0.78) -> pd.DataFrame:
    """Cocokkan produk Sociolla <-> Beautyhaul per tanggal snapshot & brand."""
    df = df.copy()
    df["canonical_key"] = ""
    df["match_status"] = "single_platform"
    df["match_score"] = 0.0

    for (sdate, brand), grp in df.groupby(["snapshot_date", "brand_name"]):
        soc_idx = grp[grp["platform"] == "Sociolla"].index.tolist()
        bh_idx = grp[grp["platform"] == "Beautyhaul"].index.tolist()

        used_bh = set()
        for si in soc_idx:
            s_name = df.at[si, "clean_name"]
            best_score, best_bi = 0.0, None
            for bi in bh_idx:
                if bi in used_bh:
                    continue
                score = SequenceMatcher(None, s_name, df.at[bi, "clean_name"]).ratio()
                if score > best_score:
                    best_score, best_bi = score, bi

            if best_bi is not None and best_score >= threshold:
                used_bh.add(best_bi)
                ckey = f"{brand.lower()}::{s_name}"
                df.at[si, "canonical_key"] = ckey
                df.at[best_bi, "canonical_key"] = ckey
                df.at[si, "match_status"] = "matched_both"
                df.at[best_bi, "match_status"] = "matched_both"
                df.at[si, "match_score"] = round(best_score, 3)
                df.at[best_bi, "match_score"] = round(best_score, 3)
            else:
                df.at[si, "canonical_key"] = f"{brand.lower()}::{s_name}"

        for bi in bh_idx:
            if bi not in used_bh:
                df.at[bi, "canonical_key"] = f"{brand.lower()}::{df.at[bi, 'clean_name']}"

    return df


if __name__ == "__main__":
    print("=== TRANSFORM, FILTER SKINCARE, & MERGE ===")
    t0 = time.perf_counter()

    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]

    soc_docs = list(db["raw_sociolla"].find())
    bh_docs = list(db["raw_beautyhaul"].find())
    print(f"Raw MongoDB -> Sociolla: {len(soc_docs)}, Beautyhaul: {len(bh_docs)}")

    df = pd.DataFrame(normalize_sociolla(soc_docs) + normalize_beautyhaul(bh_docs))

    non_skin_mask = df["skincare_category"] == "Non-Skincare"
    invalid_mask = (df["price_final_idr"] <= 0) | (df["clean_name"] == "")

    df_non_skin = df[non_skin_mask].copy()
    df_rejected = df[~non_skin_mask & invalid_mask].copy()
    df_valid = df[~non_skin_mask & ~invalid_mask].drop_duplicates(subset=["source_id"]).copy()

    df_merged = merge_products(df_valid, threshold=0.78)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df_merged.to_csv(OUTPUT_DIR / "staging_merged_skincare.csv", index=False)
    df_non_skin.to_csv(OUTPUT_DIR / "filtered_non_skincare.csv", index=False)
    df_rejected.to_csv(OUTPUT_DIR / "rejected_rows.csv", index=False)

    latest_date = df_merged["snapshot_date"].max()
    latest = df_merged[df_merged["snapshot_date"] == latest_date]
    matched_latest = latest[latest["match_status"] == "matched_both"]

    print(f"\nSelesai dalam {round(time.perf_counter() - t0, 2)} detik!")
    print(f"Tanggal snapshot tersedia : {sorted(df_merged['snapshot_date'].unique())}")
    print(f"Total Skincare Valid      : {len(df_merged)} rows (Non-Skincare: {len(df_non_skin)}, Rejected: {len(df_rejected)})")
    print(f"Snapshot terbaru ({latest_date}): {len(latest)} rows | MATCHED di kedua toko: {matched_latest['canonical_key'].nunique()} pasang")

    print("\n--- SEBARAN PER KATEGORI SKINCARE (SNAPSHOT TERBARU) ---")
    print(latest.groupby(["skincare_category", "platform"]).size().unstack(fill_value=0))

    print("\n--- CONTOH 8 PASANG PRODUK MATCHED & SELISIH HARGA ---")
    if not matched_latest.empty:
        piv = matched_latest.pivot_table(
            index=["brand_name", "skincare_category", "canonical_key"],
            columns="platform",
            values="price_final_idr",
            aggfunc="min",
        ).dropna().reset_index()
        if {"Sociolla", "Beautyhaul"}.issubset(piv.columns):
            piv["selisih_soc_vs_bh"] = piv["Sociolla"] - piv["Beautyhaul"]
            print(piv.head(8).to_string(index=False))
    else:
        print("Belum ada pasangan matched_both pada snapshot terbaru (salah satu platform kosong).")