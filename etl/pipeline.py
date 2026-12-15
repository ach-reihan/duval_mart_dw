from datetime import datetime, date, timedelta
import random
import uuid
import pandas as pd

from etl.db import get_dw_conn, get_oltp_conn, copy_df, log_audit
from etl.extractors import (
    POSExtractor, GudangExtractor, FileExtractor,
    WeatherAPIExtractor, InflationAPIExtractor
)
from etl.transformers import transform_weather_to_daily, transform_inflation
from etl.loaders import load_dimensions, load_fact_penjualan, load_fact_inventaris


def _get_watermark(conn, source_name: str):
    cur = conn.cursor()
    cur.execute("SELECT last_extracted_at FROM staging.etl_watermark WHERE source_name = %s", (source_name,))
    row = cur.fetchone()
    cur.close()
    return row[0] if row else None


def _set_watermark(conn, source_name: str, ts: datetime):
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO staging.etl_watermark (source_name, last_extracted_at, updated_at)
        VALUES (%s, %s, CURRENT_TIMESTAMP)
        ON CONFLICT (source_name) DO UPDATE
        SET last_extracted_at = EXCLUDED.last_extracted_at, updated_at = CURRENT_TIMESTAMP
        """,
        (source_name, ts),
    )
    cur.close()


def run_pipeline(mode: str = "daily_incremental"):
    """
    Mode tersedia:
    - full_initial      : Reset DW & staging lalu load seluruh data dari awal
    - daily_incremental : Load delta transaksi POS, gudang, file, dan BMKG live sesuai watermark
    - weather_only      : Update prakiraan cuaca BMKG (jadwal 06:00 & 18:00)
    - inflation_only    : Update inflasi bulanan BPS (jadwal tanggal 2 tiap bulan)
    """
    run_id = f"RUN-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{str(uuid.uuid4())[:6]}"
    dw_conn = get_dw_conn()
    cur = dw_conn.cursor()

    if mode == "full_initial":
        cur.execute("""
            TRUNCATE dw.fact_penjualan, dw.fact_inventaris,
                     dw.dim_kasir, dw.dim_produk, dw.dim_supplier,
                     dw.dim_cabang, dw.dim_gudang, dw.dim_promosi,
                     dw.dim_cuaca, dw.dim_inflasi, dw.dim_waktu,
                     staging.stg_pos_cabang, staging.stg_pos_produk, staging.stg_pos_kasir,
                     staging.stg_pos_transaksi_detail, staging.stg_gudang_master,
                     staging.stg_gudang_pergerakan, staging.stg_file_supplier,
                     staging.stg_file_promosi, staging.stg_api_cuaca_raw,
                     staging.stg_api_inflasi_raw, staging.etl_watermark
            RESTART IDENTITY CASCADE;
        """)
        dw_conn.commit()
    else:
        # Bersihkan staging batch sementara agar selalu mewakili batch terbaru
        cur.execute("""
            TRUNCATE staging.stg_pos_cabang, staging.stg_pos_produk, staging.stg_pos_kasir,
                     staging.stg_pos_transaksi_detail, staging.stg_gudang_master,
                     staging.stg_gudang_pergerakan, staging.stg_file_supplier,
                     staging.stg_file_promosi, staging.stg_api_cuaca_raw,
                     staging.stg_api_inflasi_raw;
        """)
        dw_conn.commit()
    cur.close()

    results = []

    if mode in ("full_initial", "daily_incremental"):
        wm_pos = None if mode == "full_initial" else _get_watermark(dw_conn, "OLTP_POS")
        wm_gdg = None if mode == "full_initial" else _get_watermark(dw_conn, "OLTP_GUDANG")

        # 1. EXTRACT & STAGING
        t0 = datetime.now()
        pos_ext = POSExtractor(last_extracted_at=wm_pos)
        pos_ext.connect()
        pos_data = pos_ext.validate(pos_ext.extract())
        pos_ext.close()
        copy_df(dw_conn, pos_data["cabang"], "staging.stg_pos_cabang", list(pos_data["cabang"].columns))
        copy_df(dw_conn, pos_data["produk"], "staging.stg_pos_produk", list(pos_data["produk"].columns))
        copy_df(dw_conn, pos_data["kasir"], "staging.stg_pos_kasir", list(pos_data["kasir"].columns))
        copy_df(dw_conn, pos_data["trx_detail"], "staging.stg_pos_transaksi_detail", list(pos_data["trx_detail"].columns))
        log_audit(dw_conn, run_id, mode, "OLTP_POS", "staging.stg_pos_transaksi_detail", t0, datetime.now(),
                  pos_ext.stats["extracted"], pos_ext.stats["valid"], pos_ext.stats["rejected"], len(pos_data["trx_detail"]),
                  "SUCCESS", pos_ext.stats["notes"])
        results.append(("Extract POS", pos_ext.stats))

        t0 = datetime.now()
        gdg_ext = GudangExtractor(last_extracted_at=wm_gdg)
        gdg_ext.connect()
        gdg_data = gdg_ext.validate(gdg_ext.extract())
        gdg_ext.close()
        copy_df(dw_conn, gdg_data["gudang"], "staging.stg_gudang_master", list(gdg_data["gudang"].columns))
        copy_df(
            dw_conn,
            gdg_data["pergerakan"],
            "staging.stg_gudang_pergerakan",
            ["tanggal", "kode_gudang", "kode_cabang", "kode_produk", "stok_masuk", "stok_keluar", "selisih_opname", "on_time_rate"],
        )
        log_audit(dw_conn, run_id, mode, "OLTP_GUDANG", "staging.stg_gudang_pergerakan", t0, datetime.now(),
                  gdg_ext.stats["extracted"], gdg_ext.stats["valid"], gdg_ext.stats["rejected"], len(gdg_data["pergerakan"]),
                  "SUCCESS", gdg_ext.stats["notes"])
        results.append(("Extract Gudang", gdg_ext.stats))

        t0 = datetime.now()
        file_ext = FileExtractor()
        file_ext.connect()
        file_data = file_ext.validate(file_ext.extract())
        file_ext.close()
        copy_df(dw_conn, file_data["supplier"], "staging.stg_file_supplier", list(file_data["supplier"].columns))
        copy_df(dw_conn, file_data["promosi"], "staging.stg_file_promosi", list(file_data["promosi"].columns))
        log_audit(dw_conn, run_id, mode, "FILE_EXCEL_CSV", "staging.stg_file_*", t0, datetime.now(),
                  file_ext.stats["extracted"], file_ext.stats["valid"], file_ext.stats["rejected"],
                  len(file_data["supplier"]) + len(file_data["promosi"]), "SUCCESS", file_ext.stats["notes"])
        results.append(("Extract Excel/CSV", file_ext.stats))

        t0 = datetime.now()
        w_ext = WeatherAPIExtractor()
        w_ext.connect()
        w_raw = w_ext.validate(w_ext.extract(include_history=(mode == "full_initial")))
        w_ext.close()
        copy_df(dw_conn, w_raw, "staging.stg_api_cuaca_raw", list(w_raw.columns))
        log_audit(dw_conn, run_id, mode, "API_BMKG_CUACA", "staging.stg_api_cuaca_raw", t0, datetime.now(),
                  w_ext.stats["extracted"], w_ext.stats["valid"], w_ext.stats["rejected"], len(w_raw),
                  "SUCCESS", w_ext.stats["notes"])
        results.append(("Extract Cuaca BMKG", w_ext.stats))

        t0 = datetime.now()
        i_ext = InflationAPIExtractor()
        i_ext.connect()
        i_raw = i_ext.validate(i_ext.extract())
        i_ext.close()
        copy_df(dw_conn, i_raw, "staging.stg_api_inflasi_raw", [
            "kota", "provinsi", "bulan", "tahun", "inflasi_bulanan_pct",
            "inflasi_tahunan_pct", "inflasi_makanan_pct", "kelompok_pengeluaran", "sumber_data"
        ])
        log_audit(dw_conn, run_id, mode, "API_BPS_INFLASI", "staging.stg_api_inflasi_raw", t0, datetime.now(),
                  i_ext.stats["extracted"], i_ext.stats["valid"], i_ext.stats["rejected"], len(i_raw),
                  "SUCCESS", i_ext.stats["notes"])
        results.append(("Extract Inflasi BPS", i_ext.stats))

        # 2. TRANSFORM & LOAD DIMENSIONS
        t0 = datetime.now()
        cuaca_daily = transform_weather_to_daily(w_raw)
        inflasi_clean = transform_inflation(i_raw, ensure_year_month=(2026, 12))
        eff_d = date(2024, 12, 1) if mode == "full_initial" else date.today()
        dim_counts = load_dimensions(
            dw_conn,
            {
                "supplier": file_data["supplier"],
                "cabang": pos_data["cabang"],
                "produk": pos_data["produk"],
                "gudang": gdg_data["gudang"],
                "kasir": pos_data["kasir"],
                "promosi": file_data["promosi"],
                "cuaca_daily": cuaca_daily,
                "inflasi_clean": inflasi_clean,
            },
            effective_date=eff_d,
        )
        log_audit(dw_conn, run_id, mode, "STAGING", "dw.dim_*", t0, datetime.now(),
                  sum(dim_counts.values()), sum(dim_counts.values()), 0, sum(dim_counts.values()),
                  "SUCCESS", f"Detail dims: {dim_counts}")

        # 3. LOAD FACTS + UPDATE WATERMARKS
        t0 = datetime.now()
        n_sales = load_fact_penjualan(dw_conn, pos_data["trx_detail"])
        log_audit(dw_conn, run_id, mode, "staging.stg_pos_transaksi_detail", "dw.fact_penjualan",
                  t0, datetime.now(), len(pos_data["trx_detail"]), len(pos_data["trx_detail"]), 0, n_sales,
                  "SUCCESS", "Incremental batch load" if mode == "daily_incremental" else "Initial backfill")
        if not pos_data["trx_detail"].empty:
            max_ts = pd.to_datetime(pos_data["trx_detail"]["tanggal_waktu"]).max().to_pydatetime()
            _set_watermark(dw_conn, "OLTP_POS", max_ts)

        t0 = datetime.now()
        n_inv = load_fact_inventaris(dw_conn, gdg_data["pergerakan"])
        log_audit(dw_conn, run_id, mode, "staging.stg_gudang_pergerakan", "dw.fact_inventaris",
                  t0, datetime.now(), len(gdg_data["pergerakan"]), len(gdg_data["pergerakan"]), 0, n_inv,
                  "SUCCESS", "Incremental batch load" if mode == "daily_incremental" else "Initial backfill")
        if not gdg_data["pergerakan"].empty:
            max_inv_d = pd.to_datetime(gdg_data["pergerakan"]["tanggal"]).max()
            _set_watermark(dw_conn, "OLTP_GUDANG", datetime(max_inv_d.year, max_inv_d.month, max_inv_d.day))

        dw_conn.commit()
        results.append(("Load Facts", {"fact_penjualan": n_sales, "fact_inventaris": n_inv, "dims": dim_counts}))

    elif mode == "weather_only":
        t0 = datetime.now()
        w_ext = WeatherAPIExtractor()
        w_ext.connect()
        w_raw = w_ext.validate(w_ext.extract(include_history=False))
        w_ext.close()
        cuaca_daily = transform_weather_to_daily(w_raw)
        cur = dw_conn.cursor()
        for _, r in cuaca_daily.iterrows():
            cur.execute(
                """
                INSERT INTO dw.dim_cuaca (kota, tanggal, suhu_rata2_c, kelembapan_pct, kondisi_cuaca, kategori_curah_hujan, sumber_data)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (kota, tanggal) DO UPDATE SET
                    suhu_rata2_c = EXCLUDED.suhu_rata2_c, kelembapan_pct = EXCLUDED.kelembapan_pct,
                    kondisi_cuaca = EXCLUDED.kondisi_cuaca, kategori_curah_hujan = EXCLUDED.kategori_curah_hujan,
                    sumber_data = EXCLUDED.sumber_data
                """,
                (r["kota"], r["tanggal"], float(r["suhu_rata2_c"]), float(r["kelembapan_pct"]), r["kondisi_cuaca"], r["kategori_curah_hujan"], r["sumber_data"]),
            )
        cur.close()
        log_audit(dw_conn, run_id, mode, "API_BMKG_CUACA", "dw.dim_cuaca", t0, datetime.now(),
                  w_ext.stats["extracted"], w_ext.stats["valid"], w_ext.stats["rejected"], len(cuaca_daily),
                  "SUCCESS", w_ext.stats["notes"])
        dw_conn.commit()
        results.append(("Sync Cuaca BMKG", w_ext.stats))

    elif mode == "inflation_only":
        t0 = datetime.now()
        i_ext = InflationAPIExtractor()
        i_ext.connect()
        i_raw = i_ext.validate(i_ext.extract())
        i_ext.close()
        inf_clean = transform_inflation(i_raw, ensure_year_month=(2026, 12))
        cur = dw_conn.cursor()
        for _, r in inf_clean.iterrows():
            cur.execute(
                """
                INSERT INTO dw.dim_inflasi (kota, bulan, tahun, inflasi_bulanan_pct, inflasi_tahunan_pct, inflasi_makanan_pct, kelompok_pengeluaran, sumber_data)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (kota, bulan, tahun) DO UPDATE SET
                    inflasi_bulanan_pct = EXCLUDED.inflasi_bulanan_pct,
                    inflasi_tahunan_pct = EXCLUDED.inflasi_tahunan_pct,
                    inflasi_makanan_pct = EXCLUDED.inflasi_makanan_pct,
                    sumber_data = EXCLUDED.sumber_data
                """,
                (r["kota"], int(r["bulan"]), int(r["tahun"]), float(r["inflasi_bulanan_pct"]), float(r["inflasi_tahunan_pct"]), float(r["inflasi_makanan_pct"]), r["kelompok_pengeluaran"], r["sumber_data"]),
            )
        cur.close()
        log_audit(dw_conn, run_id, mode, "API_BPS_INFLASI", "dw.dim_inflasi", t0, datetime.now(),
                  i_ext.stats["extracted"], i_ext.stats["valid"], i_ext.stats["rejected"], len(inf_clean),
                  "SUCCESS", i_ext.stats["notes"])
        dw_conn.commit()
        results.append(("Sync Inflasi BPS", i_ext.stats))

    dw_conn.close()
    return run_id, results


def simulate_new_daily_oltp():
    """Menyisipkan transaksi hari berikutnya + kenaikan harga 2 SKU di OLTP untuk demo Incremental & SCD2."""
    oltp = get_oltp_conn()
    cur = oltp.cursor()
    cur.execute("SELECT COALESCE(MAX(tanggal_waktu)::date, DATE '2026-12-07') FROM pos.transaksi")
    next_day = cur.fetchone()[0] + timedelta(days=1)

    cabang_df = pd.read_sql("SELECT kode_cabang, kota FROM pos.cabang", oltp)
    kasir_df = pd.read_sql("SELECT kode_kasir, kode_cabang FROM pos.kasir", oltp)
    produk_df = pd.read_sql("SELECT kode_produk, harga_jual, kode_supplier FROM pos.produk", oltp)

    # Simulasi kenaikan harga jual 2 produk untuk demo SCD Type 2
    cur.execute(
        """
        UPDATE pos.produk
        SET harga_jual = harga_jual + 500, updated_at = CURRENT_TIMESTAMP
        WHERE kode_produk IN ('SKU-0001', 'SKU-0051')
        """
    )

    city_gudang = {"Jakarta": "GDG-JKT-01", "Bandung": "GDG-BDG-01", "Surabaya": "GDG-SBY-01"}
    trx_rows, det_rows, sm_rows, sk_rows = [], [], [], []
    seq = random.randint(900000, 999999)

    for _, cab in cabang_df.iterrows():
        c_code = cab["kode_cabang"]
        g_code = city_gudang[cab["kota"]]
        ksr_list = kasir_df[kasir_df["kode_cabang"] == c_code]["kode_kasir"].tolist()
        for i in range(18):
            seq += 1
            no_trx = f"TRX-{next_day.strftime('%Y%m%d')}-{c_code[-2:]}-{seq}"
            dt_str = f"{next_day.isoformat()} {random.randint(8,21):02d}:{random.randint(0,59):02d}:00"
            trx_rows.append((no_trx, dt_str, c_code, random.choice(ksr_list), None, random.choice(["QRIS", "Tunai", "Debit"]), "PRM-2612-DES", dt_str))
            samp_prods = produk_df.sample(2)
            for _, p in samp_prods.iterrows():
                qty = random.randint(1, 3)
                harga = float(p["harga_jual"])
                diskon = round(harga * qty * 0.15, 2)
                sub = round(harga * qty - diskon, 2)
                det_rows.append((no_trx, p["kode_produk"], qty, harga, diskon, sub))
                sk_rows.append((next_day.isoformat(), g_code, c_code, p["kode_produk"], qty, "Penjualan POS", dt_str))

        for _, p in produk_df.sample(5).iterrows():
            sm_rows.append((next_day.isoformat(), g_code, c_code, p["kode_produk"], p["kode_supplier"], 20, True, f"{next_day.isoformat()} 14:00:00"))

    copy_df(oltp, pd.DataFrame(trx_rows, columns=["no_transaksi", "tanggal_waktu", "kode_cabang", "kode_kasir", "id_pelanggan", "metode_bayar", "kode_promosi", "created_at"]),
            "pos.transaksi", ["no_transaksi", "tanggal_waktu", "kode_cabang", "kode_kasir", "id_pelanggan", "metode_bayar", "kode_promosi", "created_at"])
    copy_df(oltp, pd.DataFrame(det_rows, columns=["no_transaksi", "kode_produk", "qty", "harga_satuan", "diskon_rupiah", "subtotal"]),
            "pos.detail_transaksi", ["no_transaksi", "kode_produk", "qty", "harga_satuan", "diskon_rupiah", "subtotal"])
    copy_df(oltp, pd.DataFrame(sm_rows, columns=["tanggal", "kode_gudang", "kode_cabang", "kode_produk", "kode_supplier", "qty_masuk", "is_on_time", "created_at"]),
            "gudang.stok_masuk", ["tanggal", "kode_gudang", "kode_cabang", "kode_produk", "kode_supplier", "qty_masuk", "is_on_time", "created_at"])
    copy_df(oltp, pd.DataFrame(sk_rows, columns=["tanggal", "kode_gudang", "kode_cabang", "kode_produk", "qty_keluar", "keterangan", "created_at"]),
            "gudang.stok_keluar", ["tanggal", "kode_gudang", "kode_cabang", "kode_produk", "qty_keluar", "keterangan", "created_at"])

    cur.close()
    oltp.commit()
    oltp.close()
    return next_day, len(trx_rows), len(det_rows)