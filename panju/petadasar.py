"""Peta dasar sebagai satu gambar untuk kulit relief 3D.

Ubin standar OpenStreetMap untuk kotak area diunduh, dirangkai, dan dipotong tepat pada
batasnya (proyeksi Web Mercator), lalu dapat ditumpangi gambar NDVI.

Kepatuhan kebijakan ubin OSMF (https://operations.osmfoundation.org/policies/tiles/):
pemakaian ringan (±16–30 ubin per lokasi, hanya saat pengguna membuka tampilan 3D dengan
relief), User-Agent yang mengidentifikasi PANJU, maksimal 2 unduhan bersamaan, hasil
di-cache oleh aplikasi, dan atribusi © kontributor OpenStreetMap ditampilkan.
(Ubin raster CARTO tidak dipakai karena kini meminta kunci API untuk akses di luar browser.)
"""

from __future__ import annotations

import io
import math
from concurrent.futures import ThreadPoolExecutor

import requests
from PIL import Image

from panju import konfigurasi as cfg

URL_UBIN = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
UKURAN_UBIN = 256
ATRIBUSI = "Peta dasar di permukaan relief: © kontributor OpenStreetMap"


class GalatUbin(OSError):
    """Ubin peta tidak valid (mis. gambar pengganti dari server)."""


def _piksel_global(lon: float, lat: float, zoom: int) -> tuple[float, float]:
    """Koordinat piksel global Web Mercator pada zoom tertentu."""
    n = 2**zoom * UKURAN_UBIN
    x = (lon + 180.0) / 360.0 * n
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def _unduh(z: int, x: int, y: int) -> Image.Image:
    url = URL_UBIN.format(z=z, x=x, y=y)
    resp = requests.get(url, headers={"User-Agent": cfg.NOMINATIM_USER_AGENT}, timeout=30)
    resp.raise_for_status()
    gambar = Image.open(io.BytesIO(resp.content)).convert("RGB")
    if gambar.size != (UKURAN_UBIN, UKURAN_UBIN):
        raise GalatUbin(f"ubin {z}/{x}/{y} berukuran {gambar.size}, bukan ubin peta yang valid")
    return gambar


def rangkai_peta(batas: list[float], lebar_maks: int = 1200) -> bytes:
    """PNG peta dasar untuk batas [barat, selatan, timur, utara]."""
    barat, selatan, timur, utara = batas
    # Zoom terbesar yang lebarnya masih <= lebar_maks piksel.
    zoom = 18
    while zoom > 10:
        x0, _ = _piksel_global(barat, utara, zoom)
        x1, _ = _piksel_global(timur, selatan, zoom)
        if x1 - x0 <= lebar_maks:
            break
        zoom -= 1
    x0, y0 = _piksel_global(barat, utara, zoom)
    x1, y1 = _piksel_global(timur, selatan, zoom)
    ubin_x = range(int(x0 // UKURAN_UBIN), int(x1 // UKURAN_UBIN) + 1)
    ubin_y = range(int(y0 // UKURAN_UBIN), int(y1 // UKURAN_UBIN) + 1)
    daftar = [(tx, ty) for ty in ubin_y for tx in ubin_x]

    with ThreadPoolExecutor(max_workers=2) as eksekutor:
        gambar = list(eksekutor.map(lambda t: _unduh(zoom, *t), daftar))

    kanvas = Image.new("RGB", (len(ubin_x) * UKURAN_UBIN, len(ubin_y) * UKURAN_UBIN))
    for (tx, ty), g in zip(daftar, gambar):
        kanvas.paste(g, ((tx - ubin_x.start) * UKURAN_UBIN, (ty - ubin_y.start) * UKURAN_UBIN))
    ox, oy = ubin_x.start * UKURAN_UBIN, ubin_y.start * UKURAN_UBIN
    potong = kanvas.crop((round(x0 - ox), round(y0 - oy), round(x1 - ox), round(y1 - oy)))
    keluaran = io.BytesIO()
    potong.save(keluaran, format="PNG")
    return keluaran.getvalue()


def tumpuk(peta_png: bytes, alas_png: bytes | None, ketebalan: float) -> bytes:
    """Tumpangkan gambar alas (NDVI/area hijau, boleh transparan) di atas peta dasar.

    ketebalan 0–1 = tingkat kepekatan alas. Alas diperbesar tanpa penghalusan agar piksel
    10 m Sentinel-2 tetap terlihat apa adanya.
    """
    peta = Image.open(io.BytesIO(peta_png)).convert("RGBA")
    if alas_png is not None and ketebalan > 0:
        alas = Image.open(io.BytesIO(alas_png)).convert("RGBA").resize(peta.size, Image.NEAREST)
        alfa = alas.getchannel("A").point(lambda a: round(a * ketebalan))
        alas.putalpha(alfa)
        peta = Image.alpha_composite(peta, alas)
    keluaran = io.BytesIO()
    peta.convert("RGB").save(keluaran, format="JPEG", quality=88)
    return keluaran.getvalue()
