@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if exist Alice_EN.xlsx (
  copy /Y Alice_EN.xlsx Alice_EN_backup.xlsx >nul
  echo Da sao luu Alice_EN.xlsx thanh Alice_EN_backup.xlsx, se giu lai ban dich cu.
  python make_workbook.py --merge Alice_EN.xlsx
) else (
  python make_workbook.py
)
if errorlevel 1 (type logs\latest.log 2>nul)
pause
