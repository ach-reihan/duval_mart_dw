from abc import ABC, abstractmethod
from datetime import datetime
import json
import os
import pandas as pd
import requests
from etl.db import get_oltp_conn, get_dw_conn


class BaseExtractor(ABC):
    """Abstract base class untuk seluruh komponen Extract Duval Mart ETL."""

    def __init__(self, source_name: str):
        self.source_name = source_name
        self.conn = None
        self.extracted_at = datetime.now()
        self.stats = {"extracted": 0, "valid": 0, "rejected": 0, "notes": ""}

    @abstractmethod
    def connect(self):
        pass

    @abstractmethod
    def extract(self, **kwargs):
        pass

    @abstractmethod
    def validate(self, data):
        pass

    @abstractmethod
    def close(self):
        pass


class POSExtractor(BaseExtractor):
    """Mengambil data master & transaksi POS dari duval_oltp.pos (support incremental watermark)."""

    def __init__(self, last_extracted_at: datetime | None = None):
        super().__init__("OLTP_POS")
        self.last_extracted_at = last_extracted_at

    def connect(self):
        self.conn = get_oltp_conn()

    def extract(self, **kwargs):
        self.extracted_at = datetime.now()
        cabang = pd.read_sql(
            """
            SELECT kode_cabang, nama_cabang, kota, provinsi, kode_adm4,
                   alamat, luas_toko_m2, tanggal_buka, nama_manager
            FROM pos.cabang
            """,
            self.conn,
        )
        produk = pd.read_sql(
            """
            SELECT kode_produk, nama_produk, kategori, sub_kategori,
                   satuan, kode_supplier, harga_beli, harga_jual
            FROM pos.produk
            """,
            self.conn,
        )
        kasir = pd.read_sql(
            """
            SELECT kode_kasir, nama_kasir, kode_cabang, shift_utama, tanggal_mulai_kerja
            FROM pos.kasir
            """,
            self.conn,
        )

        if self.last_extracted_at:
            query_trx = """
                SELECT t.no_transaksi, t.tanggal_waktu, t.kode_cabang, t.kode_kasir,
                       t.id_pelanggan, t.metode_bayar, t.kode_promosi,
                       d.kode_produk, d.qty, d.harga_satuan, d.diskon_rupiah, d.subtotal
                FROM pos.transaksi t
                JOIN pos.detail_transaksi d ON t.no_transaksi = d.no_transaksi
                WHERE t.tanggal_waktu > %s
            """
            trx_detail = pd.read_sql(query_trx, self.conn, params=(self.last_extracted_at,))
        else:
            query_trx = """
                SELECT t.no_transaksi, t.tanggal_waktu, t.kode_cabang, t.kode_kasir,
                       t.id_pelanggan, t.metode_bayar, t.kode_promosi,
                       d.kode_produk, d.qty, d.harga_satuan, d.diskon_rupiah, d.subtotal
                FROM pos.transaksi t
                JOIN pos.detail_transaksi d ON t.no_transaksi = d.no_transaksi
            """
            trx_detail = pd.read_sql(query_trx, self.conn)

        return {"cabang": cabang, "produk": produk, "kasir": kasir, "trx_detail": trx_detail}

    def validate(self, data: dict):
        trx = data["trx_detail"]
        raw_cnt = len(trx)
        valid_mask = (
            trx["no_transaksi"].notna()
            & trx["kode_produk"].notna()
            & (trx["qty"] > 0)
            & (trx["subtotal"] >= 0)
        )
        valid_trx = trx[valid_mask].copy()
        rejected_cnt = raw_cnt - len(valid_trx)
        data["trx_detail"] = valid_trx
        self.stats = {
            "extracted": raw_cnt,
            "valid": len(valid_trx),
            "rejected": rejected_cnt,
            "notes": f"Master: {len(data['cabang'])} cabang, {len(data['produk'])} SKU, {len(data['kasir'])} kasir",
        }
        return data

    def close(self):
        if self.conn:
            self.conn.close()


class GudangExtractor(BaseExtractor):
    """Mengambil data master gudang & pergerakan stok harian dari duval_oltp.gudang."""

    def __init__(self, last_extracted_at: datetime | None = None):
        super().__init__("OLTP_GUDANG")
        self.last_extracted_at = last_extracted_at

    def connect(self):
        self.conn = get_oltp_conn()

    def extract(self, **kwargs):
        self.extracted_at = datetime.now()
        gudang = pd.read_sql("SELECT * FROM gudang.gudang", self.conn)
        date_filter = ""
        params = None
        if self.last_extracted_at:
            date_filter = "WHERE tanggal > %s"
            params = (self.last_extracted_at.date(),)

        sm = pd.read_sql(
            f"""
            SELECT tanggal, kode_gudang, kode_cabang, kode_produk,
                   SUM(qty_masuk) AS stok_masuk,
                   ROUND(AVG(CASE WHEN is_on_time THEN 100.0 ELSE 0.0 END), 2) AS on_time_rate
            FROM gudang.stok_masuk {date_filter}
            GROUP BY tanggal, kode_gudang, kode_cabang, kode_produk
            """,
            self.conn,
            params=params,
        )
        sk = pd.read_sql(
            f"""
            SELECT tanggal, kode_gudang, kode_cabang, kode_produk,
                   SUM(qty_keluar) AS stok_keluar
            FROM gudang.stok_keluar {date_filter}
            GROUP BY tanggal, kode_gudang, kode_cabang, kode_produk
            """,
            self.conn,
            params=params,
        )
        op = pd.read_sql(
            f"""
            SELECT tanggal, kode_cabang, kode_produk,
                   SUM(selisih) AS selisih_opname
            FROM gudang.stok_opname {date_filter}
            GROUP BY tanggal, kode_cabang, kode_produk
            """,
            self.conn,
            params=params,
        )
        return {"gudang": gudang, "stok_masuk": sm, "stok_keluar": sk, "opname": op}

    def validate(self, data: dict):
        sm = data["stok_masuk"]
        sk = data["stok_keluar"]
        op = data["opname"]

        merged = pd.merge(
            sm, sk, on=["tanggal", "kode_gudang", "kode_cabang", "kode_produk"], how="outer"
        )
        # Isi kode_gudang bila hanya ada di stok_keluar/opname
        city_g = {"DM-JKT": "GDG-JKT-01", "DM-BDG": "GDG-BDG-01", "DM-SBY": "GDG-SBY-01"}
        if not op.empty:
            op = op.copy()
            op["kode_gudang"] = op["kode_cabang"].str[:6].map(city_g).fillna("GDG-PST-01")
            merged = pd.merge(
                merged, op, on=["tanggal", "kode_gudang", "kode_cabang", "kode_produk"], how="outer"
            )
        else:
            merged["selisih_opname"] = 0

        merged["stok_masuk"] = merged["stok_masuk"].fillna(0).astype(int)
        merged["stok_keluar"] = merged["stok_keluar"].fillna(0).astype(int)
        merged["selisih_opname"] = merged["selisih_opname"].fillna(0).astype(int)
        merged["on_time_rate"] = merged["on_time_rate"].fillna(100.0)

        raw_cnt = len(merged)
        valid_df = merged[
            merged["tanggal"].notna() & merged["kode_cabang"].notna() & merged["kode_produk"].notna()
        ].copy()
        rejected_cnt = raw_cnt - len(valid_df)

        self.stats = {
            "extracted": raw_cnt,
            "valid": len(valid_df),
            "rejected": rejected_cnt,
            "notes": f"Gudang master: {len(data['gudang'])} unit",
        }
        return {"gudang": data["gudang"], "pergerakan": valid_df}

    def close(self):
        if self.conn:
            self.conn.close()


class FileExtractor(BaseExtractor):
    """Membaca file Excel supplier & CSV promosi beserta pembersihan data kotor."""

    def __init__(self, supplier_path="data_files/daftar_supplier.xlsx", promo_path="data_files/jadwal_promosi.csv"):
        super().__init__("FILE_EXCEL_CSV")
        self.supplier_path = supplier_path
        self.promo_path = promo_path

    def connect(self):
        if not os.path.exists(self.supplier_path):
            raise FileNotFoundError(f"File tidak ditemukan: {self.supplier_path}")
        if not os.path.exists(self.promo_path):
            raise FileNotFoundError(f"File tidak ditemukan: {self.promo_path}")

    def extract(self, **kwargs):
        self.extracted_at = datetime.now()
        supplier = pd.read_excel(self.supplier_path)
        promosi = pd.read_csv(self.promo_path)
        return {"supplier": supplier, "promosi": promosi}

    def validate(self, data: dict):
        sup_raw = data["supplier"].copy()
        prm_raw = data["promosi"].copy()
        raw_total = len(sup_raw) + len(prm_raw)

        # Validasi Supplier: buang kode_supplier null, trim spasi, hapus duplikat
        sup_raw["kode_supplier"] = sup_raw["kode_supplier"].astype(str).str.strip()
        sup_valid = sup_raw[
            sup_raw["kode_supplier"].notna()
            & (sup_raw["kode_supplier"] != "nan")
            & (sup_raw["kode_supplier"] != "")
        ].drop_duplicates(subset=["kode_supplier"], keep="first").copy()
        sup_valid["lead_time_hari"] = pd.to_numeric(sup_valid["lead_time_hari"], errors="coerce").fillna(2).astype(int)
        sup_valid["kontak"] = sup_valid["kontak"].fillna("-")

        # Validasi Promosi: buang diskon_pct < 0 atau > 100
        prm_raw["kode_promosi"] = prm_raw["kode_promosi"].astype(str).str.strip()
        prm_valid = prm_raw[
            prm_raw["kode_promosi"].notna()
            & (prm_raw["diskon_pct"] >= 0)
            & (prm_raw["diskon_pct"] <= 100)
        ].drop_duplicates(subset=["kode_promosi"], keep="first").copy()

        valid_total = len(sup_valid) + len(prm_valid)
        rejected_total = raw_total - valid_total
        self.stats = {
            "extracted": raw_total,
            "valid": valid_total,
            "rejected": rejected_total,
            "notes": f"Ditolak: {len(sup_raw) - len(sup_valid)} supplier kotor/duplikat, {len(prm_raw) - len(prm_valid)} promo invalid",
        }
        return {"supplier": sup_valid, "promosi": prm_valid}

    def close(self):
        pass


class WeatherAPIExtractor(BaseExtractor):
    """Mengambil histori cuaca simulasi + prakiraan live dari BMKG Open API (wajib kredit BMKG)."""

    CITY_ADM4 = {
        "Jakarta": "31.71.06.1001",
        "Bandung": "32.73.02.1004",
        "Surabaya": "35.78.08.1001",
    }

    def __init__(self, history_csv="data_files/histori_cuaca_2024_2026.csv"):
        super().__init__("API_BMKG_CUACA")
        self.history_csv = history_csv
        self.session = None

    def connect(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "DuvalMart-BI-ETL/1.0"})

    def extract(self, include_history=True, **kwargs):
        self.extracted_at = datetime.now()
        frames = []

        if include_history and os.path.exists(self.history_csv):
            hist_df = pd.read_csv(self.history_csv)
            frames.append(hist_df)

        live_rows = []
        live_ok = 0
        for city, adm4 in self.CITY_ADM4.items():
            url = f"https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={adm4}"
            try:
                resp = self.session.get(url, timeout=15)
                resp.raise_for_status()
                payload = resp.json()
                cuaca_nested = payload.get("data", [{}])[0].get("cuaca", [])
                for sub in cuaca_nested:
                    for item in sub:
                        live_rows.append({
                            "kota": city,
                            "kode_adm4": adm4,
                            "waktu_lokal": item.get("local_datetime"),
                            "suhu_c": float(item.get("t", 28.0)),
                            "kelembapan_pct": float(item.get("hu", 75.0)),
                            "kondisi_cuaca": item.get("weather_desc", "Berawan"),
                            "curah_hujan_mm": float(item.get("tp", 0.0) or 0.0),
                            "sumber_data": "BMKG Open API (Live)",
                        })
                live_ok += 1
            except Exception as e:
                print(f"[WARN] Gagal akses BMKG untuk {city}: {e}")

        if live_rows:
            live_df = pd.DataFrame(live_rows)
            live_df.to_csv("data_files/bmkg_live_cache.csv", index=False)
            frames.append(live_df)
        elif os.path.exists("data_files/bmkg_live_cache.csv"):
            frames.append(pd.read_csv("data_files/bmkg_live_cache.csv"))

        self._live_ok = live_ok
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    def validate(self, df: pd.DataFrame):
        raw_cnt = len(df)
        if df.empty:
            self.stats = {"extracted": 0, "valid": 0, "rejected": 0, "notes": "Data cuaca kosong"}
            return df
        valid_df = df[
            df["kota"].notna()
            & df["waktu_lokal"].notna()
            & df["suhu_c"].between(10, 48)
            & df["kelembapan_pct"].between(10, 100)
        ].copy()
        rejected_cnt = raw_cnt - len(valid_df)
        self.stats = {
            "extracted": raw_cnt,
            "valid": len(valid_df),
            "rejected": rejected_cnt,
            "notes": f"Live BMKG berhasil untuk {getattr(self, '_live_ok', 0)}/3 kota (Sumber: BMKG)",
        }
        return valid_df

    def close(self):
        if self.session:
            self.session.close()


class InflationAPIExtractor(BaseExtractor):
    """Mengambil data inflasi historis resmi dari BPS WebAPI (var 2249, 2262, 2293)."""

    BULAN_MAP = {
        "januari": 1, "februari": 2, "maret": 3, "april": 4,
        "mei": 5, "juni": 6, "juli": 7, "agustus": 8,
        "september": 9, "oktober": 10, "november": 11, "desember": 12,
    }

    def __init__(self, api_key: str | None = None):
        super().__init__("API_BPS_INFLASI")
        self.api_key = api_key or os.getenv("BPS_API_KEY")
        self.session = None

    def connect(self):
        self.session = requests.Session()

    def _fetch_bps_var(self, var_id: int, tahun_codes: list[int], vervar_map: dict[int, str]):
        rows = []
        for th in tahun_codes:
            url = f"https://webapi.bps.go.id/v1/api/list/model/data/lang/ind/domain/0000/var/{var_id}/th/{th}/key/{self.api_key}/"
            resp = self.session.get(url, timeout=25)
            resp.raise_for_status()
            payload = resp.json()
            if payload.get("status") != "OK" or not payload.get("datacontent"):
                continue

            var_val = str(payload["var"][0]["val"])
            turvar_val = str(payload["turvar"][0]["val"]) if payload.get("turvar") else "0"
            tahun_obj = payload["tahun"][0]
            tahun_val = str(tahun_obj["val"])
            tahun_num = int(tahun_obj["label"])
            dc = payload["datacontent"]

            for tt in payload.get("turtahun", []):
                tt_label = str(tt.get("label", "")).strip().lower()
                if tt_label not in self.BULAN_MAP:
                    continue
                bulan_num = self.BULAN_MAP[tt_label]
                tt_val = str(tt["val"])

                for ver_id, city_name in vervar_map.items():
                    key = f"{ver_id}{var_val}{turvar_val}{tahun_val}{tt_val}"
                    if key in dc and dc[key] is not None:
                        rows.append({
                            "kota": city_name,
                            "bulan": bulan_num,
                            "tahun": tahun_num,
                            "nilai": float(dc[key]),
                        })
        return pd.DataFrame(rows)

    def extract(self, **kwargs):
        self.extracted_at = datetime.now()
        cache_path = "data_files/bps_inflasi_cache.csv"
        tahun_codes = [124, 125, 126]  # 2024, 2025, 2026

        try:
            # 2249: Inflasi Tahunan Y-on-Y 150 Kab/Kota
            df_yoy = self._fetch_bps_var(2249, tahun_codes, {42: "Jakarta", 48: "Bandung", 74: "Surabaya"})
            df_yoy = df_yoy.rename(columns={"nilai": "inflasi_tahunan_pct"})

            # 2262: Inflasi Bulanan M-to-M 38 Provinsi
            df_mom = self._fetch_bps_var(2262, tahun_codes, {3100: "Jakarta", 3200: "Bandung", 3500: "Surabaya"})
            df_mom = df_mom.rename(columns={"nilai": "inflasi_bulanan_pct"})

            # 2293: Inflasi Bulanan Makanan, Minuman & Tembakau 38 Provinsi
            df_mkn = self._fetch_bps_var(2293, tahun_codes, {3100: "Jakarta", 3200: "Bandung", 3500: "Surabaya"})
            df_mkn = df_mkn.rename(columns={"nilai": "inflasi_makanan_pct"})

            merged = pd.merge(df_yoy, df_mom, on=["kota", "bulan", "tahun"], how="outer")
            merged = pd.merge(merged, df_mkn, on=["kota", "bulan", "tahun"], how="outer")

            prov_map = {"Jakarta": "DKI Jakarta", "Bandung": "Jawa Barat", "Surabaya": "Jawa Timur"}
            merged["provinsi"] = merged["kota"].map(prov_map)
            merged["kelompok_pengeluaran"] = "Umum & Makanan/Minuman (BPS 2022=100)"
            merged["sumber_data"] = "BPS WebAPI (Resmi)"

            # Filter periode proyek: Des 2024 - Des 2026
            merged = merged[(merged["tahun"] > 2024) | ((merged["tahun"] == 2024) & (merged["bulan"] == 12))].copy()
            merged.to_csv(cache_path, index=False)
            self._used_cache = False
            return merged
        except Exception as e:
            print(f"[WARN] Gagal akses BPS WebAPI, memakai cache lokal: {e}")
            self._used_cache = True
            return pd.read_csv(cache_path) if os.path.exists(cache_path) else pd.DataFrame()

    def validate(self, df: pd.DataFrame):
        raw_cnt = len(df)
        if df.empty:
            self.stats = {"extracted": 0, "valid": 0, "rejected": 0, "notes": "Data inflasi kosong"}
            return df
        valid_df = df[
            df["kota"].notna()
            & df["bulan"].between(1, 12)
            & df["tahun"].between(2024, 2027)
        ].drop_duplicates(subset=["kota", "bulan", "tahun"]).copy()
        rejected_cnt = raw_cnt - len(valid_df)
        src_note = "BPS Cache Lokal" if getattr(self, "_used_cache", False) else "BPS WebAPI Live (var 2249, 2262, 2293)"
        self.stats = {
            "extracted": raw_cnt,
            "valid": len(valid_df),
            "rejected": rejected_cnt,
            "notes": src_note,
        }
        return valid_df

    def close(self):
        if self.session:
            self.session.close()