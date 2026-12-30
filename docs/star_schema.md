# Grain dan Star Schema

DDL: `sql/ddl_star_schema.sql` (4 dimensi, 2 fact).

## Grain

| Tabel fact | Grain (1 baris =) | Jenis | Kunci unik | Measure |
|---|---|---|---|---|
| fact.fact_product_price_snapshot | 1 listing produk di 1 platform pada 1 tanggal snapshot | Periodic snapshot | source_id | price_original_idr, price_final_idr, discount_pct, rating, review_count, variant_count |
| fact.fact_product_review | 1 ulasan | Transaction | source_id | average_rating, star_effectiveness, star_value_for_money |

Harga, diskon, dan rating tidak aditif: gunakan AVG/MIN/MAX, bukan SUM. `review_count` adalah angka kumulatif, jadi jangan dijumlahkan lintas tanggal.

## Diagram

```mermaid
erDiagram
    dim_date ||--o{ fact_product_price_snapshot : date_key
    dim_platform ||--o{ fact_product_price_snapshot : platform_key
    dim_brand ||--o{ fact_product_price_snapshot : brand_key
    dim_product ||--o{ fact_product_price_snapshot : product_key
    dim_date ||--o{ fact_product_review : date_key
    dim_platform ||--o{ fact_product_review : platform_key
    dim_brand ||--o{ fact_product_review : brand_key
    dim_product ||--o{ fact_product_review : product_key

    dim_date {
        int date_key PK
        date full_date
        smallint month
        boolean is_weekend
    }
    dim_brand {
        int brand_key PK
        string brand_name
        string brand_tier
    }
    dim_platform {
        int platform_key PK
        string platform_name
        string ingestion_method
    }
    dim_product {
        int product_key PK
        string canonical_key UK
        int brand_key FK
        string skincare_category
        string product_name_display
        string match_status
    }
    fact_product_price_snapshot {
        bigint snapshot_id PK
        string source_id UK
        int date_key FK
        int platform_key FK
        int brand_key FK
        int product_key FK
        numeric price_final_idr
        numeric discount_pct
        numeric match_score
    }
    fact_product_review {
        bigint review_fact_id PK
        string source_id UK
        int date_key FK
        int platform_key FK
        int brand_key FK
        int product_key FK
        numeric average_rating
    }
```

## Catatan desain

- `dim_product.brand_key` juga ada di fact agar query per brand tidak perlu join lewat produk.
- `match_status` di `dim_product` bisa berubah antar tanggal. Untuk analisis historis, pakai kolom di fact harga.
- `etl.run_log` adalah tabel monitoring, bukan bagian dari star schema.
