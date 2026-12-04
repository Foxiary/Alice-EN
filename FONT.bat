@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
rem Va font + exe cho khoang cach chu Latin (doc source\game\romfs\font.fnt, font_b.fnt va source\game\exefs\MG\main, FD\main)
rem Ten mac dinh nu chinh (aihi-ri, runa) lay tu names.csv. Ket qua: dist\FONT\romfs, dist\FONT\exefs\MG (game goc, mod ...8001), dist\FONT\exefs\FD, logs\font_preview.png
python fontfix.py --preview
if errorlevel 1 echo LOI: xem thong bao o tren
pause
