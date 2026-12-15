# Duval Mart Data Warehouse

An ETL pipeline and Streamlit dashboard for the Duval Mart business intelligence project.

## Requirements

- Python 3.10 or newer
- PostgreSQL
- A BPS WebAPI key for live inflation data (optional; local cache may be used)

## Setup on Windows

1. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Create `.env` from the template and set your PostgreSQL credentials and, if available, BPS API key:

   ```powershell
   Copy-Item .env.example .env
   ```

4. Initialize and seed the PostgreSQL databases, then run the initial ETL:

   ```powershell
   python 02_init_db.py
   python 03_seed_sources.py
   python run_etl.py --mode full_initial
   ```

5. Start the dashboard:

   ```powershell
   python -m streamlit run app.py
   ```

Keep credentials in `.env`; do not commit that file. Review files in `data_files/` for sensitive or licensed content before publishing them.
