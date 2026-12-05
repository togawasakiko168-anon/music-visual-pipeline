@echo off
chcp 65001 >nul
echo === 音乐可视化 · 环境检查 ===
where node >nul 2>nul || (echo [X] 没找到 node，请先装 Node.js 22 & pause & exit /b 1)
for /f %%v in ('node -v') do echo [OK] Node %%v
where npm >nul 2>nul && (for /f %%v in ('npm -v') do echo [OK] npm %%v) || echo [X] 没找到 npm
if exist node_modules (echo [OK] 依赖已安装) else (echo [!] 依赖未安装，请运行 02_install.bat)
pause
