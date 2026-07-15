# Pico 4 Ultra 实时 Tracking + VST 视频流（含预览）

本文说明如何在 **不使用 Record 录制按钮** 的情况下，把 Pico 头显的：

1. **Tracking 姿态数据**（实时 JSON）
2. **VST 透视相机视频**（实时 H.264 流 + 桌面预览）

传到 Windows PC，供你们自己的系统使用。

已在 **Pico 4 Ultra（企业版 VST）+ Windows + USB** 环境验证可用。

---

## 1. 原理（同事必读）

| 数据 | 怎么出来 | PC 怎么接 |
|------|----------|-----------|
| Tracking | 头显 XRoboToolkit 里 **Head ON + Send ON** | 经 PC-Service → SDK 回调 |
| VST 视频 | PC 发 `RequestVRCamera` → 头显开相机并 `StartSendImage` | TCP 推到本机 **18765**，解码预览 |

**不要点 Record。** Record 是落盘 mp4/txt 的另一条路；本方案是真直播流。

公司 Wi‑Fi 常有设备隔离，设备 ping 不通 PC。因此固定用法：

- USB 连接 + `adb reverse`
- 头显 Network 填 **`127.0.0.1`**（不是 PC 的局域网 IP）

---

## 2. 目录结构

```
Pico相机流捕获/
├── README.md                 ← 本文件
├── live_stream_sdk.py        ← 主程序：SDK + 收流 + 解码预览
├── start_preview.bat         ← 双击启动（推荐）
├── run_live_stream.ps1       ← 设好 adb reverse 再启动
├── grant_xrobot_perms.ps1    ← 给 APK 授权
├── fix_pico_usb.ps1          ← USB / 驱动排错
├── downloads/
│   └── XRoboToolkit-PICO-1.1.1.apk
├── tools/
│   ├── PC-Service-win/       ← RoboticsServiceProcess.exe
│   ├── platform-tools/       ← adb
│   ├── sdk_runtime/          ← PXREARobotSDK.dll 等
│   └── usb_drivers/
└── recordings/               ← 每次运行自动新建 stream_时间戳/
```

每次成功运行后，输出在：

```
recordings/stream_YYYYMMDD_HHMMSS/
  tracking_live.jsonl   # 每行一条 Tracking JSON
  vst_stream.bin        # 长度前缀 + Annex-B H.264 原始流
```

桌面会弹出预览窗：**Pico VST Preview**（按 `q` 退出）。

---

## 3. 环境准备（只做一次）

### 3.1 硬件 / 系统

- Pico 4 Ultra（需企业 VST 能力；本机已验证 `persist.pico.vst.switch.state=1`）
- Windows 10/11 PC
- **数据线**（需支持数据，不能是纯充电线）
- 头显开启开发者选项 / USB 调试

### 3.2 软件依赖

1. **Python 3**（已加入 PATH）  
   安装预览依赖：

   ```bat
   pip install -r requirements.txt
   ```
   （或：`pip install av opencv-python numpy`）
2. **PC-Service**  
   已放在 `tools\PC-Service-win\`。首次可双击运行一次 `RoboticsServiceProcess.exe`。

3. **头显安装 XRoboToolkit**

   ```bat
   tools\platform-tools\adb.exe install -r -g downloads\XRoboToolkit-PICO-1.1.1.apk
   powershell -ExecutionPolicy Bypass -File grant_xrobot_perms.ps1
   ```

4. **代理注意**  
   若本机开了 Clash / FlClash 等，脚本会清空当前进程的 `HTTP_PROXY`。  
   本地 SDK 必须直连 `127.0.0.1:60061`，不能走代理。

---

## 4. 每次使用流程（标准操作）

### 步骤 A：PC

1. USB 连接 Pico，确认：

   ```bat
   tools\platform-tools\adb.exe devices
   ```

   应显示 `xxxxxx device`（不是 `unauthorized`）。

2. 启动 **PC-Service**（若未在运行）：

   ```
   tools\PC-Service-win\RoboticsServiceProcess.exe
   ```

3. 启动收流 + 预览（任选其一）：

   - 双击 **`start_preview.bat`**
   - 或 PowerShell：

     ```powershell
     .\run_live_stream.ps1
     ```

   脚本会自动：

   - `adb reverse`：`60061` / `63901` / `18765`
   - 连接 SDK、监听视频口、弹出预览窗

### 步骤 B：头显

1. 打开 **XRoboToolkit**  
   （若点不开，可从 PC 强制启动，见下方「常用 ADB」）

2. **Network**
   - IP：`127.0.0.1`
   - 点 **Connect**
   - 等到状态 **WORKING**

3. **Tracking**
   - **Head ON**
   - **Send ON**
   - **不要点 Record**

4. 回到 PC：应看到
   - 控制台有 `[sdk] device find` / `[track] frames=...` / `[video] ... MB`
   - 窗口 **Pico VST Preview** 有实时画面

### 步骤 C：停止

- 预览窗按 **`q`**，或关闭控制台窗口
- 头显可保持 WORKING，下次再开 PC 脚本即可

---

## 5. 成功标志

| 现象 | 含义 |
|------|------|
| `[sdk] server connected` | 已连上本机 PC-Service |
| `[sdk] device find: TestDevice` 或真实 SN | 头显已上线 |
| `[video] connected from ...` | 相机流已接通 |
| `[track] frames=...` 增大 | Tracking 在收 |
| 预览窗有画面 | H.264 解码正常 |
| `recordings\stream_*\` 下 jsonl / bin 变大 | 落盘正常 |

---

## 6. 常用 ADB 命令

```bat
REM 查看设备
tools\platform-tools\adb.exe devices

REM 端口反代（脚本一般会自动做）
tools\platform-tools\adb.exe reverse tcp:60061 tcp:60061
tools\platform-tools\adb.exe reverse tcp:63901 tcp:63901
tools\platform-tools\adb.exe reverse tcp:18765 tcp:18765

REM 启用并打开 XRoboToolkit（应用被禁用或点不开时）
tools\platform-tools\adb.exe shell pm enable com.xrobotoolkit.client
tools\platform-tools\adb.exe shell am start -n com.xrobotoolkit.client/com.unity3d.player.UnityPlayerActivity

REM 授权（安装后执行一次）
powershell -ExecutionPolicy Bypass -File grant_xrobot_perms.ps1
```

---

## 7. 排错

| 问题 | 处理 |
|------|------|
| `adb devices` 空 / unauthorized | 换数据线；头显点允许 USB 调试；可跑 `fix_pico_usb.ps1` |
| 头显连不上 / 不是 WORKING | 确认 PC-Service 在跑；确认 reverse 三条端口；IP 必须是 **127.0.0.1** |
| SDK 连上但无 device | 头显先 Disconnect 再 Connect；关闭系统代理后再开脚本 |
| 有 Tracking 无视频 | 确认企业 VST；看是否弹出 Receive VR camera；脚本会发 `RequestVRCamera` |
| 有视频文件但预览黑 | 确认已 `pip install av opencv-python numpy`；用 `start_preview.bat` 开（需带 GUI） |
| XRoboToolkit 点不开 | 可能被禁用：`adb shell pm enable com.xrobotoolkit.client` 后再 `am start` |
| 公司 Wi‑Fi 直连 PC IP 失败 | **正常**，不要改回局域网 IP，继续用 USB + `127.0.0.1` |

---

## 8. 对接你们自己的系统

当前落盘格式：

- **Tracking**：`tracking_live.jsonl`，每行一个 JSON（含 `Head.pose`、时间戳等）
- **视频**：`vst_stream.bin`  
  帧格式为：`4 字节大端 length` + `Annex-B H.264 payload`  
  分辨率常用 **2160×810 @ 60**（以实际编码为准）

实时对接时可直接改 `live_stream_sdk.py`：

- Tracking：在 SDK 回调 `PXREADeviceStateJson` 里转发
- 视频：在收包解码处把 BGR/`numpy` 帧送进你们管线（预览用的就是同一路）

不要依赖 Record 产生的 `CameraRecord_*.mp4` / `trackingData_*.txt`，那是另一条产品路径。

---

## 9. 一句话检查清单

1. USB 已连，`adb devices` 正常  
2. `RoboticsServiceProcess` 在跑  
3. 双击 `start_preview.bat`  
4. 头显 Connect **`127.0.0.1`** → **WORKING**  
5. **Head + Send ON**，不点 Record  
6. 看到 **Pico VST Preview** 画面  

完成以上即表示本方案工作正常。
