#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
真·数据流（不点 Record）+ 实时视频预览：
  - Tracking：Send ON → SDK 回调 → tracking_live.jsonl
  - 视频：RequestVRCamera → StartSendImage → 本机 :18765
    协议：4 字节大端 length + Annex-B H.264
    解码预览窗口：Pico VST Preview（按 q 退出）

用法：
  python live_stream_sdk.py
  python live_stream_sdk.py --no-preview
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import struct
import sys
import threading
import time
from ctypes import (
    CFUNCTYPE,
    POINTER,
    Structure,
    c_char,
    c_char_p,
    c_int,
    c_uint64,
    c_void_p,
)
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SDK_DIR = HERE / "tools" / "sdk_runtime"
DLL_PATH = SDK_DIR / "PXREARobotSDK.dll"
VIDEO_PORT = 18765
ADB = HERE / "tools" / "platform-tools" / "adb.exe"
PREVIEW_MAX_W = 1280

# ---- PXREA enums / structs ----
PXREAServerConnect = 1 << 2
PXREAServerDisconnect = 1 << 3
PXREADeviceFind = 1 << 4
PXREADeviceMissing = 1 << 5
PXREADeviceConnect = 1 << 9
PXREADeviceStateJson = 1 << 25
PXREADeviceCustomMessage = 1 << 26
PXREAFullMask = 0xFFFFFFFF


class PXREADevStateJson(Structure):
    _fields_ = [
        ("devID", c_char * 32),
        ("stateJson", c_char * 16352),
    ]


CallbackType = CFUNCTYPE(None, c_void_p, c_int, c_int, c_void_p)

devices: set[str] = set()
server_ok = False
lock = threading.Lock()
track_fp = None
track_count = 0
out_dir: Path | None = None

# latest BGR frame for preview
_frame_lock = threading.Lock()
_latest_frame = None
_video_stats = {"bytes": 0, "packets": 0, "decoded": 0, "err": ""}


def log(msg: str) -> None:
    print(msg, flush=True)


def adb_reverse() -> None:
    if not ADB.exists():
        return
    for p in (60061, 63901, VIDEO_PORT):
        os.system(f'"{ADB}" reverse tcp:{p} tcp:{p} >nul 2>&1')


def recv_exact(conn: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def start_video_receiver(bin_path: Path, enable_preview: bool) -> threading.Thread:
    def run():
        global _latest_frame
        codec = None
        if enable_preview:
            try:
                import av

                codec = av.CodecContext.create("h264", "r")
                log("[video] H.264 decoder ready (PyAV)")
            except Exception as e:
                log(f"[video] decoder init failed: {e}")
                _video_stats["err"] = str(e)

        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", VIDEO_PORT))
        srv.listen(1)
        log(f"[video] listening on :{VIDEO_PORT} -> {bin_path}")
        try:
            conn, addr = srv.accept()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            log(f"[video] connected from {addr}")
            t0 = time.time()
            with open(bin_path, "wb") as f:
                while True:
                    hdr = recv_exact(conn, 4)
                    if hdr is None:
                        break
                    (length,) = struct.unpack(">I", hdr)
                    if length <= 0 or length > 16 * 1024 * 1024:
                        log(f"[video] bad length={length}, stop")
                        break
                    payload = recv_exact(conn, length)
                    if payload is None:
                        break

                    f.write(hdr)
                    f.write(payload)
                    _video_stats["bytes"] += 4 + length
                    _video_stats["packets"] += 1

                    if codec is not None:
                        try:
                            import av

                            packet = av.Packet(payload)
                            for frame in codec.decode(packet):
                                img = frame.to_ndarray(format="bgr24")
                                with _frame_lock:
                                    _latest_frame = img
                                _video_stats["decoded"] += 1
                        except Exception as e:
                            # decoder may need a few packets before first frame
                            _video_stats["err"] = str(e)

                    total = _video_stats["bytes"]
                    if total % (2 * 1024 * 1024) < (4 + length):
                        dt = max(time.time() - t0, 1e-6)
                        log(
                            f"[video] {total/1e6:.1f} MB  "
                            f"({total/dt/1e6:.2f} MB/s)  "
                            f"pkt={_video_stats['packets']}  "
                            f"dec={_video_stats['decoded']}"
                        )
            conn.close()
            log(f"[video] closed, total {_video_stats['bytes']/1e6:.2f} MB")
        except OSError as e:
            log(f"[video] error: {e}")
        finally:
            srv.close()

    th = threading.Thread(target=run, daemon=True, name="video-recv")
    th.start()
    return th


def preview_loop(stop_event: threading.Event) -> None:
    """Must run on main thread for OpenCV GUI on Windows."""
    import cv2

    win = "Pico VST Preview"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    log("[preview] window open — press q to quit")
    last_info = 0.0
    while not stop_event.is_set():
        frame = None
        with _frame_lock:
            if _latest_frame is not None:
                frame = _latest_frame.copy()
        if frame is not None:
            h, w = frame.shape[:2]
            if w > PREVIEW_MAX_W:
                scale = PREVIEW_MAX_W / w
                frame = cv2.resize(frame, (int(w * scale), int(h * scale)))
            now = time.time()
            if now - last_info > 0.5:
                txt = (
                    f"{w}x{h}  dec={_video_stats['decoded']}  "
                    f"track={track_count}  "
                    f"{_video_stats['bytes']/1e6:.1f}MB"
                )
                cv2.putText(
                    frame,
                    txt,
                    (12, 28),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 220, 0),
                    2,
                    cv2.LINE_AA,
                )
                last_info = now
            cv2.imshow(win, frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            log("[preview] q pressed, stopping")
            stop_event.set()
            break
        if frame is None:
            time.sleep(0.01)
    cv2.destroyAllWindows()


def make_callback(sdk):
    @CallbackType
    def on_cb(context, typ, status, user_data):
        global server_ok, track_count, track_fp
        try:
            if typ == PXREAServerConnect:
                server_ok = True
                log("[sdk] server connected")
            elif typ == PXREAServerDisconnect:
                server_ok = False
                log("[sdk] server disconnected")
            elif typ == PXREADeviceFind:
                devid = ctypes.cast(user_data, c_char_p).value
                if devid:
                    d = devid.decode("utf-8", errors="ignore")
                    with lock:
                        devices.add(d)
                    log(f"[sdk] device find: {d}")
            elif typ == PXREADeviceConnect:
                devid = ctypes.cast(user_data, c_char_p).value
                if devid:
                    d = devid.decode("utf-8", errors="ignore")
                    with lock:
                        devices.add(d)
                    log(f"[sdk] device connect: {d} status={status}")
            elif typ == PXREADeviceMissing:
                devid = ctypes.cast(user_data, c_char_p).value
                if devid:
                    d = devid.decode("utf-8", errors="ignore")
                    with lock:
                        devices.discard(d)
                    log(f"[sdk] device missing: {d}")
            elif typ == PXREADeviceStateJson and user_data:
                dsj = ctypes.cast(user_data, POINTER(PXREADevStateJson)).contents
                raw = bytes(dsj.stateJson).split(b"\x00", 1)[0].decode("utf-8", errors="ignore")
                if not raw:
                    return
                try:
                    obj = json.loads(raw)
                except json.JSONDecodeError:
                    return
                if obj.get("functionName") != "Tracking":
                    return
                val = obj.get("value")
                if isinstance(val, str):
                    try:
                        val = json.loads(val)
                    except json.JSONDecodeError:
                        pass
                if track_fp is not None:
                    track_fp.write(json.dumps(val, ensure_ascii=False) + "\n")
                    track_count += 1
                    if track_count % 180 == 0:
                        log(f"[track] frames={track_count}")
        except Exception as e:
            log(f"[sdk] callback error: {e}")

    sdk._cb_ref = on_cb
    return on_cb


def main() -> None:
    global track_fp, out_dir
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-preview", action="store_true", help="disable OpenCV window")
    args = parser.parse_args()
    enable_preview = not args.no_preview

    if not DLL_PATH.exists():
        sys.exit(f"[x] missing DLL: {DLL_PATH}")

    if enable_preview:
        try:
            import av  # noqa: F401
            import cv2  # noqa: F401
        except ImportError as e:
            sys.exit(f"[x] preview deps missing: {e}\n  pip install av opencv-python numpy")

    os.add_dll_directory(str(SDK_DIR))
    os.environ["PATH"] = str(SDK_DIR) + os.pathsep + os.environ.get("PATH", "")

    adb_reverse()

    out_dir = HERE / "recordings" / f"stream_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    out_dir.mkdir(parents=True, exist_ok=True)
    video_bin = out_dir / "vst_stream.bin"
    track_path = out_dir / "tracking_live.jsonl"

    log(f"[i] output: {out_dir}")
    log("[i] headset: WORKING + Head ON + Send ON, DO NOT press Record")
    log(f"[i] preview: {'ON (press q to quit)' if enable_preview else 'OFF'}")

    start_video_receiver(video_bin, enable_preview=enable_preview)
    time.sleep(0.3)

    dll = ctypes.WinDLL(str(DLL_PATH))
    dll.PXREAInit.argtypes = [c_void_p, CallbackType, c_int]
    dll.PXREAInit.restype = c_int
    dll.PXREADeinit.argtypes = []
    dll.PXREADeinit.restype = c_int
    dll.PXREADeviceControlJson.argtypes = [c_char_p, c_char_p]
    dll.PXREADeviceControlJson.restype = c_int

    cb = make_callback(dll)
    rc = dll.PXREAInit(None, cb, PXREAFullMask)
    log(f"[sdk] PXREAInit rc={rc}")
    if rc != 0:
        sys.exit("[x] PXREAInit failed — is RoboticsServiceProcess running?")

    track_fp = open(track_path, "a", encoding="utf-8")

    cam_value = {
        "on": 1,
        "port": VIDEO_PORT,
        "width": 2160,
        "height": 810,
        "fps": 60,
        "bitrate": 20 * 1024 * 1024,
        "captureRenderMode": 2,
    }
    payload = json.dumps(
        {
            "functionName": "RequestVRCamera",
            "value": json.dumps(cam_value, separators=(",", ":")),
        },
        ensure_ascii=False,
    ).encode("utf-8")

    def adb_serials() -> list[str]:
        sns: list[str] = []
        if not ADB.exists():
            return sns
        try:
            import subprocess

            out = subprocess.check_output([str(ADB), "devices"], text=True, timeout=5)
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "device":
                    sns.append(parts[0])
        except Exception:
            pass
        return sns

    def candidates_now() -> list[str]:
        with lock:
            found = list(devices)
        # 动态读取当前 USB 序列号，兼容换设备
        ordered = found + adb_serials() + ["TestDevice"]
        seen: set[str] = set()
        return [x for x in ordered if not (x in seen or seen.add(x))]

    def send_open_camera() -> bool:
        ok = False
        for devid in candidates_now():
            log(f"[sdk] RequestVRCamera -> {devid}")
            r = dll.PXREADeviceControlJson(devid.encode("utf-8"), payload)
            log(f"[sdk] DeviceControlJson rc={r}")
            if r == 0:
                ok = True
        return ok

    log("[i] waiting for headset device...")
    sent = False
    for i in range(150):
        if devices and not sent:
            log(f"[sdk] devices online: {list(devices)}")
            sent = send_open_camera()
            break
        if i in (25, 50, 100) and not devices:
            log("[!] still no device — Connect 127.0.0.1 until WORKING")
        time.sleep(0.2)

    if not devices:
        log("[!] no device find yet; trying known SN")
        send_open_camera()

    stop_event = threading.Event()

    def device_watch():
        """若头显在预览阶段才上线，补发一次开相机。"""
        opened = sent
        while not stop_event.is_set():
            if devices and not opened:
                log(f"[sdk] late device online: {list(devices)}")
                send_open_camera()
                opened = True
            time.sleep(0.5)

    threading.Thread(target=device_watch, daemon=True, name="device-watch").start()

    def cleanup():
        log("[i] stopping...")
        stop = {
            "functionName": "RequestVRCamera",
            "value": json.dumps({"on": 0, "port": VIDEO_PORT}, separators=(",", ":")),
        }
        stop_payload = json.dumps(stop).encode("utf-8")
        for devid in candidates_now():
            try:
                dll.PXREADeviceControlJson(devid.encode("utf-8"), stop_payload)
            except Exception:
                pass
        try:
            dll.PXREADeinit()
        except Exception:
            pass
        if track_fp:
            track_fp.close()
        log(f"[✓] tracking lines={track_count} -> {track_path}")
        log(
            f"[✓] video -> {video_bin} "
            f"({video_bin.stat().st_size if video_bin.exists() else 0} bytes, "
            f"decoded={_video_stats['decoded']})"
        )

    try:
        if enable_preview:
            preview_loop(stop_event)
        else:
            log("[i] streaming... Ctrl+C to stop")
            while not stop_event.is_set():
                time.sleep(1)
    except KeyboardInterrupt:
        stop_event.set()
    finally:
        cleanup()


if __name__ == "__main__":
    main()
