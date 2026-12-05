@echo off
chcp 65001 >nul
echo === 安装依赖（首次会下载 Remotion + Chrome，约 300 MB）===
call npm install
if errorlevel 1 (echo [X] 安装失败 & pause & exit /b 1)
echo [OK] 完成，接下来运行 03_render.bat
pause
