# PANJU

Aplikasi web untuk mengecek seberapa hijau lingkungan di sekitar sebuah alamat di Indonesia,
berdasarkan citra satelit Sentinel-2 yang diolah di Google Earth Engine.

Versi daring: https://panju-app.streamlit.app/

Masukkan alamat (atau klik peta), lalu PANJU menampilkan persentase luas hijau dalam radius
tertentu, perbandingannya dengan kabupaten/kota setempat, tren dari tahun ke tahun, perbandingan
beberapa lokasi, dan tampilan bangunan 3D.

Dibuat untuk Tugas Pengganti UAS mata kuliah Teknologi Geospasial.

## Menjalankan di komputer sendiri

Butuh Windows, Python 3.12, dan akun Google Earth Engine (nonkomersial).

1. Jalankan `setup_venv.bat` untuk memasang library.
2. Jalankan `autentikasi_ee.bat` untuk login ke Earth Engine (cukup sekali).
   Jika memakai project Google Cloud lain, ganti `EE_PROJECT` di `panju/konfigurasi.py`.
3. Jalankan `jalankan.bat`, lalu buka http://localhost:8501.

## Sumber data

Sentinel-2 dan Cloud Score+ (Copernicus, Google), batas wilayah FAO GAUL 2025,
Google Open Buildings, FABDEM, serta pencarian alamat dan peta dari © kontributor OpenStreetMap.
