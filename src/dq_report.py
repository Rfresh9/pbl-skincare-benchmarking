"""Buat docs/data_quality.md dari CSV di folder output/. Jalankan: python src/dq_report.py"""
from pathlib import Path
import pandas as pd

BASE = Path(__file__).resolve().parent.parent
OUT, DOCS = BASE / "output", BASE / "docs"


def md(df):
    head = [str(df.index.name or "")] + [str(c) for c in df.columns]
    rows = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    rows += ["| " + " | ".join(str(x) for x in (i, *r)) + " |" for i, r in zip(df.index, df.values.tolist())]
    return "\n".join(rows)


def main():
    v, n, r = (pd.read_csv(OUT / f) for f in
               ("staging_merged_skincare.csv", "filtered_non_skincare.csv", "rejected_rows.csv"))
    key = ["snapshot_date", "brand_name", "platform"]
    per = pd.concat([d[key].assign(status=s) for d, s in ((v, "valid_rows"), (n, "non_skincare"), (r, "rejected_rows")) if len(d)])
    per = per.pivot_table(index=["brand_name", "platform"], columns="status", aggfunc="size", fill_value=0)
    per = per.reindex(columns=["valid_rows", "non_skincare", "rejected_rows"], fill_value=0).reset_index("platform")

    match = v.groupby(["snapshot_date", "match_status"]).size().unstack(fill_value=0)
    pairs = v[v.match_status == "matched_both"].groupby("snapshot_date").canonical_key.nunique()
    match["matched_pairs"] = pairs.reindex(match.index, fill_value=0)

    total = len(v) + len(n) + len(r)
    dup_keys = int((v.groupby(["snapshot_date", "canonical_key", "platform"]).size() > 1).sum())
    text = f"""# Laporan Data Quality

| Metrik | Jumlah baris |
|---|---|
| valid_rows | {len(v)} |
| non_skincare | {len(n)} |
| rejected_rows | {len(r)} |
| Total (tidak termasuk duplikat source_id yang dibuang) | {total} |

## Matching per snapshot (baris; matched_pairs = pasangan unik)

{md(match)}

## Per brand dan platform

{md(per)}

## Catatan kualitas

- Baris valid tanpa ukuran di nama produk: {int(v.size_value.isna().sum())} dari {len(v)}.
- Kategori "Other Skincare" (perlu cek manual): {int((v.skincare_category == "Other Skincare").sum())}.
- canonical_key ganda pada platform dan tanggal yang sama: {dup_keys}.
- Cakupan: skincare wajah. Makeup, bodycare, haircare, parfum, lip care, dan aksesori dikeluarkan.
- Akurasi matching belum diukur; perlu validasi manual terhadap sampel pasangan.
"""
    DOCS.mkdir(exist_ok=True)
    (DOCS / "data_quality.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
