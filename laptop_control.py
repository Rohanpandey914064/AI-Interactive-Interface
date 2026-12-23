"""Background Windows System Tray app for hand-gesture laptop control.

Runs invisibly (via pythonw.exe) with a tray icon near the clock/Wi-Fi area:
- Click / Toggle ON-OFF to enable/disable webcam hand tracking (releases camera when OFF).
- Right hand closed fist: smooth accelerated cursor movement.
- Right hand open + double thumb+index pinch: Left Click.
- Right hand open + double thumb+middle pinch: Right Click.
- Left hand hold thumb+index pinch: smooth Scroll UP.
- Left hand hold thumb+middle pinch: smooth Scroll DOWN.
- Open hand horizontal swipe: Alt+Tab window switch.
"""

import ctypes
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if sys.stdout is None or sys.stderr is None:
    _log = open(ROOT / "laptop_control.log", "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = _log
    if sys.stderr is None:
        sys.stderr = _log

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision
from PIL import Image, ImageDraw
import pystray

from gesture_config import (
    compute_signature,
    load_config,
    match_signature,
    run_custom_action,
)
from dashboard import open_dashboard, start_dashboard_server
MODEL_PATH = ROOT / "vendor" / "hand_landmarker.task"
FACE_MODEL_PATH = ROOT / "vendor" / "face_landmarker.task"
STARTUP_VBS = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Magic-Hand.vbs"
LAUNCHER_VBS = ROOT / "Launch Laptop Control.vbs"

# --- Windows user32 input helpers ---
user32 = ctypes.windll.user32
SCREEN_W = user32.GetSystemMetrics(0)
SCREEN_H = user32.GetSystemMetrics(1)

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP = 0x0002
VK_MENU = 0x12
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_LWIN = 0x5B
VK_TAB = 0x09
VK_D = 0x44
VK_S = 0x53
VK_MEDIA_PLAY_PAUSE = 0xB3
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF


def win_move(nx: float, ny: float):
    px = max(0, min(SCREEN_W - 1, int(round(nx * (SCREEN_W - 1)))))
    py = max(0, min(SCREEN_H - 1, int(round(ny * (SCREEN_H - 1)))))
    user32.SetCursorPos(px, py)


def win_left_click():
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def win_double_click():
    win_left_click()
    time.sleep(0.05)
    win_left_click()


def win_right_click():
    user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)


def win_scroll(delta: int):
    user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(delta), 0)


def win_ctrl_scroll(delta: int):
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(delta), 0)
    user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def win_combo(*vks):
    def _send():
        for vk in vks:
            user32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.03)
        for vk in reversed(vks):
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.02)

    threading.Thread(target=_send, daemon=True).start()


def win_play_pause():
    user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 0, 0)
    user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, KEYEVENTF_KEYUP, 0)


def win_key_tap(vk: int):
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


_brightness_lock = threading.Lock()
_brightness_val = [None]


def adjust_brightness(delta_pct: int):
    """Adjusts laptop screen brightness via WMI in a background thread."""
    def _run():
        if not _brightness_lock.acquire(blocking=False):
            return
        try:
            cmd = (
                "$b = (Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness; "
                f"$n = [Math]::Max(5, [Math]::Min(100, $b + ({int(delta_pct)}))); "
                "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, $n)"
            )
            subprocess.run(
                ["powershell.exe", "-NoLogo", "-NoProfile", "-Command", cmd],
                capture_output=True, creationflags=0x08000000, timeout=3
            )
        except Exception:
            pass
        finally:
            _brightness_lock.release()

    threading.Thread(target=_run, daemon=True).start()


def win_alt_tab(reverse: bool = False):
    def _send():
        user32.keybd_event(VK_MENU, 0, 0, 0)
        time.sleep(0.04)
        if reverse:
            user32.keybd_event(VK_SHIFT, 0, 0, 0)
            time.sleep(0.02)
        user32.keybd_event(VK_TAB, 0, 0, 0)
        time.sleep(0.04)
        user32.keybd_event(VK_TAB, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)
        if reverse:
            user32.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)

    threading.Thread(target=_send, daemon=True).start()


# --- Tuned gesture constants (Windows Enhance Pointer Precision style) ---
EPP_MIN_GAIN = 0.55      # sub-1x precision for very slow micro-aiming
EPP_MAX_GAIN = 5.5       # high gain for fast across-screen flicks
EPP_V_LOW = 0.04         # speed (screen/s) below which precision mode dominates
EPP_V_HIGH = 0.42        # speed (screen/s) where max flick gain is reached
DEADZONE = 0.0003        # tiny camera noise floor
ALPHA_MIN = 0.24         # heavy jitter smoothing when moving slowly
ALPHA_MAX = 0.72         # responsive low-lag smoothing on fast flicks
DOUBLE_PINCH_S = 0.90
HOLD_DRAG_S = 0.35       # hold thumb+index pinch this long to grab/drag (LEFTDOWN until release)
CLICK_PINCH_ON = 0.34
CLICK_PINCH_OFF = 0.39
CLICK_FREEZE_S = 0.16
FAST_MOVE_VETO = 0.45
SCROLL_INTERVAL_S = 0.028
SCROLL_STEP = 38


def epp_gain(speed: float) -> float:
    """Windows Enhance Pointer Precision transfer curve: sub-1x slow, smooth ramp on fast flicks."""
    if speed <= EPP_V_LOW:
        return EPP_MIN_GAIN + (1.0 - EPP_MIN_GAIN) * (speed / EPP_V_LOW) * 0.45
    t = min(1.0, (speed - EPP_V_LOW) / (EPP_V_HIGH - EPP_V_LOW))
    # Smooth power curve for natural acceleration
    curved = t ** 1.35
    return 0.75 + (EPP_MAX_GAIN - 0.75) * curved


def dist2d(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def hand_size(lm) -> float:
    return max(1e-4, dist2d(lm[0], lm[9]))


def finger_gap(lm, tip_idx: int) -> float:
    return dist2d(lm[4], lm[tip_idx]) / hand_size(lm)


def is_fist(lm) -> bool:
    w = lm[0]
    return (
        dist2d(w, lm[8]) < dist2d(w, lm[6]) * 1.15
        and dist2d(w, lm[12]) < dist2d(w, lm[10]) * 1.15
        and dist2d(w, lm[16]) < dist2d(w, lm[14]) * 1.15
        and dist2d(w, lm[20]) < dist2d(w, lm[18]) * 1.15
    )


def finger_extended(lm, tip: int, pip: int, ratio: float = 1.15) -> bool:
    return dist2d(lm[0], lm[tip]) > dist2d(lm[0], lm[pip]) * ratio


def is_open_hand(lm) -> bool:
    extended = sum(1 for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)) if finger_extended(lm, tip, pip))
    return extended >= 3


def is_three_fingers(lm) -> bool:
    """Index, Middle, Ring extended; Pinky curled."""
    return (
        finger_extended(lm, 8, 6, 1.15)
        and finger_extended(lm, 12, 10, 1.15)
        and finger_extended(lm, 16, 14, 1.15)
        and not finger_extended(lm, 20, 18, 1.12)
    )


def is_victory(lm) -> bool:
    """Index + Middle extended (Peace/V sign); Ring + Pinky curled."""
    return (
        finger_extended(lm, 8, 6, 1.15)
        and finger_extended(lm, 12, 10, 1.15)
        and not finger_extended(lm, 16, 14, 1.12)
        and not finger_extended(lm, 20, 18, 1.12)
    )


def is_namaste(right_lm, left_lm) -> bool:
    """Both hands pressed together (Namaste pose) for 2s Sleep/Wake lock."""
    if right_lm is None or left_lm is None:
        return False
    if not (is_open_hand(right_lm) and is_open_hand(left_lm)):
        return False
    hs = max(1e-4, (hand_size(right_lm) + hand_size(left_lm)) * 0.5)
    palm_close = dist2d(right_lm[9], left_lm[9]) < hs * 1.15
    idx_close = dist2d(right_lm[8], left_lm[8]) < hs * 1.15
    mid_close = dist2d(right_lm[12], left_lm[12]) < hs * 1.15
    return palm_close and idx_close and mid_close


class HandController:
    def __init__(self):
        self.enabled = True
        self.locked = False
        self.on_lock_change = None
        self.stop_event = threading.Event()
        self.cursor_x = 0.5
        self.cursor_y = 0.5
        self._cfg_lock = threading.Lock()
        self.cfg = load_config()
        self._live_sigs = {"right": None, "left": None}
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def reload_config(self):
        with self._cfg_lock:
            self.cfg = load_config()

    def get_live_signature(self, hand: str):
        with self._cfg_lock:
            sig = self._live_sigs.get(hand)
            return list(sig) if sig is not None else None

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def _loop(self):
        base_options = mp_python.BaseOptions(model_asset_path=str(MODEL_PATH))
        options = mp_vision.HandLandmarkerOptions(
            base_options=base_options,
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.55,
            min_hand_presence_confidence=0.55,
            min_tracking_confidence=0.55,
        )
        landmarker = mp_vision.HandLandmarker.create_from_options(options)

        cap = None
        was_fist = False
        prev_kx = prev_ky = 0.0
        prev_kt = 0.0
        smooth_dx = smooth_dy = 0.0
        last_px = last_py = -1
        idx_down = mid_down = ring_down = pinky_down = False
        idx_down_at = 0.0
        pinky_down_at = 0.0
        pinky_start_y = 0.0
        pinky_moved = False
        last_vol_at = 0.0
        idx_dragging = False
        idx_first_at = mid_first_at = 0.0
        freeze_until = 0.0
        left_idx_down = left_mid_down = False
        last_scroll_at = 0.0
        last_alt_tab_at = 0.0
        last_vswipe_at = 0.0
        swipe_hist = []
        vswipe_hist = []
        zoom_prev_dist = None
        last_zoom_at = 0.0
        namaste_since = None
        namaste_last_ok = 0.0
        namaste_toggled = False
        victory_since = None
        victory_last_ok = 0.0
        left_victory_since = None
        left_victory_last_ok = 0.0
        left_victory_fired = False
        last_play_at = 0.0
        left_3_y = None
        last_bright_at = 0.0
        custom_state = {}
        face_landmarker = None
        rwink_at = None
        rwink_first_at = 0.0
        last_ts_ms = 0
        prev_palm_x = prev_palm_y = None
        prev_palm_t = 0.0

        try:
            while not self.stop_event.is_set():
                if not self.enabled:
                    if cap is not None:
                        cap.release()
                        cap = None
                    if idx_dragging:
                        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                        idx_dragging = False
                    was_fist = False
                    idx_down = mid_down = left_idx_down = left_mid_down = False
                    swipe_hist.clear()
                    time.sleep(0.15)
                    continue

                if cap is None:
                    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                    cap.set(cv2.CAP_PROP_FPS, 30)
                    if not cap.isOpened():
                        cap.release()
                        cap = None
                        time.sleep(1.0)
                        continue

                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.02)
                    continue

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                now = time.monotonic()
                ts_ms = max(last_ts_ms + 1, int(now * 1000))
                last_ts_ms = ts_ms

                res = landmarker.detect_for_video(mp_img, ts_ms)
                right_lm = None
                left_lm = None
                if res.hand_landmarks and res.handedness:
                    for lm, hd in zip(res.hand_landmarks, res.handedness):
                        label = hd[0].category_name.lower()
                        # Unflipped camera frame: MediaPipe "Right" = user's right hand, "Left" = left hand
                        if label == "right" and right_lm is None:
                            right_lm = lm
                        elif label == "left" and left_lm is None:
                            left_lm = lm
                        elif right_lm is None:
                            right_lm = lm

                with self._cfg_lock:
                    self._live_sigs["right"] = compute_signature(right_lm) if right_lm is not None else None
                    self._live_sigs["left"] = compute_signature(left_lm) if left_lm is not None else None
                    cfg = self.cfg
                en = cfg.get("enabled", {})
                custom_list = cfg.get("custom", [])

                # --- RIGHT EYE DOUBLE WINK -> Left Click (optional, runs on same webcam frame) ---
                if en.get("eye_click", True) and not self.locked and FACE_MODEL_PATH.exists():
                    if face_landmarker is None:
                        f_opts = mp_vision.FaceLandmarkerOptions(
                            base_options=mp_python.BaseOptions(model_asset_path=str(FACE_MODEL_PATH)),
                            running_mode=mp_vision.RunningMode.VIDEO,
                            num_faces=1,
                            min_face_detection_confidence=0.55,
                            min_face_presence_confidence=0.55,
                            min_tracking_confidence=0.55,
                        )
                        face_landmarker = mp_vision.FaceLandmarker.create_from_options(f_opts)
                    f_res = face_landmarker.detect_for_video(mp_img, ts_ms)
                    if f_res.face_landmarks:
                        flm = f_res.face_landmarks[0]
                        ear_r = dist2d(flm[159], flm[145]) / max(1e-4, dist2d(flm[33], flm[133]))
                        ear_l = dist2d(flm[386], flm[374]) / max(1e-4, dist2d(flm[362], flm[263]))
                        if ear_r < 0.19 and ear_l > 0.22:
                            if rwink_at is None:
                                rwink_at = now
                        elif rwink_at is not None and ear_r > 0.22:
                            dur = now - rwink_at
                            rwink_at = None
                            if 0.08 <= dur <= 0.65:
                                if now - rwink_first_at <= 0.90:
                                    rwink_first_at = 0.0
                                    win_left_click()
                                else:
                                    rwink_first_at = now
                    else:
                        rwink_at = None
                else:
                    rwink_at = None

                # --- NAMASTE HOLD (2.0s) -> Sleep / Wake Gesture Lock ---
                if en.get("namaste_lock", True) and is_namaste(right_lm, left_lm):
                    namaste_last_ok = now
                    if namaste_since is None:
                        namaste_since = now
                        namaste_toggled = False
                    elif not namaste_toggled and now - namaste_since >= 2.0:
                        namaste_toggled = True
                        self.locked = not self.locked
                        if idx_dragging:
                            idx_dragging = False
                            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                        if self.on_lock_change:
                            self.on_lock_change()
                elif namaste_since is not None and now - namaste_last_ok > 0.18:
                    namaste_since = None
                    namaste_toggled = False

                if self.locked:
                    was_fist = False
                    idx_down = mid_down = ring_down = left_idx_down = left_mid_down = False
                    swipe_hist.clear()
                    vswipe_hist.clear()
                    zoom_prev_dist = None
                    victory_since = None
                    left_victory_since = None
                    left_3_y = None
                    continue

                # --- CUSTOM NO-CODE GESTURES ---
                for cg in custom_list:
                    if not cg.get("enabled", True):
                        continue
                    cid = cg.get("id", "")
                    lm = right_lm if cg.get("hand", "right") == "right" else left_lm
                    st = custom_state.setdefault(cid, {"since": None, "fired": False, "cooldown": 0.0})
                    if lm is not None and now >= st["cooldown"] and match_signature(self._live_sigs.get(cg.get("hand", "right")), cg.get("signature")):
                        if st["since"] is None:
                            st["since"] = now
                            st["fired"] = False
                        elif not st["fired"] and now - st["since"] >= float(cg.get("holdSec", 0.3)):
                            st["fired"] = True
                            st["cooldown"] = now + 1.2
                            run_custom_action(cg.get("action", {}))
                    else:
                        st["since"] = None
                        st["fired"] = False

                # --- TWO-HAND PINCH ZOOM (Ctrl + Scroll) ---
                two_hand_zoom = False
                if en.get("zoom", True) and right_lm is not None and left_lm is not None:
                    ri_pinch = finger_gap(right_lm, 8) < CLICK_PINCH_ON
                    li_pinch = finger_gap(left_lm, 8) < CLICK_PINCH_ON
                    if ri_pinch and li_pinch and not idx_dragging:
                        two_hand_zoom = True
                        rx, ry = 1.0 - right_lm[9].x, right_lm[9].y
                        lx, ly = 1.0 - left_lm[9].x, left_lm[9].y
                        zdist = math.hypot(rx - lx, ry - ly)
                        if zoom_prev_dist is None:
                            zoom_prev_dist = zdist
                        else:
                            dz = zdist - zoom_prev_dist
                            if abs(dz) > 0.018 and now - last_zoom_at > 0.06:
                                last_zoom_at = now
                                zoom_prev_dist = zdist
                                win_ctrl_scroll(120 if dz > 0 else -120)
                    else:
                        zoom_prev_dist = None
                else:
                    zoom_prev_dist = None

                # --- RIGHT HAND: fist = move cursor, open = pause + double-pinch clicks ---
                if right_lm is not None and not two_hand_zoom:
                    fist = is_fist(right_lm)
                    i_gap = finger_gap(right_lm, 8)
                    m_gap = finger_gap(right_lm, 12)

                    # Mirror X so moving right hand right moves cursor right
                    palm_x, palm_y = 1.0 - right_lm[9].x, right_lm[9].y
                    fast_move = False
                    if prev_palm_x is not None and now - prev_palm_t > 1e-3:
                        spd = math.hypot(palm_x - prev_palm_x, palm_y - prev_palm_y) / (now - prev_palm_t)
                        fast_move = spd > FAST_MOVE_VETO
                    prev_palm_x, prev_palm_y, prev_palm_t = palm_x, palm_y, now

                    if ((en.get("cursor_move", True) and fist) or idx_dragging) and now >= freeze_until:
                        if not was_fist:
                            was_fist = True
                            prev_kx, prev_ky, prev_kt = palm_x, palm_y, now
                            smooth_dx = smooth_dy = 0.0
                        else:
                            dt = max(0.004, min(0.1, now - prev_kt))
                            dx = palm_x - prev_kx
                            dy = palm_y - prev_ky
                            prev_kx, prev_ky, prev_kt = palm_x, palm_y, now
                            step = math.hypot(dx, dy)
                            if step < DEADZONE:
                                dx = dy = 0.0
                                step = 0.0
                            speed = step / dt
                            gain = epp_gain(speed)
                            alpha = ALPHA_MIN + (ALPHA_MAX - ALPHA_MIN) * min(1.0, speed / EPP_V_HIGH)
                            smooth_dx += alpha * (dx * gain - smooth_dx)
                            smooth_dy += alpha * (dy * gain - smooth_dy)
                            if abs(smooth_dx) > 5e-5 or abs(smooth_dy) > 5e-5:
                                self.cursor_x = max(0.0, min(1.0, self.cursor_x + smooth_dx))
                                self.cursor_y = max(0.0, min(1.0, self.cursor_y + smooth_dy))
                                px = max(0, min(SCREEN_W - 1, int(round(self.cursor_x * (SCREEN_W - 1)))))
                                py = max(0, min(SCREEN_H - 1, int(round(self.cursor_y * (SCREEN_H - 1)))))
                                if px != last_px or py != last_py:
                                    last_px, last_py = px, py
                                    user32.SetCursorPos(px, py)
                    else:
                        was_fist = False
                        smooth_dx = smooth_dy = 0.0

                    if (en.get("left_click", True) or en.get("hold_drag", True)) and not fist and not fast_move and not mid_down:
                        if not idx_down and i_gap < CLICK_PINCH_ON:
                            idx_down = True
                            idx_down_at = now
                            freeze_until = now + CLICK_FREEZE_S
                        elif en.get("hold_drag", True) and idx_down and not idx_dragging and i_gap <= CLICK_PINCH_OFF and now - idx_down_at >= HOLD_DRAG_S:
                            idx_dragging = True
                            idx_first_at = 0.0
                            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                        elif idx_down and i_gap > CLICK_PINCH_OFF:
                            idx_down = False
                            if idx_dragging:
                                idx_dragging = False
                                user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                            elif en.get("left_click", True) and now - idx_first_at <= DOUBLE_PINCH_S:
                                idx_first_at = 0.0
                                win_left_click()
                            else:
                                idx_first_at = now
                            freeze_until = now + CLICK_FREEZE_S
                    elif fist:
                        if idx_dragging:
                            idx_dragging = False
                            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                        idx_down = False

                    if en.get("right_click", True) and not fist and not fast_move and not idx_down:
                        if not mid_down and m_gap < CLICK_PINCH_ON + 0.02:
                            mid_down = True
                            freeze_until = now + CLICK_FREEZE_S
                            if now - mid_first_at <= DOUBLE_PINCH_S:
                                mid_first_at = 0.0
                                win_right_click()
                            else:
                                mid_first_at = now
                        elif mid_down and m_gap > CLICK_PINCH_OFF + 0.02:
                            mid_down = False
                            freeze_until = now + CLICK_FREEZE_S
                    elif fist:
                        mid_down = False

                    if en.get("double_click", True) and not fist and not fast_move and not idx_down and not mid_down:
                        r_gap = finger_gap(right_lm, 16)
                        if not ring_down and r_gap < CLICK_PINCH_ON + 0.02:
                            ring_down = True
                            freeze_until = now + CLICK_FREEZE_S
                            win_double_click()
                        elif ring_down and r_gap > CLICK_PINCH_OFF + 0.02:
                            ring_down = False
                            freeze_until = now + CLICK_FREEZE_S
                    elif fist:
                        ring_down = False

                    if en.get("volume", True) and not fist and not fast_move and not idx_down and not mid_down and not ring_down:
                        p_gap = finger_gap(right_lm, 20)
                        if not pinky_down and p_gap < CLICK_PINCH_ON + 0.03:
                            pinky_down = True
                            pinky_down_at = now
                            pinky_start_y = palm_y
                            pinky_moved = False
                            freeze_until = now + CLICK_FREEZE_S
                        elif pinky_down and p_gap <= CLICK_PINCH_OFF + 0.03:
                            dy_v = palm_y - pinky_start_y
                            if abs(dy_v) > 0.025 and now - last_vol_at > 0.14:
                                last_vol_at = now
                                pinky_moved = True
                                win_key_tap(VK_VOLUME_UP if dy_v < 0 else VK_VOLUME_DOWN)
                                pinky_start_y = palm_y
                        elif pinky_down and p_gap > CLICK_PINCH_OFF + 0.03:
                            pinky_down = False
                            if not pinky_moved and now - pinky_down_at <= 0.45:
                                win_key_tap(VK_VOLUME_MUTE)
                            freeze_until = now + CLICK_FREEZE_S
                    elif fist:
                        pinky_down = False

                    # Right Victory Sign (V): Tap = Play/Pause media
                    if en.get("play_pause", True) and is_victory(right_lm) and not idx_down and not mid_down and not ring_down and not pinky_down:
                        victory_last_ok = now
                        if victory_since is None:
                            victory_since = now
                    elif victory_since is not None and now - victory_last_ok > 0.15:
                        dur = victory_last_ok - victory_since
                        if 0.08 <= dur <= 0.70 and now - last_play_at > 0.9:
                            last_play_at = now
                            win_play_pause()
                        victory_since = None

                    # 3-Finger Vertical Swipe: Up = Win+Tab (Task View), Down = Win+D (Desktop)
                    if en.get("three_swipe", True) and now - last_vswipe_at > 1.0:
                        three_up = is_three_fingers(right_lm) and not idx_down and not mid_down and not ring_down
                        vswipe_hist.append((now, palm_x, palm_y, three_up))
                        vswipe_hist = [(t, x, y, ok3) for t, x, y, ok3 in vswipe_hist if now - t <= 0.45]
                        if len(vswipe_hist) >= 4:
                            ok3_ratio = sum(1 for _, _, _, ok3 in vswipe_hist if ok3) / len(vswipe_hist)
                            dx_v = vswipe_hist[-1][1] - vswipe_hist[0][1]
                            dy_v = vswipe_hist[-1][2] - vswipe_hist[0][2]
                            if ok3_ratio >= 0.6 and abs(dy_v) > 0.16 and abs(dy_v) > 1.8 * abs(dx_v):
                                last_vswipe_at = now
                                vswipe_hist.clear()
                                if dy_v < 0:
                                    win_combo(VK_LWIN, VK_TAB)
                                else:
                                    win_combo(VK_LWIN, VK_D)
                    else:
                        vswipe_hist.clear()

                    # Open-hand horizontal swipe -> Alt+Tab (forgiving of 1-frame motion blur)
                    if en.get("alt_tab", True) and now - last_alt_tab_at > 0.9:
                        is_open = is_open_hand(right_lm) and not idx_down and not mid_down
                        swipe_hist.append((now, palm_x, palm_y, is_open))
                        swipe_hist = [(t, x, y, o) for t, x, y, o in swipe_hist if now - t <= 0.45]
                        if len(swipe_hist) >= 4:
                            open_ratio = sum(1 for _, _, _, o in swipe_hist if o) / len(swipe_hist)
                            dx_swipe = swipe_hist[-1][1] - swipe_hist[0][1]
                            dy_swipe = swipe_hist[-1][2] - swipe_hist[0][2]
                            if open_ratio >= 0.6 and abs(dx_swipe) > 0.18 and abs(dx_swipe) > 1.8 * abs(dy_swipe):
                                last_alt_tab_at = now
                                swipe_hist.clear()
                                win_alt_tab(reverse=(dx_swipe < 0))
                    else:
                        swipe_hist.clear()
                else:
                    was_fist = False
                    if idx_dragging:
                        idx_dragging = False
                        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                    idx_down = mid_down = ring_down = pinky_down = False
                    prev_palm_x = None
                    swipe_hist.clear()
                    vswipe_hist.clear()

                # --- LEFT HAND: hold thumb+index pinch = scroll UP, thumb+middle pinch = scroll DOWN ---
                if left_lm is not None and not two_hand_zoom:
                    li_gap = finger_gap(left_lm, 8)
                    lm_gap = finger_gap(left_lm, 12)
                    if en.get("scroll_up", True) and not left_mid_down:
                        if not left_idx_down and li_gap < CLICK_PINCH_ON:
                            left_idx_down = True
                        elif left_idx_down and li_gap > CLICK_PINCH_OFF:
                            left_idx_down = False
                    elif not en.get("scroll_up", True):
                        left_idx_down = False
                    if en.get("scroll_down", True) and not left_idx_down:
                        if not left_mid_down and lm_gap < CLICK_PINCH_ON + 0.02:
                            left_mid_down = True
                        elif left_mid_down and lm_gap > CLICK_PINCH_OFF + 0.02:
                            left_mid_down = False
                    elif not en.get("scroll_down", True):
                        left_mid_down = False
                    if (left_idx_down or left_mid_down) and now - last_scroll_at >= SCROLL_INTERVAL_S:
                        last_scroll_at = now
                        win_scroll(SCROLL_STEP if left_idx_down else -SCROLL_STEP)

                    # Left hand Victory (V) Hold (1.0s) -> Screenshot (Win+Shift+S)
                    if en.get("screenshot", True) and not left_idx_down and not left_mid_down and is_victory(left_lm):
                        left_victory_last_ok = now
                        if left_victory_since is None:
                            left_victory_since = now
                            left_victory_fired = False
                        elif not left_victory_fired and now - left_victory_since >= 1.0:
                            left_victory_fired = True
                            win_combo(VK_LWIN, VK_SHIFT, VK_S)
                    elif left_victory_since is not None and now - left_victory_last_ok > 0.15:
                        left_victory_since = None
                        left_victory_fired = False

                    # Left hand 3-finger Up/Down -> Screen Brightness
                    if en.get("brightness", True) and not left_idx_down and not left_mid_down and is_three_fingers(left_lm):
                        ly = left_lm[9].y
                        if left_3_y is None:
                            left_3_y = ly
                        elif abs(ly - left_3_y) > 0.025 and now - last_bright_at > 0.25:
                            last_bright_at = now
                            adjust_brightness(8 if ly < left_3_y else -8)
                            left_3_y = ly
                    else:
                        left_3_y = None
                else:
                    left_idx_down = left_mid_down = False
                    left_3_y = None
                    if left_victory_since is not None and now - left_victory_last_ok > 0.15:
                        left_victory_since = None
                        left_victory_fired = False
        finally:
            if cap is not None:
                cap.release()
            landmarker.close()
            if face_landmarker is not None:
                face_landmarker.close()


def make_tray_icon(active: bool, locked: bool = False) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if not active:
        bg = (100, 116, 139, 255)
    elif locked:
        bg = (245, 158, 11, 255)  # Amber when sleep-locked
    else:
        bg = (16, 185, 129, 255)
    d.ellipse((6, 6, 58, 58), fill=bg, outline=(255, 255, 255, 220), width=4)
    d.ellipse((24, 24, 40, 40), fill=(255, 255, 255, 255))
    return img


def is_startup_enabled() -> bool:
    return STARTUP_VBS.exists()


def toggle_startup():
    if STARTUP_VBS.exists():
        STARTUP_VBS.unlink(missing_ok=True)
    else:
        STARTUP_VBS.parent.mkdir(parents=True, exist_ok=True)
        txt = LAUNCHER_VBS.read_text(encoding="utf-8").replace('laptop_control.py"""', 'laptop_control.py"" --tray"')
        STARTUP_VBS.write_text(txt, encoding="ascii")


def main():
    tray_only = "--tray" in sys.argv
    # Prevent duplicate tray instances; clicking the app icon again opens the Dashboard
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\MagicHandTrayMutex")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        if not tray_only:
            open_dashboard()
        return

    ctrl = HandController()
    ctrl.start()

    def refresh(icon):
        icon.icon = make_tray_icon(ctrl.enabled, ctrl.locked)
        state_lbl = "OFF" if not ctrl.enabled else ("LOCKED" if ctrl.locked else "ON")
        icon.title = f"Magic Hand ({state_lbl})"
        icon.update_menu()

    def on_dashboard(_icon, _item):
        open_dashboard()

    def on_toggle(icon, _item):
        ctrl.enabled = not ctrl.enabled
        refresh(icon)

    def on_startup(icon, _item):
        toggle_startup()
        icon.update_menu()

    def on_quit(icon, _item):
        ctrl.stop()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open Gesture Dashboard", on_dashboard, default=True),
        pystray.MenuItem(
            lambda _i: "Turn OFF" if ctrl.enabled else "Turn ON",
            on_toggle,
        ),
        pystray.MenuItem(
            "Start with Windows",
            on_startup,
            checked=lambda _i: is_startup_enabled(),
        ),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", on_quit),
    )

    tray = pystray.Icon(
        "magic-hand",
        make_tray_icon(True),
        "Magic Hand (ON)",
        menu,
    )

    start_dashboard_server(ctrl, on_state_change=lambda: refresh(tray))
    if not tray_only:
        open_dashboard()

    def on_setup(icon):
        icon.visible = True

    ctrl.on_lock_change = lambda: refresh(tray)
    tray.run(setup=on_setup)


if __name__ == "__main__":
    main()
