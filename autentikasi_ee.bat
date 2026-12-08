@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Lingkungan Python belum ada. Jalankan setup_venv.bat terlebih dahulu.
  pause
  exit /b 1
)
echo ==============================================
echo  Login Google Earth Engine (cukup sekali per komputer)
echo  Browser akan terbuka: masuk dengan akun Google yang punya
echo  Google Cloud project terdaftar Earth Engine, lalu setujui izinnya.
echo  ID project dibaca dari panju\konfigurasi.py (EE_PROJECT).
echo ==============================================
".venv\Scripts\python.exe" -c "import ee; from panju import konfigurasi as k; ee.Authenticate(auth_mode='localhost'); ee.Initialize(project=k.EE_PROJECT); print('Uji:', ee.Number(1).add(1).getInfo()); print('Earth Engine siap untuk project', k.EE_PROJECT)"
if errorlevel 1 (
  echo.
  echo GAGAL. Periksa ID project di panju\konfigurasi.py dan pastikan project terdaftar Earth Engine.
  pause
  exit /b 1
)
pause
