@echo off
cd /d "%~dp0"
title ThomCare - Quan Ly Nha Thuoc Nguyen Bang
echo ============================================================
echo   THOMCARE - NHA THUOC NGUYEN BANG (CHU: TRAN THOM)
echo ============================================================
echo.

set "PY_CMD="
where python >nul 2>nul && set "PY_CMD=python"
if not defined PY_CMD (
  where py >nul 2>nul && set "PY_CMD=py -3"
)
if not defined PY_CMD (
  echo [LOI] May nay chua cai Python 3!
  echo Vui long cai Python 3.12+ tu https://www.python.org/downloads/
  echo (Nho tich chon "Add python.exe to PATH" khi cai dat).
  pause
  exit /b 1
)

for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } | Select-Object -First 1 -ExpandProperty IPAddress)" 2^>nul`) do set "LAN_IP=%%I"

powershell -NoProfile -Command "try { $c = New-Object System.Net.Sockets.TcpClient('127.0.0.1', 8088); $c.Close(); exit 0 } catch { exit 1 }"
if %errorlevel%==0 (
  echo [OK] Phan mem ThomCare dang chay san tren cong 8088!
  echo   - Tren may nay: http://127.0.0.1:8088
  if defined LAN_IP echo   - May khac cung Wifi: http://%LAN_IP%:8088
  start "" http://127.0.0.1:8088
  timeout /t 3 >nul
  exit /b 0
)

echo [1/2] Dang khoi dong may chu noi bo (0.0.0.0:8088)...
echo   - Tren may nay:      http://127.0.0.1:8088
if defined LAN_IP (
  echo   - May khac cung Wifi: http://%LAN_IP%:8088
) else (
  echo   - May khac cung Wifi: chay "ipconfig" de xem IPv4 roi vao http://[IP]:8088
)
echo   - (Luu y: Giu cua so den nay mo trong suot thoi gian ban hang!)
echo.

start "" /b cmd /c "timeout /t 2 >nul & start "" http://127.0.0.1:8088"
%PY_CMD% app.py --host 0.0.0.0 --port 8088
pause
