"""Shared gesture configuration, pose signature matching, and custom action runner."""

import ctypes
import json
import math
import os
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "gestures_config.json"

user32 = ctypes.windll.user32
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010

BUILTIN_GESTURES = [
    {"id": "cursor_move", "hand": "Right", "img": "fist.jpg", "name": "Closed Fist (Mutthi)", "desc": "Move mouse cursor smoothly (Enhance Pointer Precision)"},
    {"id": "left_click", "hand": "Right", "img": "r_idx_pinch.jpg", "name": "Double Thumb + Index Pinch", "desc": "Left Click (2 quick pinches within 0.9s)"},
    {"id": "hold_drag", "hand": "Right", "img": "r_idx_pinch.jpg", "name": "Hold Thumb + Index (> 0.35s)", "desc": "Hold & Drag windows, files, or text"},
    {"id": "right_click", "hand": "Right", "img": "r_mid_pinch.jpg", "name": "Double Thumb + Middle Pinch", "desc": "Right Click (context menu)"},
    {"id": "double_click", "hand": "Right", "img": "r_ring_pinch.jpg", "name": "Thumb + Ring Pinch", "desc": "Double Click (open folders/files fast)"},
    {"id": "volume", "hand": "Right", "img": "r_pinky_pinch.jpg", "name": "Thumb + Pinky Pinch", "desc": "Up/Down = Volume, Quick Pinch = Mute"},
    {"id": "alt_tab", "hand": "Right", "img": "swipe_h.jpg", "name": "Open-Hand Sideways Swipe", "desc": "Switch Windows (Alt + Tab)"},
    {"id": "three_swipe", "hand": "Right", "img": "three.jpg", "name": "3-Finger Swipe Up / Down", "desc": "Task View (Win+Tab) / Show Desktop (Win+D)"},
    {"id": "play_pause", "hand": "Right", "img": "victory.jpg", "name": "Victory (V) Tap", "desc": "Play / Pause media (YouTube, VLC, Spotify)"},
    {"id": "screenshot", "hand": "Left", "img": "l_victory.jpg", "name": "Victory (V) Hold (1s)", "desc": "Take Screenshot (Win + Shift + S)"},
    {"id": "namaste_lock", "hand": "Both", "img": "namaste.jpg", "name": "Namaste Hold (2s)", "desc": "Sleep / Wake Gesture Lock"},
    {"id": "scroll_up", "hand": "Left", "img": "l_idx_pinch.jpg", "name": "Hold Thumb + Index Pinch", "desc": "Smooth Scroll UP"},
    {"id": "scroll_down", "hand": "Left", "img": "l_mid_pinch.jpg", "name": "Hold Thumb + Middle Pinch", "desc": "Smooth Scroll DOWN"},
    {"id": "brightness", "hand": "Left", "img": "three.jpg", "name": "3-Finger Move Up / Down", "desc": "Screen Brightness Up / Down"},
    {"id": "zoom", "hand": "Both", "img": "zoom.jpg", "name": "Two-Hand Pinch In / Out", "desc": "Zoom In / Out (Ctrl + Scroll)"},
    {"id": "eye_click", "hand": "Eye", "img": "open.jpg", "name": "Right Eye Double Wink", "desc": "Left Click (wink right eye twice within 0.9s)"},
]

VK_MAP = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "tab": 0x09, "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "up": 0x26, "down": 0x28,
    "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
    "play_pause": 0xB3, "next_track": 0xB0, "prev_track": 0xB1,
    "vol_up": 0xAF, "vol_down": 0xAE, "vol_mute": 0xAD,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
}


def default_config() -> dict:
    return {
        "enabled": {g["id"]: True for g in BUILTIN_GESTURES},
        "custom": [],
    }


def load_config() -> dict:
    cfg = default_config()
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw.get("enabled"), dict):
                for k, v in raw["enabled"].items():
                    cfg["enabled"][k] = bool(v)
            if isinstance(raw.get("custom"), list):
                cfg["custom"] = raw["custom"]
        except Exception:
            pass
    return cfg


def save_config(cfg: dict):
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _d(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def compute_signature(lm) -> list[float]:
    """10-float scale-invariant hand pose signature from 21 MediaPipe landmarks."""
    hs = max(1e-4, _d(lm[0], lm[9]))
    ext = [_d(lm[0], lm[t]) / hs for t in (4, 8, 12, 16, 20)]
    pinch = [_d(lm[4], lm[t]) / hs for t in (8, 12, 16, 20)]
    spread = [_d(lm[5], lm[17]) / hs]
    return [round(v, 4) for v in (ext + pinch + spread)]


def match_signature(sig_a: list[float], sig_b: list[float], threshold: float = 0.20) -> bool:
    if not sig_a or not sig_b or len(sig_a) != len(sig_b):
        return False
    rms = math.sqrt(sum((a - b) ** 2 for a, b in zip(sig_a, sig_b)) / len(sig_a))
    return rms <= threshold


def _parse_vk(token: str) -> int | None:
    t = token.strip().lower()
    if t in VK_MAP:
        return VK_MAP[t]
    if len(t) == 1 and ("a" <= t <= "z" or "0" <= t <= "9"):
        return ord(t.upper())
    return None


def run_custom_action(action: dict):
    """Executes a user-defined custom gesture action without any code."""
    if not isinstance(action, dict):
        return
    atype = action.get("type", "")
    val = str(action.get("value", "")).strip()

    if atype == "hotkey" and val:
        vks = [vk for tok in val.split("+") if (vk := _parse_vk(tok)) is not None]
        if not vks:
            return

        def _send():
            for vk in vks:
                user32.keybd_event(vk, 0, 0, 0)
                time.sleep(0.03)
            for vk in reversed(vks):
                user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
                time.sleep(0.02)

        threading.Thread(target=_send, daemon=True).start()

    elif atype == "media" and val in VK_MAP:
        vk = VK_MAP[val]
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)

    elif atype == "mouse":
        if val == "left_click":
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        elif val == "right_click":
            user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
            user32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
        elif val == "double_click":
            for _ in range(2):
                user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                time.sleep(0.05)

    elif atype == "open" and val:
        if val.startswith(("http://", "https://")):
            webbrowser.open(val)
        else:
            try:
                os.startfile(val)
            except Exception:
                subprocess.Popen(val, shell=True)
