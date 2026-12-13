@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "engine\runtime\python.exe" goto noengine
"engine\runtime\python.exe" -s "app\check_ready.py"
if errorlevel 1 goto wait
start "" "engine\runtime\pythonw.exe" -s "app\luna_app.py"
exit /b
:noengine
echo.
echo   找不到语音引擎（engine 文件夹），露娜启动不了。
echo   请按照 README 的安装步骤，把 common.7z.001 解压到这个文件夹里（右键 -^> 7-Zip -^> 提取到当前位置）。
echo.
echo   Engine folder not found. Please follow the README:
echo   extract common.7z.001 into this folder (right-click -^> 7-Zip -^> Extract Here).
echo.
:wait
pause
