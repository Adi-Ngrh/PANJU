# PANJU — Cek Hijau Lingkungan Rumah

Aplikasi web untuk mengukur **seberapa hijau lingkungan sekitar sebuah alamat** di Indonesia
memakai citra satelit Sentinel-2 dan Google Earth Engine. Dibuat untuk Tugas Pengganti UAS
mata kuliah Teknologi Geospasial.

Pengguna memasukkan alamat rumah/kos (atau klik peta / isi koordinat), lalu PANJU:

1. mengubah alamat menjadi koordinat (*geocoding* dengan Nominatim OpenStreetMap);
2. menghitung **persentase luas hijau** (piksel NDVI ≥ ambang) dan NDVI rata-rata dalam radius
   300 / 500 / 1000 m;
3. membandingkannya dengan **rata-rata kabupaten/kota** tempat alamat berada;
4. menampilkan **tren kehijauan** hingga 10 tahun terakhir (mulai 2019; rentang mengikuti data terbaru);
5. **membandingkan beberapa alamat** sekaligus (peringkat, grafik, peta, unduhan CSV);
6. menampilkan **bangunan sekitar dalam 3D** (diekstrusi menurut tingginya) di atas **relief tanah**
   (DEM) yang dilapisi peta NDVI.

| Materi (Shellito, *Introduction to Geospatial Technologies*, 5th ed.) | Dipakai di PANJU |
|---|---|
| Bab 8 — Geocoding | Alamat → koordinat (Nominatim), input klik peta/koordinat |
| Bab 10 — Pantulan spektral, NDVI | NDVI dari band merah (B4) dan inframerah dekat (B8) |
| Bab 11 — Citra satelit, resolusi, pemantauan | Sentinel-2 10 m, komposit tahunan, tren 2019–2025 |
| Bab 13 — Digital Terrain Modeling | Relief tanah dari DEM FABDEM 30 m, pengali relief |
| Bab 14 — Geovisualisasi 3D | Ekstrusi bangunan menurut tinggi (Open Buildings 2.5D) di atas relief |

---

## 1. Prasyarat

- Windows 10/11.
- **Python 3.12** (cek di PowerShell: `py -V:3.12 --version`; bila belum ada: `py install 3.12`
  atau unduh dari python.org).
- Koneksi internet.
- Akun Google dengan **Google Cloud project yang terdaftar Earth Engine** untuk penggunaan
  nonkomersial (*Community Tier*, gratis): https://code.earthengine.google.com/register

## 2. Instalasi (sekali saja)

1. Buka folder `PANJU`.
2. Klik dua kali **`setup_venv.bat`**. Skrip ini:
   - mencari Python 3.12,
   - membuat *virtual environment* `.venv` di dalam folder PANJU (tidak mengubah Python global),
   - menginstal library dari `requirements.txt`,
   - memeriksa hasilnya dan menulis ringkasan ke `setup_check.txt`.

   Jika berhasil, jendela menampilkan **SELESAI. Semua tools siap.**

3. Jika memakai Google Cloud project lain, ubah ID project di `panju/konfigurasi.py`:

   ```python
   EE_PROJECT = "panju-app"   # ganti dengan ID project Anda
   ```

4. Klik dua kali **`autentikasi_ee.bat`**. Browser terbuka; masuk dengan akun Google pemilik
   project tadi dan setujui izinnya. Jika berhasil muncul `Earth Engine siap untuk project ...`.
   Token login disimpan oleh Earth Engine di `%USERPROFILE%\.config\earthengine\credentials`
   (di luar folder proyek, jadi tidak ikut terbagikan).

## 3. Menjalankan

Klik dua kali **`jalankan.bat`**, lalu buka http://localhost:8501 (biasanya terbuka otomatis).
Tutup jendela hitam (atau tekan `Ctrl+C`) untuk menghentikan aplikasi.

Alternatif lewat PowerShell dari folder PANJU:

```powershell
.venv\Scripts\python.exe -m streamlit run app.py
```

## 4. Cara memakai

**Sidebar**

1. *Pilih lokasi* dengan salah satu cara:
   - **Cari alamat** — ketik alamat (mis. `Jalan Margonda Raya, Depok`) lalu tekan **Cari**;
     pilih hasil yang tepat dari daftar.
   - **Klik peta** — klik titik rumah pada peta di tab Hasil.
   - **Isi koordinat** — isi lintang/bujur lalu tekan **Pakai koordinat**.
2. *Pengaturan*: radius analisis (300/500/1000 m), ambang NDVI "hijau" (bawaan 0,30), tahun citra.

**Tab**

| Tab | Isi |
|---|---|
| **Hasil** | Luas hijau (%), NDVI rata-rata, jumlah citra; perbandingan dengan rata-rata kabupaten/kota; peta dengan lapisan NDVI, area hijau, dan lingkaran radius; tombol *Tambahkan ke perbandingan*. |
| **Tren** | Tekan *Hitung tren untuk lokasi ini*: grafik 2019–2025, perubahan dan kemiringan tren, opsi tren kabupaten/kota, tabel per tahun, dua peta NDVI berdampingan. |
| **Bandingkan** | Daftar hingga 8 lokasi (nama bisa diubah, bisa dihapus), peringkat, grafik batang dengan garis rata-rata wilayah, tabel, **Unduh tabel (CSV)**, peta semua lokasi. |
| **3D** | Tekan *Tampilkan 3D untuk lokasi ini*: bangunan dalam radius (maks. 500 m) diekstrusi menurut tingginya di atas relief tanah; pilihan alas (NDVI penuh / area hijau saja / tanpa alas), ketebalan alas, relief tanah aktif/nonaktif, pengali relief (×1–×5); jumlah bangunan, % tapak, tinggi rata-rata, ketinggian tanah. Seret untuk memutar, klik kanan/Ctrl + seret untuk memiringkan. |

Perhitungan pertama untuk sebuah kabupaten/kota bisa memakan waktu (±10 detik untuk kota,
hingga ±1 menit untuk kabupaten sangat luas). Hasilnya disimpan di
`data/statistik_wilayah.json` sehingga berikutnya langsung tampil.

## 5. Metode singkat

- **NDVI** = (B8 − B4) / (B8 + B4) dari Sentinel-2 *Surface Reflectance Harmonized*
  (`COPERNICUS/S2_SR_HARMONIZED`, 10 m).
- **Komposit tahunan**: citra satu tahun kalender (citra dengan awan ≥ 70% dilewati), piksel
  berawan/berbayang dibuang dengan *Cloud Score+* (`GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED`,
  `cs_cdf ≥ 0,6`), lalu diambil **median** NDVI per piksel.
- **Luas hijau** = persentase piksel dalam lingkaran radius yang NDVI-nya ≥ ambang.
- **Rata-rata kabupaten/kota**: batas wilayah FAO GAUL 2025 level 2 (`FAO/GAUL/2025/level2`);
  histogram NDVI seluruh wilayah (resolusi menyesuaikan, maks. ±1 juta piksel). Selisih lebih
  dari ±5 poin persen dianggap berbeda.
- **Tren**: skor tiap tahun dan kemiringan regresi linear (poin persen per tahun). Rentang tahun
  ditentukan otomatis dari data yang benar-benar tersedia: PANJU memeriksa tanggal citra Sentinel-2 SR
  dan Cloud Score+ terbaru di Indonesia (diperiksa ulang tiap hari); sebuah tahun dianggap lengkap bila
  data sudah ada sampai tahun berikutnya. Rentang = 10 tahun lengkap terakhir, tidak lebih awal dari
  2019 (saat ini 2019–2025). Pengaturannya ada di `panju/konfigurasi.py` (`TAHUN_AWAL_MIN`,
  `PANJANG_TREN`, `TAHUN_AKHIR_CADANGAN`).
- **3D**: poligon Google Open Buildings V3 (keyakinan ≥ 0,70) dan tinggi rata-rata dari
  Open Buildings 2.5D Temporal tahun 2023.
- **Relief tanah**: DEM FABDEM 30 m (bangunan & pohon sudah dihapus, jadi tinggi bangunan tidak
  terhitung dua kali), dikirim sebagai gambar Terrarium (z + 32768 = R·256 + G + B/256) ke
  `TerrainLayer` deck.gl; bangunan diletakkan pada ketinggian tanah di titik pusatnya yang dibaca dari
  gambar yang sama. Beda tinggi bisa dilebihkan (×1–×5); tinggi bangunan tidak dilebihkan.
  Kulit permukaan = peta OpenStreetMap (ubin dirangkai di server) yang ditumpangi NDVI/area hijau
  sesuai slider ketebalan, sehingga jalan dan nama tempat ikut mengikuti relief.

## 6. Keterbatasan

- Geocoding Nominatim di Indonesia sering hanya tepat sampai tingkat jalan/kelurahan; gunakan
  klik peta bila titik meleset.
- Piksel 10 m kurang detail untuk pohon pinggir jalan atau taman kecil.
- Tutupan awan tropis dan musim (mis. kemarau panjang 2023) dapat membuat skor naik-turun antar
  tahun.
- Wilayah kabupaten mencakup hutan dan sawah, sehingga permukiman di kabupaten cenderung tampak
  "kurang hijau" dibanding rata-rata wilayahnya.
- Data tinggi bangunan berhenti di 2023; bangunan kecil/tertutup pohon bisa tidak terdeteksi.
- DEM 30 m menghaluskan detail tanah (tebing, saluran kecil); relief yang dilebihkan bukan skala asli.

## 7. Data, layanan, dan lisensi

| Data/layanan | Sumber | Lisensi/ketentuan |
|---|---|---|
| Sentinel-2 SR Harmonized | Copernicus (ESA) via Google Earth Engine | Copernicus Sentinel Data Terms and Conditions |
| Cloud Score+ S2 | Google (Pasquarella dkk., 2023) | CC BY 4.0 |
| Batas kabupaten/kota | FAO GAUL 2025 level 2 | CC BY 4.0 |
| Bangunan (poligon) | Google Open Buildings V3 (Sirko dkk., 2021) | CC BY 4.0 |
| Tinggi bangunan | Google Open Buildings 2.5D Temporal (Sirko dkk., 2023) | CC BY 4.0 atau ODbL v1.0 (pilih salah satu) |
| Ketinggian tanah (DEM) | FABDEM 30 m (Hawker dkk., 2022), aset komunitas Earth Engine `projects/sat-io/open-datasets/FABDEM` | CC BY-NC-SA 4.0 (nonkomersial) |
| Geocoding | Nominatim, OpenStreetMap | © kontributor OpenStreetMap (ODbL); kebijakan penggunaan Nominatim |
| Peta dasar | OpenStreetMap (peta 2D dan kulit relief 3D), CARTO (peta 3D datar) | © kontributor OpenStreetMap, © CARTO |

Kepatuhan kebijakan Nominatim: maksimal 1 permintaan per detik untuk seluruh aplikasi, User-Agent
khusus PANJU, hasil pencarian di-cache 7 hari, tanpa *autocomplete*, dan atribusi OSM ditampilkan.

Kepatuhan kebijakan ubin OpenStreetMap (untuk kulit relief 3D): ±16–30 ubin per lokasi, hanya saat
tampilan 3D dengan relief dibuka, User-Agent PANJU, maksimal 2 unduhan bersamaan, hasil di-cache
1 hari, atribusi ditampilkan.

Penggunaan Earth Engine dibatasi untuk menghemat kuota Community Tier: radius maks. 1000 m
(3D maks. 500 m), hasil di-cache, statistik wilayah disimpan, tren/3D hanya dihitung bila diminta,
perbandingan maks. 8 lokasi.

## 8. Struktur folder

```
PANJU/
├── app.py                  # antarmuka Streamlit (sidebar + 4 tab)
├── panju/
│   ├── analisis.py         # semua perhitungan Earth Engine (NDVI, skor, wilayah, tren, 3D)
│   ├── geocoding.py        # Nominatim + pembatas 1 permintaan/detik + cache
│   ├── simpanan.py         # penyimpanan statistik kabupaten/kota (JSON)
│   ├── petadasar.py        # merangkai ubin OSM + NDVI menjadi kulit relief 3D
│   ├── tampilan.py         # gaya visual: warna, CSS, nama aplikasi, format angka Indonesia
│   └── konfigurasi.py      # ID project, pilihan radius/tahun, batas-batas
├── data/statistik_wilayah.json   # hasil statistik wilayah yang sudah dihitung
├── .streamlit/config.toml  # pengaturan tampilan Streamlit
├── requirements.txt
├── setup_venv.bat          # instalasi
├── autentikasi_ee.bat      # login Earth Engine
└── jalankan.bat            # menjalankan aplikasi
```

## 9. Deploy ke Streamlit Community Cloud (opsional)

Token login lokal tidak ikut ke server, jadi diperlukan *service account*:

1. Di Google Cloud Console (project Anda): buat *service account*, beri peran
   **Earth Engine Resource Viewer** (atau Writer) dan **Service Usage Consumer**, lalu buat kunci JSON.
2. Daftarkan email service account itu di project Earth Engine yang sama.
3. Unggah kode ke GitHub (berkas kunci **jangan** ikut di-commit; `.gitignore` sudah mengabaikannya).
4. Di Streamlit Community Cloud → *App settings* → *Secrets*, isi:

   ```toml
   ee_project = "panju-app"

   [ee_service_account]
   type = "service_account"
   project_id = "panju-app"
   private_key_id = "..."
   private_key = "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n"
   client_email = "nama@panju-app.iam.gserviceaccount.com"
   client_id = "..."
   token_uri = "https://oauth2.googleapis.com/token"
   ```

   Untuk uji lokal dengan service account, isi yang sama boleh ditaruh di
   `.streamlit/secrets.toml` (sudah diabaikan git).

## 10. Pemecahan masalah

| Gejala | Penyebab & solusi |
|---|---|
| `setup_venv.bat`: *Python 3.12 tidak ditemukan* | Instal Python 3.12 (`py install 3.12`), lalu ulangi. |
| *Gagal terhubung ke Google Earth Engine* | Jalankan `autentikasi_ee.bat`; pastikan `EE_PROJECT` benar dan project terdaftar Earth Engine. |
| *Alamat tidak ditemukan* | Tulis lebih umum (nama jalan + kota) atau pakai **Klik peta**. |
| Skor "Tidak ada piksel bebas awan" | Pilih tahun lain di sidebar. |
| Peta NDVI muncul bertahap | Normal; ubin peta dihitung Earth Engine saat diminta. |
| Rata-rata kabupaten lama dihitung | Normal untuk perhitungan pertama wilayah luas; berikutnya tersimpan. |
