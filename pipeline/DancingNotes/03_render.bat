@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%~4"=="" (
  echo usage: 03_render.bat EVENTS.json MAPC.json AUDIO.wav OUT.mp4
  echo   EVENTS = 迁移后的规范事件 JSON; MAPC = 标定产物; AUDIO = 原始录音
  pause
  exit /b 1
)
if not exist node_modules (echo [X] 请先运行 02_install.bat & pause & exit /b 1)
echo === 正式渲染: 门禁 -^> render-data -^> Remotion -^> mux ===
python -X utf8 scripts\render_final.py --events "%~1" --mapc "%~2" --audio "%~3" --out "%~4"
if errorlevel 1 (echo [X] 正式渲染被拒绝或失败, 未产出成片 & pause & exit /b 1)
echo [OK] 完成: %~4
pause
