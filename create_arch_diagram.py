import os

os.makedirs("assets", exist_ok=True)

svg_content = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1160 460" width="100%" height="100%" font-family="Segoe UI, Arial, sans-serif">
  <defs>
    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569"/>
    </marker>
    <filter id="shadow" x="-2%" y="-2%" width="104%" height="106%">
      <feDropShadow dx="0" dy="2" stdDeviation="2" flood-color="#0f172a" flood-opacity="0.08"/>
    </filter>
  </defs>

  <rect width="1160" height="460" rx="12" fill="#f8fafc" stroke="#e2e8f0" stroke-width="1.5"/>
  <text x="580" y="32" text-anchor="middle" font-size="18" font-weight="700" fill="#0f172a">Arsitektur End-to-End Duval Mart Data Warehouse (Pendekatan Kimball)</text>

  <!-- KOLOM 1: SUMBER DATA -->
  <rect x="20" y="52" width="210" height="388" rx="10" fill="#eff6ff" stroke="#93c5fd" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="125" y="76" text-anchor="middle" font-size="13" font-weight="700" fill="#1e3a8a">1. SUMBER DATA</text>

  <rect x="34" y="92" width="182" height="58" rx="7" fill="#ffffff" stroke="#60a5fa"/>
  <text x="125" y="114" text-anchor="middle" font-size="11.5" font-weight="700" fill="#1e40af">OLTP POS (duval_oltp.pos)</text>
  <text x="125" y="131" text-anchor="middle" font-size="10" fill="#475569">transaksi, detail, produk, kasir</text>
  <text x="125" y="144" text-anchor="middle" font-size="9.5" fill="#64748b">(Dummy / Asumsi)</text>

  <rect x="34" y="160" width="182" height="58" rx="7" fill="#ffffff" stroke="#60a5fa"/>
  <text x="125" y="182" text-anchor="middle" font-size="11.5" font-weight="700" fill="#1e40af">OLTP Gudang (gudang)</text>
  <text x="125" y="199" text-anchor="middle" font-size="10" fill="#475569">stok_masuk, keluar, opname</text>
  <text x="125" y="212" text-anchor="middle" font-size="9.5" fill="#64748b">(Dummy / Asumsi)</text>

  <rect x="34" y="228" width="182" height="58" rx="7" fill="#ffffff" stroke="#60a5fa"/>
  <text x="125" y="250" text-anchor="middle" font-size="11.5" font-weight="700" fill="#1e40af">File Excel &amp; CSV</text>
  <text x="125" y="267" text-anchor="middle" font-size="10" fill="#475569">daftar_supplier.xlsx, promo.csv</text>
  <text x="125" y="280" text-anchor="middle" font-size="9.5" fill="#64748b">(Dummy + Uji Data Kotor)</text>

  <rect x="34" y="296" width="182" height="62" rx="7" fill="#ffffff" stroke="#38bdf8"/>
  <text x="125" y="317" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0369a1">BMKG Open API</text>
  <text x="125" y="334" text-anchor="middle" font-size="10" fill="#475569">Prakiraan 3-jam per adm4</text>
  <text x="125" y="348" text-anchor="middle" font-size="9.5" fill="#0284c7">(Nyata Live + Simulasi Iklim)</text>

  <rect x="34" y="368" width="182" height="58" rx="7" fill="#ffffff" stroke="#38bdf8"/>
  <text x="125" y="389" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0369a1">BPS WebAPI (2022=100)</text>
  <text x="125" y="406" text-anchor="middle" font-size="10" fill="#475569">Inflasi var 2249, 2262, 2293</text>
  <text x="125" y="419" text-anchor="middle" font-size="9.5" fill="#0284c7">(Nyata Resmi 2024–2026)</text>

  <!-- KOLOM 2: EXTRACT -->
  <rect x="262" y="52" width="190" height="388" rx="10" fill="#fefce8" stroke="#fde047" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="357" y="76" text-anchor="middle" font-size="13" font-weight="700" fill="#854d0e">2. EXTRACT (Python)</text>
  <text x="357" y="93" text-anchor="middle" font-size="10" fill="#713f12">OOP: BaseExtractor + Validasi</text>

  <rect x="276" y="106" width="162" height="44" rx="7" fill="#ffffff" stroke="#facc15"/>
  <text x="357" y="126" text-anchor="middle" font-size="11" font-weight="700" fill="#713f12">POSExtractor</text>
  <text x="357" y="141" text-anchor="middle" font-size="9.5" fill="#64748b">Incremental Watermark</text>

  <rect x="276" y="166" width="162" height="44" rx="7" fill="#ffffff" stroke="#facc15"/>
  <text x="357" y="186" text-anchor="middle" font-size="11" font-weight="700" fill="#713f12">GudangExtractor</text>
  <text x="357" y="201" text-anchor="middle" font-size="9.5" fill="#64748b">Agregat Masuk/Keluar/Opname</text>

  <rect x="276" y="234" width="162" height="44" rx="7" fill="#ffffff" stroke="#facc15"/>
  <text x="357" y="254" text-anchor="middle" font-size="11" font-weight="700" fill="#713f12">FileExtractor</text>
  <text x="357" y="269" text-anchor="middle" font-size="9.5" fill="#64748b">Filter Null, Duplikat, Diskon</text>

  <rect x="276" y="304" width="162" height="44" rx="7" fill="#ffffff" stroke="#facc15"/>
  <text x="357" y="324" text-anchor="middle" font-size="11" font-weight="700" fill="#713f12">WeatherAPIExtractor</text>
  <text x="357" y="339" text-anchor="middle" font-size="9.5" fill="#64748b">HTTP JSON + Cache Fallback</text>

  <rect x="276" y="374" width="162" height="44" rx="7" fill="#ffffff" stroke="#facc15"/>
  <text x="357" y="394" text-anchor="middle" font-size="11" font-weight="700" fill="#713f12">InflationAPIExtractor</text>
  <text x="357" y="409" text-anchor="middle" font-size="9.5" fill="#64748b">Filter JKT, BDG, SBY</text>

  <!-- KOLOM 3: STAGING -->
  <rect x="484" y="52" width="190" height="388" rx="10" fill="#f3e8ff" stroke="#d8b4fe" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="579" y="76" text-anchor="middle" font-size="13" font-weight="700" fill="#581c87">3. STAGING AREA</text>
  <text x="579" y="93" text-anchor="middle" font-size="10" fill="#6b21a8">PostgreSQL: duval_dw.staging</text>

  <rect x="498" y="112" width="162" height="170" rx="7" fill="#ffffff" stroke="#c084fc"/>
  <text x="579" y="133" text-anchor="middle" font-size="11" font-weight="700" fill="#6b21a8">Tabel Staging Mentah</text>
  <text x="579" y="155" text-anchor="middle" font-size="10" fill="#475569">• stg_pos_transaksi_detail</text>
  <text x="579" y="174" text-anchor="middle" font-size="10" fill="#475569">• stg_pos_cabang / produk / kasir</text>
  <text x="579" y="193" text-anchor="middle" font-size="10" fill="#475569">• stg_gudang_pergerakan</text>
  <text x="579" y="212" text-anchor="middle" font-size="10" fill="#475569">• stg_file_supplier / promosi</text>
  <text x="579" y="231" text-anchor="middle" font-size="10" fill="#475569">• stg_api_cuaca_raw (3-jam)</text>
  <text x="579" y="250" text-anchor="middle" font-size="10" fill="#475569">• stg_api_inflasi_raw</text>
  <text x="579" y="270" text-anchor="middle" font-size="9.5" fill="#7e22ce">COPY Bulk Load (CSV Stream)</text>

  <rect x="498" y="298" width="162" height="122" rx="7" fill="#ffffff" stroke="#c084fc"/>
  <text x="579" y="320" text-anchor="middle" font-size="11" font-weight="700" fill="#6b21a8">Metadata &amp; Audit</text>
  <text x="579" y="344" text-anchor="middle" font-size="10.5" font-weight="600" fill="#334155">etl_audit_log</text>
  <text x="579" y="360" text-anchor="middle" font-size="9.5" fill="#64748b">Catat extracted, valid, rejected</text>
  <text x="579" y="384" text-anchor="middle" font-size="10.5" font-weight="600" fill="#334155">etl_watermark</text>
  <text x="579" y="400" text-anchor="middle" font-size="9.5" fill="#64748b">Lacak timestamp batch terakhir</text>

  <!-- KOLOM 4: TRANSFORM & LOAD -->
  <rect x="706" y="52" width="194" height="388" rx="10" fill="#ecfdf5" stroke="#6ee7b7" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="803" y="76" text-anchor="middle" font-size="13" font-weight="700" fill="#065f46">4. TRANSFORM &amp; LOAD</text>
  <text x="803" y="93" text-anchor="middle" font-size="10" fill="#047857">Python Pandas + SQL Loader</text>

  <rect x="720" y="112" width="166" height="150" rx="7" fill="#ffffff" stroke="#34d399"/>
  <text x="803" y="133" text-anchor="middle" font-size="11" font-weight="700" fill="#065f46">Standar Transform</text>
  <text x="803" y="155" text-anchor="middle" font-size="10" fill="#475569">• Cleansing null &amp; spasi</text>
  <text x="803" y="174" text-anchor="middle" font-size="10" fill="#475569">• Agregasi cuaca 3-jam → harian</text>
  <text x="803" y="193" text-anchor="middle" font-size="10" fill="#475569">• Derivasi HPP &amp; Margin</text>
  <text x="803" y="212" text-anchor="middle" font-size="10" fill="#475569">• Lookup Surrogate Key</text>
  <text x="803" y="231" text-anchor="middle" font-size="10" fill="#475569">• Carry-forward inflasi bln jln</text>
  <text x="803" y="250" text-anchor="middle" font-size="10" fill="#475569">• Hitung stok awal/akhir</text>

  <rect x="720" y="278" width="166" height="142" rx="7" fill="#ffffff" stroke="#34d399"/>
  <text x="803" y="299" text-anchor="middle" font-size="11" font-weight="700" fill="#065f46">Strategi Load</text>
  <text x="803" y="322" text-anchor="middle" font-size="10" fill="#475569">• Fact: Incremental Batch</text>
  <text x="803" y="341" text-anchor="middle" font-size="10" fill="#475569">• Dim Produk/Cabang/Supp:</text>
  <text x="803" y="356" text-anchor="middle" font-size="10" font-weight="700" fill="#047857">  SCD Type 2 (Histori)</text>
  <text x="803" y="376" text-anchor="middle" font-size="10" fill="#475569">• Cuaca: Full Reload Harian</text>
  <text x="803" y="395" text-anchor="middle" font-size="10" fill="#475569">• Inflasi: Full Reload Bulanan</text>

  <!-- KOLOM 5: DW & BI -->
  <rect x="932" y="52" width="208" height="388" rx="10" fill="#fff1f2" stroke="#fda4af" stroke-width="1.5" filter="url(#shadow)"/>
  <text x="1036" y="76" text-anchor="middle" font-size="13" font-weight="700" fill="#9f1239">5. DATA WAREHOUSE &amp; BI</text>
  <text x="1036" y="93" text-anchor="middle" font-size="10" fill="#be123c">Star Schema: duval_dw.dw</text>

  <rect x="946" y="112" width="180" height="82" rx="7" fill="#ffffff" stroke="#fb7185"/>
  <text x="1036" y="133" text-anchor="middle" font-size="11" font-weight="700" fill="#9f1239">2 Tabel Fakta</text>
  <text x="1036" y="153" text-anchor="middle" font-size="10.5" font-weight="600" fill="#334155">fact_penjualan</text>
  <text x="1036" y="170" text-anchor="middle" font-size="10.5" font-weight="600" fill="#334155">fact_inventaris</text>
  <text x="1036" y="185" text-anchor="middle" font-size="9" fill="#64748b">Grain Harian &amp; Item Transaksi</text>

  <rect x="946" y="206" width="180" height="114" rx="7" fill="#ffffff" stroke="#fb7185"/>
  <text x="1036" y="227" text-anchor="middle" font-size="11" font-weight="700" fill="#9f1239">9 Tabel Dimensi</text>
  <text x="1036" y="247" text-anchor="middle" font-size="9.8" fill="#475569">dim_waktu • dim_cabang (SCD2)</text>
  <text x="1036" y="264" text-anchor="middle" font-size="9.8" fill="#475569">dim_produk (SCD2) • dim_supplier</text>
  <text x="1036" y="281" text-anchor="middle" font-size="9.8" fill="#475569">dim_kasir • dim_gudang</text>
  <text x="1036" y="298" text-anchor="middle" font-size="9.8" fill="#475569">dim_promosi • dim_cuaca (BMKG)</text>
  <text x="1036" y="313" text-anchor="middle" font-size="9.8" fill="#475569">dim_inflasi (BPS)</text>

  <rect x="946" y="332" width="180" height="88" rx="7" fill="#881337"/>
  <text x="1036" y="355" text-anchor="middle" font-size="11.5" font-weight="700" fill="#ffffff">Aplikasi BI (Streamlit)</text>
  <text x="1036" y="374" text-anchor="middle" font-size="9.8" fill="#fecdd3">• Dashboard KPI 6 Divisi</text>
  <text x="1036" y="390" text-anchor="middle" font-size="9.8" fill="#fecdd3">• Kontrol ETL &amp; Audit Log</text>
  <text x="1036" y="406" text-anchor="middle" font-size="9.8" fill="#fecdd3">• Preset &amp; SQL Query Builder</text>

  <!-- PANAH ANTAR KOLOM -->
  <line x1="216" y1="121" x2="274" y2="128" stroke="#475569" stroke-width="1.6" marker-end="url(#arrow)"/>
  <line x1="216" y1="189" x2="274" y2="188" stroke="#475569" stroke-width="1.6" marker-end="url(#arrow)"/>
  <line x1="216" y1="257" x2="274" y2="256" stroke="#475569" stroke-width="1.6" marker-end="url(#arrow)"/>
  <line x1="216" y1="327" x2="274" y2="326" stroke="#475569" stroke-width="1.6" marker-end="url(#arrow)"/>
  <line x1="216" y1="397" x2="274" y2="396" stroke="#475569" stroke-width="1.6" marker-end="url(#arrow)"/>

  <line x1="452" y1="240" x2="482" y2="240" stroke="#475569" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="674" y1="240" x2="704" y2="240" stroke="#475569" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="900" y1="240" x2="930" y2="240" stroke="#475569" stroke-width="2" marker-end="url(#arrow)"/>
</svg>
"""

with open("assets/arsitektur_duval_mart.svg", "w", encoding="utf-8") as f:
    f.write(svg_content)

print("[OK] Diagram arsitektur berhasil dibuat di assets/arsitektur_duval_mart.svg")