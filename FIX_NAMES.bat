@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
echo [1] Xem truoc (khong ghi file)
python sheet_fix.py --names
echo.
set /p ok=Ap dung vao Excel? (y/n): 
if /i "%ok%"=="y" python sheet_fix.py --names --apply
echo.
pause
