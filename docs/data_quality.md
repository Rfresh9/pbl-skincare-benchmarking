# Laporan Data Quality

| Metrik | Jumlah baris |
|---|---|
| valid_rows | 830 |
| non_skincare | 329 |
| rejected_rows | 0 |
| Total (tidak termasuk duplikat source_id yang dibuang) | 1159 |

## Matching per snapshot (baris; matched_pairs = pasangan unik)

| snapshot_date | matched_both | single_platform | matched_pairs |
|---|---|---|---|
| 2026-12-30 | 422 | 408 | 211 |

## Per brand dan platform

| brand_name | platform | valid_rows | non_skincare | rejected_rows |
|---|---|---|---|---|
| Avoskin | Beautyhaul | 57 | 6 | 0 |
| Avoskin | Sociolla | 50 | 3 | 0 |
| Azarine | Beautyhaul | 15 | 4 | 0 |
| Azarine | Sociolla | 48 | 25 | 0 |
| Cetaphil | Beautyhaul | 23 | 4 | 0 |
| Cetaphil | Sociolla | 21 | 1 | 0 |
| Hada Labo | Beautyhaul | 30 | 0 | 0 |
| Hada Labo | Sociolla | 21 | 0 | 0 |
| Kahf | Beautyhaul | 13 | 23 | 0 |
| Kahf | Sociolla | 19 | 26 | 0 |
| Npure | Beautyhaul | 74 | 9 | 0 |
| Npure | Sociolla | 36 | 4 | 0 |
| Scarlett Whitening | Beautyhaul | 32 | 13 | 0 |
| Scarlett Whitening | Sociolla | 21 | 46 | 0 |
| Senka | Beautyhaul | 11 | 0 | 0 |
| Senka | Sociolla | 24 | 0 | 0 |
| Skintific | Beautyhaul | 122 | 24 | 0 |
| Skintific | Sociolla | 85 | 22 | 0 |
| Wardah | Beautyhaul | 64 | 61 | 0 |
| Wardah | Sociolla | 64 | 58 | 0 |

## Catatan kualitas

- Baris valid tanpa ukuran di nama produk: 703 dari 830.
- Kategori "Other Skincare" (perlu cek manual): 15.
- canonical_key ganda pada platform dan tanggal yang sama: 10.
- Cakupan: skincare wajah. Makeup, bodycare, haircare, parfum, lip care, dan aksesori dikeluarkan.
- Akurasi matching belum diukur; perlu validasi manual terhadap sampel pasangan.
