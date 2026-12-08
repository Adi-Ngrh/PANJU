@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Lingkungan Python belum ada. Jalankan setup_venv.bat terlebih dahulu.
  pause
  exit /b 1
)
echo ==============================================
echo  PANJU - Cek Hijau Lingkungan Rumah
echo  Aplikasi terbuka di browser: http://localhost:8501
echo  Tutup jendela ini (atau tekan Ctrl+C) untuk menghentikan.
echo ==============================================
".venv\Scripts\python.exe" -m streamlit run app.py
pause
