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

# Scope: skincare WAJAH. Makeup, bodycare, haircare, parfum, lip care, dan aksesori dikeluarkan.
NON_SKINCARE_PAT = re.compile(
    r"\b(lip\w*|cushion|foundation|concealer|loose\s*powder|face\s*powder|compact\s*powder|"
    r"cake\s*powder|matte\s*powder|power\s*powder|hair\s*powder|bedak|two\s*way\s*cake|bb\s*cream|dd\s*cream|"
    r"colourverse|blush(\s*on)?|mascara|(eye\s*)?liner|starliner|eyebrow|brow|eye\s*shadow|eye\s*palette|bronzer|highlighter|"
    r"make\s*up\s*(set|bundle)|setting\s*spray|primer(?!\s*sunscreen)|tint|cheek|brush|blender|"
    r"parfum\w*|perfume\w*|eau\s*de|cologne|edt|edp|body|bacne|axillary|shower|bath|deodorant|antiperspirant|"
    r"shampoo|conditioner|pomade|hair|beard|hand\s*cream|toothpaste)\b",
    re.IGNORECASE,
)
# Produk wajah yang mengandung kata di atas
KEEP_PAT = re.compile(r"face\s*(&|and)\s*body\s*sunscreen", re.IGNORECASE)

BUNDLE_PAT = re.compile(
    r"\b(set|bundle|kit|combos?|package|starter\s*pack|value\s*pack|mini\s*series|daily\s*kit)\b|"
    r"\bbhr\b|cetaphil for", re.IGNORECASE)

# Urutan penting: yang paling spesifik di atas
SKINCARE_RULES = [
    ("Bundle", BUNDLE_PAT.pattern),
    ("Eye & Spot Care", r"\b(eye\s*cream|eye\s*serum|eye\s*gel|acne\s*spot|spot\s*treatment|patch|eyemazing)\b"),
    ("Mask", r"\b(mask(?!\s*serum)|masker|clay\s*stick)\b(?!.*\bserum$)"),
    ("Sunscreen", r"\b(sunscreen|sunblock|sun\s*(serum|gel|stick|spray|ampoule|essence)|sun[- ]essence|uv\s*shield|perfect\s*uv|sun\s*spf|spf\s*\d+)\b|beat the sun"),
    ("Cleanser", r"\b(cleanser|cleansing|facial\s*(wash|foam|soap)|face\s*(wash|soap)|micellar|foam\w*|scrub|peeling|perfect\s*whip|whip|white\s*clay|makeup\s*remover|soap)\b"),
    ("Toner", r"\b(toner|essence|mist|pads?)\b"),
    ("Serum", r"\b(serum|ampoule|booster|concentrate|elixir|retinol|niacinamide|vitamin\s*c|salicylic|collagen|arbutin)\b"),
    ("Moisturizer", r"\b(moisturi[sz]er|moisture|cream|gel|lotion|emulsion|barrier|balm|milk)\b"),
]


def classify_skincare(name: str) -> str:
    if not name or (NON_SKINCARE_PAT.search(name) and not KEEP_PAT.search(name)):
        return "Non-Skincare"
    for cat, pat in SKINCARE_RULES:
        if re.search(pat, name, re.IGNORECASE):
            return cat
    return "Other Skincare"


SIZE_PAT = re.compile(
    r"(?:\b(\d+)\s*(?:x|×|pcs\s*x)\s*)?(\d+(?:[.,]\d+)?)\s*(ml|gram|gr|g)\b(?:\s*[x×]\s*(\d+)\b)?", re.IGNORECASE)
TWIN_PAT = re.compile(r"\b(twin\s*pack|isi\s*2)\b", re.IGNORECASE)
PROMO_PAT = re.compile(r"\b(clearance\s*sale|buy\s*\d\s*get\s*\d|b1g1)\b", re.IGNORECASE)


def parse_size(name: str):
    """Kembalikan (ukuran, satuan, jumlah_pack). Diambil dari nama asli."""
    m = SIZE_PAT.search(name or "")
    size = float(m[2].replace(",", ".")) if m else None
    unit = ("ml" if m[3].lower() == "ml" else "g") if m else None
    pack = int(m[1] or m[4] or 1) if m else 1
    if pack == 1 and TWIN_PAT.search(name or ""):
        pack = 2
    return size, unit, pack


def clean_product_name(name: str, brand: str = "") -> str:
    if not name:
        return ""
    text = name.lower()
    text = PROMO_PAT.sub(" ", text)
    text = TWIN_PAT.sub(" ", text)
    text = SIZE_PAT.sub(" ", text)
    if brand:
        aliases = [brand.lower()] + (["scarlett"] if brand.lower().startswith("scarlett") else [])
        for alias in aliases:
            text = re.sub(rf"\b{re.escape(alias)}\b", " ", text)
    text = re.sub(r"\b(by\s+wardah|new packaging|renewal|revamp|new shades|sale)\b", " ", text)
    text = re.sub(r"\bmoisturis", "moisturiz", text)
    text = re.sub(r"[^a-z0-9%\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def match_attrs(raw_name: str) -> dict:
    """Atribut yang harus konsisten agar dua listing boleh dipasangkan."""
    low = raw_name.lower()
    size, unit, pack = parse_size(raw_name)
    promo = PROMO_PAT.search(low)
    return {
        "size": (size, unit) if size else None,
        "pack": pack,
        "promo": re.sub(r"\s+", "", promo[0]) if promo else "",
        "flags": (bool(re.search(r"\brefill\b", low)), bool(re.search(r"\btravel\b", low)),
                  bool(re.search(r"\bmini\b", low)), bool(BUNDLE_PAT.search(low)),
                  bool(re.search(r"\bacne\b", low)), bool(re.search(r"\boil\b(?!\s*(free|control|&|and))", low))),
        "category": classify_skincare(raw_name),
        "numbers": (frozenset(re.findall(r"(\d+(?:[.,]\d+)?)\s*%", low)),
                    frozenset(re.findall(r"spf\s*(\d+)", low))),
    }


def compatible(a: dict, b: dict) -> bool:
    if (a["pack"], a["promo"], a["flags"], a["category"]) != (b["pack"], b["promo"], b["flags"], b["category"]):
        return False
    if a["size"] and b["size"] and a["size"] != b["size"]:
        return False
    # angka persen / SPF hanya ditolak jika keduanya menyebutkan dan berbeda
    return all(not x or not y or x == y for x, y in zip(a["numbers"], b["numbers"]))


def build_key(brand: str, clean: str, attrs: dict) -> str:
    parts = [f"{brand.lower()}::{clean}"]
    if attrs["size"]:
        parts.append(f"{attrs['size'][0]:g}{attrs['size'][1]}")
    if attrs["pack"] > 1:
        parts.append(f"x{attrs['pack']}")
    if attrs["promo"]:
        parts.append(attrs["promo"])
    return "|".join(parts)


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
    """Cocokkan produk Sociolla <-> Beautyhaul per tanggal snapshot & brand (skor tertinggi dulu)."""
    df = df.copy()
    df["match_status"] = "single_platform"
    df["match_score"] = 0.0
    attrs = {i: match_attrs(n) for i, n in df["raw_product_name"].items()}
    df["size_value"] = [attrs[i]["size"][0] if attrs[i]["size"] else None for i in df.index]
    df["size_unit"] = [attrs[i]["size"][1] if attrs[i]["size"] else None for i in df.index]
    df["pack_qty"] = [attrs[i]["pack"] for i in df.index]
    df["canonical_key"] = [build_key(df.at[i, "brand_name"], df.at[i, "clean_name"], attrs[i]) for i in df.index]

    for _, grp in df.groupby(["snapshot_date", "brand_name"]):
        soc = grp[grp["platform"] == "Sociolla"].index
        bh = grp[grp["platform"] == "Beautyhaul"].index
        pairs = []
        for si in soc:
            for bi in bh:
                if not compatible(attrs[si], attrs[bi]):
                    continue
                score = SequenceMatcher(None, df.at[si, "clean_name"], df.at[bi, "clean_name"]).ratio()
                if score >= threshold:
                    size_bonus = attrs[si]["size"] == attrs[bi]["size"]
                    pairs.append((score, size_bonus, si, bi))

        used = set()
        for score, _, si, bi in sorted(pairs, key=lambda x: (-x[0], -x[1], x[2], x[3])):
            if si in used or bi in used:
                continue
            used.update([si, bi])
            merged = dict(attrs[si])
            merged["size"] = attrs[si]["size"] or attrs[bi]["size"]
            key = build_key(df.at[si, "brand_name"], df.at[si, "clean_name"], merged)
            for i in (si, bi):
                df.at[i, "canonical_key"] = key
                df.at[i, "match_status"] = "matched_both"
                df.at[i, "match_score"] = round(score, 3)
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