"""Gaya visual PANJU: warna, CSS, nama aplikasi, format angka, dan kartu metrik."""

from __future__ import annotations

import re

import streamlit as st

# Tema gelap. Semua TEKS hijau memakai satu warna yang sama dengan nama PANJU.
WARNA = {
    "hijau": "#97C459",       # nama aplikasi & semua teks hijau
    "hijau_muda": "#639922",  # elemen non-teks: seri/batang data lokasi, kontrol
    "abu": "#B4B2A9",         # seri pembanding (kabupaten/kota)
    "abu_terang": "#D3D1C7",  # penanda rata-rata kota di grafik batang
    "bata": "#F0997B",        # teks selisih negatif (terbaca di latar gelap)
    "biru": "#378ADD",        # radius & titik lokasi
    "latar_kartu": "#2A2A27",
    "teks_redup": "#A8A79F",
}

_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Serif+Display&display=swap');
div.panju-nama {{ font-family: 'DM Serif Display', Georgia, serif !important; font-size: 2.6rem !important;
  line-height: 1; color: {WARNA['hijau']}; margin: 0; }}
div.panju-tagline {{ font-size: 0.85rem !important; color: {WARNA['teks_redup']}; margin: 0.35rem 0 0.75rem; }}
[data-testid="stMetric"] {{ background: {WARNA['latar_kartu']}; border-radius: 8px; padding: 0.6rem 0.9rem; }}
[data-testid="stMetricValue"] {{ font-size: 1.7rem; }}
[class*="st-key-warna-hijau"] [data-testid="stMetricValue"] {{ color: {WARNA['hijau']}; }}
[class*="st-key-warna-bata"] [data-testid="stMetricValue"] {{ color: {WARNA['bata']}; }}
.panju-sumber {{ font-size: 0.75rem; color: {WARNA['teks_redup']}; }}
</style>
"""


def pasang_gaya() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def nama_aplikasi() -> None:
    st.markdown('<div class="panju-nama">PANJU</div><div class="panju-tagline">Cek hijau lingkungan rumah</div>',
                unsafe_allow_html=True)


def angka(x: float, desimal: int = 1, tanda: bool = False) -> str:
    """Angka berformat Indonesia: koma desimal, tanda minus tipografis."""
    teks = f"{x:+.{desimal}f}" if tanda else f"{x:.{desimal}f}"
    return teks.replace("-", "−").replace(".", ",")


def ribuan(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".")


def metrik(kolom, label: str, nilai: str, bantuan: str | None = None, warna: str | None = None,
           kunci: str | None = None) -> None:
    """Kartu metrik berlabel; warna ("hijau"/"bata") mewarnai nilainya lewat CSS."""
    with kolom:
        if warna:
            slug = kunci or re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
            with st.container(key=f"warna-{warna}-{slug}"):
                st.metric(label, nilai, help=bantuan)
        else:
            st.metric(label, nilai, help=bantuan)
