# Handoff & Project Context — PBL Big Data (Group 1)

> **Instruksi untuk Chat Baru:** Baca seluruh file ini dulu untuk memahami konteks lengkap proyek PBL ini, lalu langsung lanjutkan dari bagian **Langkah Selanjutnya (Next Steps)**. Gaya bimbingan yang diinginkan user: **step-by-step, jelas, ringkas, dan praktis** (jelaskan konsep saat user bertanya, jangan lompat terlalu jauh sekaligus).

---

## 1. Identitas & Konsep Bisnis Project

- **Tema:** E-Commerce Skincare (*Competitor Benchmarking*)
- **Judul:** *"Analisis Benchmarking Kompetitor untuk Strategi Manajemen Startup E-Commerce Skincare (Studi Kasus: Sociolla & Beautyhaul)"*
- **Pendahuluan (Sudah di-ACC Mentor — Kak Abilhzn & Kak Frenwin):**
  - **Latar Belakang:** Startup e-commerce skincare baru perlu melihat kelebihan dan kekurangan dari dua toko besar yang sudah ada (**Sociolla** dan **Beautyhaul**), supaya hasilnya bisa jadi data acuan bagi tim manajemen sebelum menyusun strategi bisnis.
  - **Masalah:** Data harga, diskon, stok, dan ulasan di kedua platform tersebar dengan struktur berbeda sehingga sulit dibandingkan secara objektif oleh tim manajemen.
  - **Solusi:** Membangun pipeline data end-to-end (`Extract → Staging MongoDB → Merge & Transform → Data Warehouse Star Schema`) untuk menyatukan katalog brand facial skincare populer beserta sampel ulasan 1 tahun terakhir.
  - **Tujuan:** Menyediakan Data Warehouse siap query bagi manajemen startup untuk merumuskan strategi harga & promo, kelengkapan katalog, celah stok, dan momentum tren pasar.
- **4 Fokus Output Analitik (Query SQL / Dashboard):**
  1. **Perbandingan Harga & Diskon (*Pricing Benchmark*):** Tabel perbandingan harga normal, harga diskon, serta selisih harga (IDR & `%`) untuk produk yang sama (*matched*) di Sociolla & Beautyhaul.
  2. **Kelengkapan Katalog (*Assortment Gap*):** Jumlah produk per brand di masing-masing toko serta daftar produk yang hanya tersedia di salah satu toko (`single_platform`).
  3. **Ketersediaan Stok (*Out-of-Stock*):** Persentase dan daftar produk yang sedang habis stok di Sociolla maupun Beautyhaul.
  4. **Tren Ulasan & Rating 1 Tahun:** Data tren bulanan (12 bulan terakhir) jumlah ulasan dan rata-rata rating tiap brand (dari ulasan Sociolla; Beautyhaul tidak memiliki fitur ulasan produk yang lengkap).

---

## 2. Kriteria Penilaian PBL & Catatan Terbaru dari Monev

### 7 Poin Penilaian PBL (`PBL/konteks.md` & `PBL/adfa.md`)
1. Cara tarik data (wajib minimal 2 sumber & eksplorasi metode berbeda)
2. Tools yang dipakai
3. Metrik yang diukur (*latency*, *throughput*, durasi, *data quality*)
4. Hasil database (2 layer: **MongoDB** Data Lake/Staging + **PostgreSQL** Data Warehouse)
5. **Grain**
6. **Star Schema** (minimal 4 Dimension + 2 Fact, mengikuti standar Modul 9)
7. Output query analitik (+ opsional visualisasi Grafana untuk monitoring ETL / Power BI untuk bisnis)

### Catatan Tambahan Wajib dari Monev (22 Des 2026)
1. **Scraping selama seminggu** untuk mengumpulkan beberapa tanggal snapshot (multi-hari).
2. **ETL Automation** — pipeline harus bisa berjalan otomatis (misal 1 skrip orkestrator `run_pipeline.py` + dijadwalkan via **Windows Task Scheduler / cron / Prefect / APScheduler**).
3. **Target Volume Data (Naikkan Scale!):**
   - Saat ini sudah ada **1.823 rows** skincare valid (dari 5 brand × 3 hari snapshot) + **820 rows** ulasan 1 tahun.
   - Target baru dari Monev: **minimal 5.000 rows, idealnya ≥ 10.000 rows**!
   - **Cara aman mencapai ≥ 10.000 rows tanpa membebani device:**
     - Perluas dari **5 brand → 8–10 brand irisan top Sociolla & Beautyhaul** (sudah terverifikasi ada di keduanya: `skintific`, `cetaphil`, `avoskin`, `wardah`, `kahf`, **`azarine`**, **`npure`**, **`scarlett`**, **`senka`**, **`hada labo`**).
     - Jalankan snapshot otomatis selama **5–7 hari** → `~1.000 skincare/hari × 6 hari ≈ 6.000+ rows` di `fact.product_price_snapshot`.
     - Perbanyak sampel ulasan 1 tahun (`TOP_N_PER_BRAND = 15–20`, `MAX_PAGES_PER_PROD = 5`) → `~4.000–5.000+ rows` di `fact.product_review`.
     - **Total gabungan di Data Warehouse: ≥ 10.000 rows!**

---

## 3. Environment & Temuan Teknis (Sudah Terverifikasi 100%)

- **Workspace:** `E:\Academic\Revi_Kuliah\LABS\BIG_DATA\PBL\Tubes` *(folder `PBL\Solo` disimpan sebagai backup eksperimen awal)*.
- **Python:** **Gunakan Python 3.12** (`py -3.12` atau `.venv` di `PBL\.venv`, JANGAN pakai MSYS2 Python 3.14).
- **Databases (Sudah terpasang lokal di Windows Services `services.msc`):**
  - **MongoDB** (`localhost:27017`, service `MongoDB`) — DB: `pbl_skincare_staging`
    - Koleksi saat ini: `raw_sociolla` (1.331 docs), `raw_beautyhaul` (1.177 docs), `raw_sociolla_reviews` (820 docs, rentang `2025-12-01` s.d. `2026-12-19`), `etl_run_log`.
    - Tanggal snapshot yang sudah terkumpul: `2026-12-15`, `2026-12-17`, `2026-12-19`.
  - **PostgreSQL 18** (`localhost:5432`, service `postgresql-x64-18`) — Target DB: `pbl_skincare_dw` *(belum di-load; siap dieksekusi)*.
- **Cara Kerja 2 Sumber Data (Sudah Berjalan Mulus):**
  1. **Sociolla (REST API JSON):**
     - Katalog: `https://soco-api.sociolla.com/global-search` (wajib header `"soc-platform": "sociolla-web-desktop"`, pagination `limit=20, skip=0,20,...`). Avg latency ~506 ms, throughput ~16.4 rec/s.
     - Ulasan 1 Tahun: `https://soco-api.sociolla.com/reviews` (filter `product_id`, `sort=-created_at`, cutoff `>= 2025-12-01`). Avg latency ~878 ms.
  2. **Beautyhaul (HTML Scraping `BeautifulSoup`):**
     - URL: `https://www.beautyhaul.com/search/{page}?q={brand}` (**pagination berbasis path `/search/1`, `/search/2`, BUKAN `?page=2`**).
     - Data produk tertanam di atribut HTML `<div x-data="productCard({...})">`. Avg latency ~609 ms, throughput ~9.27 rec/s.
- **Hasil Uji Transform & Merge Awal (`Solo`):**
  - 2.508 raw katalog → **1.823 rows murni Skincare** (`685` Non-Skincare makeup/parfum/haircare otomatis terfilter, `0` rejected).
  - Snapshot `2026-12-19`: 616 rows skincare → **175 pasang produk `matched_both`** antara Sociolla & Beautyhaul!

---

## 4. Struktur Folder `PBL/Tubes/`

```text
PBL/Tubes/
├── .env                          # Konfigurasi lokal (JANGAN di-commit ke Git)
├── .env.example                  # Template konfigurasi untuk dibagikan ke tim
├── .gitignore
├── requirements.txt
├── HANDOFF_CHAT_BARU.md          # Dokumen konteks & pembagian tugas ini
├── output/                       # Staging CSV sementara hasil transform_merge.py
├── sql/                          # (Next) File DDL & 4 Query SQL Analitik
└── src/
    ├── extract_sociolla.py       # Extract katalog Sociolla (REST API) -> MongoDB
    ├── extract_beautyhaul.py     # Extract katalog Beautyhaul (HTML BS4) -> MongoDB
    ├── extract_reviews_sociolla.py # Extract ulasan 1 tahun Sociolla -> MongoDB
    ├── transform_merge.py        # Filter skincare, klasifikasi kategori, fuzzy merge
    ├── load_dw.py                # (Next) Load Star Schema ke PostgreSQL 18
    └── run_pipeline.py           # (Next) Orkestrator ETL Automation
```

---

## 5. Pembagian Tugas Tim (3 Orang: Revikhasha, Callistaa, Kesya)

Pembagian dirancang **modular** agar tidak saling tabrakan dan setiap orang paham bagian end-to-end:

| Anggota | Peran Utama | Tanggung Jawab File / Output |
| :--- | :--- | :--- |
| **1. Revikhasha** *(Lead / Pipeline & Automation)* | **Extract Sociolla + ETL Automation + Integrasi DWH** | • Perluas `src/extract_sociolla.py` & `src/extract_reviews_sociolla.py` ke 8–10 brand (target ≥10.000 rows total).<br>• Buat orkestrator **`src/run_pipeline.py`** + setup **ETL Automation** (Windows Task Scheduler / cron harian selama 1 minggu).<br>• Catat & evaluasi metrik `etl.run_log` (latency, throughput, durasi). |
| **2. Callistaa** *(Data Quality, Transform & Merge)* | **Extract Beautyhaul + Transform, Filtering & Merge Data** | • Perluas `src/extract_beautyhaul.py` ke 8–10 brand yang sama.<br>• Sempurnakan **`src/transform_merge.py`**: rapikan rule filter Skincare vs Non-Skincare, perketat normalisasi ukuran (`ml`/`g`/`twinpack`) agar akurasi *fuzzy merge* makin tinggi.<br>• Siapkan laporan **Data Quality** (`valid_rows`, `non_skincare`, `rejected_rows`, akurasi merge). |
| **3. Kesya** *(Data Warehouse & Analytics)* | **Star Schema PostgreSQL + 4 Query Analitik + Visualisasi** | • Bangun **`src/load_dw.py`** & **`sql/ddl_star_schema.sql`** (4 Dimension + 2 Fact di PostgreSQL 18).<br>• Tulis **`sql/analytics.sql`** untuk 4 output utama (*Pricing Benchmark, Assortment Gap, Out-of-Stock, Tren Ulasan 1 Tahun*).<br>• Buat visualisasi hasil analitik (**Power BI** / Jupyter) & opsional **Grafana** untuk monitoring log ETL + susun slide presentasi akhir. |

---

## 6. Langkah Selanjutnya di Chat Baru (Next Steps)

1. **Perluas daftar brand** di `src/extract_sociolla.py`, `src/extract_beautyhaul.py`, dan `src/extract_reviews_sociolla.py` dari 5 → **8–10 brand** (`skintific, cetaphil, avoskin, wardah, kahf, azarine, npure, scarlett, senka, hada labo`) untuk mengejar target Monev **≥ 5.000–10.000 rows**.
2. **Buat `src/load_dw.py`** (Star Schema PostgreSQL 18: 4 Dimension + 2 Fact + `etl.run_log` + Quality Gate) & pastikan path `output/` bekerja saat dijalankan dari root `PBL/Tubes/`.
3. **Buat `src/run_pipeline.py` + Setup ETL Automation** (Windows Task Scheduler) agar scraping + transform + load berjalan otomatis harian selama 1 minggu.
4. **Buat `sql/analytics.sql`** (4 Query Analitik untuk manajemen startup) + **Visualisasi** (Power BI / Grafana).
