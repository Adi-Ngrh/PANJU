"""Penyimpanan lokal hasil statistik kabupaten/kota (berkas JSON di folder data/).

Statistik satu kabupaten/kota per tahun cukup dihitung sekali di Earth Engine,
lalu dipakai ulang oleh semua pengguna dan setelah aplikasi dijalankan ulang.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

BERKAS = Path(__file__).resolve().parent.parent / "data" / "statistik_wilayah.json"
# Naikkan versi bila metode perhitungan berubah agar data lama tidak terpakai.
VERSI_METODE = "v1"

_kunci = threading.Lock()


def _baca_semua() -> dict:
    try:
        return json.loads(BERKAS.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def kunci_wilayah(kode: int, tahun: int) -> str:
    return f"{VERSI_METODE}_{kode}_{tahun}"


def baca(kunci: str) -> dict | None:
    with _kunci:
        return _baca_semua().get(kunci)


def simpan(kunci: str, nilai: dict) -> None:
    with _kunci:
        data = _baca_semua()
        data[kunci] = nilai
        BERKAS.parent.mkdir(parents=True, exist_ok=True)
        sementara = BERKAS.with_suffix(".tmp")
        sementara.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        sementara.replace(BERKAS)
