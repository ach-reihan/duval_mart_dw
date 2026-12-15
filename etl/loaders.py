from datetime import date, datetime, timedelta
import pandas as pd
import numpy as np
from etl.db import copy_df


def populate_dim_waktu(conn, start_date=date(2024, 1, 1), end_date=date(2027, 12, 31)):
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM dw.dim_waktu")
    if cur.fetchone()[0] > 0:
        cur.close()
        return 0

    hari_id = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
    bulan_id = [
        "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
        "Juli", "Agustus", "September", "Oktober", "November", "Desember"
    ]
    libur_nasional = {
        date(2024, 12, 25), date(2025, 1, 1), date(2025, 3, 31), date(2025, 4, 1),
        date(2025, 5, 1), date(2025, 8, 17), date(2025, 12, 25),
        date(2026, 1, 1), date(2026, 3, 20), date(2026, 3, 21),
        date(2026, 5, 1), date(2026, 8, 17), date(2026, 12, 25),
    }

    rows = []
    d = start_date
    while d <= end_date:
        rows.append({
            "sk_waktu": int(d.strftime("%Y%m%d")),
            "tanggal": d,
            "nama_hari": hari_id[d.weekday()],
            "minggu_ke": int(d.isocalendar().week),
            "bulan": d.month,
            "nama_bulan": bulan_id[d.month],
            "kuartal": (d.month - 1) // 3 + 1,
            "tahun": d.year,
            "is_weekend": d.weekday() >= 5,
            "is_hari_libur": d in libur_nasional,
        })
        d += timedelta(days=1)

    df = pd.DataFrame(rows)
    copy_df(conn, df, "dw.dim_waktu", list(df.columns))
    cur.close()
    return len(df)


def upsert_scd2(
    conn,
    df_new: pd.DataFrame,
    table_name: str,
    bk_col: str,
    tracked_cols: list[str],
    all_cols: list[str],
    effective_date: date | None = None,
):
    """Implementasi generic Slowly Changing Dimension (SCD) Type 2."""
    if df_new.empty:
        return 0
    eff_d = effective_date or date.today()
    cur_df = pd.read_sql(f"SELECT * FROM {table_name} WHERE is_current = TRUE", conn)
    cur = conn.cursor()
    loaded = 0

    existing_map = {str(r[bk_col]): r for _, r in cur_df.iterrows()}
    to_insert = []
    to_expire_sk = []
    sk_col = [c for c in cur_df.columns if c.startswith("sk_")][0]

    for _, row in df_new.iterrows():
        bk = str(row[bk_col])
        if bk not in existing_map:
            rec = {c: row[c] for c in all_cols}
            rec["tanggal_mulai_berlaku"] = eff_d
            rec["tanggal_akhir_berlaku"] = date(9999, 12, 31)
            rec["is_current"] = True
            to_insert.append(rec)
        else:
            old = existing_map[bk]
            changed = any(str(old[c]) != str(row[c]) for c in tracked_cols)
            if changed:
                to_expire_sk.append(int(old[sk_col]))
                rec = {c: row[c] for c in all_cols}
                rec["tanggal_mulai_berlaku"] = eff_d
                rec["tanggal_akhir_berlaku"] = date(9999, 12, 31)
                rec["is_current"] = True
                to_insert.append(rec)

    if to_expire_sk:
        cur.execute(
            f"""
            UPDATE {table_name}
            SET tanggal_akhir_berlaku = %s, is_current = FALSE
            WHERE {sk_col} = ANY(%s)
            """,
            (eff_d - timedelta(days=1), to_expire_sk),
        )

    if to_insert:
        ins_df = pd.DataFrame(to_insert)
        cols = all_cols + ["tanggal_mulai_berlaku", "tanggal_akhir_berlaku", "is_current"]
        copy_df(conn, ins_df, table_name, cols)
        loaded = len(ins_df)

    cur.close()
    return loaded


def load_dimensions(conn, data_bundle: dict, effective_date: date | None = None):
    eff_d = effective_date or date(2024, 12, 1)
    counts = {}

    counts["dim_waktu"] = populate_dim_waktu(conn)

    # SCD Type 2: dim_supplier
    sup_df = data_bundle["supplier"].copy()
    counts["dim_supplier"] = upsert_scd2(
        conn, sup_df, "dw.dim_supplier", "kode_supplier",
        tracked_cols=["nama_supplier", "lead_time_hari", "kontak"],
        all_cols=["kode_supplier", "nama_supplier", "kota_asal", "kategori_pasokan", "lead_time_hari", "kontak"],
        effective_date=eff_d,
    )

    # SCD Type 2: dim_cabang
    cab_df = data_bundle["cabang"].copy()
    counts["dim_cabang"] = upsert_scd2(
        conn, cab_df, "dw.dim_cabang", "kode_cabang",
        tracked_cols=["nama_manager", "luas_toko_m2", "alamat"],
        all_cols=["kode_cabang", "nama_cabang", "kota", "provinsi", "kode_adm4", "alamat", "luas_toko_m2", "tanggal_buka", "nama_manager"],
        effective_date=eff_d,
    )

    # Lookup sk_supplier untuk dim_produk (SCD Type 2)
    sup_dim = pd.read_sql("SELECT sk_supplier, kode_supplier FROM dw.dim_supplier WHERE is_current = TRUE", conn)
    prod_df = data_bundle["produk"].rename(columns={"harga_beli": "harga_beli_standar", "harga_jual": "harga_jual_standar"})
    prod_df = pd.merge(prod_df, sup_dim, on="kode_supplier", how="left")
    counts["dim_produk"] = upsert_scd2(
        conn, prod_df, "dw.dim_produk", "kode_produk",
        tracked_cols=["nama_produk", "harga_beli_standar", "harga_jual_standar", "sk_supplier"],
        all_cols=["kode_produk", "nama_produk", "kategori", "sub_kategori", "satuan", "sk_supplier", "harga_beli_standar", "harga_jual_standar"],
        effective_date=eff_d,
    )

    # dim_gudang (upsert via insert missing)
    cur = conn.cursor()
    gdg_df = data_bundle["gudang"]
    for _, r in gdg_df.iterrows():
        cur.execute(
            """
            INSERT INTO dw.dim_gudang (kode_gudang, nama_gudang, kota, tipe_gudang)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (kode_gudang) DO UPDATE SET nama_gudang = EXCLUDED.nama_gudang
            """,
            (r["kode_gudang"], r["nama_gudang"], r["kota"], r["tipe_gudang"]),
        )
    counts["dim_gudang"] = len(gdg_df)

    # dim_kasir
    cab_dim = pd.read_sql("SELECT sk_cabang, kode_cabang FROM dw.dim_cabang WHERE is_current = TRUE", conn)
    ksr_df = pd.merge(data_bundle["kasir"], cab_dim, on="kode_cabang", how="left")
    for _, r in ksr_df.iterrows():
        cur.execute(
            """
            INSERT INTO dw.dim_kasir (kode_kasir, nama_kasir, sk_cabang, shift_utama, tanggal_mulai_kerja)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (kode_kasir) DO UPDATE SET shift_utama = EXCLUDED.shift_utama
            """,
            (r["kode_kasir"], r["nama_kasir"], int(r["sk_cabang"]), r["shift_utama"], r["tanggal_mulai_kerja"]),
        )
    counts["dim_kasir"] = len(ksr_df)

    # dim_promosi
    prm_df = data_bundle["promosi"]
    for _, r in prm_df.iterrows():
        cur.execute(
            """
            INSERT INTO dw.dim_promosi (kode_promosi, nama_promosi, kategori_target, diskon_pct, tanggal_mulai, tanggal_selesai, kanal_promo)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (kode_promosi) DO UPDATE SET diskon_pct = EXCLUDED.diskon_pct
            """,
            (r["kode_promosi"], r["nama_promosi"], r["kategori_target"], float(r["diskon_pct"]), r["tanggal_mulai"], r["tanggal_selesai"], r["kanal_promo"]),
        )
    counts["dim_promosi"] = len(prm_df)

    # dim_cuaca (upsert per kota+tanggal -> full reload harian perilaku)
    cuaca_df = data_bundle["cuaca_daily"]
    for _, r in cuaca_df.iterrows():
        cur.execute(
            """
            INSERT INTO dw.dim_cuaca (kota, tanggal, suhu_rata2_c, kelembapan_pct, kondisi_cuaca, kategori_curah_hujan, sumber_data)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (kota, tanggal) DO UPDATE SET
                suhu_rata2_c = EXCLUDED.suhu_rata2_c,
                kelembapan_pct = EXCLUDED.kelembapan_pct,
                kondisi_cuaca = EXCLUDED.kondisi_cuaca,
                kategori_curah_hujan = EXCLUDED.kategori_curah_hujan,
                sumber_data = EXCLUDED.sumber_data
            """,
            (r["kota"], r["tanggal"], float(r["suhu_rata2_c"]), float(r["kelembapan_pct"]), r["kondisi_cuaca"], r["kategori_curah_hujan"], r["sumber_data"]),
        )
    counts["dim_cuaca"] = len(cuaca_df)

    # dim_inflasi (upsert per kota+bulan+tahun -> full reload bulanan)
    inf_df = data_bundle["inflasi_clean"]
    for _, r in inf_df.iterrows():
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
    counts["dim_inflasi"] = len(inf_df)

    cur.close()
    return counts


def load_fact_penjualan(conn, trx_df: pd.DataFrame) -> int:
    if trx_df.empty:
        return 0

    df = trx_df.copy()
    df["tanggal_waktu"] = pd.to_datetime(df["tanggal_waktu"])
    df["tanggal"] = df["tanggal_waktu"].dt.date
    df["sk_waktu"] = df["tanggal_waktu"].dt.strftime("%Y%m%d").astype(int)
    df["bulan"] = df["tanggal_waktu"].dt.month
    df["tahun"] = df["tanggal_waktu"].dt.year
    df["kode_promosi"] = df["kode_promosi"].fillna("NON-PROMO")
    df["is_member"] = df["id_pelanggan"].notna()

    dim_cabang = pd.read_sql("SELECT sk_cabang, kode_cabang, kota FROM dw.dim_cabang WHERE is_current = TRUE", conn)
    dim_produk = pd.read_sql("SELECT sk_produk, kode_produk, harga_beli_standar FROM dw.dim_produk WHERE is_current = TRUE", conn)
    dim_kasir = pd.read_sql("SELECT sk_kasir, kode_kasir FROM dw.dim_kasir", conn)
    dim_promo = pd.read_sql("SELECT sk_promosi, kode_promosi FROM dw.dim_promosi", conn)
    dim_cuaca = pd.read_sql("SELECT sk_cuaca, kota, tanggal FROM dw.dim_cuaca", conn)
    dim_inflasi = pd.read_sql("SELECT sk_inflasi, kota, bulan, tahun FROM dw.dim_inflasi", conn)

    df = df.merge(dim_cabang, on="kode_cabang", how="left")
    df = df.merge(dim_produk, on="kode_produk", how="left")
    df = df.merge(dim_kasir, on="kode_kasir", how="left")
    df = df.merge(dim_promo, on="kode_promosi", how="left")
    df = df.merge(dim_cuaca, on=["kota", "tanggal"], how="left")
    df = df.merge(dim_inflasi, on=["kota", "bulan", "tahun"], how="left")

    # Fallback aman jika ada tanggal cuaca/inflasi yang belum tersedia
    latest_cuaca = dim_cuaca.sort_values("tanggal").groupby("kota")["sk_cuaca"].last().to_dict()
    latest_inf = dim_inflasi.sort_values(["tahun", "bulan"]).groupby("kota")["sk_inflasi"].last().to_dict()
    df["sk_cuaca"] = df["sk_cuaca"].fillna(df["kota"].map(latest_cuaca)).astype(int)
    df["sk_inflasi"] = df["sk_inflasi"].fillna(df["kota"].map(latest_inf)).astype(int)

    df["hpp_total"] = (df["qty"] * df["harga_beli_standar"].astype(float)).round(2)
    df["subtotal_penjualan"] = df["subtotal"].astype(float).round(2)
    df["margin_rupiah"] = (df["subtotal_penjualan"] - df["hpp_total"]).round(2)
    df["created_at_oltp"] = df["tanggal_waktu"]

    cols = [
        "sk_waktu", "sk_produk", "sk_cabang", "sk_kasir", "sk_promosi",
        "sk_cuaca", "sk_inflasi", "no_transaksi", "id_pelanggan", "is_member",
        "qty", "harga_satuan", "diskon_rupiah", "subtotal_penjualan",
        "hpp_total", "margin_rupiah", "created_at_oltp"
    ]
    copy_df(conn, df, "dw.fact_penjualan", cols)
    return len(df)


def load_fact_inventaris(conn, mov_df: pd.DataFrame) -> int:
    if mov_df.empty:
        return 0

    df = mov_df.copy()
    df["tanggal"] = pd.to_datetime(df["tanggal"]).dt.date
    df["sk_waktu"] = pd.to_datetime(df["tanggal"]).dt.strftime("%Y%m%d").astype(int)

    dim_cabang = pd.read_sql("SELECT sk_cabang, kode_cabang FROM dw.dim_cabang WHERE is_current = TRUE", conn)
    dim_produk = pd.read_sql("SELECT sk_produk, kode_produk FROM dw.dim_produk WHERE is_current = TRUE", conn)
    dim_gudang = pd.read_sql("SELECT sk_gudang, kode_gudang FROM dw.dim_gudang", conn)

    df = df.merge(dim_cabang, on="kode_cabang", how="left")
    df = df.merge(dim_produk, on="kode_produk", how="left")
    df = df.merge(dim_gudang, on="kode_gudang", how="left")

    # Ambil stok akhir terakhir dari fact_inventaris sebagai stok awal incremental
    prev_stock_df = pd.read_sql(
        """
        SELECT DISTINCT ON (sk_cabang, sk_produk) sk_cabang, sk_produk, stok_akhir
        FROM dw.fact_inventaris
        ORDER BY sk_cabang, sk_produk, sk_waktu DESC
        """,
        conn,
    )
    prev_map = {
        (int(r["sk_cabang"]), int(r["sk_produk"])): int(r["stok_akhir"])
        for _, r in prev_stock_df.iterrows()
    }

    df = df.sort_values(["sk_cabang", "sk_produk", "sk_waktu"]).reset_index(drop=True)
    stok_awal_list, stok_akhir_list, stockout_list = [], [], []

    for r in df.itertuples(index=False):
        key = (int(r.sk_cabang), int(r.sk_produk))
        s_awal = prev_map.get(key, 32)
        raw_akhir = s_awal + int(r.stok_masuk) - int(r.stok_keluar) + int(r.selisih_opname)
        is_so = raw_akhir <= 2
        s_akhir = max(0, raw_akhir)
        # Re-seed buffer bila stok benar-benar habis di hari berikutnya agar simulasi realistis
        prev_map[key] = 28 if s_akhir == 0 else s_akhir
        stok_awal_list.append(s_awal)
        stok_akhir_list.append(s_akhir)
        stockout_list.append(is_so)

    df["stok_awal"] = stok_awal_list
    df["stok_akhir"] = stok_akhir_list
    df["is_stockout"] = stockout_list
    df["on_time_delivery_pct"] = df["on_time_rate"].astype(float).round(2)

    cols = [
        "sk_waktu", "sk_produk", "sk_cabang", "sk_gudang",
        "stok_awal", "stok_masuk", "stok_keluar", "stok_akhir",
        "selisih_opname", "is_stockout", "on_time_delivery_pct"
    ]
    copy_df(conn, df, "dw.fact_inventaris", cols)
    return len(df)