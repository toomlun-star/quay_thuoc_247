@echo off
cd /d "%~dp0"
title Mo cong Wifi 8088 cho ThomCare
echo ============================================================
echo   MO CONG WIFI 8088 CHO CAC MAY TAI NHA THUOC CUNG TRUY CAP
echo ============================================================
echo.

net session >nul 2>&1
if %errorlevel% neq 0 (
  echo Dang yeu cau quyen Administrator de mo Windows Firewall cong 8088...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

netsh advfirewall firewall delete rule name="ThomCare8088" >nul 2>&1
netsh advfirewall firewall add rule name="ThomCare8088" dir=in action=allow protocol=TCP localport=8088
if %errorlevel%==0 (
  echo.
  echo [THANH CONG] Da mo cong 8088 tren Windows Firewall!
  for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } | Select-Object -ExpandProperty IPAddress)" 2^>nul`) do (
    echo   Cac may/dien thoai cung Wifi nha thuoc hay mo: http://%%I:8088
  )
) else (
  echo [LOI] Khong them duoc rule Firewall. Vui long thu chay lai bang Run as Administrator.
)
echo.
pause
