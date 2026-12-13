@echo off
cd /d "%~dp0"
title Sao luu du lieu ThomCare
echo ============================================================
echo   SAO LUU AN TOAN DU LIEU NHA THUOC (pharmacy.db)
echo ============================================================
echo.

set "PY_CMD="
where python >nul 2>nul && set "PY_CMD=python"
if not defined PY_CMD (
  where py >nul 2>nul && set "PY_CMD=py -3"
)
if not defined PY_CMD (
  if not exist backups mkdir backups
  for /f "usebackq delims=" %%T in (`powershell -NoProfile -Command "Get-Date -Format 'yyyyMMdd_HHmmss'"`) do set "STAMP=%%T"
  copy /y "pharmacy.db" "backups\pharmacy_%STAMP%.db" >nul
  echo [OK] Da copy sao luu vao: backups\pharmacy_%STAMP%.db
  pause
  exit /b 0
)

%PY_CMD% -c "import os, sqlite3, datetime; os.makedirs('backups', exist_ok=True); ts = datetime.datetime.now().strftime('%%Y%%m%%d_%%H%%M%%S'); dst_path = os.path.join('backups', f'pharmacy_{ts}.db'); src = sqlite3.connect('pharmacy.db'); dst = sqlite3.connect(dst_path); src.backup(dst); dst.close(); src.close(); print('[OK] Da sao luu du lieu an toan:', os.path.abspath(dst_path))"
echo.
pause
