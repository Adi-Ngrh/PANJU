@echo off
setlocal
cd /d "%~dp0"
echo ==============================================
echo  Setup lingkungan Python untuk PANJU
echo ==============================================

echo [1/4] Mencari Python 3.12...
set "PY="
py -V:3.12 --version >nul 2>&1 && set "PY=py -V:3.12"
if not defined PY (py -3.12 --version >nul 2>&1 && set "PY=py -3.12")
if not defined PY (
  echo Python 3.12 tidak ditemukan. Jalankan: py install 3.12
  goto gagal
)
echo Memakai: %PY%
%PY% --version

echo [2/4] Membuat virtual environment .venv ...
if exist ".venv\Scripts\python.exe" (
  echo .venv sudah ada, langkah ini dilewati.
) else (
  %PY% -m venv .venv
)
if not exist ".venv\Scripts\python.exe" goto gagal

echo [3/4] Menginstal library dari requirements.txt ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto gagal

echo [4/4] Memeriksa hasil instalasi ...
".venv\Scripts\python.exe" -c "import sys, streamlit, ee, geopy, folium, streamlit_folium, pydeck, pandas, altair, requests; print('python', sys.version.split()[0]); print('streamlit', streamlit.__version__); print('earthengine-api', ee.__version__); print('geopy', geopy.__version__); print('folium', folium.__version__); print('pydeck', pydeck.__version__)" > setup_check.txt 2>&1
rem Simpan hasil pemeriksaan impor SEBELUM perintah lain mengubah errorlevel.
set "HASIL=%errorlevel%"
type setup_check.txt
if not "%HASIL%"=="0" goto gagal

echo.
echo SELESAI. Semua tools siap.
echo Langkah berikutnya: autentikasi_ee.bat (sekali saja), lalu jalankan.bat
pause
exit /b 0

:gagal
echo.
echo GAGAL. Ambil screenshot jendela ini dan kirimkan ke Claude.
pause
exit /b 1
