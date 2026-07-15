@echo off
chcp 65001 >nul
cd /d "%~dp0"

REM FlClash 等代理会劫持本机 SDK，必须清空
set HTTP_PROXY=
set HTTPS_PROXY=
set ALL_PROXY=
set http_proxy=
set https_proxy=
set all_proxy=
set NO_PROXY=127.0.0.1,localhost,::1
set no_proxy=%NO_PROXY%

echo Starting Pico live stream + preview...
echo Working dir: %CD%
where python >nul 2>&1
if errorlevel 1 (
  echo [x] 找不到 python，请先安装并加入 PATH
  pause
  exit /b 1
)

python live_stream_sdk.py
echo.
echo Exited. Press any key to close.
pause >nul
