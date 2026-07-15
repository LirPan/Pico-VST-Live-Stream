# grant_xrobot_perms.ps1 — 一键给 XRoboToolkit 开齐录制/Tracking 所需权限
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$adb = Join-Path $here "tools\platform-tools\adb.exe"
$pkg = "com.xrobotoolkit.client"
$apk = Join-Path $here "downloads\XRoboToolkit-PICO-1.1.1.apk"

Write-Host "Reinstall with -g ..." -ForegroundColor Cyan
& $adb install -r -g $apk

$perms = @(
  "android.permission.CAMERA","android.permission.RECORD_AUDIO",
  "android.permission.READ_EXTERNAL_STORAGE","android.permission.WRITE_EXTERNAL_STORAGE",
  "android.permission.READ_MEDIA_VIDEO","android.permission.READ_MEDIA_IMAGES","android.permission.READ_MEDIA_AUDIO",
  "com.picovr.permission.HAND_TRACKING","com.picovr.permission.FACE_TRACKING"
)
foreach ($p in $perms) { & $adb shell pm grant $pkg $p 2>$null; Write-Host "grant $p" }

foreach ($op in @("MANAGE_EXTERNAL_STORAGE","WRITE_EXTERNAL_STORAGE","READ_EXTERNAL_STORAGE","LEGACY_STORAGE","NO_ISOLATED_STORAGE")) {
  & $adb shell appops set $pkg $op allow 2>$null
  Write-Host "appops $op allow"
}

& $adb shell "mkdir -p /sdcard/Android/data/$pkg/files/record /sdcard/Android/data/$pkg/files/tracking"
& $adb reverse tcp:60061 tcp:60061 2>$null
& $adb reverse tcp:63901 tcp:63901 2>$null
& $adb reverse tcp:18765 tcp:18765 2>$null

Write-Host "Opening All-files access page — please toggle ALLOW on headset" -ForegroundColor Yellow
& $adb shell am start -a android.settings.MANAGE_APP_ALL_FILES_ACCESS_PERMISSION -d "package:$pkg"
& $adb shell monkey -p $pkg -c android.intent.category.LAUNCHER 1 2>$null
Write-Host "Done." -ForegroundColor Green
