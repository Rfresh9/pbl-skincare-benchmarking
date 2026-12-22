# PBL Big Data — Skincare E-Commerce Competitor Benchmarking (Sociolla vs Beautyhaul)

**Judul:** *Analisis Benchmarking Kompetitor untuk Strategi Manajemen Startup E-Commerce Skincare (Studi Kasus: Sociolla & Beautyhaul)*  
**Kelompok:** Group 1 — Revikhasha, Callistaa, Kesya

---

## Ringkasan Arsitektur Pipeline

```text
Sociolla (REST API JSON) ──┐
                           ├──> MongoDB (Data Lake / Staging) ──> Transform & Fuzzy Merge ──> PostgreSQL 18 (Star Schema DWH) ──> SQL Analytics & Dashboard
Beautyhaul (HTML BS4) ─────┘
```

- **Sumber Data (2 Metode Berbeda):**
  1. **Sociolla:** REST API JSON (`soco-api.sociolla.com`) — katalog 10 brand & sampel ulasan 1 tahun terakhir.
  2. **Beautyhaul:** HTML Scraping dengan `BeautifulSoup` (`beautyhaul.com/search/{page}?q={brand}`) — parsing atribut `x-data="productCard(...)"`.
- **10 Brand Target (Irisan Sociolla & Beautyhaul):**
  `skintific`, `cetaphil`, `avoskin`, `wardah`, `kahf`, `azarine`, `npure`, `scarlett`, `senka`, `hada labo`.
- **4 Output Analitik Utama:**
  1. *Pricing Benchmark* (perbandingan harga normal, harga diskon, dan selisih harga produk *matched*).
  2. *Assortment Gap* (kelengkapan katalog per brand & produk `single_platform`).
  3. *Out-of-Stock* (persentase dan daftar produk habis stok).
  4. *Tren Ulasan & Rating 1 Tahun* (tren bulanan ulasan & rating per brand).

---

## Struktur Folder

```text
PBL/Tubes/
├── .env.example                    # Template environment variables (salin ke .env)
├── .gitignore                      # Mengabaikan .env, .venv/, output/, *.log
├── requirements.txt                # Dependensi Python 3.12
├── README.md
├── HANDOFF_CHAT_BARU.md            # Konteks proyek & catatan Monev
├── output/                         # (Lokal/ignored) Staging CSV hasil transform
├── sql/                            # DDL Star Schema & 4 Query Analitik
└── src/
    ├── extract_sociolla.py         # Extract katalog Sociolla -> MongoDB
    ├── extract_beautyhaul.py       # Extract katalog Beautyhaul -> MongoDB
    ├── extract_reviews_sociolla.py # Extract ulasan 1 tahun Sociolla -> MongoDB
    ├── transform_merge.py          # Filter skincare, klasifikasi, fuzzy merge
    ├── load_dw.py                  # Load Star Schema ke PostgreSQL 18
    └── run_pipeline.py             # Orkestrator ETL Automation harian
```

---

## Pembagian Tugas Tim

| Anggota | Peran | Tanggung Jawab Utama |
| :--- | :--- | :--- |
| **Revikhasha** | Pipeline, Extract & ETL Automation | Extract 10 brand + ulasan, `run_pipeline.py`, Windows Task Scheduler (harian 1 minggu), metrik performa `etl_run_log`. |
| **Callistaa** | Data Quality, Transform & Desain DWH | Audit kualitas data 10 brand, penyempurnaan filter Skincare & *fuzzy merge* di `src/transform_merge.py`, laporan Data Quality, diagram Star Schema & `sql/ddl_star_schema.sql`. |
| **Kesya** | SQL Analytics, Dashboard & Presentasi | 4 query analitik di `sql/analytics.sql`, visualisasi dashboard (Power BI / Grafana), dan penyusunan slide presentasi akhir. |

---

## Cara Setup di Laptop Anggota Tim

1. **Clone repository:**
   ```bash
   git clone https://github.com/Rfresh9/pbl-skincare-benchmarking.git
   cd pbl-skincare-benchmarking
   ```
2. **Buat virtual environment Python 3.12 & install dependensi:**
   ```bash
   py -3.12 -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. **Konfigurasi `.env`:**
   Salin `.env.example` menjadi `.env`, lalu sesuaikan kredensial MongoDB dan PostgreSQL 18 lokal masing-masing.
4. **Jalankan tahapan ETL:**
   ```bash
   python src/extract_sociolla.py
   python src/extract_beautyhaul.py
   python src/transform_merge.py
   python src/extract_reviews_sociolla.py
   ```
