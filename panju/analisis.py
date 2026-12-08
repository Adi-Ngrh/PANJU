"""Analisis kehijauan dengan Google Earth Engine (tanpa ketergantungan Streamlit).

NDVI = (NIR - Merah) / (NIR + Merah) = (B8 - B4) / (B8 + B4) pada Sentinel-2.
Komposit tahunan = median NDVI dari citra satu tahun (citra dengan awan >= 70%
dilewati) setelah piksel berawan/berbayang dibuang dengan Cloud Score+.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone

import ee

KOLEKSI_S2 = "COPERNICUS/S2_SR_HARMONIZED"
KOLEKSI_CS_PLUS = "GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED"
# Batas administrasi tingkat 2 (kabupaten/kota) FAO GAUL 2025: 514 fitur untuk Indonesia.
KOLEKSI_ADMIN = "FAO/GAUL/2025/level2"

MAKS_AWAN_CITRA = 70  # lewati citra yang >= 70% berawan (hemat komputasi, hampir tanpa data)
AMBANG_CS = 0.60  # cs_cdf >= 0.6 dianggap piksel cerah (rekomendasi Google)
SKALA_M = 10  # resolusi band B4/B8 Sentinel-2

# Statistik seluruh kabupaten/kota dibatasi ~1 juta piksel (menghemat kuota EECU);
# wilayah luas dihitung pada resolusi lebih kasar.
MAKS_PIKSEL_WILAYAH = 1e6
# Histogram NDVI: 40 kelas selebar 0,05 dari -1 sampai 1, sehingga persentase hijau
# untuk ambang kelipatan 0,05 bisa dihitung ulang tanpa memanggil Earth Engine.
HIST_MIN, HIST_MAKS, HIST_KELAS = -1.0, 1.0, 40

VIS_NDVI = {
    "min": -0.1,
    "max": 0.8,
    "palette": ["#8c510a", "#d8b365", "#f6e8c3", "#d9ef8b", "#91cf60", "#1a9850", "#00441b"],
}


def inisialisasi(project: str, service_account: dict | None = None) -> None:
    """Menghubungkan ke Earth Engine.

    Tanpa service_account: memakai token login lokal (earthengine authenticate).
    Dengan service_account (isi kunci JSON dari st.secrets): untuk deploy.
    """
    if service_account:
        kredensial = ee.ServiceAccountCredentials(
            service_account["client_email"], key_data=json.dumps(dict(service_account))
        )
        ee.Initialize(kredensial, project=project)
    else:
        ee.Initialize(project=project)


def _koleksi_s2(wilayah: ee.Geometry, tahun) -> ee.ImageCollection:
    """Citra Sentinel-2 SR satu tahun yang menyentuh wilayah (citra sangat berawan dilewati)."""
    awal = ee.Date.fromYMD(tahun, 1, 1)
    return (
        ee.ImageCollection(KOLEKSI_S2)
        .filterBounds(wilayah)
        .filterDate(awal, awal.advance(1, "year"))
        .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", MAKS_AWAN_CITRA))
    )


def tanggal_data_terbaru(hari_ke_belakang: int = 120) -> str | None:
    """Tanggal (YYYY-MM-DD) data terbaru yang lengkap untuk analisis di wilayah Indonesia.

    Diambil yang lebih lama antara citra Sentinel-2 SR terbaru dan Cloud Score+ terbaru,
    karena keduanya dibutuhkan. Hanya memeriksa metadata (murah), dalam `hari_ke_belakang`
    hari terakhir. None bila tidak ada data dalam rentang itu.
    """
    indonesia = ee.Geometry.Rectangle([94.5, -11.5, 141.5, 6.5])
    akhir = ee.Date(datetime.now(timezone.utc).isoformat())
    awal = akhir.advance(-hari_ke_belakang, "day")
    terbaru = [
        ee.ImageCollection(k).filterBounds(indonesia).filterDate(awal, akhir)
        .aggregate_max("system:time_start")
        for k in (KOLEKSI_S2, KOLEKSI_CS_PLUS)
    ]
    hasil = ee.List(terbaru).getInfo()
    if any(h is None for h in hasil):
        return None
    return datetime.fromtimestamp(min(hasil) / 1000, timezone.utc).date().isoformat()


def rentang_tahun(tanggal_terbaru: str | None, awal_min: int, panjang: int,
                  akhir_cadangan: int) -> tuple[int, int]:
    """(tahun_awal, tahun_akhir) untuk analisis.

    Sebuah tahun dianggap lengkap bila data sudah ada sampai tahun berikutnya; jadi
    tahun_akhir = tahun data terbaru − 1. Tanpa informasi data, dipakai akhir_cadangan.
    """
    akhir = int(tanggal_terbaru[:4]) - 1 if tanggal_terbaru else akhir_cadangan
    return max(awal_min, akhir - panjang + 1), akhir


def komposit_ndvi(wilayah: ee.Geometry, tahun: int) -> tuple[ee.Image, ee.Number]:
    """Komposit median NDVI satu tahun dan jumlah citra Sentinel-2 yang dipakai."""
    awal = ee.Date.fromYMD(tahun, 1, 1)
    akhir = awal.advance(1, "year")
    s2 = _koleksi_s2(wilayah, tahun)
    cs = ee.ImageCollection(KOLEKSI_CS_PLUS).filterBounds(wilayah).filterDate(awal, akhir)

    def ndvi_cerah(img: ee.Image) -> ee.Image:
        cerah = img.select("cs_cdf").gte(AMBANG_CS)
        return img.normalizedDifference(["B8", "B4"]).rename("NDVI").updateMask(cerah)

    koleksi = s2.linkCollection(cs, ["cs_cdf"]).map(ndvi_cerah)
    return koleksi.median().rename("NDVI"), s2.size()


def skor_banyak(titik: list[tuple[float, float]], radius_m: int, ambang: float,
                tahun: int) -> list[dict]:
    """Skor kehijauan untuk beberapa titik (lat, lon) sekaligus dalam satu permintaan.

    Untuk tiap titik, dalam lingkaran radius_m:
    - persen_hijau: persentase piksel ber-NDVI >= ambang (dari piksel yang valid)
    - ndvi_rata: NDVI rata-rata
    - piksel_valid: jumlah piksel 10 m yang punya data cerah
    - cakupan_persen: piksel_valid dibanding perkiraan jumlah piksel dalam lingkaran
    - jumlah_citra: jumlah citra Sentinel-2 yang menyentuh lingkaran
    Median dihitung per piksel, jadi hasilnya sama dengan menghitung tiap titik terpisah.
    """
    fc = ee.FeatureCollection([
        ee.Feature(ee.Geometry.Point([lon, lat]).buffer(radius_m), {"idx": i})
        for i, (lat, lon) in enumerate(titik)
    ])
    ndvi, _ = komposit_ndvi(fc.geometry(), tahun)
    citra = ndvi.addBands(ndvi.gte(ambang).rename("hijau"))
    stat = citra.reduceRegions(
        collection=fc,
        reducer=ee.Reducer.mean().combine(ee.Reducer.count(), sharedInputs=True),
        scale=SKALA_M,
    ).map(lambda f: f.set("jumlah_citra", _koleksi_s2(f.geometry(), tahun).size()))
    baris = {
        int(f["properties"]["idx"]): f["properties"]
        for f in stat.map(lambda f: f.setGeometry(None)).getInfo()["features"]
    }

    perkiraan_total = math.pi * radius_m**2 / (SKALA_M**2)
    keluaran = []
    for i in range(len(titik)):
        p = baris.get(i, {})
        piksel_valid = int(p.get("NDVI_count") or 0)
        keluaran.append({
            "persen_hijau": None if p.get("hijau_mean") is None else 100.0 * p["hijau_mean"],
            "ndvi_rata": p.get("NDVI_mean"),
            "piksel_valid": piksel_valid,
            "cakupan_persen": min(100.0, 100.0 * piksel_valid / perkiraan_total),
            "jumlah_citra": int(p.get("jumlah_citra") or 0),
        })
    return keluaran


def hitung_skor(lat: float, lon: float, radius_m: int, ambang: float, tahun: int) -> dict:
    """Skor kehijauan satu titik (lihat skor_banyak)."""
    return skor_banyak([(lat, lon)], radius_m, ambang, tahun)[0]


def tren_skor(lat: float, lon: float, radius_m: int, ambang: float,
              tahun_awal: int, tahun_akhir: int) -> list[dict]:
    """Skor kehijauan per tahun dalam satu permintaan Earth Engine (dipetakan di server)."""
    area = ee.Geometry.Point([lon, lat]).buffer(radius_m)

    def per_tahun(t):
        t = ee.Number(t).int()
        ndvi, jumlah_citra = komposit_ndvi(area, t)
        stat = ndvi.addBands(ndvi.gte(ambang).rename("hijau")).reduceRegion(
            reducer=ee.Reducer.mean().combine(ee.Reducer.count(), sharedInputs=True),
            geometry=area,
            scale=SKALA_M,
            maxPixels=int(1e8),
        )
        return ee.Dictionary({
            "tahun": t,
            "hijau": stat.get("hijau_mean", None),
            "ndvi": stat.get("NDVI_mean", None),
            "piksel_valid": stat.get("NDVI_count", 0),
            "jumlah_citra": jumlah_citra,
        })

    hasil = ee.List.sequence(tahun_awal, tahun_akhir).map(per_tahun).getInfo()
    perkiraan_total = math.pi * radius_m**2 / (SKALA_M**2)
    keluaran = []
    for h in hasil:
        piksel = int(h.get("piksel_valid") or 0)
        keluaran.append({
            "tahun": int(h["tahun"]),
            "persen_hijau": None if h.get("hijau") is None else 100.0 * h["hijau"],
            "ndvi_rata": h.get("ndvi"),
            "jumlah_citra": int(h["jumlah_citra"]),
            "cakupan_persen": min(100.0, 100.0 * piksel / perkiraan_total),
        })
    return keluaran


def kemiringan_tren(tahun: list[int], nilai: list[float]) -> float | None:
    """Kemiringan regresi linear kuadrat terkecil (satuan nilai per tahun)."""
    pasangan = [(t, v) for t, v in zip(tahun, nilai) if v is not None]
    if len(pasangan) < 3:
        return None
    n = len(pasangan)
    rt = sum(t for t, _ in pasangan) / n
    rv = sum(v for _, v in pasangan) / n
    penyebut = sum((t - rt) ** 2 for t, _ in pasangan)
    return sum((t - rt) * (v - rv) for t, v in pasangan) / penyebut


# ---------------------------------------------------------------- Kabupaten/kota
def cari_wilayah(lat: float, lon: float) -> dict | None:
    """Kabupaten/kota (GAUL 2025) yang memuat titik; None bila titik di laut/luar data."""
    fitur = ee.FeatureCollection(KOLEKSI_ADMIN).filterBounds(ee.Geometry.Point([lon, lat])).first()
    info = ee.Algorithms.If(
        fitur,
        ee.Dictionary({
            "kode": ee.Feature(fitur).get("GAUL2_CODE"),
            "nama": ee.Feature(fitur).get("GAUL2_NAME"),
            "provinsi": ee.Feature(fitur).get("GAUL1_NAME"),
            "luas_km2": ee.Feature(fitur).geometry().area(100).divide(1e6),
        }),
        None,
    ).getInfo()
    if not info:
        return None
    nama = info["nama"]
    # GAUL menulis kabupaten tanpa awalan, sedangkan kota diawali "Kota".
    info["nama_lengkap"] = nama if nama.lower().startswith("kota") else f"Kabupaten {nama}"
    info["kode"] = int(info["kode"])
    return info


def skala_wilayah(luas_km2: float) -> int:
    """Resolusi (meter, kelipatan 10) agar jumlah piksel <= MAKS_PIKSEL_WILAYAH."""
    skala = math.sqrt(luas_km2 * 1e6 / MAKS_PIKSEL_WILAYAH)
    return max(SKALA_M, int(math.ceil(skala / 10.0)) * 10)


def statistik_wilayah(kode: int, luas_km2: float, tahun: int) -> dict:
    """Histogram NDVI & NDVI rata-rata seluruh kabupaten/kota untuk satu tahun.

    Hasilnya tidak bergantung ambang, sehingga bisa disimpan dan dipakai ulang.
    """
    wilayah = ee.FeatureCollection(KOLEKSI_ADMIN).filter(ee.Filter.eq("GAUL2_CODE", kode)).geometry()
    ndvi, jumlah_citra = komposit_ndvi(wilayah, tahun)
    skala = skala_wilayah(luas_km2)
    reducer = ee.Reducer.fixedHistogram(HIST_MIN, HIST_MAKS, HIST_KELAS).combine(
        ee.Reducer.mean(), sharedInputs=True
    )
    stat = ndvi.reduceRegion(
        reducer=reducer, geometry=wilayah, scale=skala, maxPixels=int(1e9), tileScale=4
    )
    hasil = ee.Dictionary({"stat": stat, "jumlah_citra": jumlah_citra}).getInfo()
    s = hasil["stat"]
    return {
        # daftar [batas_bawah_kelas, jumlah_piksel]
        "histogram": [[round(b, 4), c] for b, c in (s.get("NDVI_histogram") or [])],
        "ndvi_rata": s.get("NDVI_mean"),
        "skala_m": skala,
        "jumlah_citra": int(hasil["jumlah_citra"]),
    }


def persen_hijau_histogram(histogram: list, ambang: float) -> float | None:
    """Persentase piksel dengan NDVI >= ambang, dihitung dari histogram."""
    total = sum(c for _, c in histogram)
    if total <= 0:
        return None
    hijau = sum(c for b, c in histogram if b >= ambang - 1e-6)
    return 100.0 * hijau / total


# ---------------------------------------------------------------- Bangunan 3D
KOLEKSI_BANGUNAN = "GOOGLE/Research/open-buildings/v3/polygons"
KOLEKSI_TINGGI = "GOOGLE/Research/open-buildings-temporal/v1"
TAHUN_TINGGI = 2023  # data tinggi bangunan tersedia 2016–2023
AMBANG_KEYAKINAN = 0.70  # skor keyakinan minimum poligon (presisi ±85% menurut Google)
MAKS_BANGUNAN = 4000  # batas jumlah poligon yang dikirim ke peta 3D


# DEM "tanah telanjang" (bangunan & pohon sudah dihapus) 30 m: FABDEM (Hawker dkk., 2022),
# aset komunitas Earth Engine (awesome-gee-community-catalog), lisensi CC BY-NC-SA 4.0.
# DSM seperti Copernicus GLO30 tidak dipakai karena sudah memuat tinggi bangunan.
KOLEKSI_DEM = "projects/sat-io/open-datasets/FABDEM"


def _dem(wilayah: ee.Geometry) -> ee.Image:
    """Ketinggian tanah (m dpl) dengan interpolasi bilinear agar permukaannya halus."""
    koleksi = ee.ImageCollection(KOLEKSI_DEM).filterBounds(wilayah)
    return (koleksi.mosaic().setDefaultProjection(koleksi.first().projection())
            .resample("bilinear").rename("z"))


def bangunan_3d(lat: float, lon: float, radius_m: int) -> dict:
    """Poligon bangunan (Open Buildings V3) dalam radius beserta tinggi rata-rata 2023.

    Tinggi diambil dari band building_height Open Buildings 2.5D Temporal
    (rata-rata piksel dalam poligon, skala 4 m). Ketinggian tanah di bawah bangunan
    untuk tampilan relief dibaca dari gambar relief (lihat ketinggian_dari_relief),
    bukan di sini, agar bangunan tepat menempel pada permukaan yang digambar.
    """
    area = ee.Geometry.Point([lon, lat]).buffer(radius_m)
    semua = (ee.FeatureCollection(KOLEKSI_BANGUNAN).filterBounds(area)
             .filter(ee.Filter.gte("confidence", AMBANG_KEYAKINAN)))
    tinggi = (ee.ImageCollection(KOLEKSI_TINGGI).filterBounds(area)
              .filter(ee.Filter.calendarRange(TAHUN_TINGGI, TAHUN_TINGGI, "year"))
              .select("building_height").mosaic())
    dengan_tinggi = tinggi.reduceRegions(
        collection=semua.limit(MAKS_BANGUNAN),
        reducer=ee.Reducer.mean().setOutputs(["tinggi"]),
        scale=4,
    ).select(["tinggi", "area_in_meters"])
    hasil = ee.Dictionary({
        "jumlah": semua.size(),
        "luas_tapak": semua.aggregate_sum("area_in_meters"),
        # FeatureCollection di dalam Dictionary tidak ikut dikirim isinya, jadi diubah ke List.
        "fitur": dengan_tinggi.toList(MAKS_BANGUNAN),
    }).getInfo()

    bangunan = []
    for f in hasil["fitur"]:
        geom = f["geometry"]
        # Poligon sederhana: ambil cincin luar; MultiPolygon dipecah per poligon.
        cincin = ([geom["coordinates"][0]] if geom["type"] == "Polygon"
                  else [p[0] for p in geom["coordinates"]] if geom["type"] == "MultiPolygon" else [])
        t = f["properties"].get("tinggi")
        for c in cincin:
            bangunan.append({"poligon": c, "tinggi": None if t is None else round(float(t), 1),
                             "luas": round(float(f["properties"].get("area_in_meters") or 0), 1)})

    luas_lingkaran = math.pi * radius_m**2
    tinggi_valid = [b["tinggi"] for b in bangunan if b["tinggi"] is not None]
    return {
        "bangunan": bangunan,
        "jumlah": int(hasil["jumlah"]),
        "terpotong": int(hasil["jumlah"]) > MAKS_BANGUNAN,
        "persen_tapak": 100.0 * float(hasil["luas_tapak"] or 0) / luas_lingkaran,
        "tinggi_rata": sum(tinggi_valid) / len(tinggi_valid) if tinggi_valid else None,
        "tinggi_maks": max(tinggi_valid) if tinggi_valid else None,
    }


def relief(lat: float, lon: float, radius_m: int, piksel: int = 256) -> dict:
    """Data relief tanah untuk TerrainLayer deck.gl.

    - url: PNG ketinggian berformat Terrarium (z + 32768 = R*256 + G + B/256), EPSG:3857,
      meliputi kotak yang sama dengan alas NDVI (radius × 1,3).
    - batas: [barat, selatan, timur, utara] kotak tersebut.
    - z_min/z_max: ketinggian minimum/maksimum dalam kotak (m dpl).
    - radius_min/radius_maks/radius_rata: statistik ketinggian dalam lingkaran radius.
    """
    titik = ee.Geometry.Point([lon, lat])
    kotak = titik.buffer(radius_m * 1.3).bounds()
    z = _dem(kotak)
    v = z.add(32768)
    terrarium = ee.Image.cat([
        v.divide(256).floor(), v.floor().mod(256), v.subtract(v.floor()).multiply(256).floor(),
    ]).rename(["r", "g", "b"])
    url = terrarium.visualize(bands=["r", "g", "b"], min=0, max=255).clip(kotak).getThumbURL(
        {"region": kotak, "dimensions": piksel, "format": "png", "crs": "EPSG:3857"}
    )
    minmax = ee.Reducer.minMax()
    info = ee.Dictionary({
        "kotak": z.reduceRegion(minmax, kotak, 30),
        "radius": z.reduceRegion(minmax.combine(ee.Reducer.mean(), sharedInputs=True),
                                 titik.buffer(radius_m), 30),
        "koordinat": kotak.coordinates().get(0),
    }).getInfo()
    bujur = [c[0] for c in info["koordinat"]]
    lintang = [c[1] for c in info["koordinat"]]
    return {
        "url": url,
        "batas": [min(bujur), min(lintang), max(bujur), max(lintang)],
        "z_min": info["kotak"]["z_min"],
        "z_max": info["kotak"]["z_max"],
        "radius_min": info["radius"]["z_min"],
        "radius_maks": info["radius"]["z_max"],
        "radius_rata": info["radius"]["z_mean"],
    }


def _y_mercator(lat: float) -> float:
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def ketinggian_dari_relief(png: bytes, batas: list[float], titik: list[list[float]]) -> list[float]:
    """Ketinggian tanah (m dpl) di titik [[lon, lat], ...], dibaca dari PNG Terrarium.

    PNG berproyeksi Web Mercator meliputi batas [barat, selatan, timur, utara];
    nilai diinterpolasi bilinear antar-piksel sehingga sama dengan permukaan yang digambar.
    """
    import io

    from PIL import Image

    gambar = Image.open(io.BytesIO(png)).convert("RGB")
    lebar, tinggi = gambar.size
    px = gambar.load()
    barat, selatan, timur, utara = batas
    y_utara, y_selatan = _y_mercator(utara), _y_mercator(selatan)

    def z_piksel(i: int, j: int) -> float:
        r, g, b = px[min(max(i, 0), lebar - 1), min(max(j, 0), tinggi - 1)]
        return r * 256 + g + b / 256 - 32768

    hasil = []
    for lon, lat in titik:
        fx = (lon - barat) / (timur - barat) * lebar - 0.5
        fy = (y_utara - _y_mercator(lat)) / (y_utara - y_selatan) * tinggi - 0.5
        i, j = math.floor(fx), math.floor(fy)
        dx, dy = fx - i, fy - j
        hasil.append(
            z_piksel(i, j) * (1 - dx) * (1 - dy) + z_piksel(i + 1, j) * dx * (1 - dy)
            + z_piksel(i, j + 1) * (1 - dx) * dy + z_piksel(i + 1, j + 1) * dx * dy
        )
    return hasil


WARNA_AREA_HIJAU = "#1faa45"


def gambar_ndvi(lat: float, lon: float, radius_m: int, tahun: int, piksel: int = 256,
                jenis: str = "ndvi", ambang: float = 0.3) -> dict:
    """URL gambar PNG (Web Mercator) untuk alas peta 3D beserta batasnya [barat, selatan, timur, utara].

    jenis="ndvi": gradasi NDVI penuh.
    jenis="hijau": hanya piksel NDVI >= ambang (hijau), piksel lain transparan.
    """
    titik = ee.Geometry.Point([lon, lat])
    kotak = titik.buffer(radius_m * 1.3).bounds()
    ndvi, _ = komposit_ndvi(kotak, tahun)
    if jenis == "hijau":
        citra = ndvi.gte(ambang).selfMask().visualize(palette=[WARNA_AREA_HIJAU])
    else:
        citra = ndvi.visualize(**VIS_NDVI)
    url = citra.clip(kotak).getThumbURL(
        {"region": kotak, "dimensions": piksel, "format": "png", "crs": "EPSG:3857"}
    )
    koordinat = kotak.coordinates().get(0).getInfo()
    bujur = [c[0] for c in koordinat]
    lintang = [c[1] for c in koordinat]
    return {"url": url, "batas": [min(bujur), min(lintang), max(bujur), max(lintang)]}


# ---------------------------------------------------------------- Peta
def url_tile(lat: float, lon: float, radius_m: int, ambang: float, tahun: int) -> dict:
    """URL tile XYZ untuk lapisan peta: NDVI (sekitar titik) dan area hijau (dalam radius)."""
    titik = ee.Geometry.Point([lon, lat])
    area = titik.buffer(radius_m)
    area_tampil = titik.buffer(radius_m * 2).bounds()
    ndvi, _ = komposit_ndvi(area_tampil, tahun)

    peta_ndvi = ndvi.clip(area_tampil).getMapId(VIS_NDVI)
    hijau = ndvi.gte(ambang).selfMask().clip(area)
    peta_hijau = hijau.getMapId({"palette": ["#00e676"]})
    return {
        "ndvi": peta_ndvi["tile_fetcher"].url_format,
        "hijau": peta_hijau["tile_fetcher"].url_format,
    }
