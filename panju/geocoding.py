"""Geocoding alamat dengan Nominatim (OpenStreetMap).

Mematuhi kebijakan penggunaan Nominatim:
- maksimal 1 permintaan per detik untuk SELURUH aplikasi (kunci global antar-sesi),
- User-Agent khusus yang mengidentifikasi PANJU,
- hasil pencarian di-cache sehingga kueri yang sama tidak dikirim ulang,
- pencarian hanya saat pengguna menekan tombol (tanpa autocomplete).
"""

from __future__ import annotations

import threading
import time

import streamlit as st
from geopy.exc import GeopyError
from geopy.geocoders import Nominatim

from panju import konfigurasi as cfg


class GalatGeocoding(Exception):
    """Kesalahan saat menghubungi layanan geocoding."""


@st.cache_resource
def _layanan() -> dict:
    """Satu objek geocoder dan satu kunci untuk seluruh proses Streamlit."""
    return {
        "geocoder": Nominatim(user_agent=cfg.NOMINATIM_USER_AGENT, timeout=10),
        "kunci": threading.Lock(),
        "terakhir": [0.0],
    }


def _normalisasi(kueri: str) -> str:
    return " ".join(kueri.strip().lower().split())


@st.cache_data(ttl=cfg.NOMINATIM_CACHE_DETIK, show_spinner=False)
def _cari_tercache(kueri_normal: str) -> list[dict]:
    layanan = _layanan()
    # Kunci dipegang selama permintaan berlangsung agar permintaan berurutan
    # dan selalu berjarak minimal NOMINATIM_JEDA_DETIK.
    with layanan["kunci"]:
        sisa = cfg.NOMINATIM_JEDA_DETIK - (time.monotonic() - layanan["terakhir"][0])
        if sisa > 0:
            time.sleep(sisa)
        try:
            hasil = layanan["geocoder"].geocode(
                kueri_normal,
                exactly_one=False,
                limit=5,
                country_codes="id",
                language="id",
                addressdetails=False,
            )
        except GeopyError as e:
            raise GalatGeocoding(str(e)) from e
        finally:
            layanan["terakhir"][0] = time.monotonic()

    return [
        {
            "label": h.address,
            "lat": float(h.latitude),
            "lon": float(h.longitude),
            # addresstype menunjukkan tingkat ketelitian (mis. house, road, village)
            "jenis": h.raw.get("addresstype") or h.raw.get("type", "-"),
        }
        for h in (hasil or [])
    ]


def cari_alamat(kueri: str) -> list[dict]:
    """Mengembalikan hingga 5 kandidat lokasi di Indonesia untuk sebuah alamat."""
    kueri_normal = _normalisasi(kueri)
    if len(kueri_normal) < 3:
        return []
    return _cari_tercache(kueri_normal)
