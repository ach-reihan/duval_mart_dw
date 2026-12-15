import os
import io
import random
from datetime import date, datetime, timedelta
import numpy as np
import pandas as pd
import psycopg2
from faker import Faker
from dotenv import load_dotenv

load_dotenv()
fake = Faker("id_ID")
np.random.seed(42)
random.seed(42)

PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASSWORD = os.getenv("PG_PASSWORD", "postgres")
DB_OLTP = os.getenv("PG_DB_OLTP", "duval_oltp")

os.makedirs("data_files", exist_ok=True)


def get_oltp_conn():
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASSWORD, dbname=DB_OLTP
    )


def copy_df(conn, df: pd.DataFrame, table_name: str, columns: list[str]):
    buf = io.StringIO()
    df[columns].to_csv(buf, index=False, header=False, na_rep="")
    buf.seek(0)
    cur = conn.cursor()
    col_str = ", ".join(columns)
    cur.copy_expert(
        f"COPY {table_name} ({col_str}) FROM STDIN WITH (FORMAT CSV, NULL '')", buf
    )
    cur.close()


def generate_master_data():
    # 1. Cabang (6 cabang di 3 kota dengan kode adm4 BMKG asli)
    cabang_df = pd.DataFrame([
        ("DM-JKT-01", "Duval Mart Menteng", "Jakarta", "DKI Jakarta", "31.71.06.1001", "Jl. HOS Cokroaminoto No. 45, Menteng", 180, "2022-03-15", "Raka Pratama"),
        ("DM-JKT-02", "Duval Mart Jati Padang", "Jakarta", "DKI Jakarta", "31.74.04.1002", "Jl. Taman Margasatwa No. 12, Pasar Minggu", 160, "2023-01-10", "Nadia Kusuma"),
        ("DM-BDG-01", "Duval Mart Dago", "Bandung", "Jawa Barat", "32.73.02.1004", "Jl. Ir. H. Juanda No. 118, Coblong", 175, "2022-07-01", "Dimas Wijaya"),
        ("DM-BDG-02", "Duval Mart Gumuruh", "Bandung", "Jawa Barat", "32.73.12.1001", "Jl. Gatot Subroto No. 204, Batununggal", 140, "2023-08-20", "Sinta Dewi"),
        ("DM-SBY-01", "Duval Mart Gubeng", "Surabaya", "Jawa Timur", "35.78.08.1001", "Jl. Raya Gubeng No. 78, Gubeng", 190, "2022-05-12", "Bagus Santoso"),
        ("DM-SBY-02", "Duval Mart Tegalsari", "Surabaya", "Jawa Timur", "35.78.05.1001", "Jl. Basuki Rahmat No. 92, Tegalsari", 165, "2023-04-03", "Citra Lestari"),
    ], columns=["kode_cabang", "nama_cabang", "kota", "provinsi", "kode_adm4", "alamat", "luas_toko_m2", "tanggal_buka", "nama_manager"])

    # 2. Gudang
    gudang_df = pd.DataFrame([
        ("GDG-PST-01", "Gudang Pusat Distribusi Cikarang", "Jakarta", "Gudang Pusat"),
        ("GDG-JKT-01", "Hub Logistik Jakarta", "Jakarta", "Hub Regional"),
        ("GDG-BDG-01", "Hub Logistik Bandung", "Bandung", "Hub Regional"),
        ("GDG-SBY-01", "Hub Logistik Surabaya", "Surabaya", "Hub Regional"),
    ], columns=["kode_gudang", "nama_gudang", "kota", "tipe_gudang"])

    # 3. Supplier (18 supplier + 2 baris kotor untuk uji cleansing/validasi)
    kategori_list = ["Minuman Dingin", "Kopi & Siap Saji", "Makanan Ringan", "Sembako & Dapur", "Kebersihan Rumah", "Personal Care"]
    sup_rows = []
    for i in range(1, 19):
        sup_rows.append({
            "kode_supplier": f"SUP-{i:03d}",
            "nama_supplier": f"PT {fake.company().replace(',', '')} Nusantara",
            "kota_asal": random.choice(["Jakarta", "Bandung", "Surabaya", "Bekasi", "Tangerang", "Sidoarjo"]),
            "kategori_pasokan": kategori_list[(i - 1) % len(kategori_list)],
            "lead_time_hari": random.choice([1, 2, 2, 3, 4]),
            "kontak": fake.phone_number(),
        })
    supplier_clean_df = pd.DataFrame(sup_rows)

    # Tambah data kotor ke Excel untuk tes validasi ETL
    supplier_excel_df = pd.concat([
        supplier_clean_df,
        pd.DataFrame([
            {"kode_supplier": "  SUP-001  ", "nama_supplier": "PT DUPLIKAT TEST", "kota_asal": "Jakarta", "kategori_pasokan": "Minuman Dingin", "lead_time_hari": 2, "kontak": "081111"},
            {"kode_supplier": None, "nama_supplier": "Supplier Tanpa Kode", "kota_asal": "Bandung", "kategori_pasokan": "Sembako & Dapur", "lead_time_hari": None, "kontak": None},
        ])
    ], ignore_index=True)
    supplier_excel_df.to_excel("data_files/daftar_supplier.xlsx", index=False)

    # 4. Produk (300 SKU: 50 per kategori)
    sub_map = {
        "Minuman Dingin": [("Air Mineral", 3000, 4500), ("Teh Botol", 4200, 6000), ("Isotonik", 5500, 7800), ("Jus Kemasan", 6500, 9200), ("Soda Kaleng", 5800, 8500)],
        "Kopi & Siap Saji": [("Kopi Kaleng", 6000, 8800), ("Kopi Panas Cup", 7000, 12000), ("Mie Instan Cup", 4200, 6500), ("Onigiri", 9500, 14500), ("Roti Sandwich", 8500, 13000)],
        "Makanan Ringan": [("Keripik Kentang", 8000, 11500), ("Biskuit", 6500, 9500), ("Cokelat Batang", 9000, 13000), ("Kacang Panggang", 7200, 10200), ("Wafer", 5000, 7500)],
        "Sembako & Dapur": [("Beras 1kg", 13500, 16500), ("Minyak Goreng 1L", 15500, 18800), ("Gula Pasir 1kg", 14500, 17500), ("Kecap Manis", 11000, 14200), ("Telur Pack", 22000, 27500)],
        "Kebersihan Rumah": [("Detergen Cair", 14000, 18500), ("Sabun Cuci Piring", 9500, 13000), ("Pembersih Lantai", 11500, 15500), ("Tisu Wajah", 10500, 14500), ("Pengharum Ruangan", 16000, 21500)],
        "Personal Care": [("Sabun Mandi", 16500, 22000), ("Shampoo", 18000, 24500), ("Pasta Gigi", 11000, 15000), ("Deodoran", 15500, 21000), ("Sunscreen Travel", 26000, 35000)],
    }
    satuan_map = {
        "Minuman Dingin": "Botol", "Kopi & Siap Saji": "Pcs", "Makanan Ringan": "Pack",
        "Sembako & Dapur": "Pack", "Kebersihan Rumah": "Pouch", "Personal Care": "Pcs"
    }
    prod_rows = []
    sku_idx = 1
    for kat, subs in sub_map.items():
        sup_candidates = supplier_clean_df[supplier_clean_df["kategori_pasokan"] == kat]["kode_supplier"].tolist()
        for i in range(50):
            sub_name, base_beli, base_jual = subs[i % len(subs)]
            var_factor = 1 + ((i // len(subs)) * 0.06)
            beli = round(base_beli * var_factor / 100) * 100
            jual = round(base_jual * var_factor / 100) * 100
            prod_rows.append({
                "kode_produk": f"SKU-{sku_idx:04d}",
                "nama_produk": f"Duval {sub_name} Varian {i+1}",
                "kategori": kat,
                "sub_kategori": sub_name,
                "satuan": satuan_map[kat],
                "kode_supplier": sup_candidates[i % len(sup_candidates)],
                "harga_beli": beli,
                "harga_jual": jual,
            })
            sku_idx += 1
    produk_df = pd.DataFrame(prod_rows)

    # 5. Kasir (18 kasir: 3 per cabang)
    kasir_rows = []
    k_idx = 1
    for c in cabang_df["kode_cabang"]:
        for shift in ["Pagi", "Siang", "Malam"]:
            kasir_rows.append({
                "kode_kasir": f"KSR-{k_idx:03d}",
                "nama_kasir": fake.first_name() + " " + fake.last_name(),
                "kode_cabang": c,
                "shift_utama": shift,
                "tanggal_mulai_kerja": fake.date_between(start_date=date(2022, 1, 1), end_date=date(2024, 11, 1)),
            })
            k_idx += 1
    kasir_df = pd.DataFrame(kasir_rows)

    # 6. Pelanggan (600 member)
    pel_rows = []
    for i in range(1, 601):
        pel_rows.append({
            "id_pelanggan": f"MBR-{i:05d}",
            "nama_pelanggan": fake.name(),
            "kota": random.choice(["Jakarta", "Bandung", "Surabaya"]),
            "tanggal_daftar": fake.date_between(start_date=date(2022, 6, 1), end_date=date(2026, 10, 1)),
        })
    pelanggan_df = pd.DataFrame(pel_rows)

    # 7. Promosi CSV (14 promo + 1 baris invalid untuk uji validasi)
    promo_rows = [
        ("NON-PROMO", "Harga Reguler", "Semua Kategori", 0.0, "2024-01-01", "2027-12-31", "Toko"),
        ("PRM-2412-NATAL", "Duval Year End Treats", "Makanan Ringan", 15.0, "2024-12-15", "2024-12-31", "Toko & Member"),
        ("PRM-2501-SEGAR", "Fresh January Cold Drinks", "Minuman Dingin", 12.0, "2025-01-10", "2025-01-25", "Toko"),
        ("PRM-2503-RAMADAN", "Paket Hemat Ramadan", "Sembako & Dapur", 10.0, "2025-03-01", "2025-03-30", "Toko & Member"),
        ("PRM-2505-KOPI", "Morning Coffee Rush", "Kopi & Siap Saji", 15.0, "2025-05-05", "2025-05-20", "Member App"),
        ("PRM-2507-LIBUR", "School Holiday Snack Fest", "Makanan Ringan", 15.0, "2025-07-01", "2025-07-15", "Toko"),
        ("PRM-2508-MERDEKA", "Promo Kemerdekaan 17%", "Minuman Dingin", 17.0, "2025-08-10", "2025-08-20", "Toko"),
        ("PRM-2510-CLEAN", "Clean Home October", "Kebersihan Rumah", 12.0, "2025-10-01", "2025-10-15", "Toko"),
        ("PRM-2512-NATAL", "December Fest Duval Mart", "Kopi & Siap Saji", 15.0, "2025-12-15", "2025-12-31", "Toko & Member"),
        ("PRM-2602-RAMADAN", "Ramadan Berkah Sembako", "Sembako & Dapur", 10.0, "2026-02-18", "2026-03-20", "Toko & Member"),
        ("PRM-2605-SUMMER", "Beat The Heat Drink Promo", "Minuman Dingin", 18.0, "2026-05-10", "2026-05-25", "Toko"),
        ("PRM-2608-MERDEKA", "Merdeka Ngopi Hemat", "Kopi & Siap Saji", 17.0, "2026-08-12", "2026-08-22", "Member App"),
        ("PRM-2610-CARE", "Self Care Fair", "Personal Care", 15.0, "2026-10-05", "2026-10-20", "Toko"),
        ("PRM-2612-DES", "December Chill & Sip", "Minuman Dingin", 15.0, "2026-12-01", "2026-12-15", "Toko & Member"),
        # Baris kotor sengaja untuk demo validasi
        ("PRM-INVALID", "Promo Diskon Minus", "Makanan Ringan", -10.0, "2026-11-01", "2026-11-10", "Toko"),
    ]
    promo_df = pd.DataFrame(promo_rows, columns=["kode_promosi", "nama_promosi", "kategori_target", "diskon_pct", "tanggal_mulai", "tanggal_selesai", "kanal_promo"])
    promo_df.to_csv("data_files/jadwal_promosi.csv", index=False)

    return cabang_df, gudang_df, supplier_clean_df, produk_df, kasir_df, pelanggan_df, promo_df[promo_df["diskon_pct"] >= 0]


def generate_weather_history(start_d: date, end_d: date, cabang_df: pd.DataFrame):
    # Profil iklim kota agar realistis
    city_profile = {
        "Jakarta": {"adm4": "31.71.06.1001", "base_temp": 30.2, "rain_prob_wet": 0.48, "rain_prob_dry": 0.16},
        "Bandung": {"adm4": "32.73.02.1004", "base_temp": 24.0, "rain_prob_wet": 0.55, "rain_prob_dry": 0.25},
        "Surabaya": {"adm4": "35.78.08.1001", "base_temp": 31.4, "rain_prob_wet": 0.42, "rain_prob_dry": 0.10},
    }
    rows = []
    daily_weather_lookup = {}
    d = start_d
    while d <= end_d:
        is_wet_season = d.month in [11, 12, 1, 2, 3, 4]
        for city, prof in city_profile.items():
            rain_prob = prof["rain_prob_wet"] if is_wet_season else prof["rain_prob_dry"]
            is_rain_day = random.random() < rain_prob
            day_temp_offset = random.uniform(-1.5, 2.2) - (1.8 if is_rain_day else 0.0)
            temps, rhs, rains = [], [], []
            for hour in [0, 3, 6, 9, 12, 15, 18, 21]:
                diurnal = -2.2 if hour in [0, 3, 6] else (2.5 if hour in [12, 15] else 0.0)
                t = round(prof["base_temp"] + day_temp_offset + diurnal + random.uniform(-0.6, 0.6), 1)
                rh = round(min(98, max(55, (84 if is_rain_day else 70) - diurnal * 2.5 + random.uniform(-4, 4))), 1)
                if is_rain_day and hour in [12, 15, 18, 21]:
                    rain_mm = round(random.uniform(2.0, 18.0), 1)
                    desc = "Hujan Lebat" if rain_mm > 10 else "Hujan Ringan"
                elif is_rain_day:
                    rain_mm = round(random.uniform(0.0, 1.5), 1)
                    desc = "Berawan"
                else:
                    rain_mm = 0.0
                    desc = "Cerah" if hour in [9, 12, 15] else "Cerah Berawan"
                rows.append({
                    "kota": city,
                    "kode_adm4": prof["adm4"],
                    "waktu_lokal": datetime(d.year, d.month, d.day, hour, 0, 0).strftime("%Y-%m-%d %H:%M:%S"),
                    "suhu_c": t,
                    "kelembapan_pct": rh,
                    "kondisi_cuaca": desc,
                    "curah_hujan_mm": rain_mm,
                    "sumber_data": "Simulasi Iklim Historis",
                })
                temps.append(t)
            avg_t = sum(temps) / len(temps)
            daily_weather_lookup[(city, d)] = ("Hujan" if is_rain_day else ("Panas" if avg_t >= 30.8 else "Normal"))
        d += timedelta(days=1)

    weather_df = pd.DataFrame(rows)
    weather_df.to_csv("data_files/histori_cuaca_2024_2026.csv", index=False)
    return daily_weather_lookup


def generate_transactions_and_inventory(start_d: date, end_d: date, cabang_df, produk_df, kasir_df, pelanggan_df, promo_df, weather_lookup):
    print("Men-generate transaksi POS & pergerakan stok gudang...")
    branch_mult = {
        "DM-JKT-01": 1.25, "DM-JKT-02": 1.05,
        "DM-BDG-01": 1.15, "DM-BDG-02": 0.72,  # DM-BDG-02 sengaja lebih rendah untuk bahan analisis eksekutif
        "DM-SBY-01": 1.20, "DM-SBY-02": 1.00,
    }
    city_gudang = {"Jakarta": "GDG-JKT-01", "Bandung": "GDG-BDG-01", "Surabaya": "GDG-SBY-01"}

    kasir_by_cabang = {
        c: kasir_df[kasir_df["kode_cabang"] == c]["kode_kasir"].tolist()
        for c in cabang_df["kode_cabang"]
    }
    prod_by_kat = {
        k: produk_df[produk_df["kategori"] == k][["kode_produk", "harga_jual", "kode_supplier"]].to_dict("records")
        for k in produk_df["kategori"].unique()
    }
    all_prods = produk_df[["kode_produk", "kategori", "harga_jual", "kode_supplier"]].to_dict("records")
    member_ids = pelanggan_df["id_pelanggan"].tolist()
    metode_list = ["QRIS", "Debit", "Tunai", "E-Wallet"]
    metode_prob = [0.42, 0.20, 0.23, 0.15]

    promo_records = promo_df[promo_df["kode_promosi"] != "NON-PROMO"].to_dict("records")
    for p in promo_records:
        p["d_start"] = date.fromisoformat(str(p["tanggal_mulai"]))
        p["d_end"] = date.fromisoformat(str(p["tanggal_selesai"]))

    trx_rows = []
    det_rows = []
    stok_masuk_rows = []
    stok_keluar_rows = []
    opname_rows = []

    trx_seq = 1
    d = start_d
    while d <= end_d:
        is_weekend = d.weekday() >= 5
        active_promos = [p for p in promo_records if p["d_start"] <= d <= p["d_end"]]

        for _, cab in cabang_df.iterrows():
            c_code = cab["kode_cabang"]
            city = cab["kota"]
            w_cond = weather_lookup.get((city, d), "Normal")

            base_n = 15 * branch_mult[c_code]
            if is_weekend:
                base_n *= 1.28
            if active_promos:
                base_n *= 1.15
            n_trx = max(6, int(np.random.poisson(base_n)))

            # Pembobotan kategori sesuai cuaca
            kat_weights = {
                "Minuman Dingin": 1.38 if w_cond == "Panas" else (0.85 if w_cond == "Hujan" else 1.05),
                "Kopi & Siap Saji": 1.32 if w_cond == "Hujan" else 1.0,
                "Makanan Ringan": 1.25 if w_cond == "Hujan" else 1.05,
                "Sembako & Dapur": 1.10 if is_weekend else 0.90,
                "Kebersihan Rumah": 0.70,
                "Personal Care": 0.75,
            }
            if active_promos:
                for p in active_promos:
                    if p["kategori_target"] in kat_weights:
                        kat_weights[p["kategori_target"]] *= 1.35

            kats = list(kat_weights.keys())
            w_vals = np.array(list(kat_weights.values()))
            w_probs = w_vals / w_vals.sum()

            sold_qty_today = {}
            for _ in range(n_trx):
                no_trx = f"TRX-{d.strftime('%Y%m%d')}-{c_code[-2:]}-{trx_seq:06d}"
                trx_seq += 1
                hr = random.randint(7, 22)
                mn = random.randint(0, 59)
                sc = random.randint(0, 59)
                dt_str = f"{d.isoformat()} {hr:02d}:{mn:02d}:{sc:02d}"
                ksr = random.choice(kasir_by_cabang[c_code])
                id_pel = random.choice(member_ids) if random.random() < 0.35 else None
                metode = random.choices(metode_list, weights=metode_prob, k=1)[0]

                # Pilih 1-4 item
                n_items = random.choices([1, 2, 3, 4], weights=[0.35, 0.35, 0.20, 0.10], k=1)[0]
                chosen_kats = random.choices(kats, weights=w_probs, k=n_items)

                used_promo = "NON-PROMO"
                chosen_skus = set()
                for kat in chosen_kats:
                    prod = random.choice(prod_by_kat[kat])
                    if prod["kode_produk"] in chosen_skus:
                        continue
                    chosen_skus.add(prod["kode_produk"])

                    qty = random.choices([1, 2, 3, 4], weights=[0.62, 0.24, 0.10, 0.04], k=1)[0]
                    harga = float(prod["harga_jual"])
                    diskon = 0.0
                    for p in active_promos:
                        if p["kategori_target"] == kat:
                            used_promo = p["kode_promosi"]
                            diskon = round((harga * qty) * (float(p["diskon_pct"]) / 100.0), 2)
                            break
                    subtotal = round(harga * qty - diskon, 2)
                    det_rows.append((no_trx, prod["kode_produk"], qty, harga, diskon, subtotal))
                    sold_qty_today[prod["kode_produk"]] = sold_qty_today.get(prod["kode_produk"], 0) + qty

                trx_rows.append((no_trx, dt_str, c_code, ksr, id_pel, metode, used_promo, dt_str))

            # Logistik gudang: stok keluar untuk SKU terjual + restock berkala + opname mingguan
            g_code = city_gudang[city]
            for sku, q_out in sold_qty_today.items():
                stok_keluar_rows.append((d.isoformat(), g_code, c_code, sku, q_out, "Penjualan POS", d.isoformat() + " 23:00:00"))

            # Restock ~18 SKU/cabang/hari
            restock_sample = random.sample(all_prods, 18)
            for prod in restock_sample:
                # Supplier SUP-003 dan SUP-009 sengaja tingkat on-time lebih rendah (~82%)
                on_time_prob = 0.82 if prod["kode_supplier"] in ["SUP-003", "SUP-009"] else 0.97
                stok_masuk_rows.append((
                    d.isoformat(), g_code, c_code, prod["kode_produk"], prod["kode_supplier"],
                    random.randint(15, 45), random.random() < on_time_prob, d.isoformat() + " 14:00:00"
                ))

            # Stok opname setiap hari Minggu untuk 20 SKU sampel
            if d.weekday() == 6:
                for prod in random.sample(all_prods, 20):
                    s_sis = random.randint(10, 60)
                    # ~98.5% akurat, ~1.5% ada selisih -1 s/d -3
                    diff = random.choice([-2, -1]) if random.random() < 0.08 else 0
                    stok_fisik = max(0, s_sis + diff)
                    opname_rows.append((d.isoformat(), c_code, prod["kode_produk"], s_sis, stok_fisik, stok_fisik - s_sis, d.isoformat() + " 21:00:00"))

        d += timedelta(days=1)

    trx_df = pd.DataFrame(trx_rows, columns=["no_transaksi", "tanggal_waktu", "kode_cabang", "kode_kasir", "id_pelanggan", "metode_bayar", "kode_promosi", "created_at"])
    det_df = pd.DataFrame(det_rows, columns=["no_transaksi", "kode_produk", "qty", "harga_satuan", "diskon_rupiah", "subtotal"])
    sm_df = pd.DataFrame(stok_masuk_rows, columns=["tanggal", "kode_gudang", "kode_cabang", "kode_produk", "kode_supplier", "qty_masuk", "is_on_time", "created_at"])
    sk_df = pd.DataFrame(stok_keluar_rows, columns=["tanggal", "kode_gudang", "kode_cabang", "kode_produk", "qty_keluar", "keterangan", "created_at"])
    op_df = pd.DataFrame(opname_rows, columns=["tanggal", "kode_cabang", "kode_produk", "stok_sistem", "stok_fisik", "selisih", "created_at"])
    return trx_df, det_df, sm_df, sk_df, op_df


def main():
    cabang_df, gudang_df, supplier_df, produk_df, kasir_df, pelanggan_df, promo_df = generate_master_data()
    start_d = date(2024, 12, 1)
    end_d = date(2026, 12, 7)

    weather_lookup = generate_weather_history(start_d, end_d, cabang_df)
    trx_df, det_df, sm_df, sk_df, op_df = generate_transactions_and_inventory(
        start_d, end_d, cabang_df, produk_df, kasir_df, pelanggan_df, promo_df, weather_lookup
    )

    conn = get_oltp_conn()
    cur = conn.cursor()
    cur.execute("""
        TRUNCATE pos.detail_transaksi, pos.transaksi, pos.pelanggan, pos.kasir, pos.produk, pos.cabang,
                 gudang.stok_opname, gudang.stok_keluar, gudang.stok_masuk, gudang.gudang
        RESTART IDENTITY CASCADE;
    """)
    cur.close()

    copy_df(conn, cabang_df, "pos.cabang", list(cabang_df.columns))
    copy_df(conn, produk_df, "pos.produk", list(produk_df.columns))
    copy_df(conn, kasir_df, "pos.kasir", list(kasir_df.columns))
    copy_df(conn, pelanggan_df, "pos.pelanggan", list(pelanggan_df.columns))
    copy_df(conn, trx_df, "pos.transaksi", list(trx_df.columns))
    copy_df(conn, det_df, "pos.detail_transaksi", list(det_df.columns))

    copy_df(conn, gudang_df, "gudang.gudang", list(gudang_df.columns))
    copy_df(conn, sm_df, "gudang.stok_masuk", list(sm_df.columns))
    copy_df(conn, sk_df, "gudang.stok_keluar", list(sk_df.columns))
    copy_df(conn, op_df, "gudang.stok_opname", list(op_df.columns))

    conn.commit()
    conn.close()

    print("=== SEEDING SUMBER DATA SELESAI ===")
    print(f"  pos.cabang          : {len(cabang_df):,} baris")
    print(f"  pos.produk          : {len(produk_df):,} baris")
    print(f"  pos.kasir           : {len(kasir_df):,} baris")
    print(f"  pos.pelanggan       : {len(pelanggan_df):,} baris")
    print(f"  pos.transaksi       : {len(trx_df):,} baris")
    print(f"  pos.detail_transaksi: {len(det_df):,} baris")
    print(f"  gudang.stok_masuk   : {len(sm_df):,} baris")
    print(f"  gudang.stok_keluar  : {len(sk_df):,} baris")
    print(f"  gudang.stok_opname  : {len(op_df):,} baris")
    print("  File Excel & CSV    : data_files/daftar_supplier.xlsx, jadwal_promosi.csv, histori_cuaca_2024_2026.csv")


if __name__ == "__main__":
    main()