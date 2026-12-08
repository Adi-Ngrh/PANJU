"""Pengaturan umum PANJU. Tidak boleh berisi kredensial apa pun."""

# ID Google Cloud project yang terdaftar Earth Engine (nonkomersial).
# Bisa ditimpa lewat st.secrets["ee_project"].
EE_PROJECT = "panju-app"

# Identitas aplikasi untuk Nominatim (wajib menurut kebijakan penggunaan OSMF).
NOMINATIM_USER_AGENT = (
    "PANJU/0.1 (aplikasi tugas kuliah Teknologi Geospasial: cek kehijauan lingkungan rumah)"
)
NOMINATIM_JEDA_DETIK = 1.0  # maksimal 1 permintaan per detik untuk seluruh aplikasi
NOMINATIM_CACHE_DETIK = 7 * 24 * 3600

# Pilihan analisis
RADIUS_PILIHAN = [300, 500, 1000]  # meter
RADIUS_DEFAULT = 500
AMBANG_NDVI_DEFAULT = 0.3
# Rentang tahun ditentukan otomatis saat aplikasi berjalan dari data yang benar-benar tersedia
# di Earth Engine (lihat analisis.rentang_tahun): tahun akhir = tahun lengkap terakhir,
# rentang = PANJANG_TREN tahun, tidak lebih awal dari TAHUN_AWAL_MIN.
TAHUN_AWAL_MIN = 2019  # Sentinel-2 SR di Indonesia lengkap mulai 2019
PANJANG_TREN = 10  # tahun
TAHUN_AKHIR_CADANGAN = 2025  # dipakai bila pengecekan ke Earth Engine gagal
# Nilai aktif; diisi ulang oleh app.py saat aplikasi berjalan.
TAHUN_AKHIR = TAHUN_AKHIR_CADANGAN
TAHUN_AWAL = max(TAHUN_AWAL_MIN, TAHUN_AKHIR - PANJANG_TREN + 1)
MAKS_BANDING = 8  # batas lokasi di tab Bandingkan (menghemat kuota Earth Engine)

# Batas kasar wilayah Indonesia (untuk peringatan input koordinat)
BATAS_INDONESIA = {"lat_min": -11.5, "lat_max": 6.5, "lon_min": 94.5, "lon_max": 141.5}

# Pusat peta awal (Indonesia)
PUSAT_AWAL = (-2.5, 118.0)
ZOOM_AWAL = 5
