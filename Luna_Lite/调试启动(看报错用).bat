@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "engine\runtime\python.exe" (
  echo   Engine folder not found. Please extract common.7z.001 into this folder first.
  pause
  exit /b
)
echo [debug] Luna with console log...
"engine\runtime\python.exe" -s "app\luna_app.py"
pause
