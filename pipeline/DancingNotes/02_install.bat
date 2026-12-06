@echo off
chcp 65001 >nul
echo === 安装依赖（首次会下载 Remotion + Chrome，约 300 MB）===
call npm install
if errorlevel 1 (echo [X] 安装失败 & pause & exit /b 1)

if not exist "public\score\score.svg" (
  echo [X] 缺 public\score\score.svg，请重新下载完整仓库 ZIP
  pause & exit /b 1
)

if not exist "public\score\piano.wav" (
  where ffmpeg >nul 2>nul || (echo [X] 没找到 ffmpeg，请先装 ffmpeg 再重跑本脚本 & pause & exit /b 1)
  echo === 从示例录音生成音轨 public\score\piano.wav ===
  ffmpeg -v error -y -i "..\..\examples\praeludium\Praeludium.mp3" -ar 48000 -ac 2 -c:a pcm_s16le "public\score\piano.wav"
  if errorlevel 1 (echo [X] 音轨生成失败 & pause & exit /b 1)
  echo [OK] 音轨已生成
)

echo [OK] 完成，接下来运行 03_render.bat
pause
