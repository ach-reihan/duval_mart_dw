import warnings
warnings.filterwarnings("ignore", message=".*pandas only supports SQLAlchemy.*")
import argparse
from etl.pipeline import run_pipeline

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Duval Mart Data Warehouse ETL Runner")
    parser.add_argument(
        "--mode",
        choices=["full_initial", "daily_incremental", "weather_only", "inflation_only"],
        default="daily_incremental",
        help="Pilih mode eksekusi pipeline ETL",
    )
    args = parser.parse_args()

    print(f"=== MENJALANKAN ETL DUVAL MART (mode={args.mode}) ===")
    run_id, results = run_pipeline(mode=args.mode)
    print(f"Run ID: {run_id}")
    for step_name, info in results:
        print(f"  [OK] {step_name}: {info}")