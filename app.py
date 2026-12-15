import warnings
warnings.filterwarnings("ignore", message=".*pandas only supports SQLAlchemy.*")

import os
import math
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from etl.db import get_dw_conn, get_oltp_conn
from etl.pipeline import run_pipeline, simulate_new_daily_oltp

st.set_page_config(
    page_title="Duval Mart - Data Warehouse & BI Portal",
    page_icon="🛒",
    layout="wide",
)

# ==============================================================================
# HELPER FORMAT ANGKA & GRAFIK INDONESIA
# ==============================================================================
def fmt_id(val, decimals=0, prefix="", suffix="") -> str:
    """Format angka gaya Indonesia: titik (.) ribuan, koma (,) desimal."""
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return "-"
    try:
        num = float(val)
    except (ValueError, TypeError):
        return str(val)

    sign = "-" if num < 0 else ""
    num = abs(num)
    if decimals == 0:
        s = f"{round(num):,}".replace(",", ".")
    else:
        s = f"{num:,.{decimals}f}"
        s = s.replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{sign}{prefix}{s}{suffix}"


def fmt_id_short(val, is_currency=False, is_pct=False) -> str:
    """Format singkatan sumbu grafik dengan istilah Indonesia (rb, jt, miliar)."""
    if val is None:
        return ""
    num = float(val)
    if is_pct:
        return fmt_id(num, decimals=1, suffix="%")
    prefix = "Rp " if is_currency else ""
    sign = "-" if num < 0 else ""
    anum = abs(num)
    if anum >= 1_000_000_000:
        v_str = fmt_id(anum / 1_000_000_000, decimals=1).removesuffix(",0")
        return f"{sign}{prefix}{v_str} miliar"
    if anum >= 1_000_000:
        v_str = fmt_id(anum / 1_000_000, decimals=1).removesuffix(",0")
        return f"{sign}{prefix}{v_str} jt"
    if anum >= 1_000:
        v_str = fmt_id(anum / 1_000, decimals=0)
        return f"{sign}{prefix}{v_str} rb"
    return f"{sign}{prefix}{fmt_id(anum, decimals=0)}"


def format_df_id(df: pd.DataFrame) -> pd.DataFrame:
    """Mengonversi kolom numerik tabel menjadi format angka Indonesia (kecuali kode/tahun/bulan)."""
    if df.empty:
        return df
    out = df.copy()
    skip_cols = {
        "tahun", "bulan", "minggu_ke", "kuartal", "sk_waktu", "sk_produk",
        "sk_cabang", "sk_cuaca", "sk_inflasi", "sk_supplier", "sk_kasir",
        "sk_promosi", "sk_gudang", "id_detail", "id_masuk", "id_keluar",
        "id_opname", "luas_toko_m2", "lead_time_hari",
    }
    currency_hints = ("omzet", "margin", "harga", "diskon_rupiah", "subtotal", "hpp", "net_revenue")
    pct_hints = ("pct", "rate", "persen", "inflasi", "kelembapan")

    for col in out.columns:
        if col in skip_cols or not pd.api.types.is_numeric_dtype(out[col]):
            continue
        col_l = col.lower()
        is_curr = any(h in col_l for h in currency_hints) and "pct" not in col_l
        is_pct = any(h in col_l for h in pct_hints)
        is_float = pd.api.types.is_float_dtype(out[col])

        if is_pct:
            out[col] = out[col].apply(lambda x: fmt_id(x, decimals=2, suffix="%"))
        elif is_curr:
            out[col] = out[col].apply(lambda x: fmt_id(x, decimals=0, prefix="Rp "))
        elif "suhu" in col_l or "curah_hujan" in col_l:
            out[col] = out[col].apply(lambda x: fmt_id(x, decimals=2))
        elif is_float:
            # Cek apakah nilainya bilangan bulat (mis. hasil ROUND(..., 0) PostgreSQL)
            non_na = out[col].dropna()
            if not non_na.empty and (non_na % 1 == 0).all():
                out[col] = out[col].apply(lambda x: fmt_id(x, decimals=0))
            else:
                out[col] = out[col].apply(lambda x: fmt_id(x, decimals=2))
        else:
            out[col] = out[col].apply(lambda x: fmt_id(x, decimals=0))
    return out


def apply_id_plotly(
    fig,
    max_val: float,
    min_val: float = 0.0,
    is_currency: bool = False,
    is_pct: bool = False,
    y_title: str = "",
):
    """Menerapkan pemisah Indonesia, tick sumbu rb/jt/miliar, dan hover format Indonesia."""
    span = max(max_val - min_val, 1e-6)
    ticks = np.linspace(min_val, max_val * 1.08 if max_val > 0 else 1.0, 6)
    if not is_pct and max_val >= 10:
        ticks = np.unique(np.round(ticks))
    ticktext = [fmt_id_short(t, is_currency=is_currency, is_pct=is_pct) for t in ticks]

    fig.update_layout(
        separators=",.",
        yaxis_title=y_title if y_title else fig.layout.yaxis.title.text,
    )
    fig.update_yaxes(tickmode="array", tickvals=ticks, ticktext=ticktext)

    for trace in fig.data:
        y_arr = trace.y
        if y_arr is None:
            continue
        dec = 2 if is_pct else 0
        pref = "Rp " if is_currency else ""
        suff = "%" if is_pct else ""
        formatted_y = [fmt_id(v, decimals=dec, prefix=pref, suffix=suff) for v in y_arr]
        trace.customdata = formatted_y
        label_name = trace.name if trace.name else (y_title or "Nilai")
        trace.hovertemplate = f"<b>%{{x}}</b><br>{label_name}: %{{customdata}}<extra></extra>"
        if hasattr(trace, "text") and trace.text is not None:
            trace.textposition = "outside"
    return fig


# ==============================================================================
# HELPER QUERY
# ==============================================================================
@st.cache_data(ttl=120)
def query_dw(sql: str) -> pd.DataFrame:
    conn = get_dw_conn()
    try:
        return pd.read_sql(sql, conn)
    finally:
        conn.close()


@st.cache_data(ttl=120)
def query_oltp(sql: str) -> pd.DataFrame:
    conn = get_oltp_conn()
    try:
        return pd.read_sql(sql, conn)
    finally:
        conn.close()


# ==============================================================================
# HEADER & SIDEBAR
# ==============================================================================
st.title("Duval Mart - Data Warehouse & Business Intelligence Portal")
st.caption(
    "Arsitektur Kimball Star Schema | 6 Cabang (Jakarta, Bandung, Surabaya) | "
    "Integrasi POS, Gudang, Excel/CSV, BMKG Open API & BPS WebAPI (Des 2024 – Des 2026)"
)

with st.sidebar:
    st.header("Navigasi & Ringkasan")
    summary_counts = query_dw("""
        SELECT
            (SELECT COUNT(*) FROM dw.fact_penjualan) AS baris_penjualan,
            (SELECT COUNT(*) FROM dw.fact_inventaris) AS baris_inventaris,
            (SELECT COUNT(*) FROM dw.dim_produk WHERE is_current = TRUE) AS sku_aktif,
            (SELECT MAX(tanggal) FROM dw.dim_waktu w JOIN dw.fact_penjualan f ON w.sk_waktu = f.sk_waktu) AS tanggal_terakhir
    """).iloc[0]
    st.metric("Fact Penjualan", fmt_id(summary_counts["baris_penjualan"]))
    st.metric("Fact Inventaris", fmt_id(summary_counts["baris_inventaris"]))
    st.metric("SKU Aktif (SCD2)", fmt_id(summary_counts["sku_aktif"]))
    st.metric("Data Transaksi s/d", str(summary_counts["tanggal_terakhir"]))
    st.divider()
    if st.button("Refresh Cache Dashboard", width="stretch"):
        st.cache_data.clear()
        st.rerun()
    st.info("Sumber Cuaca Live: BMKG Open API\nSumber Inflasi Resmi: BPS WebAPI (2022=100)")


tab1, tab2, tab3, tab4 = st.tabs([
    "Arsitektur & Sumber Data",
    "Proses ETL & Audit Kualitas",
    "Dashboard KPI 6 Divisi",
    "SQL Explorer & Batasan DW",
])


# ==============================================================================
# TAB 1: ARSITEKTUR, SUMBER DATA & CONTOH TRANSFORM
# ==============================================================================
with tab1:
    st.subheader("Arsitektur End-to-End Duval Mart Data Warehouse")
    if os.path.exists("assets/arsitektur_duval_mart.png"):
        st.image("assets/arsitektur_duval_mart.png", width="stretch")
    elif os.path.exists("assets/arsitektur_duval_mart.svg"):
        with open("assets/arsitektur_duval_mart.svg", "r", encoding="utf-8") as f:
            st.markdown(f.read(), unsafe_allow_html=True)
    else:
        st.warning("File diagram arsitektur belum dibuat. Jalankan `python create_arch_diagram.py`.")

    st.subheader("Pemetaan Data Nyata vs Asumsi (Dummy)")
    st.dataframe(pd.DataFrame([
        {"Sumber": "OLTP POS (pos.transaksi, detail_transaksi, produk, kasir, cabang)", "Kategori": "Asumsi / Dummy", "Keterangan": "~80 ribu transaksi realistis Des 2024–Des 2026 mengikuti pola cuaca & akhir pekan"},
        {"Sumber": "OLTP Gudang (stok_masuk, stok_keluar, stok_opname)", "Kategori": "Asumsi / Dummy", "Keterangan": "Pergerakan stok harian 6 cabang & 4 unit gudang"},
        {"Sumber": "File Excel & CSV (daftar_supplier.xlsx, jadwal_promosi.csv)", "Kategori": "Asumsi / Dummy", "Keterangan": "18 supplier & 14 kampanye promo (+3 baris kotor disengaja untuk uji validasi)"},
        {"Sumber": "BMKG Open API (prakiraan-cuaca per kode adm4)", "Kategori": "Nyata + Simulasi Historis", "Keterangan": "API BMKG live untuk hari berjalan (3 hari ke depan); histori 2024–Nov 2026 disimulasikan sesuai iklim kota"},
        {"Sumber": "BPS WebAPI (var 2249, 2262, 2293)", "Kategori": "Nyata (Resmi BPS)", "Keterangan": "Data inflasi resmi bulanan & tahunan 2024–2026 untuk Jakarta, Bandung, Surabaya"},
    ]), width="stretch", hide_index=True)

    st.subheader("Inspeksi Sampel Sumber Data Asli")
    sumber_pilih = st.selectbox(
        "Pilih sumber untuk melihat struktur & sampel barisnya:",
        [
            "OLTP POS: pos.transaksi",
            "OLTP POS: pos.detail_transaksi",
            "OLTP Gudang: gudang.stok_masuk",
            "File Excel: daftar_supplier.xlsx (termasuk data kotor)",
            "File CSV: jadwal_promosi.csv (termasuk data kotor)",
            "Staging API BMKG: staging.stg_api_cuaca_raw",
            "Staging API BPS: staging.stg_api_inflasi_raw",
        ],
    )
    if sumber_pilih == "OLTP POS: pos.transaksi":
        st.dataframe(format_df_id(query_oltp("SELECT * FROM pos.transaksi ORDER BY tanggal_waktu DESC LIMIT 10")), width="stretch", hide_index=True)
    elif sumber_pilih == "OLTP POS: pos.detail_transaksi":
        st.dataframe(format_df_id(query_oltp("SELECT * FROM pos.detail_transaksi ORDER BY id_detail DESC LIMIT 10")), width="stretch", hide_index=True)
    elif sumber_pilih == "OLTP Gudang: gudang.stok_masuk":
        st.dataframe(format_df_id(query_oltp("SELECT * FROM gudang.stok_masuk ORDER BY id_masuk DESC LIMIT 10")), width="stretch", hide_index=True)
    elif sumber_pilih == "File Excel: daftar_supplier.xlsx (termasuk data kotor)":
        st.dataframe(format_df_id(pd.read_excel("data_files/daftar_supplier.xlsx")), width="stretch", hide_index=True)
    elif sumber_pilih == "File CSV: jadwal_promosi.csv (termasuk data kotor)":
        st.dataframe(format_df_id(pd.read_csv("data_files/jadwal_promosi.csv")), width="stretch", hide_index=True)
    elif sumber_pilih == "Staging API BMKG: staging.stg_api_cuaca_raw":
        st.dataframe(format_df_id(query_dw("SELECT * FROM staging.stg_api_cuaca_raw ORDER BY waktu_lokal DESC LIMIT 15")), width="stretch", hide_index=True)
    elif sumber_pilih == "Staging API BPS: staging.stg_api_inflasi_raw":
        st.dataframe(format_df_id(query_dw("SELECT * FROM staging.stg_api_inflasi_raw ORDER BY tahun DESC, bulan DESC LIMIT 15")), width="stretch", hide_index=True)

    st.subheader("Bukti Proses Transform (Sebelum vs Sesudah)")
    col_t1, col_t2 = st.columns(2)
    with col_t1:
        st.markdown("**Sebelum Transform (`staging.stg_api_cuaca_raw` - Per 3 Jam)**")
        st.dataframe(
            format_df_id(query_dw("""
                SELECT kota, waktu_lokal, suhu_c, kelembapan_pct, kondisi_cuaca, curah_hujan_mm, sumber_data
                FROM staging.stg_api_cuaca_raw
                WHERE kota = 'Jakarta'
                ORDER BY waktu_lokal DESC LIMIT 8
            """)),
            width="stretch",
            hide_index=True,
        )
    with col_t2:
        st.markdown("**Sesudah Transform (`dw.dim_cuaca` - Agregasi Harian)**")
        st.dataframe(
            format_df_id(query_dw("""
                SELECT sk_cuaca, kota, tanggal, suhu_rata2_c, kelembapan_pct, kondisi_cuaca, kategori_curah_hujan, sumber_data
                FROM dw.dim_cuaca
                WHERE kota = 'Jakarta'
                ORDER BY tanggal DESC LIMIT 5
            """)),
            width="stretch",
            hide_index=True,
        )


# ==============================================================================
# TAB 2: PROSES ETL, JADWAL & HASIL PEMERIKSAAN DATA
# ==============================================================================
with tab2:
    st.subheader("Urutan & Jadwal Proses ETL")
    st.dataframe(pd.DataFrame([
        {"Urutan": 1, "Proses": "Extract & Incremental Load POS", "Jadwal": "Harian, 01:00 WIB (H+1)", "Strategi Load": "Incremental Batch (Watermark)", "Alasan": "Seluruh transaksi toko hari itu sudah final & tidak membebani kasir"},
        {"Urutan": 2, "Proses": "Extract & Incremental Load Gudang", "Jadwal": "Harian, 02:00 WIB", "Strategi Load": "Incremental Batch (Watermark)", "Alasan": "Berjalan setelah POS selesai agar stok keluar mencerminkan penjualan hari itu"},
        {"Urutan": 3, "Proses": "Sync File Supplier & Promosi", "Jadwal": "On-Demand / Manual Trigger", "Strategi Load": "SCD Type 2 (Supplier) / Upsert (Promo)", "Alasan": "Perubahan kontrak supplier & jadwal kampanye promosi tidak bersifat harian"},
        {"Urutan": 4, "Proses": "Extract Cuaca BMKG Open API", "Jadwal": "2x Sehari (06:00 & 18:00 WIB)", "Strategi Load": "Full Refresh / Upsert Harian", "Alasan": "Mengikuti siklus rilis prakiraan resmi BMKG (2x per hari)"},
        {"Urutan": 5, "Proses": "Extract Inflasi BPS WebAPI", "Jadwal": "Bulanan (Tanggal 2, 08:00 WIB)", "Strategi Load": "Full Refresh / Upsert Bulanan", "Alasan": "BPS merilis angka inflasi bulanan resmi setiap awal bulan"},
    ]), width="stretch", hide_index=True)

    st.subheader("Demo Eksekusi Pipeline ETL Secara Langsung")
    c_btn1, c_btn2, c_btn3, c_btn4 = st.columns(4)

    with c_btn1:
        if st.button("Simulasi Transaksi Hari Baru + Ubah Harga OLTP", width="stretch"):
            with st.spinner("Menambahkan transaksi hari berikutnya & mengubah harga 2 SKU di duval_oltp..."):
                nd, n_trx, n_det = simulate_new_daily_oltp()
            st.success(f"Sukses menambah {fmt_id(n_trx)} transaksi ({fmt_id(n_det)} item) untuk tanggal {nd} + menaikkan harga SKU-0001 & SKU-0051 di OLTP!")

    with c_btn2:
        if st.button("Jalankan Incremental ETL Harian", type="primary", width="stretch"):
            with st.spinner("Menjalankan Extract -> Validate -> Transform -> Incremental Load..."):
                run_id, res = run_pipeline(mode="daily_incremental")
            st.cache_data.clear()
            st.success(f"Pipeline selesai! Run ID: {run_id}")
            for name, info in res:
                st.write(f"- **{name}**: `{info}`")

    with c_btn3:
        if st.button("Sync Cuaca BMKG Live", width="stretch"):
            with st.spinner("Mengambil prakiraan terbaru dari BMKG Open API..."):
                run_id, res = run_pipeline(mode="weather_only")
            st.cache_data.clear()
            st.success(f"Sync Cuaca selesai ({run_id}): {res}")

    with c_btn4:
        if st.button("Sync Inflasi BPS Live", width="stretch"):
            with st.spinner("Mengambil data inflasi terbaru dari BPS WebAPI..."):
                run_id, res = run_pipeline(mode="inflation_only")
            st.cache_data.clear()
            st.success(f"Sync Inflasi selesai ({run_id}): {res}")

    st.subheader("Watermark Incremental & Audit Kualitas Data (`staging.etl_audit_log`)")
    col_w, col_a = st.columns([1, 2.5])
    with col_w:
        st.markdown("**Posisi Watermark Terakhir**")
        st.dataframe(query_dw("SELECT source_name, last_extracted_at, updated_at FROM staging.etl_watermark"), width="stretch", hide_index=True)
    with col_a:
        st.markdown("**Log Pemeriksaan & Audit ETL Terbaru**")
        audit_df = query_dw("""
            SELECT run_id, pipeline_name, source_name, target_table,
                   rows_extracted, rows_valid, rows_rejected, rows_loaded, status, notes, finished_at
            FROM staging.etl_audit_log
            ORDER BY finished_at DESC LIMIT 20
        """)
        st.dataframe(format_df_id(audit_df), width="stretch", hide_index=True)

    st.subheader("Bukti Riwayat Data SCD Type 2 (`dw.dim_produk`)")
    st.caption("Jika Anda menekan tombol 'Simulasi Transaksi Hari Baru + Ubah Harga OLTP' lalu 'Jalankan Incremental ETL Harian', histori harga lama & baru untuk SKU-0001 dan SKU-0051 tercatat terpisah di sini.")
    scd_df = query_dw("""
        SELECT sk_produk, kode_produk, nama_produk, harga_beli_standar, harga_jual_standar,
               tanggal_mulai_berlaku, tanggal_akhir_berlaku, is_current
        FROM dw.dim_produk
        WHERE kode_produk IN ('SKU-0001', 'SKU-0051')
        ORDER BY kode_produk, sk_produk
    """)
    st.dataframe(format_df_id(scd_df), width="stretch", hide_index=True)


# ==============================================================================
# TAB 3: DASHBOARD KPI 6 DIVISI
# ==============================================================================
with tab3:
    st.subheader("Dashboard Performa & Target KPI Seluruh Divisi")

    kota_opts = ["Semua Kota", "Jakarta", "Bandung", "Surabaya"]
    tahun_opts = ["Semua Periode (2024-2026)", "2025", "2026"]
    cf1, cf2 = st.columns(2)
    sel_kota = cf1.selectbox("Filter Kota", kota_opts)
    sel_tahun = cf2.selectbox("Filter Tahun", tahun_opts)

    where_clauses = ["1=1"]
    if sel_kota != "Semua Kota":
        where_clauses.append(f"c.kota = '{sel_kota}'")
    if sel_tahun != "Semua Periode (2024-2026)":
        where_clauses.append(f"w.tahun = {int(sel_tahun)}")
    where_sql = " AND ".join(where_clauses)

    # --- 1. OPERASIONAL TOKO ---
    st.markdown("### 1. Divisi Operasional Toko *(Owner: Store Manager)*")
    ops_df = query_dw(f"""
        SELECT c.kode_cabang, c.nama_cabang, c.kota,
               COUNT(DISTINCT f.no_transaksi) AS total_trx,
               COUNT(DISTINCT w.tanggal) AS hari_aktif,
               ROUND(SUM(f.subtotal_penjualan) / NULLIF(COUNT(DISTINCT w.tanggal), 0), 0) AS omzet_harian,
               ROUND(SUM(f.subtotal_penjualan), 0) AS total_omzet
        FROM dw.fact_penjualan f
        JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
        JOIN dw.dim_waktu w ON f.sk_waktu = w.sk_waktu
        WHERE {where_sql}
        GROUP BY c.kode_cabang, c.nama_cabang, c.kota
        ORDER BY omzet_harian DESC
    """)
    sku_ratio = query_dw(f"""
        SELECT ROUND(
            100.0 * COUNT(DISTINCT p.kode_produk) /
            NULLIF((SELECT COUNT(DISTINCT kode_produk) FROM dw.dim_produk), 0), 1
        ) AS rasio_sku_aktif
        FROM dw.fact_penjualan f
        JOIN dw.dim_produk p ON f.sk_produk = p.sk_produk
        JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
        JOIN dw.dim_waktu w ON f.sk_waktu = w.sk_waktu
        WHERE {where_sql}
    """).iloc[0]["rasio_sku_aktif"]

    avg_daily_branch = float(ops_df["omzet_harian"].mean()) if not ops_df.empty else 0.0
    m1, m2, m3 = st.columns(3)
    m1.metric("Rata-rata Omzet Harian / Cabang", fmt_id(avg_daily_branch, prefix="Rp "), delta="Target: ≥ Rp 750.000")
    m2.metric("Rasio SKU Aktif Terjual", fmt_id(sku_ratio, decimals=1, suffix="%"), delta="Target: ≥ 85,0%")
    m3.metric("Total Transaksi Teranalisis", fmt_id(ops_df["total_trx"].sum()) if not ops_df.empty else "0")

    if not ops_df.empty:
        ops_df["label_omzet"] = ops_df["omzet_harian"].apply(lambda v: fmt_id_short(v, is_currency=True))
        fig_ops = px.bar(
            ops_df, x="nama_cabang", y="omzet_harian", color="kota", text="label_omzet",
            title="Rata-rata Omzet Harian per Cabang (Garis Merah = Target Rp 750 rb/hari)",
            labels={"nama_cabang": "Nama Cabang", "omzet_harian": "Omzet Harian", "kota": "Kota"},
        )
        fig_ops.add_hline(y=750000, line_dash="dash", line_color="red")
        apply_id_plotly(fig_ops, max_val=max(float(ops_df["omzet_harian"].max()), 800000), is_currency=True, y_title="Omzet Harian (Rp)")
        fig_ops.update_traces(textposition="inside", insidetextanchor="middle")
        st.plotly_chart(fig_ops, width="stretch")

    st.divider()

    # --- 2. LOGISTIK & GUDANG ---
    st.markdown("### 2. Divisi Logistik & Gudang *(Owner: Kepala Gudang Pusat)*")
    inv_df = query_dw(f"""
        SELECT c.nama_cabang, c.kota,
               ROUND(100.0 * AVG(CASE WHEN fi.is_stockout THEN 1.0 ELSE 0.0 END), 2) AS stockout_rate_pct,
               ROUND(100.0 * (1.0 - AVG(CASE WHEN fi.selisih_opname <> 0 THEN 1.0 ELSE 0.0 END)), 2) AS akurasi_opname_pct,
               SUM(fi.stok_masuk) AS total_masuk,
               SUM(fi.stok_keluar) AS total_keluar
        FROM dw.fact_inventaris fi
        JOIN dw.dim_cabang c ON fi.sk_cabang = c.sk_cabang
        JOIN dw.dim_waktu w ON fi.sk_waktu = w.sk_waktu
        WHERE {where_sql}
        GROUP BY c.nama_cabang, c.kota
        ORDER BY stockout_rate_pct DESC
    """)
    g1, g2 = st.columns(2)
    g1.metric("Rata-rata Stockout Rate", fmt_id(inv_df["stockout_rate_pct"].mean(), 2, suffix="%") if not inv_df.empty else "0%", delta="Target: < 3,00%", delta_color="inverse")
    g2.metric("Akurasi Stok Opname", fmt_id(inv_df["akurasi_opname_pct"].mean(), 2, suffix="%") if not inv_df.empty else "0%", delta="Target: ≥ 98,00%")

    if not inv_df.empty:
        inv_df["label_so"] = inv_df["stockout_rate_pct"].apply(lambda v: fmt_id(v, 2, suffix="%"))
        fig_inv = px.bar(
            inv_df, x="nama_cabang", y="stockout_rate_pct", color="kota", text="label_so",
            title="Stockout Rate per Cabang (%) — Garis Merah Target < 3%",
            labels={"nama_cabang": "Nama Cabang", "stockout_rate_pct": "Stockout Rate (%)", "kota": "Kota"},
        )
        fig_inv.add_hline(y=3.0, line_dash="dash", line_color="red")
        apply_id_plotly(fig_inv, max_val=max(float(inv_df["stockout_rate_pct"].max()), 3.5), is_pct=True, y_title="Stockout Rate (%)")
        st.plotly_chart(fig_inv, width="stretch")

    st.divider()

    # --- 3. FINANCE ---
    st.markdown("### 3. Divisi Finance *(Owner: Manager Finance)*")
    fin_df = query_dw(f"""
        SELECT w.tahun, w.bulan,
               TO_CHAR(TO_DATE(w.tahun || '-' || w.bulan || '-01', 'YYYY-MM-DD'), 'YYYY-MM') AS periode,
               c.kota,
               ROUND(100.0 * SUM(f.margin_rupiah) / NULLIF(SUM(f.subtotal_penjualan), 0), 2) AS gross_margin_pct,
               ROUND(AVG(inf.inflasi_tahunan_pct), 2) AS inflasi_yoy_pct,
               ROUND(AVG(inf.inflasi_makanan_pct), 2) AS inflasi_makanan_mom_pct
        FROM dw.fact_penjualan f
        JOIN dw.dim_waktu w ON f.sk_waktu = w.sk_waktu
        JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
        JOIN dw.dim_inflasi inf ON f.sk_inflasi = inf.sk_inflasi
        WHERE {where_sql}
        GROUP BY w.tahun, w.bulan, c.kota
        ORDER BY w.tahun, w.bulan, c.kota
    """)
    gm_avg = fin_df["gross_margin_pct"].mean() if not fin_df.empty else 0.0
    inf_avg = fin_df["inflasi_yoy_pct"].mean() if not fin_df.empty else 0.0
    f1, f2 = st.columns(2)
    f1.metric("Rata-rata Gross Margin", fmt_id(gm_avg, 2, suffix="%"), delta="Target: ≥ 22,00%")
    f2.metric("Rata-rata Inflasi Tahunan BPS (Y-on-Y)", fmt_id(inf_avg, 2, suffix="%"), delta="Sumber: BPS WebAPI (var 2249)")

    if not fin_df.empty:
        col_f1, col_f2 = st.columns(2)
        with col_f1:
            fig_fin1 = px.line(
                fin_df, x="periode", y="gross_margin_pct", color="kota",
                title="Tren Gross Margin Bulanan per Kota (%)",
                labels={"periode": "Periode", "gross_margin_pct": "Gross Margin (%)", "kota": "Kota"},
            )
            fig_fin1.add_hline(y=22.0, line_dash="dash", line_color="red")
            apply_id_plotly(fig_fin1, min_val=max(0.0, float(fin_df["gross_margin_pct"].min()) - 2), max_val=float(fin_df["gross_margin_pct"].max()) + 2, is_pct=True, y_title="Gross Margin (%)")
            st.plotly_chart(fig_fin1, width="stretch")
        with col_f2:
            fig_fin2 = px.line(
                fin_df, x="periode", y="inflasi_yoy_pct", color="kota",
                title="Tren Inflasi Tahunan Resmi BPS (Y-on-Y) per Kota (%)",
                labels={"periode": "Periode", "inflasi_yoy_pct": "Inflasi Y-on-Y (%)", "kota": "Kota"},
            )
            apply_id_plotly(fig_fin2, min_val=0.0, max_val=max(float(fin_df["inflasi_yoy_pct"].max()), 3.5), is_pct=True, y_title="Inflasi Y-on-Y (%)")
            st.plotly_chart(fig_fin2, width="stretch")

    st.divider()

    # --- 4. MARKETING & PROMOSI ---
    st.markdown("### 4. Divisi Marketing & Promosi *(Owner: Manager Marketing)*")
    promo_df = query_dw(f"""
        WITH daily_branch AS (
            SELECT w.tanggal, c.kode_cabang,
                   SUM(f.subtotal_penjualan) AS omzet_harian,
                   BOOL_OR(pr.kode_promosi <> 'NON-PROMO') AS ada_promo
            FROM dw.fact_penjualan f
            JOIN dw.dim_promosi pr ON f.sk_promosi = pr.sk_promosi
            JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
            JOIN dw.dim_waktu w ON f.sk_waktu = w.sk_waktu
            WHERE {where_sql}
            GROUP BY w.tanggal, c.kode_cabang
        )
        SELECT CASE WHEN ada_promo THEN 'Saat Promo' ELSE 'Non-Promo' END AS status_promo,
               COUNT(*) AS jumlah_hari_cabang,
               ROUND(AVG(omzet_harian), 0) AS omzet_per_hari_aktif
        FROM daily_branch
        GROUP BY 1
    """)
    cuaca_kat_df = query_dw(f"""
        SELECT cu.kondisi_cuaca, p.kategori,
               ROUND(SUM(f.qty) * 1.0 / NULLIF(COUNT(DISTINCT w.tanggal), 0), 1) AS qty_per_hari
        FROM dw.fact_penjualan f
        JOIN dw.dim_cuaca cu ON f.sk_cuaca = cu.sk_cuaca
        JOIN dw.dim_produk p ON f.sk_produk = p.sk_produk
        JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
        JOIN dw.dim_waktu w ON f.sk_waktu = w.sk_waktu
        WHERE {where_sql} AND p.kategori IN ('Minuman Dingin', 'Kopi & Siap Saji', 'Makanan Ringan')
        GROUP BY cu.kondisi_cuaca, p.kategori
        ORDER BY cu.kondisi_cuaca, p.kategori
    """)
    if len(promo_df) == 2:
        v_non = float(promo_df.loc[promo_df["status_promo"] == "Non-Promo", "omzet_per_hari_aktif"].iloc[0])
        v_prm = float(promo_df.loc[promo_df["status_promo"] == "Saat Promo", "omzet_per_hari_aktif"].iloc[0])
        lift_pct = ((v_prm - v_non) / v_non * 100) if v_non > 0 else 0
    else:
        lift_pct = 0.0
    st.metric("Sales Lift Omzet Harian Saat Promo vs Non-Promo", f"{'+' if lift_pct >= 0 else ''}{fmt_id(lift_pct, 1, suffix='%')}", delta="Target: ≥ +15,0%")

    if not cuaca_kat_df.empty:
        cuaca_kat_df["label_qty"] = cuaca_kat_df["qty_per_hari"].apply(lambda v: fmt_id(v, 1))
        fig_cuaca = px.bar(
            cuaca_kat_df, x="kondisi_cuaca", y="qty_per_hari", color="kategori", barmode="group", text="label_qty",
            title="Pengaruh Kondisi Cuaca (BMKG/Iklim) terhadap Rata-rata Qty Terjual Harian per Kategori",
            labels={"kondisi_cuaca": "Kondisi Cuaca", "qty_per_hari": "Rata-rata Qty / Hari", "kategori": "Kategori"},
        )
        apply_id_plotly(fig_cuaca, max_val=float(cuaca_kat_df["qty_per_hari"].max()), y_title="Rata-rata Qty Terjual / Hari (Unit)")
        st.plotly_chart(fig_cuaca, width="stretch")

    st.divider()

    # --- 5. PROCUREMENT ---
    st.markdown("### 5. Divisi Procurement *(Owner: Manager Procurement)*")
    proc_df = query_dw(f"""
        SELECT s.kode_supplier, s.nama_supplier, s.kategori_pasokan,
               ROUND(AVG(fi.on_time_delivery_pct), 2) AS on_time_pct,
               SUM(fi.stok_masuk) AS total_unit_dipasok
        FROM dw.fact_inventaris fi
        JOIN dw.dim_produk p ON fi.sk_produk = p.sk_produk
        JOIN dw.dim_supplier s ON p.sk_supplier = s.sk_supplier
        JOIN dw.dim_cabang c ON fi.sk_cabang = c.sk_cabang
        JOIN dw.dim_waktu w ON fi.sk_waktu = w.sk_waktu
        WHERE {where_sql} AND fi.stok_masuk > 0
        GROUP BY s.kode_supplier, s.nama_supplier, s.kategori_pasokan
        ORDER BY on_time_pct ASC
    """)
    avg_ot = proc_df["on_time_pct"].mean() if not proc_df.empty else 0.0
    st.metric("Rata-rata Ketepatan Pasokan Supplier (On-Time)", fmt_id(avg_ot, 2, suffix="%"), delta="Target: ≥ 95,00%")
    if not proc_df.empty:
        proc_df["label_ot"] = proc_df["on_time_pct"].apply(lambda v: fmt_id(v, 1, suffix="%"))
        fig_proc = px.bar(
            proc_df, x="kode_supplier", y="on_time_pct", color="kategori_pasokan", text="label_ot",
            title="Ketepatan Pengiriman per Supplier (%) — Garis Merah Target 95%",
            labels={"kode_supplier": "Kode Supplier", "on_time_pct": "On-Time (%)", "kategori_pasokan": "Kategori Pasokan"},
        )
        fig_proc.add_hline(y=95.0, line_dash="dash", line_color="red")
        apply_id_plotly(fig_proc, min_val=0.0, max_val=105.0, is_pct=True, y_title="Ketepatan Kirim (%)")
        st.plotly_chart(fig_proc, width="stretch")

    st.divider()

    # --- 6. EKSEKUTIF ---
    st.markdown("### 6. Manajemen Puncak / Eksekutif *(Owner: Direktur Operasional)*")
    exec_df = query_dw(f"""
        SELECT TO_CHAR(TO_DATE(w.tahun || '-' || w.bulan || '-01', 'YYYY-MM-DD'), 'YYYY-MM') AS periode,
               COUNT(DISTINCT w.tanggal) AS hari_aktif,
               SUM(f.subtotal_penjualan) AS net_revenue,
               SUM(f.margin_rupiah) AS total_margin,
               ROUND(SUM(f.subtotal_penjualan) / NULLIF(COUNT(DISTINCT w.tanggal), 0), 0) AS avg_harian
        FROM dw.fact_penjualan f
        JOIN dw.dim_waktu w ON f.sk_waktu = w.sk_waktu
        JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
        WHERE {where_sql}
        GROUP BY w.tahun, w.bulan
        ORDER BY w.tahun, w.bulan
    """)
    if len(exec_df) >= 2:
        last_rev = float(exec_df.iloc[-1]["avg_harian"])
        prev_rev = float(exec_df.iloc[-2]["avg_harian"])
        mom_growth = ((last_rev - prev_rev) / prev_rev * 100) if prev_rev > 0 else 0.0
    else:
        mom_growth = 0.0
    e1, e2 = st.columns(2)
    e1.metric("Total Omzet Bersih", fmt_id(exec_df["net_revenue"].sum(), prefix="Rp ") if not exec_df.empty else "Rp 0")
    e2.metric("Pertumbuhan Rata-rata Harian (MoM)", f"{'+' if mom_growth >= 0 else ''}{fmt_id(mom_growth, 2, suffix='%')}", delta="Target: ≥ +5,00% / bulan")

    if not exec_df.empty:
        exec_melt = exec_df.melt(id_vars="periode", value_vars=["net_revenue", "total_margin"], var_name="Metrik", value_name="Nilai")
        exec_melt["Metrik"] = exec_melt["Metrik"].replace({"net_revenue": "Omzet Bersih", "total_margin": "Total Margin"})
        fig_exec = px.area(
            exec_melt, x="periode", y="Nilai", color="Metrik",
            title="Tren Omzet Bersih & Total Margin Bulanan Seluruh Jaringan Duval Mart",
            labels={"periode": "Periode", "Nilai": "Nilai (Rp)"},
        )
        apply_id_plotly(fig_exec, max_val=float(exec_df["net_revenue"].max()), is_currency=True, y_title="Nilai Rupiah (Rp)")
        st.plotly_chart(fig_exec, width="stretch")


# ==============================================================================
# TAB 4: SQL EXPLORER (PRESET + QUERY BUILDER + MANUAL) & BATASAN DW
# ==============================================================================
with tab4:
    st.subheader("SQL Explorer - Menjawab Kebutuhan Bisnis Tanpa Kesulitan Sintaks")

    mode_sql = st.radio(
        "Pilih Mode Query:",
        ["Preset Pertanyaan Bisnis", "Interactive Query Builder", "SQL Editor Manual (Read-Only)"],
        horizontal=True,
    )

    PRESETS = {
        "1. [UTAMA - Marketing & Cuaca] Pengaruh kondisi cuaca terhadap penjualan Minuman Dingin & Kopi per kota": """
SELECT c.kota, cu.kondisi_cuaca, p.kategori,
       COUNT(DISTINCT f.no_transaksi) AS jumlah_transaksi,
       SUM(f.qty) AS total_unit_terjual,
       ROUND(SUM(f.subtotal_penjualan), 0) AS total_omzet_rp
FROM dw.fact_penjualan f
JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
JOIN dw.dim_cuaca cu ON f.sk_cuaca = cu.sk_cuaca
JOIN dw.dim_produk p ON f.sk_produk = p.sk_produk
WHERE p.kategori IN ('Minuman Dingin', 'Kopi & Siap Saji')
GROUP BY c.kota, cu.kondisi_cuaca, p.kategori
ORDER BY c.kota, p.kategori, total_unit_terjual DESC;
        """,
        "2. [Finance] Perbandingan Gross Margin kategori barang terhadap Inflasi Makanan BPS (2025-2026)": """
SELECT w.tahun, c.kota,
       ROUND(100.0 * SUM(f.margin_rupiah) / NULLIF(SUM(f.subtotal_penjualan), 0), 2) AS gross_margin_pct,
       ROUND(AVG(inf.inflasi_tahunan_pct), 2) AS rata2_inflasi_yoy_bps,
       ROUND(AVG(inf.inflasi_makanan_pct), 2) AS rata2_inflasi_makanan_mom_bps
FROM dw.fact_penjualan f
JOIN dw.dim_waktu w ON f.sk_waktu = w.sk_waktu
JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
JOIN dw.dim_inflasi inf ON f.sk_inflasi = inf.sk_inflasi
WHERE w.tahun >= 2025
GROUP BY w.tahun, c.kota
ORDER BY w.tahun, c.kota;
        """,
        "3. [Operasional] Top 10 Produk Terlaris & Evaluasi Kinerja Cabang": """
SELECT p.kode_produk, p.nama_produk, p.kategori,
       SUM(f.qty) AS total_qty,
       ROUND(SUM(f.subtotal_penjualan), 0) AS total_omzet,
       ROUND(SUM(f.margin_rupiah), 0) AS total_margin
FROM dw.fact_penjualan f
JOIN dw.dim_produk p ON f.sk_produk = p.sk_produk
GROUP BY p.kode_produk, p.nama_produk, p.kategori
ORDER BY total_omzet DESC
LIMIT 10;
        """,
        "4. [Gudang] Cabang & Kategori dengan Tingkat Stockout Tertinggi": """
SELECT c.nama_cabang, p.kategori,
       COUNT(*) AS total_snapshot_hari_sku,
       SUM(CASE WHEN fi.is_stockout THEN 1 ELSE 0 END) AS kejadian_stockout,
       ROUND(100.0 * AVG(CASE WHEN fi.is_stockout THEN 1.0 ELSE 0.0 END), 2) AS stockout_rate_pct
FROM dw.fact_inventaris fi
JOIN dw.dim_cabang c ON fi.sk_cabang = c.sk_cabang
JOIN dw.dim_produk p ON fi.sk_produk = p.sk_produk
GROUP BY c.nama_cabang, p.kategori
ORDER BY stockout_rate_pct DESC
LIMIT 12;
        """,
        "5. [Procurement] Evaluasi Supplier di Bawah Target On-Time (< 95%)": """
SELECT s.kode_supplier, s.nama_supplier, s.kategori_pasokan, s.lead_time_hari,
       ROUND(AVG(fi.on_time_delivery_pct), 2) AS avg_on_time_pct,
       SUM(fi.stok_masuk) AS total_unit_masuk
FROM dw.fact_inventaris fi
JOIN dw.dim_produk p ON fi.sk_produk = p.sk_produk
JOIN dw.dim_supplier s ON p.sk_supplier = s.sk_supplier
WHERE fi.stok_masuk > 0
GROUP BY s.kode_supplier, s.nama_supplier, s.kategori_pasokan, s.lead_time_hari
HAVING AVG(fi.on_time_delivery_pct) < 95.0
ORDER BY avg_on_time_pct ASC;
        """,
        "6. [Eksekutif] Peringkat Performa 6 Cabang (Omzet, Margin, & Transaksi)": """
SELECT c.kode_cabang, c.nama_cabang, c.kota, c.nama_manager,
       COUNT(DISTINCT f.no_transaksi) AS total_transaksi,
       ROUND(SUM(f.subtotal_penjualan), 0) AS total_omzet_rp,
       ROUND(SUM(f.margin_rupiah), 0) AS total_margin_rp,
       ROUND(100.0 * SUM(f.margin_rupiah) / NULLIF(SUM(f.subtotal_penjualan), 0), 2) AS margin_pct
FROM dw.fact_penjualan f
JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
GROUP BY c.kode_cabang, c.nama_cabang, c.kota, c.nama_manager
ORDER BY total_omzet_rp DESC;
        """,
    }

    if mode_sql == "Preset Pertanyaan Bisnis":
        chosen_p = st.selectbox("Pilih Pertanyaan Bisnis:", list(PRESETS.keys()))
        sql_to_run = PRESETS[chosen_p].strip()
        st.code(sql_to_run, language="sql")
        if st.button("Jalankan Query", type="primary"):
            res_df = query_dw(sql_to_run)
            st.success(f"Berhasil menampilkan {fmt_id(len(res_df))} baris hasil.")
            st.dataframe(format_df_id(res_df), width="stretch", hide_index=True)

    elif mode_sql == "Interactive Query Builder":
        b1, b2, b3 = st.columns(3)
        dim_map = {
            "Cabang": "c.nama_cabang",
            "Kota": "c.kota",
            "Kategori Produk": "p.kategori",
            "Kondisi Cuaca": "cu.kondisi_cuaca",
            "Status Promo": "pr.nama_promosi",
            "Tahun-Bulan": "TO_CHAR(w.tanggal, 'YYYY-MM')",
            "Hari Libur / Akhir Pekan": "w.is_weekend",
            "Shift Kasir": "k.shift_utama",
        }
        sel_dim1 = b1.selectbox("Kelompokkan Berdasarkan (Utama):", list(dim_map.keys()), index=2)
        sel_dim2 = b2.selectbox("Kelompokkan Tambahan (Opsional):", ["(Tidak ada)"] + list(dim_map.keys()), index=4)
        sel_f_kota = b3.multiselect("Filter Kota (Opsional):", ["Jakarta", "Bandung", "Surabaya"])

        b4, b5, b6 = st.columns(3)
        sel_f_kat = b4.multiselect("Filter Kategori:", ["Minuman Dingin", "Kopi & Siap Saji", "Makanan Ringan", "Sembako & Dapur", "Kebersihan Rumah", "Personal Care"])
        sel_f_cuaca = b5.multiselect("Filter Cuaca:", ["Cerah Panas", "Cerah Berawan", "Sejuk Berawan", "Hujan Ringan", "Hujan Lebat"])
        limit_n = b6.slider("Batas Baris:", 5, 100, 20)

        group_cols = [f"{dim_map[sel_dim1]} AS {sel_dim1.lower().replace(' ', '_').replace('-', '_').replace('/', '')}"]
        group_by_exprs = [dim_map[sel_dim1]]
        if sel_dim2 != "(Tidak ada)" and sel_dim2 != sel_dim1:
            group_cols.append(f"{dim_map[sel_dim2]} AS {sel_dim2.lower().replace(' ', '_').replace('-', '_').replace('/', '')}")
            group_by_exprs.append(dim_map[sel_dim2])

        filters = ["1=1"]
        if sel_f_kota:
            in_k = ", ".join(f"'{x}'" for x in sel_f_kota)
            filters.append(f"c.kota IN ({in_k})")
        if sel_f_kat:
            in_kat = ", ".join(f"'{x}'" for x in sel_f_kat)
            filters.append(f"p.kategori IN ({in_kat})")
        if sel_f_cuaca:
            in_cu = ", ".join(f"'{x}'" for x in sel_f_cuaca)
            filters.append(f"cu.kondisi_cuaca IN ({in_cu})")

        built_sql = f"""
SELECT {', '.join(group_cols)},
       COUNT(DISTINCT f.no_transaksi) AS jumlah_transaksi,
       SUM(f.qty) AS total_qty,
       ROUND(SUM(f.subtotal_penjualan), 0) AS total_omzet_rp,
       ROUND(SUM(f.margin_rupiah), 0) AS total_margin_rp
FROM dw.fact_penjualan f
JOIN dw.dim_cabang c ON f.sk_cabang = c.sk_cabang
JOIN dw.dim_produk p ON f.sk_produk = p.sk_produk
JOIN dw.dim_cuaca cu ON f.sk_cuaca = cu.sk_cuaca
JOIN dw.dim_promosi pr ON f.sk_promosi = pr.sk_promosi
JOIN dw.dim_waktu w ON f.sk_waktu = w.sk_waktu
JOIN dw.dim_kasir k ON f.sk_kasir = k.sk_kasir
WHERE {' AND '.join(filters)}
GROUP BY {', '.join(group_by_exprs)}
ORDER BY total_omzet_rp DESC
LIMIT {limit_n};
        """.strip()
        st.code(built_sql, language="sql")
        if st.button("Generate & Jalankan Query", type="primary"):
            res_df = query_dw(built_sql)
            st.dataframe(format_df_id(res_df), width="stretch", hide_index=True)
            if not res_df.empty:
                x_col = res_df.columns[0]
                color_col = res_df.columns[1] if sel_dim2 != "(Tidak ada)" and sel_dim2 != sel_dim1 else None
                fig_b = px.bar(
                    res_df, x=x_col, y="total_omzet_rp", color=color_col, barmode="group",
                    title="Visualisasi Otomatis Hasil Query",
                    labels={"total_omzet_rp": "Total Omzet (Rp)"},
                )
                apply_id_plotly(fig_b, max_val=float(res_df["total_omzet_rp"].max()), is_currency=True, y_title="Total Omzet (Rp)")
                st.plotly_chart(fig_b, width="stretch")

    else:
        manual_sql = st.text_area(
            "Tulis Query SELECT ke schema dw / staging:",
            value="SELECT kota, kondisi_cuaca, COUNT(*) AS jumlah_hari, ROUND(AVG(suhu_rata2_c), 2) AS suhu_avg FROM dw.dim_cuaca GROUP BY kota, kondisi_cuaca ORDER BY kota;",
            height=140,
        )
        if st.button("Eksekusi SQL Manual"):
            clean_sql = manual_sql.strip().lower()
            if not (clean_sql.startswith("select") or clean_sql.startswith("with")):
                st.error("Demi keamanan demo, hanya query SELECT / WITH (read-only) yang diizinkan.")
            else:
                try:
                    res_df = query_dw(manual_sql)
                    st.dataframe(format_df_id(res_df), width="stretch", hide_index=True)
                except Exception as e:
                    st.error(f"Error SQL: {e}")

    st.divider()
    st.subheader("Batas yang Belum Bisa Dijawab oleh Data Warehouse Ini (Scope Boundary)")
    st.warning("""
    1. **Analisis Loyalitas Pelanggan Anonim (RFM Lengkap):** Mayoritas pembeli ritel minimarket merupakan *walk-in customer* tanpa kartu member (`id_pelanggan IS NULL`), sehingga segmentasi pelanggan hanya mencakup ±35% transaksi member.
    2. **Pola Belanja Intraday (Per Jam):** Karena *grain* waktu pada `dim_waktu` dan integrasi cuaca `dim_cuaca` diselaraskan ke level **harian**, DW ini belum menjawab lonjakan penjualan per jam (misal jam makan siang vs malam).
    3. **Keterbatasan Histori Cuaca API Terbuka BMKG:** API terbuka BMKG hanya menyediakan prakiraan cuaca **3 hari ke depan** per 3 jam, sehingga data cuaca historis Des 2024–Nov 2026 merupakan simulasi berbasis profil iklim kota, sementara API BMKG digunakan secara *live* untuk pembaruan harian berjalan.
    """)