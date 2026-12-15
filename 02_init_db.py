import os
import requests
import psycopg2
from psycopg2 import sql
from dotenv import load_dotenv

load_dotenv()

PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASSWORD = os.getenv("PG_PASSWORD", "postgres")
DB_OLTP = os.getenv("PG_DB_OLTP", "duval_oltp")
DB_DW = os.getenv("PG_DB_DW", "duval_dw")
BPS_KEY = os.getenv("BPS_API_KEY")


def get_conn(dbname="postgres"):
    conn = psycopg2.connect(
        host=PG_HOST,
        port=PG_PORT,
        user=PG_USER,
        password=PG_PASSWORD,
        dbname=dbname,
    )
    conn.autocommit = True
    return conn


def ensure_databases():
    conn = get_conn("postgres")
    cur = conn.cursor()
    for db_name in [DB_OLTP, DB_DW]:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
        if not cur.fetchone():
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
            print(f"[OK] Database '{db_name}' berhasil dibuat.")
        else:
            print(f"[INFO] Database '{db_name}' sudah ada.")
    cur.close()
    conn.close()


DDL_OLTP = """
CREATE SCHEMA IF NOT EXISTS pos;
CREATE SCHEMA IF NOT EXISTS gudang;

-- === SCHEMA POS (Sistem Kasir / Penjualan Cabang) ===
CREATE TABLE IF NOT EXISTS pos.cabang (
    kode_cabang VARCHAR(20) PRIMARY KEY,
    nama_cabang VARCHAR(100) NOT NULL,
    kota VARCHAR(50) NOT NULL,
    provinsi VARCHAR(50) NOT NULL,
    kode_adm4 VARCHAR(20) NOT NULL,
    alamat TEXT,
    luas_toko_m2 INTEGER,
    tanggal_buka DATE,
    nama_manager VARCHAR(100),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pos.produk (
    kode_produk VARCHAR(20) PRIMARY KEY,
    nama_produk VARCHAR(150) NOT NULL,
    kategori VARCHAR(60) NOT NULL,
    sub_kategori VARCHAR(60),
    satuan VARCHAR(20) NOT NULL,
    kode_supplier VARCHAR(20) NOT NULL,
    harga_beli NUMERIC(12,2) NOT NULL,
    harga_jual NUMERIC(12,2) NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pos.kasir (
    kode_kasir VARCHAR(20) PRIMARY KEY,
    nama_kasir VARCHAR(100) NOT NULL,
    kode_cabang VARCHAR(20) NOT NULL REFERENCES pos.cabang(kode_cabang),
    shift_utama VARCHAR(20),
    tanggal_mulai_kerja DATE
);

CREATE TABLE IF NOT EXISTS pos.pelanggan (
    id_pelanggan VARCHAR(20) PRIMARY KEY,
    nama_pelanggan VARCHAR(100),
    kota VARCHAR(50),
    tanggal_daftar DATE
);

CREATE TABLE IF NOT EXISTS pos.transaksi (
    no_transaksi VARCHAR(35) PRIMARY KEY,
    tanggal_waktu TIMESTAMP NOT NULL,
    kode_cabang VARCHAR(20) NOT NULL REFERENCES pos.cabang(kode_cabang),
    kode_kasir VARCHAR(20) NOT NULL REFERENCES pos.kasir(kode_kasir),
    id_pelanggan VARCHAR(20) REFERENCES pos.pelanggan(id_pelanggan),
    metode_bayar VARCHAR(30) NOT NULL,
    kode_promosi VARCHAR(20),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pos.detail_transaksi (
    id_detail SERIAL PRIMARY KEY,
    no_transaksi VARCHAR(35) NOT NULL REFERENCES pos.transaksi(no_transaksi),
    kode_produk VARCHAR(20) NOT NULL REFERENCES pos.produk(kode_produk),
    qty INTEGER NOT NULL,
    harga_satuan NUMERIC(12,2) NOT NULL,
    diskon_rupiah NUMERIC(12,2) DEFAULT 0,
    subtotal NUMERIC(14,2) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pos_trx_waktu ON pos.transaksi(tanggal_waktu);
CREATE INDEX IF NOT EXISTS idx_pos_detail_trx ON pos.detail_transaksi(no_transaksi);

-- === SCHEMA GUDANG (Sistem Inventaris & Logistik) ===
CREATE TABLE IF NOT EXISTS gudang.gudang (
    kode_gudang VARCHAR(20) PRIMARY KEY,
    nama_gudang VARCHAR(100) NOT NULL,
    kota VARCHAR(50) NOT NULL,
    tipe_gudang VARCHAR(30) NOT NULL
);

CREATE TABLE IF NOT EXISTS gudang.stok_masuk (
    id_masuk SERIAL PRIMARY KEY,
    tanggal DATE NOT NULL,
    kode_gudang VARCHAR(20) NOT NULL REFERENCES gudang.gudang(kode_gudang),
    kode_cabang VARCHAR(20) NOT NULL,
    kode_produk VARCHAR(20) NOT NULL,
    kode_supplier VARCHAR(20) NOT NULL,
    qty_masuk INTEGER NOT NULL,
    is_on_time BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS gudang.stok_keluar (
    id_keluar SERIAL PRIMARY KEY,
    tanggal DATE NOT NULL,
    kode_gudang VARCHAR(20) NOT NULL REFERENCES gudang.gudang(kode_gudang),
    kode_cabang VARCHAR(20) NOT NULL,
    kode_produk VARCHAR(20) NOT NULL,
    qty_keluar INTEGER NOT NULL,
    keterangan VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS gudang.stok_opname (
    id_opname SERIAL PRIMARY KEY,
    tanggal DATE NOT NULL,
    kode_cabang VARCHAR(20) NOT NULL,
    kode_produk VARCHAR(20) NOT NULL,
    stok_sistem INTEGER NOT NULL,
    stok_fisik INTEGER NOT NULL,
    selisih INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


DDL_DW = """
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS dw;

-- === SCHEMA STAGING & METADATA ETL ===
CREATE TABLE IF NOT EXISTS staging.etl_audit_log (
    run_id VARCHAR(40) NOT NULL,
    pipeline_name VARCHAR(60) NOT NULL,
    source_name VARCHAR(60) NOT NULL,
    target_table VARCHAR(80) NOT NULL,
    started_at TIMESTAMP NOT NULL,
    finished_at TIMESTAMP,
    rows_extracted INTEGER DEFAULT 0,
    rows_valid INTEGER DEFAULT 0,
    rows_rejected INTEGER DEFAULT 0,
    rows_loaded INTEGER DEFAULT 0,
    status VARCHAR(20) NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS staging.etl_watermark (
    source_name VARCHAR(60) PRIMARY KEY,
    last_extracted_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_pos_cabang (
    kode_cabang VARCHAR(20),
    nama_cabang VARCHAR(100),
    kota VARCHAR(50),
    provinsi VARCHAR(50),
    kode_adm4 VARCHAR(20),
    alamat TEXT,
    luas_toko_m2 INTEGER,
    tanggal_buka DATE,
    nama_manager VARCHAR(100),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_pos_produk (
    kode_produk VARCHAR(20),
    nama_produk VARCHAR(150),
    kategori VARCHAR(60),
    sub_kategori VARCHAR(60),
    satuan VARCHAR(20),
    kode_supplier VARCHAR(20),
    harga_beli NUMERIC(12,2),
    harga_jual NUMERIC(12,2),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_pos_kasir (
    kode_kasir VARCHAR(20),
    nama_kasir VARCHAR(100),
    kode_cabang VARCHAR(20),
    shift_utama VARCHAR(20),
    tanggal_mulai_kerja DATE,
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_pos_transaksi_detail (
    no_transaksi VARCHAR(35),
    tanggal_waktu TIMESTAMP,
    kode_cabang VARCHAR(20),
    kode_kasir VARCHAR(20),
    id_pelanggan VARCHAR(20),
    metode_bayar VARCHAR(30),
    kode_promosi VARCHAR(20),
    kode_produk VARCHAR(20),
    qty INTEGER,
    harga_satuan NUMERIC(12,2),
    diskon_rupiah NUMERIC(12,2),
    subtotal NUMERIC(14,2),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_gudang_master (
    kode_gudang VARCHAR(20),
    nama_gudang VARCHAR(100),
    kota VARCHAR(50),
    tipe_gudang VARCHAR(30),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_gudang_pergerakan (
    tanggal DATE,
    kode_gudang VARCHAR(20),
    kode_cabang VARCHAR(20),
    kode_produk VARCHAR(20),
    stok_masuk INTEGER,
    stok_keluar INTEGER,
    selisih_opname INTEGER,
    on_time_rate NUMERIC(5,2),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_file_supplier (
    kode_supplier VARCHAR(20),
    nama_supplier VARCHAR(120),
    kota_asal VARCHAR(50),
    kategori_pasokan VARCHAR(60),
    lead_time_hari INTEGER,
    kontak VARCHAR(60),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_file_promosi (
    kode_promosi VARCHAR(20),
    nama_promosi VARCHAR(120),
    kategori_target VARCHAR(60),
    diskon_pct NUMERIC(5,2),
    tanggal_mulai DATE,
    tanggal_selesai DATE,
    kanal_promo VARCHAR(40),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_api_cuaca_raw (
    kota VARCHAR(50),
    kode_adm4 VARCHAR(20),
    waktu_lokal TIMESTAMP,
    suhu_c NUMERIC(5,2),
    kelembapan_pct NUMERIC(5,2),
    kondisi_cuaca VARCHAR(80),
    curah_hujan_mm NUMERIC(6,2),
    sumber_data VARCHAR(50),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS staging.stg_api_inflasi_raw (
    kota VARCHAR(50),
    provinsi VARCHAR(50),
    bulan INTEGER,
    tahun INTEGER,
    inflasi_bulanan_pct NUMERIC(6,3),
    inflasi_tahunan_pct NUMERIC(6,3),
    inflasi_makanan_pct NUMERIC(6,3),
    kelompok_pengeluaran VARCHAR(100),
    sumber_data VARCHAR(50),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- === SCHEMA DW (STAR SCHEMA - KIMBALL) ===
CREATE TABLE IF NOT EXISTS dw.dim_waktu (
    sk_waktu INTEGER PRIMARY KEY, -- format YYYYMMDD
    tanggal DATE UNIQUE NOT NULL,
    nama_hari VARCHAR(15) NOT NULL,
    minggu_ke INTEGER NOT NULL,
    bulan INTEGER NOT NULL,
    nama_bulan VARCHAR(15) NOT NULL,
    kuartal INTEGER NOT NULL,
    tahun INTEGER NOT NULL,
    is_weekend BOOLEAN NOT NULL,
    is_hari_libur BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS dw.dim_cabang (
    sk_cabang SERIAL PRIMARY KEY,
    kode_cabang VARCHAR(20) NOT NULL,
    nama_cabang VARCHAR(100) NOT NULL,
    kota VARCHAR(50) NOT NULL,
    provinsi VARCHAR(50) NOT NULL,
    kode_adm4 VARCHAR(20) NOT NULL,
    alamat TEXT,
    luas_toko_m2 INTEGER,
    tanggal_buka DATE,
    nama_manager VARCHAR(100),
    tanggal_mulai_berlaku DATE NOT NULL,
    tanggal_akhir_berlaku DATE NOT NULL,
    is_current BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS dw.dim_gudang (
    sk_gudang SERIAL PRIMARY KEY,
    kode_gudang VARCHAR(20) UNIQUE NOT NULL,
    nama_gudang VARCHAR(100) NOT NULL,
    kota VARCHAR(50) NOT NULL,
    tipe_gudang VARCHAR(30) NOT NULL
);

CREATE TABLE IF NOT EXISTS dw.dim_supplier (
    sk_supplier SERIAL PRIMARY KEY,
    kode_supplier VARCHAR(20) NOT NULL,
    nama_supplier VARCHAR(120) NOT NULL,
    kota_asal VARCHAR(50),
    kategori_pasokan VARCHAR(60),
    lead_time_hari INTEGER,
    kontak VARCHAR(60),
    tanggal_mulai_berlaku DATE NOT NULL,
    tanggal_akhir_berlaku DATE NOT NULL,
    is_current BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS dw.dim_produk (
    sk_produk SERIAL PRIMARY KEY,
    kode_produk VARCHAR(20) NOT NULL,
    nama_produk VARCHAR(150) NOT NULL,
    kategori VARCHAR(60) NOT NULL,
    sub_kategori VARCHAR(60),
    satuan VARCHAR(20) NOT NULL,
    sk_supplier INTEGER REFERENCES dw.dim_supplier(sk_supplier),
    harga_beli_standar NUMERIC(12,2) NOT NULL,
    harga_jual_standar NUMERIC(12,2) NOT NULL,
    tanggal_mulai_berlaku DATE NOT NULL,
    tanggal_akhir_berlaku DATE NOT NULL,
    is_current BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS dw.dim_kasir (
    sk_kasir SERIAL PRIMARY KEY,
    kode_kasir VARCHAR(20) UNIQUE NOT NULL,
    nama_kasir VARCHAR(100) NOT NULL,
    sk_cabang INTEGER REFERENCES dw.dim_cabang(sk_cabang),
    shift_utama VARCHAR(20),
    tanggal_mulai_kerja DATE
);

CREATE TABLE IF NOT EXISTS dw.dim_promosi (
    sk_promosi SERIAL PRIMARY KEY,
    kode_promosi VARCHAR(20) UNIQUE NOT NULL,
    nama_promosi VARCHAR(120) NOT NULL,
    kategori_target VARCHAR(60),
    diskon_pct NUMERIC(5,2),
    tanggal_mulai DATE,
    tanggal_selesai DATE,
    kanal_promo VARCHAR(40)
);

CREATE TABLE IF NOT EXISTS dw.dim_cuaca (
    sk_cuaca SERIAL PRIMARY KEY,
    kota VARCHAR(50) NOT NULL,
    tanggal DATE NOT NULL,
    suhu_rata2_c NUMERIC(5,2) NOT NULL,
    kelembapan_pct NUMERIC(5,2) NOT NULL,
    kondisi_cuaca VARCHAR(50) NOT NULL,
    kategori_curah_hujan VARCHAR(30) NOT NULL,
    sumber_data VARCHAR(50) NOT NULL,
    UNIQUE (kota, tanggal)
);

CREATE TABLE IF NOT EXISTS dw.dim_inflasi (
    sk_inflasi SERIAL PRIMARY KEY,
    kota VARCHAR(50) NOT NULL,
    bulan INTEGER NOT NULL,
    tahun INTEGER NOT NULL,
    inflasi_bulanan_pct NUMERIC(6,3),
    inflasi_tahunan_pct NUMERIC(6,3),
    inflasi_makanan_pct NUMERIC(6,3),
    kelompok_pengeluaran VARCHAR(100),
    sumber_data VARCHAR(50) NOT NULL,
    UNIQUE (kota, bulan, tahun)
);

-- === FACT TABLES ===
CREATE TABLE IF NOT EXISTS dw.fact_penjualan (
    sk_penjualan BIGSERIAL PRIMARY KEY,
    sk_waktu INTEGER NOT NULL REFERENCES dw.dim_waktu(sk_waktu),
    sk_produk INTEGER NOT NULL REFERENCES dw.dim_produk(sk_produk),
    sk_cabang INTEGER NOT NULL REFERENCES dw.dim_cabang(sk_cabang),
    sk_kasir INTEGER NOT NULL REFERENCES dw.dim_kasir(sk_kasir),
    sk_promosi INTEGER NOT NULL REFERENCES dw.dim_promosi(sk_promosi),
    sk_cuaca INTEGER NOT NULL REFERENCES dw.dim_cuaca(sk_cuaca),
    sk_inflasi INTEGER NOT NULL REFERENCES dw.dim_inflasi(sk_inflasi),
    no_transaksi VARCHAR(35) NOT NULL,
    id_pelanggan VARCHAR(20),
    is_member BOOLEAN NOT NULL,
    qty INTEGER NOT NULL,
    harga_satuan NUMERIC(12,2) NOT NULL,
    diskon_rupiah NUMERIC(12,2) NOT NULL,
    subtotal_penjualan NUMERIC(14,2) NOT NULL,
    hpp_total NUMERIC(14,2) NOT NULL,
    margin_rupiah NUMERIC(14,2) NOT NULL,
    created_at_oltp TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS dw.fact_inventaris (
    sk_inventaris BIGSERIAL PRIMARY KEY,
    sk_waktu INTEGER NOT NULL REFERENCES dw.dim_waktu(sk_waktu),
    sk_produk INTEGER NOT NULL REFERENCES dw.dim_produk(sk_produk),
    sk_cabang INTEGER NOT NULL REFERENCES dw.dim_cabang(sk_cabang),
    sk_gudang INTEGER NOT NULL REFERENCES dw.dim_gudang(sk_gudang),
    stok_awal INTEGER NOT NULL,
    stok_masuk INTEGER NOT NULL,
    stok_keluar INTEGER NOT NULL,
    stok_akhir INTEGER NOT NULL,
    selisih_opname INTEGER NOT NULL,
    is_stockout BOOLEAN NOT NULL,
    on_time_delivery_pct NUMERIC(5,2) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_fact_penj_waktu ON dw.fact_penjualan(sk_waktu);
CREATE INDEX IF NOT EXISTS idx_fact_penj_cabang ON dw.fact_penjualan(sk_cabang);
CREATE INDEX IF NOT EXISTS idx_fact_penj_produk ON dw.fact_penjualan(sk_produk);
CREATE INDEX IF NOT EXISTS idx_fact_inv_waktu ON dw.fact_inventaris(sk_waktu);
"""


def init_schemas():
    for db_name, ddl in [(DB_OLTP, DDL_OLTP), (DB_DW, DDL_DW)]:
        conn = get_conn(db_name)
        cur = conn.cursor()
        cur.execute(ddl)
        cur.execute("""
            SELECT table_schema, count(*)
            FROM information_schema.tables
            WHERE table_schema IN ('pos', 'gudang', 'staging', 'dw')
            GROUP BY table_schema
            ORDER BY table_schema;
        """)
        rows = cur.fetchall()
        print(f"[OK] Schema di '{db_name}': {rows}")
        cur.close()
        conn.close()


def cek_vervar_bps():
    print("\n=== CEK LABEL WILAYAH BPS UNTUK FILTER KOTA ===")
    for vid in [2249, 2262, 2293]:
        url = f"https://webapi.bps.go.id/v1/api/list/model/data/lang/ind/domain/0000/var/{vid}/th/125/key/{BPS_KEY}/"
        r = requests.get(url, timeout=30).json()
        vervar = r.get("vervar", [])
        cocok = [
            (v.get("val"), v.get("label"))
            for v in vervar
            if any(k in v.get("label", "").upper() for k in ["JAKARTA", "BANDUNG", "JAWA BARAT", "SURABAYA", "JAWA TIMUR"])
        ]
        print(f"var={vid}: {cocok}")


if __name__ == "__main__":
    ensure_databases()
    init_schemas()
    cek_vervar_bps()