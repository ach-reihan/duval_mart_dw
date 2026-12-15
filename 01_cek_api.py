import os
import requests
from dotenv import load_dotenv

load_dotenv()
BPS_KEY = os.getenv("BPS_API_KEY")

def cari_variabel_inflasi_bps():
    print("=== 1. MENCARI VARIABEL INFLASI BPS (domain=0000) ===")
    url = "https://webapi.bps.go.id/v1/api/list"
    ditemukan = []

    for page in range(1, 15):
        params = {
            "model": "var",
            "domain": "0000",
            "keyword": "inflasi",
            "page": page,
            "key": BPS_KEY,
        }
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        payload = resp.json()

        data = payload.get("data")
        if not isinstance(data, list) or len(data) < 2:
            break

        meta, rows = data[0], data[1]
        for r in rows:
            title = r.get("title", "")
            if "2022=100" in title or "150" in title or "38 Provinsi" in title:
                ditemukan.append((r.get("var_id"), title))

        total_pages = int(meta.get("pages", 1))
        if page >= total_pages:
            break

    if ditemukan:
        for vid, title in ditemukan:
            print(f"  - var_id={vid} | {title}")
    else:
        print("  Tidak ketemu via keyword, cek langsung var 2262 & 2263...")

def tes_data_bps(var_id=2262, th=126):
    print(f"\n=== 2. TES AMBIL DATA BPS (var={var_id}, th={th} [2026]) ===")
    url = f"https://webapi.bps.go.id/v1/api/list/model/data/lang/ind/domain/0000/var/{var_id}/th/{th}/key/{BPS_KEY}/"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    payload = resp.json()
    print("  Status API:", payload.get("status"))
    print("  Label var :", [v.get("label") for v in payload.get("var", [])])
    vervar = payload.get("vervar", [])
    print("  Contoh vervar (5 pertama):", [(v.get("val"), v.get("label")) for v in vervar[:5]])
    datacontent = payload.get("datacontent", {})
    print("  Total titik data:", len(datacontent))

def tes_bmkg():
    print("\n=== 3. TES API BMKG (Duval Mart Menteng: 31.71.06.1001) ===")
    url = "https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4=31.71.06.1001"
    resp = requests.get(url, headers={"User-Agent": "DuvalMart-ETL/1.0"}, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    lokasi = data.get("lokasi", {})
    cuaca_nested = data.get("data", [{}])[0].get("cuaca", [])
    flat_cuaca = [item for sub in cuaca_nested for item in sub]
    print(f"  Lokasi: {lokasi.get('desa')}, {lokasi.get('kotkab')}, {lokasi.get('provinsi')}")
    print(f"  Jumlah slot prakiraan (per 3 jam): {len(flat_cuaca)}")
    if flat_cuaca:
        sample = flat_cuaca[0]
        print(f"  Contoh slot pertama: {sample.get('local_datetime')} | {sample.get('t')}°C | RH {sample.get('hu')}% | {sample.get('weather_desc')}")

if __name__ == "__main__":
    cari_variabel_inflasi_bps()
    tes_data_bps(var_id=2262, th=126)
    tes_bmkg()