import argparse
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
LOG_DIR = BASE_DIR / "logs"


def run_step(name: str, script_name: str, log_file, required: bool = True) -> bool:
    script_path = SRC_DIR / script_name
    header = f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] === START: {name} ({script_name}) ===\n"
    print(header, end="", flush=True)
    log_file.write(header)

    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(script_path)],
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    dur = round(time.perf_counter() - t0, 2)

    if proc.stdout:
        print(proc.stdout, end="")
        log_file.write(proc.stdout)
    if proc.stderr:
        print(proc.stderr, end="", file=sys.stderr)
        log_file.write(proc.stderr)

    status = "OK" if proc.returncode == 0 else f"FAILED (exit={proc.returncode})"
    footer = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] === END: {name} | {status} | {dur}s ===\n"
    print(footer, end="", flush=True)
    log_file.write(footer)
    log_file.flush()

    if proc.returncode != 0 and required:
        raise RuntimeError(f"Step wajib '{name}' gagal (exit code {proc.returncode}).")
    return proc.returncode == 0


def main():
    parser = argparse.ArgumentParser(description="Orkestrator ETL Harian PBL Skincare Benchmarking")
    parser.add_argument(
        "--skip-reviews",
        action="store_true",
        help="Lewati tahap extract_reviews_sociolla.py untuk run cepat",
    )
    args = parser.parse_args()

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"pipeline_{datetime.now().strftime('%Y-%m-%d')}.log"

    t_total = time.perf_counter()
    with open(log_path, "a", encoding="utf-8") as log_file:
        banner = (
            f"\n{'=' * 70}\n"
            f"PBL SKINCARE ETL PIPELINE RUN — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"Python: {sys.executable}\n"
            f"{'=' * 70}\n"
        )
        print(banner, end="", flush=True)
        log_file.write(banner)

        # 1 & 2. Extract (non-fatal agar jika salah satu toko bermasalah, pipeline tetap jalan)
        run_step("Extract Sociolla", "extract_sociolla.py", log_file, required=False)
        run_step("Extract Beautyhaul", "extract_beautyhaul.py", log_file, required=False)

        # 3. Transform & Fuzzy Merge (wajib)
        run_step("Transform & Merge", "transform_merge.py", log_file, required=True)

        # 4. Extract Reviews 1 Tahun (opsional / non-fatal)
        if not args.skip_reviews:
            run_step("Extract Reviews Sociolla", "extract_reviews_sociolla.py", log_file, required=False)

        # 5. Load Star Schema ke PostgreSQL 18 (wajib)
        run_step("Load Data Warehouse (PostgreSQL 18)", "load_dw.py", log_file, required=True)

        total_dur = round(time.perf_counter() - t_total, 2)
        summary = f"\n[DONE] Seluruh pipeline selesai dalam {total_dur} detik. Log: {log_path}\n"
        print(summary, flush=True)
        log_file.write(summary)


if __name__ == "__main__":
    main()
