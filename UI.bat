@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
rem Giao dien tieng Anh MG + Twilight line (FD): anh (ui_text.csv) + chuoi trong exe (exe_ui.csv, exe_ui_fd.csv) + ban phim A-Z man nhap ten (namekbd.py)
rem Can chay FONT.bat truoc (exe_ui.py doc dist\FONT\exefs\MG|FD\main va bang buoc chu trong dist\FONT\romfs\font.fnt)
rem Ket qua: dist\UI\MG, dist\UI\FD (romfs + exefs\main), dist\UI\LAUNCHER\romfs, logs\ui_preview\*.png, logs\exe_ui_MG|FD_report.txt
python ui_tex.py
if errorlevel 1 goto loi
python exe_ui.py
if errorlevel 1 goto loi
goto xong
:loi
echo LOI: xem thong bao o tren
:xong
pause
