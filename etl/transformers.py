import pandas as pd
import numpy as np


def transform_weather_to_daily(stg_cuaca_df: pd.DataFrame) -> pd.DataFrame:
    """Agregasi data cuaca 3-jaman menjadi rata-rata harian per kota (konformasi granularitas)."""
    if stg_cuaca_df.empty:
        return pd.DataFrame()

    df = stg_cuaca_df.copy()
    df["waktu_lokal"] = pd.to_datetime(df["waktu_lokal"])
    df["tanggal"] = df["waktu_lokal"].dt.date

    # Prioritaskan BMKG Live dibanding simulasi jika ada di tanggal & kota yang sama
    df["prio"] = df["sumber_data"].apply(lambda s: 1 if "BMKG" in str(s) else 2)
    df = df.sort_values("prio")

    daily = (
        df.groupby(["kota", "tanggal"], as_index=False)
        .agg(
            suhu_rata2_c=("suhu_c", "mean"),
            kelembapan_pct=("kelembapan_pct", "mean"),
            total_hujan_mm=("curah_hujan_mm", "sum"),
            sumber_data=("sumber_data", "first"),
        )
    )
    daily["suhu_rata2_c"] = daily["suhu_rata2_c"].round(2)
    daily["kelembapan_pct"] = daily["kelembapan_pct"].round(2)

    def klasifikasi_hujan(mm):
        if mm <= 0.5:
            return "Tidak Hujan"
        elif mm <= 15.0:
            return "Hujan Ringan"
        return "Hujan Lebat"

    def klasifikasi_cuaca(row):
        if row["total_hujan_mm"] > 15.0:
            return "Hujan Lebat"
        elif row["total_hujan_mm"] > 0.5:
            return "Hujan Ringan"
        elif row["suhu_rata2_c"] >= 30.8:
            return "Cerah Panas"
        elif row["suhu_rata2_c"] >= 27.0:
            return "Cerah Berawan"
        return "Sejuk Berawan"

    daily["kategori_curah_hujan"] = daily["total_hujan_mm"].apply(klasifikasi_hujan)
    daily["kondisi_cuaca"] = daily.apply(klasifikasi_cuaca, axis=1)

    # Isi gap tanggal (mis. jika ada selisih 1 hari antara histori & BMKG live) via forward-fill per kota
    filled_parts = []
    for city, grp in daily.groupby("kota"):
        grp = grp.sort_values("tanggal").set_index("tanggal")
        full_idx = pd.date_range(grp.index.min(), grp.index.max(), freq="D").date
        grp = grp.reindex(full_idx).ffill().reset_index().rename(columns={"index": "tanggal"})
        grp["kota"] = city
        filled_parts.append(grp)

    res = pd.concat(filled_parts, ignore_index=True)
    return res[["kota", "tanggal", "suhu_rata2_c", "kelembapan_pct", "kondisi_cuaca", "kategori_curah_hujan", "sumber_data"]]


def transform_inflation(stg_inflasi_df: pd.DataFrame, ensure_year_month=(2026, 12)) -> pd.DataFrame:
    """Membersihkan data inflasi BPS & menambahkan carry-forward bila bulan berjalan belum rilis tgl 2."""
    if stg_inflasi_df.empty:
        return pd.DataFrame()

    df = stg_inflasi_df.copy()
    df["inflasi_bulanan_pct"] = df["inflasi_bulanan_pct"].fillna(0.0).round(3)
    df["inflasi_tahunan_pct"] = df["inflasi_tahunan_pct"].ffill().fillna(0.0).round(3)
    df["inflasi_makanan_pct"] = df["inflasi_makanan_pct"].fillna(0.0).round(3)

    # Carry-forward jika bulan berjalan (mis. Des 2026 sebelum tgl 2 Jan 2027) belum terbit dari BPS
    target_y, target_m = ensure_year_month
    extra_rows = []
    for city, grp in df.groupby("kota"):
        exists = ((grp["tahun"] == target_y) & (grp["bulan"] == target_m)).any()
        if not exists:
            latest = grp.sort_values(["tahun", "bulan"]).iloc[-1].copy()
            latest["tahun"] = target_y
            latest["bulan"] = target_m
            latest["sumber_data"] = "BPS WebAPI (Proyeksi s/d Rilis Tgl 2)"
            extra_rows.append(latest)

    if extra_rows:
        df = pd.concat([df, pd.DataFrame(extra_rows)], ignore_index=True)

    return df[[
        "kota", "bulan", "tahun", "inflasi_bulanan_pct",
        "inflasi_tahunan_pct", "inflasi_makanan_pct",
        "kelompok_pengeluaran", "sumber_data"
    ]].sort_values(["tahun", "bulan", "kota"]).reset_index(drop=True)