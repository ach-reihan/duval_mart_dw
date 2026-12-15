import os
import io
import psycopg2
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASSWORD = os.getenv("PG_PASSWORD", "postgres")
DB_OLTP = os.getenv("PG_DB_OLTP", "duval_oltp")
DB_DW = os.getenv("PG_DB_DW", "duval_dw")


def get_oltp_conn():
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASSWORD, dbname=DB_OLTP
    )


def get_dw_conn():
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASSWORD, dbname=DB_DW
    )


def copy_df(conn, df: pd.DataFrame, table_name: str, columns: list[str]):
    if df.empty:
        return
    buf = io.StringIO()
    df[columns].to_csv(buf, index=False, header=False, na_rep="")
    buf.seek(0)
    cur = conn.cursor()
    col_str = ", ".join(columns)
    cur.copy_expert(
        f"COPY {table_name} ({col_str}) FROM STDIN WITH (FORMAT CSV, NULL '')", buf
    )
    cur.close()


def log_audit(
    conn,
    run_id: str,
    pipeline_name: str,
    source_name: str,
    target_table: str,
    started_at,
    finished_at,
    rows_extracted: int,
    rows_valid: int,
    rows_rejected: int,
    rows_loaded: int,
    status: str,
    notes: str = "",
):
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO staging.etl_audit_log
        (run_id, pipeline_name, source_name, target_table, started_at, finished_at,
         rows_extracted, rows_valid, rows_rejected, rows_loaded, status, notes)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            run_id,
            pipeline_name,
            source_name,
            target_table,
            started_at,
            finished_at,
            int(rows_extracted),
            int(rows_valid),
            int(rows_rejected),
            int(rows_loaded),
            status,
            notes,
        ),
    )
    cur.close()