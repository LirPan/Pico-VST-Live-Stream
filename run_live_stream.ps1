# 真·直播流（不点 Record）
# 前置：PC-Service 已开；头显 Connect 127.0.0.1 WORKING；Head+Send ON
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# FlClash 等系统代理会劫持本地 SDK 连接，必须清掉
$env:HTTP_PROXY = ""; $env:HTTPS_PROXY = ""; $env:ALL_PROXY = ""
$env:http_proxy = ""; $env:https_proxy = ""; $env:all_proxy = ""
$env:NO_PROXY = "127.0.0.1,localhost,::1"
$env:no_proxy = $env:NO_PROXY

$Adb = Join-Path $Root "tools\platform-tools\adb.exe"
if (Test-Path $Adb) {
    & $Adb reverse tcp:60061 tcp:60061 | Out-Null
    & $Adb reverse tcp:63901 tcp:63901 | Out-Null
    & $Adb reverse tcp:18765 tcp:18765 | Out-Null
    Write-Host "[ok] adb reverse 60061/63901/18765"
}

Write-Host ""
Write-Host "=== 真数据流 + 实时预览（不开 Record）==="
Write-Host "1. RoboticsServiceProcess 要在跑"
Write-Host "2. 头显 Network -> 127.0.0.1 Connect = WORKING"
Write-Host "3. Tracking: Head ON + Send ON（不要点 Record）"
Write-Host "4. 会弹出窗口 Pico VST Preview，按 q 退出"
Write-Host ""

Start-Process -FilePath (Join-Path $Root "start_preview.bat") -WorkingDirectory $Root
Write-Host "[ok] 已启动 start_preview.bat（新窗口）"
Write-Host "    预览窗标题: Pico VST Preview"
Write-Host "    输出目录: recordings\stream_时间戳\"
