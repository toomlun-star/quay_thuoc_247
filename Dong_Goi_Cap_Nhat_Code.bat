@echo off
cd /d "%~dp0"
title Dong goi ban cap nhat code (KHONG de du lieu)
echo ============================================================
echo   DONG GOI CODE MOI DE CHUYEN RA MAY QUAY (GIU NGUYEN DU LIEU)
echo ============================================================
echo.

powershell -NoProfile -Command "$items = @('app.py','db.py','services.py','excel_io.py','README.md','HUONG_DAN_CAI_DAT_O_QUAY.txt','Mo_ThomCare.bat','start_pharmacy.bat','Mo_Cong_Wifi_8088.bat','Sao_Luu_Du_Lieu.bat','Dong_Goi_Cap_Nhat_Code.bat','static','samples') | Where-Object { Test-Path $_ }; Compress-Archive -Path $items -DestinationPath 'ThomCare_Cap_Nhat_Code.zip' -Force"

if exist "ThomCare_Cap_Nhat_Code.zip" (
  echo [THANH CONG] Da tao file: %~dp0ThomCare_Cap_Nhat_Code.zip
  echo File nay CHUA CODE MOI va LOAI TRU pharmacy.db!
  echo Khi copy ra may o quay thuoc, chi can giai nen de vao thu muc
  echo phan mem la len tinh nang moi va GIU NGUYEN 100%% du lieu da ban!
) else (
  echo [LOI] Khong tao duoc file zip cap nhat.
)
echo.
pause
