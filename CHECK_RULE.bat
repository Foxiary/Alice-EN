@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
python sheet_fix.py --rules
echo.
echo Day chi la xem truoc. Muon ap dung thi chay RULE.bat.
pause
