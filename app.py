"""PANJU — Cek Hijau Lingkungan Rumah (antarmuka Streamlit).

Jalankan: .venv\\Scripts\\python.exe -m streamlit run app.py
"""

from __future__ import annotations

import math
from contextlib import nullcontext

import base64

import altair as alt
import ee
import folium
import pandas as pd
import pydeck as pdk
import requests
import streamlit as st
from streamlit_folium import st_folium

from panju import analisis, petadasar, simpanan
from panju import konfigurasi as cfg
from panju import tampilan as tp
from panju.geocoding import GalatGeocoding, cari_alamat
from panju.tampilan import angka, metrik, ribuan

st.set_page_config(page_title="PANJU — Cek hijau lingkungan rumah", page_icon=":material/eco:",
                   layout="wide")
tp.pasang_gaya()


# ---------------------------------------------------------------- Earth Engine
def _baca_rahasia(kunci: str):
    """Membaca st.secrets tanpa galat bila secrets.toml tidak ada."""
    try:
        return st.secrets.get(kunci)
    except Exception:
        return None


@st.cache_resource(show_spinner="Menghubungkan ke Google Earth Engine...")
def siapkan_ee() -> str:
    project = _baca_rahasia("ee_project") or cfg.EE_PROJECT
    analisis.inisialisasi(project, _baca_rahasia("ee_service_account"))
    return project


# Hasil Earth Engine di-cache agar lokasi & pengaturan yang sama tidak dihitung ulang
# (menghemat kuota EECU). Koordinat dibulatkan ke 5 desimal (~1 m).
@st.cache_data(ttl=3600, show_spinner=False)
def skor_tercache(lat: float, lon: float, radius: int, ambang: float, tahun: int) -> dict:
    return analisis.hitung_skor(lat, lon, radius, ambang, tahun)


@st.cache_data(ttl=3600, show_spinner=False)
def tile_tercache(lat: float, lon: float, radius: int, ambang: float, tahun: int) -> dict:
    return analisis.url_tile(lat, lon, radius, ambang, tahun)


@st.cache_data(ttl=3600, show_spinner=False)
def skor_banyak_tercache(titik: tuple, radius: int, ambang: float, tahun: int) -> list[dict]:
    return analisis.skor_banyak(list(titik), radius, ambang, tahun)


@st.cache_data(ttl=3600, show_spinner=False)
def tren_tercache(lat: float, lon: float, radius: int, ambang: float, awal: int, akhir: int) -> list[dict]:
    return analisis.tren_skor(lat, lon, radius, ambang, awal, akhir)


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def data_terbaru_tercache() -> str | None:
    """Tanggal data Sentinel-2/Cloud Score+ terbaru di Indonesia; diperiksa ulang tiap hari."""
    try:
        return analisis.tanggal_data_terbaru()
    except ee.EEException:
        return None


@st.cache_data(ttl=3600, show_spinner=False)
def bangunan_tercache(lat: float, lon: float, radius: int) -> dict:
    return analisis.bangunan_3d(lat, lon, radius)


@st.cache_data(ttl=3600, show_spinner=False)
def alas_ndvi_tercache(lat: float, lon: float, radius: int, tahun: int, jenis: str,
                       ambang: float) -> dict:
    """Gambar alas peta 3D, disematkan sebagai data URI (tidak bergantung URL sementara)."""
    g = analisis.gambar_ndvi(lat, lon, radius, tahun, jenis=jenis, ambang=ambang)
    resp = requests.get(g["url"], timeout=120)
    resp.raise_for_status()
    return {"gambar": "data:image/png;base64," + base64.b64encode(resp.content).decode("ascii"),
            "png": resp.content, "batas": g["batas"]}


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def peta_dasar_tercache(batas: tuple) -> bytes:
    """Peta dasar (ubin CARTO Voyager) untuk kulit relief; di-cache 1 hari agar ubin tidak diunduh ulang."""
    return petadasar.rangkai_peta(list(batas))


@st.cache_data(ttl=3600, show_spinner=False, max_entries=20)
def kulit_relief_tercache(peta_png: bytes, alas_png: bytes | None, ketebalan: int) -> str:
    """Peta dasar + alas NDVI (kepekatan sesuai slider) sebagai data URI JPEG."""
    jpg = petadasar.tumpuk(peta_png, alas_png, ketebalan / 100)
    return "data:image/jpeg;base64," + base64.b64encode(jpg).decode("ascii")


@st.cache_data(ttl=3600, show_spinner=False)
def relief_tercache(lat: float, lon: float, radius: int) -> dict:
    """Relief tanah (DEM FABDEM) sebagai PNG Terrarium: data URI untuk peta + byte untuk membaca ketinggian."""
    r = analisis.relief(lat, lon, radius)
    resp = requests.get(r.pop("url"), timeout=120)
    resp.raise_for_status()
    r["png"] = resp.content
    r["gambar"] = "data:image/png;base64," + base64.b64encode(resp.content).decode("ascii")
    return r


@st.cache_data(ttl=None, show_spinner=False)
def wilayah_tercache(lat: float, lon: float) -> dict | None:
    return analisis.cari_wilayah(lat, lon)


def statistik_wilayah(wilayah: dict, tahun: int) -> dict:
    """Ambil statistik kabupaten/kota dari berkas lokal; hitung di Earth Engine bila belum ada."""
    kunci = simpanan.kunci_wilayah(wilayah["kode"], tahun)
    stat = simpanan.baca(kunci)
    if stat is None:
        stat = analisis.statistik_wilayah(wilayah["kode"], wilayah["luas_km2"], tahun)
        stat["nama"] = wilayah["nama_lengkap"]
        stat["provinsi"] = wilayah["provinsi"]
        simpanan.simpan(kunci, stat)
    return stat


def jenis_wilayah(wilayah: dict) -> str:
    return "kota" if wilayah["nama_lengkap"].lower().startswith("kota") else "kabupaten"


def tampilkan_perbandingan_kota(lokasi: dict, skor: dict, ambang: float, tahun: int) -> None:
    """Bandingkan persentase luas hijau alamat dengan seluruh kabupaten/kota."""
    try:
        wilayah = wilayah_tercache(lokasi["lat"], lokasi["lon"])
        if wilayah is None:
            st.info("Titik ini tidak berada di dalam batas kabupaten/kota mana pun (mungkin di laut).")
            return
        perlu_hitung = simpanan.baca(simpanan.kunci_wilayah(wilayah["kode"], tahun)) is None
        pesan = f"Menghitung rata-rata {wilayah['nama_lengkap']} {tahun}..."
        with st.spinner(pesan) if perlu_hitung else nullcontext():
            stat = statistik_wilayah(wilayah, tahun)
    except ee.EEException as e:
        st.error(f"Earth Engine gagal menghitung rata-rata kabupaten/kota: {e}")
        return

    kota = analisis.persen_hijau_histogram(stat["histogram"], ambang)
    if kota is None:
        st.warning(f"Tidak ada data bebas awan untuk {wilayah['nama_lengkap']} pada {tahun}.")
        return

    selisih = skor["persen_hijau"] - kota
    jenis = jenis_wilayah(wilayah)
    provinsi = wilayah["provinsi"].title().replace("Dki ", "DKI ").replace("Di ", "DI ")
    st.markdown(f"##### Dibanding {wilayah['nama_lengkap']}, {provinsi}")
    k1, k2, k3 = st.columns(3)
    metrik(k1, f"Luas hijau seluruh {jenis}", f"{angka(kota)}%",
           f"Seluruh wilayah {wilayah['nama_lengkap']} ({ribuan(wilayah['luas_km2'])} km², batas FAO "
           f"GAUL 2025), dihitung pada resolusi {stat['skala_m']} m dari {stat['jumlah_citra']} citra.")
    metrik(k2, "Selisih dengan lokasi", f"{angka(selisih, tanda=True)} poin",
           f"Luas hijau lokasi dikurangi luas hijau seluruh {jenis}, dalam poin persen.",
           warna="bata" if selisih < 0 else "hijau")
    metrik(k3, f"NDVI rata-rata {jenis}", angka(stat["ndvi_rata"], 2))


def peta_ndvi_kecil(lokasi: dict, radius: int, url_ndvi: str) -> folium.Map:
    peta = folium.Map(location=[lokasi["lat"], lokasi["lon"]], zoom_start=15, tiles="OpenStreetMap")
    folium.TileLayer(tiles=url_ndvi, attr="Copernicus Sentinel-2 / Google Earth Engine",
                     overlay=True, opacity=0.8).add_to(peta)
    folium.Circle([lokasi["lat"], lokasi["lon"]], radius=radius, color="#1565c0", weight=2,
                  fill=False).add_to(peta)
    return peta


def tampilkan_tren(lokasi: dict, radius: int, ambang: float) -> None:
    """Isi tab Tren: grafik, ringkasan, tabel, dan peta perbandingan dua tahun."""
    try:
        with st.spinner(f"Menghitung skor {cfg.TAHUN_AWAL}–{cfg.TAHUN_AKHIR}..."):
            data = tren_tercache(lokasi["lat"], lokasi["lon"], radius, ambang, cfg.TAHUN_AWAL, cfg.TAHUN_AKHIR)
    except ee.EEException as e:
        st.error(f"Earth Engine gagal menghitung tren: {e}")
        return

    baris = [{"Tahun": d["tahun"], "Seri": f"Radius {radius} m", "Luas hijau (%)": d["persen_hijau"],
              "NDVI": d["ndvi_rata"]} for d in data if d["persen_hijau"] is not None]

    # Tren kabupaten/kota (opsional; dihitung sekali per tahun lalu disimpan)
    wilayah = wilayah_tercache(lokasi["lat"], lokasi["lon"])
    if wilayah:
        belum = [t for t in range(cfg.TAHUN_AWAL, cfg.TAHUN_AKHIR + 1)
                 if simpanan.baca(simpanan.kunci_wilayah(wilayah["kode"], t)) is None]
        bantuan = (f"Perlu menghitung {len(belum)} tahun lagi; untuk wilayah luas bisa beberapa menit."
                   if belum else None)
        if st.checkbox(f"Tambahkan tren {wilayah['nama_lengkap']}", help=bantuan):
            progres = st.progress(0.0, text=f"Menyiapkan statistik {wilayah['nama_lengkap']}...") if belum else None
            try:
                for i, t in enumerate(range(cfg.TAHUN_AWAL, cfg.TAHUN_AKHIR + 1)):
                    stat = statistik_wilayah(wilayah, t)
                    persen = analisis.persen_hijau_histogram(stat["histogram"], ambang)
                    if persen is not None:
                        baris.append({"Tahun": t, "Seri": wilayah["nama_lengkap"],
                                      "Luas hijau (%)": persen, "NDVI": stat["ndvi_rata"]})
                    if progres:
                        progres.progress((i + 1) / (cfg.TAHUN_AKHIR - cfg.TAHUN_AWAL + 1),
                                         text=f"Statistik {wilayah['nama_lengkap']} {t} selesai")
            except ee.EEException as e:
                st.error(f"Earth Engine gagal menghitung tren wilayah: {e}")
            if progres:
                progres.empty()

    if not baris:
        st.warning("Tidak ada data bebas awan untuk lokasi ini pada rentang tahun tersebut.")
        return

    # Ringkasan untuk seri radius
    valid = [d for d in data if d["persen_hijau"] is not None]
    if len(valid) >= 2:
        awal, akhir = valid[0], valid[-1]
        kemiringan = analisis.kemiringan_tren([d["tahun"] for d in valid],
                                              [d["persen_hijau"] for d in valid])
        perubahan = akhir["persen_hijau"] - awal["persen_hijau"]
        k1, k2, k3 = st.columns(3)
        metrik(k1, f"Perubahan luas hijau {awal['tahun']}–{akhir['tahun']}",
               f"{angka(perubahan, tanda=True)} poin",
               f"Luas hijau {akhir['tahun']} dikurangi {awal['tahun']}, dalam radius {radius} m.",
               warna="bata" if perubahan < 0 else "hijau")
        if kemiringan is not None:
            metrik(k2, "Tren rata-rata", f"{angka(kemiringan, 2, tanda=True)} poin/tahun",
                   "Kemiringan garis regresi linear luas hijau terhadap tahun. Naik-turun antar tahun "
                   "juga dipengaruhi awan dan musim.")
        metrik(k3, f"Perubahan NDVI {awal['tahun']}–{akhir['tahun']}",
               angka(akhir["ndvi_rata"] - awal["ndvi_rata"], 3, tanda=True))

    df = pd.DataFrame(baris)
    seri = list(dict.fromkeys(df["Seri"]))  # urutan muncul: radius dulu, lalu wilayah
    dasar = alt.Chart(df).encode(
        x=alt.X("Tahun:O", title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Luas hijau (%):Q", title="Luas hijau (%)", scale=alt.Scale(zero=False)),
        color=alt.Color("Seri:N", title=None, legend=alt.Legend(orient="bottom"),
                        scale=alt.Scale(domain=seri,
                                        range=[tp.WARNA["hijau_muda"], tp.WARNA["abu"]][:len(seri)])),
        tooltip=["Seri", "Tahun", alt.Tooltip("Luas hijau (%):Q", format=".1f"),
                 alt.Tooltip("NDVI:Q", format=".3f")],
    )
    st.altair_chart(dasar.mark_line(strokeWidth=2.5) + dasar.mark_point(filled=True, size=60),
                    width="stretch")

    with st.expander("Tabel data per tahun"):
        tabel = pd.DataFrame([{
            "Tahun": d["tahun"],
            "Luas hijau (%)": None if d["persen_hijau"] is None else round(d["persen_hijau"], 1),
            "NDVI rata-rata": None if d["ndvi_rata"] is None else round(d["ndvi_rata"], 3),
            "Citra dipakai": d["jumlah_citra"],
            "Cakupan data (%)": round(d["cakupan_persen"]),
        } for d in data])
        st.dataframe(tabel, hide_index=True, width="stretch")

    st.markdown("##### Peta NDVI dua tahun")
    daftar_tahun = list(range(cfg.TAHUN_AWAL, cfg.TAHUN_AKHIR + 1))
    kiri, kanan = st.columns(2)
    tahun_a = kiri.selectbox("Tahun kiri", daftar_tahun, index=0, key="tren_tahun_a")
    tahun_b = kanan.selectbox("Tahun kanan", daftar_tahun, index=len(daftar_tahun) - 1, key="tren_tahun_b")
    try:
        with st.spinner("Menyiapkan peta..."):
            url_a = tile_tercache(lokasi["lat"], lokasi["lon"], radius, ambang, tahun_a)["ndvi"]
            url_b = tile_tercache(lokasi["lat"], lokasi["lon"], radius, ambang, tahun_b)["ndvi"]
    except ee.EEException as e:
        st.error(f"Earth Engine gagal menyiapkan peta: {e}")
        return
    with kiri:
        st_folium(peta_ndvi_kecil(lokasi, radius, url_a), key="peta_tren_a", height=360,
                  use_container_width=True, returned_objects=[])
    with kanan:
        st_folium(peta_ndvi_kecil(lokasi, radius, url_b), key="peta_tren_b", height=360,
                  use_container_width=True, returned_objects=[])


def warna_skor(persen: float | None) -> str:
    """Warna penanda peta menurut persentase luas hijau (gradasi hijau palet PANJU)."""
    if persen is None:
        return "#888780"
    if persen >= 60:
        return "#27500A"
    if persen >= 40:
        return "#3B6D11"
    if persen >= 20:
        return "#639922"
    return "#97C459"


def terapkan_suntingan(daftar: list[dict], tabel: pd.DataFrame) -> tuple[list[dict], bool]:
    """Terapkan ganti nama/hapus dari tabel editor ke daftar lokasi.

    Nama kosong dikembalikan ke nama lama. Mengembalikan (daftar_baru, ada_perubahan).
    """
    baru, berubah = [], False
    for d, (_, r) in zip(daftar, tabel.iterrows()):
        if bool(r["Hapus"]):
            berubah = True
            continue
        nama = str(r["Nama"]).strip() if pd.notna(r["Nama"]) else ""
        nama = nama or d["nama"]
        berubah = berubah or nama != d["nama"]
        baru.append({**d, "nama": nama})
    return baru, berubah


def kelola_daftar_banding() -> None:
    """Tabel yang bisa diedit: ganti nama atau hapus lokasi."""
    daftar = st.session_state.daftar_banding
    df = pd.DataFrame([{"Nama": d["nama"], "Lintang": d["lat"], "Bujur": d["lon"], "Hapus": False}
                       for d in daftar])
    hasil = st.data_editor(
        df,
        key=f"editor_banding_{st.session_state.versi_banding}",
        hide_index=True,
        width="stretch",
        num_rows="fixed",
        column_config={
            "Nama": st.column_config.TextColumn("Nama (bisa diubah)", max_chars=40, required=True),
            "Lintang": st.column_config.NumberColumn(format="%.5f", disabled=True),
            "Bujur": st.column_config.NumberColumn(format="%.5f", disabled=True),
            "Hapus": st.column_config.CheckboxColumn("Hapus"),
        },
    )
    baru, berubah = terapkan_suntingan(daftar, hasil)
    if berubah:
        # Kunci editor diganti agar perubahan lama tidak terbawa ke daftar baru.
        st.session_state.daftar_banding = baru
        st.session_state.versi_banding += 1
        st.rerun()


def tampilkan_banding(radius: int, ambang: float, tahun: int) -> None:
    """Isi tab Bandingkan: skor semua lokasi, peringkat, grafik, peta, dan unduhan CSV."""
    daftar = st.session_state.daftar_banding
    kelola_daftar_banding()
    if not daftar:
        return

    o1, o2 = st.columns(2)
    sertakan_kota = o1.checkbox("Bandingkan dengan rata-rata kabupaten/kota", value=True)
    sertakan_tren = o2.checkbox(f"Sertakan tren {cfg.TAHUN_AWAL}–{cfg.TAHUN_AKHIR}", value=False,
                                help="Menambah satu perhitungan Earth Engine per lokasi.")

    titik = tuple((d["lat"], d["lon"]) for d in daftar)
    try:
        with st.spinner(f"Menghitung skor {len(daftar)} lokasi..."):
            skor_semua = skor_banyak_tercache(titik, radius, ambang, tahun)
    except ee.EEException as e:
        st.error(f"Earth Engine gagal menghitung skor: {e}")
        return

    baris = []
    for d, s in zip(daftar, skor_semua):
        r = {"Nama": d["nama"], "Luas hijau (%)": s["persen_hijau"], "NDVI": s["ndvi_rata"],
             "Lintang": d["lat"], "Bujur": d["lon"]}
        try:
            if sertakan_kota:
                wilayah = wilayah_tercache(d["lat"], d["lon"])
                if wilayah:
                    with st.spinner(f"Menyiapkan rata-rata {wilayah['nama_lengkap']}..."):
                        stat = statistik_wilayah(wilayah, tahun)
                    kota = analisis.persen_hijau_histogram(stat["histogram"], ambang)
                    r["Kabupaten/kota"] = wilayah["nama_lengkap"]
                    r["Luas hijau wilayah (%)"] = kota
                    if kota is not None and s["persen_hijau"] is not None:
                        r["Selisih (poin)"] = s["persen_hijau"] - kota
            if sertakan_tren:
                with st.spinner(f"Menghitung tren {d['nama']}..."):
                    tr = tren_tercache(d["lat"], d["lon"], radius, ambang, cfg.TAHUN_AWAL, cfg.TAHUN_AKHIR)
                r["Tren (poin/tahun)"] = analisis.kemiringan_tren(
                    [x["tahun"] for x in tr], [x["persen_hijau"] for x in tr])
        except ee.EEException as e:
            st.warning(f"Sebagian data untuk {d['nama']} gagal dihitung: {e}")
        baris.append(r)

    df = pd.DataFrame(baris).sort_values("Luas hijau (%)", ascending=False, na_position="last")
    df.insert(0, "Peringkat", range(1, len(df) + 1))

    valid = df.dropna(subset=["Luas hijau (%)"])
    if valid.empty:
        st.warning("Tidak ada data bebas awan untuk lokasi-lokasi ini pada tahun tersebut.")
        return
    # Grafik batang + penanda rata-rata kabupaten/kota
    st.caption(f"Luas hijau dalam radius {radius} m, tahun {tahun}"
               + (" · garis gelap = seluruh kabupaten/kota lokasi itu" if sertakan_kota else ""))
    urutan = valid["Nama"].tolist()
    batang = alt.Chart(valid).mark_bar(color=tp.WARNA["hijau_muda"], cornerRadiusEnd=3).encode(
        y=alt.Y("Nama:N", sort=urutan, title=None),
        x=alt.X("Luas hijau (%):Q", title="Luas hijau (%)", scale=alt.Scale(domain=[0, 100])),
        tooltip=["Nama", alt.Tooltip("Luas hijau (%):Q", format=".1f"),
                 alt.Tooltip("NDVI:Q", format=".3f")],
    )
    grafik = batang
    if "Luas hijau wilayah (%)" in valid:
        tanda = alt.Chart(valid.dropna(subset=["Luas hijau wilayah (%)"])).mark_tick(
            color=tp.WARNA["abu_terang"], thickness=3, size=22).encode(
            y=alt.Y("Nama:N", sort=urutan),
            x="Luas hijau wilayah (%):Q",
            tooltip=["Kabupaten/kota", alt.Tooltip("Luas hijau wilayah (%):Q", format=".1f")],
        )
        grafik = batang + tanda
    st.altair_chart(grafik.properties(height=max(160, 55 * len(valid))), width="stretch")

    kolom_format = {
        "Luas hijau (%)": st.column_config.NumberColumn(format="%.1f"),
        "NDVI": st.column_config.NumberColumn(format="%.3f"),
        "Luas hijau wilayah (%)": st.column_config.NumberColumn(format="%.1f"),
        "Selisih (poin)": st.column_config.NumberColumn(format="%+.1f"),
        "Tren (poin/tahun)": st.column_config.NumberColumn(format="%+.2f"),
        "Lintang": st.column_config.NumberColumn(format="%.5f"),
        "Bujur": st.column_config.NumberColumn(format="%.5f"),
    }
    st.dataframe(df, hide_index=True, width="stretch", column_config=kolom_format)
    csv = df.round(5).to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")
    st.download_button("Unduh tabel (CSV)", csv, file_name=f"panju_perbandingan_{tahun}.csv",
                       mime="text/csv", icon=":material/download:")

    # Peta semua lokasi. streamlit-folium mengabaikan fit_bounds, jadi pusat dan zoom
    # dihitung sendiri dari bentang koordinat.
    bentang = max(df["Lintang"].max() - df["Lintang"].min(), df["Bujur"].max() - df["Bujur"].min())
    # Lebar peta ±2,5 ubin (tile) 256 px; satu ubin pada zoom z = 360/2^z derajat.
    zoom = 15 if bentang < 0.005 else max(5, min(15, int(math.log2(900 / bentang)) - 1))
    peta = folium.Map(location=[(df["Lintang"].max() + df["Lintang"].min()) / 2,
                                (df["Bujur"].max() + df["Bujur"].min()) / 2],
                      zoom_start=zoom, tiles="OpenStreetMap")
    for _, r in df.iterrows():
        warna = warna_skor(r["Luas hijau (%)"])
        teks = "-" if pd.isna(r["Luas hijau (%)"]) else f"{angka(r['Luas hijau (%)'])}%"
        folium.Circle([r["Lintang"], r["Bujur"]], radius=radius, color=warna, weight=2,
                      fill=True, fill_opacity=0.25, tooltip=f"{r['Nama']}: {teks}").add_to(peta)
        folium.Marker(
            [r["Lintang"], r["Bujur"]], tooltip=f"#{r['Peringkat']} {r['Nama']}: {teks}",
            icon=folium.DivIcon(html=(
                f'<div style="background:{warna};color:#fff;border:2px solid #fff;border-radius:50%;'
                f'width:26px;height:26px;line-height:22px;text-align:center;font-weight:600;'
                f'font-family:sans-serif;transform:translate(-13px,-13px)">{r["Peringkat"]}</div>'
            )),
        ).add_to(peta)
    st_folium(peta, key="peta_banding", height=420, use_container_width=True, returned_objects=[])
    st.caption("Angka = peringkat. Makin tua hijaunya, makin luas area hijaunya.")


RADIUS_MAKS_3D = 500  # di atas ini jumlah bangunan bisa > 10.000 (terlalu berat untuk peta)
JENIS_ALAS = {"NDVI penuh": "ndvi", "Area hijau saja": "hijau", "Tanpa alas": None}
KETEBALAN_ALAS_BAWAAN = 45  # persen; cukup tipis agar peta dasar tetap terbaca
PENGALI_RELIEF = [1, 2, 3, 5]
PENGALI_RELIEF_BAWAAN = 2
WARNA_TINGGI = [  # (batas atas tinggi dalam meter, warna RGB)
    (4, [255, 224, 178]),
    (8, [255, 183, 77]),
    (15, [251, 140, 0]),
    (30, [230, 81, 0]),
    (float("inf"), [150, 40, 10]),
]


def warna_tinggi(tinggi: float | None) -> list[int]:
    if tinggi is None:
        return [189, 189, 189]
    return next(w for batas, w in WARNA_TINGGI if tinggi <= batas)


def lingkaran(lat: float, lon: float, radius_m: float, titik: int = 72) -> list[list[float]]:
    """Koordinat [lon, lat] keliling lingkaran (pendekatan bola, cukup untuk radius < 1 km)."""
    dlat = radius_m / 111_320
    dlon = radius_m / (111_320 * math.cos(math.radians(lat)))
    return [[lon + dlon * math.cos(2 * math.pi * i / titik), lat + dlat * math.sin(2 * math.pi * i / titik)]
            for i in range(titik + 1)]


def tampilkan_3d(lokasi: dict, radius: int, ambang: float, tahun: int) -> None:
    """Isi tab 3D: bangunan diekstrusi menurut tinggi di atas alas NDVI."""
    r3d = min(radius, RADIUS_MAKS_3D)
    if radius > RADIUS_MAKS_3D:
        st.caption(f"Tampilan 3D dibatasi radius {RADIUS_MAKS_3D} m agar jumlah bangunan tidak terlalu banyak.")
    lat, lon = lokasi["lat"], lokasi["lon"]
    try:
        with st.spinner("Mengambil poligon dan tinggi bangunan (Google Open Buildings)..."):
            data = bangunan_tercache(lat, lon, r3d)
        with st.spinner("Menyiapkan skor kehijauan..."):
            skor = skor_tercache(lat, lon, r3d, ambang, tahun)
    except ee.EEException as e:
        st.error(f"Earth Engine gagal mengambil data bangunan: {e}")
        return
    # Pilihan alas peta (NDVI penuh / area hijau saja / tanpa alas), relief tanah dari DEM,
    # ketebalan alas, dan pengali relief.
    p1, p2 = st.columns([3, 2])
    jenis_alas = p1.radio(
        "Alas peta", list(JENIS_ALAS), horizontal=True, key="jenis_alas_3d",
        help="Area hijau saja: hanya piksel NDVI ≥ ambang yang diwarnai; sisanya transparan "
             "(atau abu-abu muda bila relief aktif) sehingga peta dasar terlihat.",
    )
    pakai_relief = p2.toggle(
        "Tampilkan relief tanah (DEM)", value=True, key="relief_3d",
        help="Permukaan tanah dibentuk dari DEM FABDEM 30 m (tanah tanpa bangunan & pohon); "
             "bangunan diletakkan di atas ketinggian tanahnya.",
    )
    q1, q2 = st.columns([3, 2])
    jenis = JENIS_ALAS[jenis_alas]
    ketebalan = q1.slider(
        "Ketebalan alas (%)", 0, 100, KETEBALAN_ALAS_BAWAAN, 5, key="ketebalan_alas_3d",
        disabled=jenis is None and not pakai_relief,
        help="0% = hanya peta dasar, 100% = alas pekat menutupi peta dasar. Bila relief aktif, "
             "peta dasar dan alas sama-sama menjadi kulit permukaan relief.",
    )
    pengali = q2.select_slider(
        "Pengali relief", options=PENGALI_RELIEF, value=PENGALI_RELIEF_BAWAAN,
        format_func=lambda x: f"×{x}", key="pengali_relief_3d", disabled=not pakai_relief,
        help="Beda tinggi tanah dilebihkan agar terlihat; tinggi bangunan TIDAK ikut dilebihkan.",
    )

    rel = None
    if pakai_relief:
        try:
            with st.spinner("Menyiapkan relief tanah (DEM FABDEM)..."):
                rel = relief_tercache(lat, lon, r3d)
        except (ee.EEException, requests.RequestException) as e:
            st.warning(f"Relief tanah tidak dapat dimuat, tampilan datar dipakai. ({e})")
    alas = None
    if jenis is not None:
        try:
            with st.spinner(f"Menyiapkan alas {jenis_alas.lower()} {tahun}..."):
                alas = alas_ndvi_tercache(lat, lon, r3d, tahun, jenis, ambang)
        except (ee.EEException, requests.RequestException) as e:
            st.warning(f"Alas peta tidak dapat dimuat, bangunan tetap ditampilkan. ({e})")
    # Dengan relief, peta dasar ikut menjadi kulit permukaan (dirangkai dari ubin, lalu
    # ditumpangi alas), sehingga jalan & nama tempat mengikuti relief.
    kulit = None
    if rel:
        try:
            with st.spinner("Menyiapkan peta dasar untuk permukaan relief..."):
                kulit = kulit_relief_tercache(peta_dasar_tercache(tuple(rel["batas"])),
                                              alas["png"] if alas else None, ketebalan)
        except (requests.RequestException, OSError) as e:
            st.warning(f"Peta dasar tidak dapat dimuat untuk permukaan relief; hanya alas yang "
                       f"ditampilkan. ({e})")

    k1, k2, k3, k4, k5 = st.columns(5)
    metrik(k1, "Bangunan", ribuan(data["jumlah"]),
           f"Dalam radius {r3d} m. Poligon Google Open Buildings V3 dengan keyakinan "
           f"≥ {angka(analisis.AMBANG_KEYAKINAN, 2)}."
           + (f" Hanya {ribuan(analisis.MAKS_BANGUNAN)} yang digambar." if data["terpotong"] else ""))
    metrik(k2, "Tapak bangunan", f"{angka(data['persen_tapak'])}%",
           "Jumlah luas atap bangunan dibagi luas lingkaran radius.")
    if skor and skor["persen_hijau"] is not None:
        metrik(k3, "Area hijau", f"{angka(skor['persen_hijau'])}%",
               f"NDVI ≥ {angka(ambang, 2)}, tahun {tahun}.", warna="hijau", kunci="area-hijau-3d")
    metrik(k4, "Tinggi rata-rata", "-" if data["tinggi_rata"] is None else f"{angka(data['tinggi_rata'])} m",
           None if data["tinggi_maks"] is None else
           f"Tertinggi {angka(data['tinggi_maks'], 0)} m. Data tinggi Open Buildings 2.5D tahun "
           f"{analisis.TAHUN_TINGGI}.")
    if rel:
        metrik(k5, "Ketinggian tanah", f"{angka(rel['radius_min'], 0)}–{angka(rel['radius_maks'], 0)} m",
               f"Meter di atas permukaan laut dalam radius {r3d} m (DEM FABDEM 30 m). Relief digambar "
               f"dilebihkan ×{pengali}; tinggi bangunan tidak dilebihkan.")

    # Ketinggian dasar (m, relatif terhadap titik terendah kotak × pengali) untuk bangunan,
    # garis lingkaran, dan titik lokasi, dibaca dari gambar relief yang sama dengan permukaannya.
    jalur = lingkaran(lat, lon, r3d)
    if rel:
        pusat = [[sum(p[0] for p in b["poligon"]) / len(b["poligon"]),
                  sum(p[1] for p in b["poligon"]) / len(b["poligon"])] for b in data["bangunan"]]
        z_semua = analisis.ketinggian_dari_relief(rel["png"], rel["batas"], pusat + jalur + [[lon, lat]])
        z_rel = [(z - rel["z_min"]) * pengali for z in z_semua]
        z_bangunan, z_jalur, z_titik = (z_rel[:len(pusat)], z_rel[len(pusat):-1], z_rel[-1])
    else:
        z_bangunan, z_jalur, z_titik = [0.0] * len(data["bangunan"]), [0.0] * len(jalur), 0.0

    bangunan = [{**b, "poligon": [[x, y, z] for x, y in b["poligon"]], "warna": warna_tinggi(b["tinggi"]),
                 "tinggi_teks": "tidak ada data" if b["tinggi"] is None else f"{b['tinggi']:.1f} m"}
                for b, z in zip(data["bangunan"], z_bangunan)]
    lapisan = []
    # pdk.types.String: tanpa ini pydeck menambah awalan "@@=" sehingga deck.gl membaca
    # "data:image/png;..." sebagai ekspresi JavaScript dan gagal.
    if kulit:
        # Bila peta dasar sudah menjadi kulit relief, peta datar Streamlit ditutup bidang polos
        # yang luas (sedikit di bawah relief) agar tidak tampak terpisah — tampilan seperti maket.
        # Mematikan peta dasar lewat pydeck tidak bisa: Streamlit memakai gaya bawaannya sendiri.
        lebar = 0.5
        lapisan.append(pdk.Layer(
            "SolidPolygonLayer",
            data=[{"bidang": [[lon - lebar, lat - lebar, -1], [lon + lebar, lat - lebar, -1],
                              [lon + lebar, lat + lebar, -1], [lon - lebar, lat + lebar, -1]]}],
            get_polygon="bidang", get_fill_color=[30, 30, 28], pickable=False,  # = latar tema gelap
        ))
    if rel:
        lapisan.append(pdk.Layer(
            "TerrainLayer",
            elevation_data=pdk.types.String(rel["gambar"]),
            # Kulit = peta dasar + alas (kepekatan sudah dicampur); cadangan: alas saja.
            texture=(pdk.types.String(kulit) if kulit
                     else pdk.types.String(alas["gambar"]) if alas else None),
            bounds=rel["batas"],
            # Terrarium: z = R*256 + G + B/256 − 32768; digeser ke titik terendah lalu dikali pengali.
            elevation_decoder={"rScaler": 256 * pengali, "gScaler": pengali, "bScaler": pengali / 256,
                               "offset": -(32768 + rel["z_min"]) * pengali},
            color=[215, 214, 208],
            mesh_max_error=0.5,
            opacity=1.0 if kulit else ketebalan / 100,
        ))
    elif alas:
        lapisan.append(pdk.Layer("BitmapLayer", image=pdk.types.String(alas["gambar"]),
                                 bounds=alas["batas"], opacity=ketebalan / 100))
    lapisan.append(pdk.Layer(
        # Sedikit di atas permukaan agar tidak tertutup segitiga mesh relief.
        "PathLayer", data=[{"jalur": [[x, y, z + 2.5] for (x, y), z in zip(jalur, z_jalur)]}],
        get_path="jalur", get_color=[21, 101, 192], width_min_pixels=3,
    ))
    lapisan.append(pdk.Layer(
        "PolygonLayer", data=bangunan, get_polygon="poligon", extruded=True,
        get_elevation="tinggi", elevation_scale=1, get_fill_color="warna",
        get_line_color=[90, 90, 90], pickable=True, auto_highlight=True,
    ))
    lapisan.append(pdk.Layer(
        "ScatterplotLayer", data=[{"posisi": [lon, lat, z_titik + 1]}], get_position="posisi",
        get_fill_color=[21, 101, 192], get_radius=8, radius_min_pixels=6,
    ))
    deck = pdk.Deck(
        layers=lapisan,
        initial_view_state=pdk.ViewState(latitude=lat, longitude=lon,
                                         zoom=15.6 if r3d >= 500 else 16.3, pitch=55, bearing=-20),
        map_provider="carto", map_style="dark",
        tooltip={"html": "Tinggi: <b>{tinggi_teks}</b><br/>Luas tapak: {luas} m²"},
    )
    st.pydeck_chart(deck, height=600)
    # Legenda ringkas: kotak warna tinggi bangunan + petunjuk interaksi + atribusi.
    kotak = "".join(
        f'<span style="display:inline-block;width:11px;height:11px;border-radius:2px;margin:0 3px 0 10px;'
        f'vertical-align:-1px;background:rgb({w[0]},{w[1]},{w[2]})"></span>{teks}'
        for (_, w), teks in zip(WARNA_TINGGI, ["≤ 4 m", "4–8 m", "8–15 m", "15–30 m", "> 30 m"])
    )
    st.markdown(f'<div class="panju-sumber">Tinggi bangunan{kotak}<br>Seret untuk memutar, '
                f'Ctrl + seret untuk memiringkan.'
                + (f" {petadasar.ATRIBUSI}." if kulit else "") + "</div>", unsafe_allow_html=True)
    with st.expander("Tentang data"):
        st.markdown(
            f"""
- **Bentuk bangunan**: Google Open Buildings V3 (deteksi dari citra resolusi tinggi);
  hanya poligon dengan skor keyakinan ≥ {angka(analisis.AMBANG_KEYAKINAN, 2)}.
- **Tinggi**: Google Open Buildings 2.5D Temporal, tahun **{analisis.TAHUN_TINGGI}**
  (data terakhir yang tersedia), resolusi efektif ±4 m; tinggi tiap bangunan = rata-rata
  piksel di dalam poligonnya.
- Keterbatasan: bangunan kecil atau tertutup pohon bisa tidak terdeteksi; tinggi bangunan
  ramping (menara) cenderung lebih rendah dari aslinya; data tinggi berhenti di
  {analisis.TAHUN_TINGGI}, sedangkan NDVI memakai tahun {tahun}.
- **Relief tanah**: DEM FABDEM 30 m (Hawker dkk., 2022) — model "tanah telanjang" turunan
  Copernicus DEM yang bangunan dan pohonnya sudah dihapus, sehingga tinggi bangunan tidak
  terhitung dua kali. Diinterpolasi bilinear; beda tinggi bisa dilebihkan dengan pengali relief.
- **Alas**: NDVI Sentinel-2 10 m (cokelat = vegetasi jarang, hijau = rapat); piksel tampak
  kotak-kotak karena resolusi 10 m.
- Lisensi data: Open Buildings V3 — CC BY 4.0; Open Buildings 2.5D Temporal — CC BY 4.0
  atau ODbL v1.0; FABDEM — CC BY-NC-SA 4.0 (nonkomersial).
  Peta dasar © kontributor OpenStreetMap, © CARTO.
"""
        )


# ---------------------------------------------------------------- Status sesi
st.session_state.setdefault("lokasi", None)  # {"lat", "lon", "label", "sumber"}
st.session_state.setdefault("kandidat", [])
st.session_state.setdefault("klik_terakhir", None)
st.session_state.setdefault("daftar_banding", [])  # [{"nama", "lat", "lon", "label"}]
st.session_state.setdefault("versi_banding", 0)


def tambah_ke_banding(lokasi: dict) -> str:
    """Tambahkan lokasi aktif ke daftar perbandingan; kembalikan pesan untuk pengguna."""
    daftar = st.session_state.daftar_banding
    if any(abs(d["lat"] - lokasi["lat"]) < 1e-5 and abs(d["lon"] - lokasi["lon"]) < 1e-5
           for d in daftar):
        return "Lokasi ini sudah ada di daftar perbandingan."
    if len(daftar) >= cfg.MAKS_BANDING:
        return f"Daftar perbandingan sudah penuh (maksimal {cfg.MAKS_BANDING} lokasi)."
    if lokasi["sumber"].startswith("alamat"):
        nama = lokasi["label"].split(",")[0].strip()[:40]
    else:
        nama = f"Lokasi {len(daftar) + 1}"
    daftar.append({"nama": nama, "lat": lokasi["lat"], "lon": lokasi["lon"], "label": lokasi["label"]})
    st.session_state.versi_banding += 1
    return f"{nama} ditambahkan ke perbandingan ({len(daftar)}/{cfg.MAKS_BANDING})."


def atur_lokasi(lat: float, lon: float, label: str, sumber: str) -> None:
    st.session_state.lokasi = {
        "lat": round(float(lat), 5),
        "lon": round(float(lon), 5),
        "label": label,
        "sumber": sumber,
    }


def pilih_kandidat() -> None:
    k = st.session_state.kandidat[st.session_state.pilihan_kandidat]
    atur_lokasi(k["lat"], k["lon"], k["label"], f"alamat (ketelitian: {k['jenis']})")


def di_indonesia(lat: float, lon: float) -> bool:
    b = cfg.BATAS_INDONESIA
    return b["lat_min"] <= lat <= b["lat_max"] and b["lon_min"] <= lon <= b["lon_max"]


# ---------------------------------------------------------------- Earth Engine & rentang tahun
try:
    siapkan_ee()
    ee_siap = True
except Exception as e:  # noqa: BLE001 — tampilkan galat apa pun ke pengguna
    ee_siap = False
    st.error(f"Gagal terhubung ke Google Earth Engine: {e}")

# Rentang tahun mengikuti data yang benar-benar tersedia (bukan sekadar tanggal hari ini).
TANGGAL_DATA = data_terbaru_tercache() if ee_siap else None
cfg.TAHUN_AWAL, cfg.TAHUN_AKHIR = analisis.rentang_tahun(
    TANGGAL_DATA, cfg.TAHUN_AWAL_MIN, cfg.PANJANG_TREN, cfg.TAHUN_AKHIR_CADANGAN)

# ---------------------------------------------------------------- Sidebar
with st.sidebar:
    tp.nama_aplikasi()

    st.markdown("**1. Pilih lokasi**")
    cara = st.radio(
        "Cara memilih lokasi",
        ["Cari alamat", "Klik peta", "Isi koordinat"],
        label_visibility="collapsed",
    )

    if cara == "Cari alamat":
        with st.form("form_alamat"):
            kueri = st.text_input(
                "Alamat rumah/kos", placeholder="Jalan Margonda Raya, Depok",
                help="Pencarian (Nominatim, OpenStreetMap) sering hanya tepat sampai tingkat jalan. "
                     "Bila titiknya meleset, koreksi dengan Klik peta.",
            )
            cari = st.form_submit_button("Cari", width="stretch")
        if cari:
            try:
                with st.spinner("Mencari alamat..."):
                    st.session_state.kandidat = cari_alamat(kueri)
            except GalatGeocoding as e:
                st.session_state.kandidat = []
                st.error(f"Layanan pencarian alamat sedang bermasalah: {e}")
            else:
                if st.session_state.kandidat:
                    st.session_state.pilihan_kandidat = 0
                    pilih_kandidat()
                else:
                    st.warning("Alamat tidak ditemukan. Coba nama jalan dan kota saja, atau Klik peta.")
        if st.session_state.kandidat:
            st.selectbox(
                "Hasil pencarian",
                options=range(len(st.session_state.kandidat)),
                format_func=lambda i: st.session_state.kandidat[i]["label"],
                key="pilihan_kandidat",
                on_change=pilih_kandidat,
            )

    elif cara == "Klik peta":
        st.caption("Klik titik rumah pada peta di tab Hasil.")

    else:
        with st.form("form_koordinat"):
            awal = st.session_state.lokasi or {"lat": -6.2, "lon": 106.8}
            lat = st.number_input("Lintang (latitude)", -90.0, 90.0, float(awal["lat"]), format="%.5f")
            lon = st.number_input("Bujur (longitude)", -180.0, 180.0, float(awal["lon"]), format="%.5f")
            pakai = st.form_submit_button("Pakai koordinat", width="stretch")
        if pakai:
            atur_lokasi(lat, lon, f"{lat:.5f}, {lon:.5f}", "koordinat")

    st.divider()
    st.markdown("**2. Pengaturan**")
    radius = st.select_slider(
        "Radius analisis (meter)", options=cfg.RADIUS_PILIHAN, value=cfg.RADIUS_DEFAULT
    )
    ambang = st.slider(
        "Ambang NDVI hijau", 0.10, 0.60, cfg.AMBANG_NDVI_DEFAULT, 0.05,
        help="Piksel dengan NDVI sama dengan atau di atas ambang ini dihitung sebagai area hijau.",
    )
    tahun = st.selectbox(
        "Tahun citra",
        list(range(cfg.TAHUN_AKHIR, cfg.TAHUN_AWAL - 1, -1)),
        help="Komposit median Sentinel-2 selama satu tahun penuh.",
    )

    st.markdown(
        '<p class="panju-sumber" style="margin-top:2rem">Sentinel-2 · Google Earth Engine · '
        'FAO GAUL · Google Open Buildings · '
        '<a href="https://www.openstreetmap.org/copyright" style="color:inherit">© OpenStreetMap</a></p>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- Halaman utama


lokasi = st.session_state.lokasi
if lokasi and not di_indonesia(lokasi["lat"], lokasi["lon"]):
    st.warning("Lokasi berada di luar Indonesia. Analisis tetap dijalankan, tetapi PANJU dirancang untuk Indonesia.")

tab_hasil, tab_tren, tab_banding, tab_3d = st.tabs(["Hasil", "Tren", "Bandingkan", "3D"])

with tab_hasil:
    skor, tile = None, None
    if lokasi and ee_siap:
        argumen = (lokasi["lat"], lokasi["lon"], radius, round(ambang, 2), tahun)
        try:
            with st.spinner("Menghitung NDVI dari citra Sentinel-2..."):
                skor = skor_tercache(*argumen)
                tile = tile_tercache(*argumen)
        except ee.EEException as e:
            st.error(f"Earth Engine gagal memproses permintaan: {e}")

    if lokasi:
        b1, b2 = st.columns([5, 2], vertical_alignment="center")
        b1.markdown(f"**Lokasi:** {lokasi['label']}  \n"
                    f"<span class='panju-sumber'>{angka(lokasi['lat'], 5)}; {angka(lokasi['lon'], 5)}</span>",
                    unsafe_allow_html=True)
        if b2.button("Tambah ke perbandingan", key="tambah_banding_hasil", icon=":material/add:",
                     width="stretch"):
            st.toast(tambah_ke_banding(lokasi))
    else:
        st.info("Pilih lokasi lewat sidebar: cari alamat, klik peta, atau isi koordinat.")

    skor_valid = bool(skor) and skor["piksel_valid"] > 0 and skor["persen_hijau"] is not None
    if skor:
        if not skor_valid:
            st.warning("Tidak ada piksel bebas awan untuk lokasi dan tahun ini. Coba tahun lain.")
        else:
            k1, k2, k3 = st.columns(3)
            metrik(k1, f"Luas hijau (radius {radius} m)", f"{angka(skor['persen_hijau'])}%",
                   f"Persentase piksel 10 m dalam radius {radius} m yang NDVI-nya ≥ {angka(ambang, 2)}."
                   + (f" Data bebas awan hanya mencakup {skor['cakupan_persen']:.0f}% area."
                      if skor["cakupan_persen"] < 80 else ""),
                   warna="hijau")
            metrik(k2, "NDVI rata-rata", angka(skor["ndvi_rata"], 2),
                   "Rata-rata NDVI semua piksel dalam radius (−1 sampai 1); makin tinggi, makin rapat "
                   "vegetasinya.")
            metrik(k3, "Citra Sentinel-2 dipakai", str(skor["jumlah_citra"]),
                   f"Citra tahun {tahun} yang menyentuh lokasi; piksel berawan dibuang per piksel.")

    # Perbandingan kota diisi setelah peta tampil (bisa butuh waktu untuk wilayah luas).
    slot_kota = st.container()

    # Peta
    if lokasi:
        peta = folium.Map(location=[lokasi["lat"], lokasi["lon"]], zoom_start=15, tiles=None)
    else:
        peta = folium.Map(location=list(cfg.PUSAT_AWAL), zoom_start=cfg.ZOOM_AWAL, tiles=None)
    folium.TileLayer("OpenStreetMap", name="OpenStreetMap").add_to(peta)
    if tile:
        folium.TileLayer(
            tiles=tile["ndvi"], attr="Copernicus Sentinel-2 / Google Earth Engine",
            name=f"NDVI {tahun}", overlay=True, opacity=0.75,
        ).add_to(peta)
        folium.TileLayer(
            tiles=tile["hijau"], attr="Copernicus Sentinel-2 / Google Earth Engine",
            name=f"Area hijau (NDVI ≥ {angka(ambang, 2)})", overlay=True, opacity=0.6, show=False,
        ).add_to(peta)
    if lokasi:
        folium.Circle(
            [lokasi["lat"], lokasi["lon"]], radius=radius, color=tp.WARNA["biru"],
            weight=2, fill=False, tooltip=f"Radius {radius} m",
        ).add_to(peta)
        folium.Marker([lokasi["lat"], lokasi["lon"]], tooltip=lokasi["label"]).add_to(peta)
    folium.LayerControl(collapsed=False).add_to(peta)

    keluaran = st_folium(peta, key="peta_utama", height=520, use_container_width=True,
                         returned_objects=["last_clicked"])

    klik = (keluaran or {}).get("last_clicked")
    if cara == "Klik peta" and klik and klik != st.session_state.klik_terakhir:
        st.session_state.klik_terakhir = klik
        atur_lokasi(klik["lat"], klik["lng"], f"Titik pilihan ({klik['lat']:.5f}, {klik['lng']:.5f})",
                    "klik peta")
        st.rerun()

    if tile:
        st.markdown('<p class="panju-sumber">NDVI: cokelat = vegetasi jarang, hijau = rapat · '
                    'lingkaran biru = radius analisis</p>', unsafe_allow_html=True)

    if skor_valid:
        with slot_kota:
            tampilkan_perbandingan_kota(lokasi, skor, round(ambang, 2), tahun)

    with st.expander("Cara menghitung"):
        st.markdown(
            f"""
- **NDVI** = (NIR − Merah) / (NIR + Merah), dari band B8 dan B4 Sentinel-2 (10 m). Vegetasi
  memantulkan inframerah dekat dengan kuat dan menyerap cahaya merah.
- Citra tahun {tahun} dikumpulkan (citra ≥ 70% berawan dilewati), piksel berawan/berbayang dibuang
  dengan Cloud Score+, lalu diambil median NDVI tiap piksel.
- **Luas hijau** = persentase piksel dalam radius {radius} m dengan NDVI ≥ {angka(ambang, 2)}.
- **Rata-rata kabupaten/kota** dihitung dengan cara yang sama untuk seluruh wilayah administrasi
  (batas FAO GAUL 2025).
- Keterbatasan: piksel 10 m kurang detail untuk pohon pinggir jalan; titik hasil pencarian alamat
  bisa meleset; wilayah kabupaten mencakup hutan dan sawah.
"""
        )

with tab_tren:
    st.markdown(f"##### Tren kehijauan {cfg.TAHUN_AWAL}–{cfg.TAHUN_AKHIR}")
    if not lokasi:
        st.info("Pilih lokasi lebih dulu lewat sidebar.")
    elif ee_siap:
        # Tren hanya dihitung setelah diminta, agar tidak memakai kuota Earth Engine
        # setiap kali halaman dimuat ulang.
        if not st.session_state.get("tren_aktif"):
            if st.button("Hitung tren untuk lokasi ini", type="primary"):
                st.session_state.tren_aktif = True
                st.rerun()
        if st.session_state.get("tren_aktif"):
            tampilkan_tren(lokasi, radius, round(ambang, 2))
with tab_banding:
    st.markdown("##### Bandingkan beberapa lokasi")
    if lokasi and st.button(f"Tambah lokasi saat ini ({lokasi['label'][:50]})",
                            key="tambah_banding_tab", icon=":material/add:"):
        st.toast(tambah_ke_banding(lokasi))
    if not st.session_state.daftar_banding:
        st.info("Belum ada lokasi di daftar perbandingan.")
    elif ee_siap:
        tampilkan_banding(radius, round(ambang, 2), tahun)
with tab_3d:
    st.markdown("##### Bangunan sekitar dalam 3D")
    if not lokasi:
        st.info("Pilih lokasi lebih dulu lewat sidebar.")
    elif ee_siap:
        if not st.session_state.get("tiga_d_aktif"):
            if st.button("Tampilkan 3D untuk lokasi ini", type="primary"):
                st.session_state.tiga_d_aktif = True
                st.rerun()
        if st.session_state.get("tiga_d_aktif"):
            tampilkan_3d(lokasi, radius, round(ambang, 2), tahun)
