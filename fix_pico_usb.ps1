# fix_pico_usb.ps1 — 检测 Pico USB 并尝试绑定 ADB 驱动
# 用法: 右键「使用 PowerShell 运行」或在本目录执行 .\fix_pico_usb.ps1
$ErrorActionPreference = "Continue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$adbCandidates = @(
  (Join-Path $here "tools\platform-tools\adb.exe"),
  (Join-Path $here "tools\scrcpy\scrcpy-win64-v3.3.1\adb.exe")
)
$adb = $adbCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
$googleInf = Join-Path $here "tools\usb_drivers\usb_driver\android_winusb.inf"

Write-Host "==== 1) 当前 USB 异常设备 ====" -ForegroundColor Cyan
pnputil /enum-devices /problem

Write-Host "`n==== 2) 查找 Pico / Android (VID 2D40 / 18D1) ====" -ForegroundColor Cyan
$devs = Get-PnpDevice -PresentOnly -EA SilentlyContinue | Where-Object {
  $_.InstanceId -match 'VID_2D40|VID_18D1' -or $_.FriendlyName -match 'Pico|Android|ADB|PUI'
}
if (-not $devs) {
  Write-Host "未发现 Pico USB 枚举。请按下面做完后重新运行本脚本：" -ForegroundColor Yellow
  Write-Host "  1. 换一根【能传数据】的 USB-C 线（不要只用充电线）"
  Write-Host "  2. 插电脑主板 USB 口（尽量不用前面板/HUB）"
  Write-Host "  3. 头显：设置 → 通用 → 开发者 → 打开 USB 调试"
  Write-Host "  4. 头显：USB 连接选【文件传输】"
  Write-Host "  5. 戴上头显，弹窗点【允许 USB 调试】"
  Write-Host "  6. 若设备管理器出现黄色感叹号：右键→更新驱动→浏览计算机→选："
  Write-Host "     $((Join-Path $here 'tools\usb_drivers\usb_driver'))"
} else {
  $devs | Format-Table Status,Class,FriendlyName,InstanceId -AutoSize
  foreach ($d in $devs) {
    if ($d.Status -ne 'OK') {
      Write-Host "尝试对异常设备更新驱动: $($d.FriendlyName)" -ForegroundColor Yellow
      if (Test-Path $googleInf) {
        pnputil /add-driver $googleInf /install | Out-Host
      }
      # 触发重新枚举
      Disable-PnpDevice -InstanceId $d.InstanceId -Confirm:$false -EA SilentlyContinue
      Start-Sleep 1
      Enable-PnpDevice -InstanceId $d.InstanceId -Confirm:$false -EA SilentlyContinue
    }
  }
}

Write-Host "`n==== 3) adb devices ====" -ForegroundColor Cyan
if (-not $adb) { Write-Host "找不到 adb.exe"; exit 1 }
& $adb kill-server 2>$null
& $adb start-server
& $adb devices -l
Write-Host "`n若显示 unauthorized：戴上头显点允许，再跑一次本脚本。" -ForegroundColor Green
