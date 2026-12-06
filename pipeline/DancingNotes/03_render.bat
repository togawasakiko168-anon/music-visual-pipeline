@echo off
chcp 65001 >nul
echo === 渲染三维母版（约 5 分钟 / 7232 帧 / 1080p60）===
if not exist node_modules (echo [X] 请先运行 02_install.bat & pause & exit /b 1)
call npx remotion render src/index.ts MusicScoreVisualizer out.mp4 --muted --gl=angle --concurrency=2
if errorlevel 1 (echo [X] 渲染失败 & pause & exit /b 1)
echo [OK] 完成: out.mp4
pause
