"""Webcam Eye-Gaze Laptop Control Engine (MediaPipe FaceLandmarker + 9-Point Calibration).

Accuracy techniques:
1. 9-Point (3x3) 2nd-degree Polynomial Ridge Regression calibration (saved to eye_calibration.json).
2. Head-Pose + Dual-Eye Iris Fusion with Wink Protection (ignores closing eye during winks).
3. Fixation vs Saccade adaptive filter (rock-steady on targets, fast on eye jumps).
4. Optional Magnetic Snap via Windows UI / Window control probing.
5. Blink-duration filter: ignores natural blinks (<0.16s), Left Wink = Left Click,
   Right Wink = Right Click, Both Closed (1.5s) = Sleep/Wake Lock, Top/Bottom edge = Scroll.
"""

import ctypes
from ctypes import wintypes
import json
import math
from pathlib import Path
import threading
import time
import tkinter as tk

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision
import numpy as np

ROOT = Path(__file__).resolve().parent
FACE_MODEL_PATH = ROOT / "vendor" / "face_landmarker.task"
CALIB_PATH = ROOT / "eye_calibration.json"

user32 = ctypes.windll.user32
SCREEN_W = user32.GetSystemMetrics(0)
SCREEN_H = user32.GetSystemMetrics(1)

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800

# FaceMesh + Iris landmark indices
L_OUTER, L_INNER, L_TOP, L_BOT, L_IRIS = 33, 133, 159, 145, 468
R_INNER, R_OUTER, R_TOP, R_BOT, R_IRIS = 362, 263, 386, 374, 473
NOSE_TIP = 1

EAR_CLOSE = 0.19
EAR_OPEN = 0.23
WINK_MIN_S = 0.20
WINK_MAX_S = 0.80
LOCK_HOLD_S = 1.50
SCROLL_EDGE = 0.03
SCROLL_INTERVAL_S = 0.05
SCROLL_STEP = 45


def _dist2d(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _ear(lm, outer, inner, top, bot) -> float:
    w = max(1e-4, _dist2d(lm[outer], lm[inner]))
    h = _dist2d(lm[top], lm[bot])
    return h / w


def extract_eye_features(lm):
    """Returns (feat_vec, ear_l, ear_r) or None. Uses dual-eye averaging + wink protection."""
    if len(lm) < 478:
        return None
    ear_l = _ear(lm, L_OUTER, L_INNER, L_TOP, L_BOT)
    ear_r = _ear(lm, R_INNER, R_OUTER, R_TOP, R_BOT)

    def eye_ratio(outer, inner, iris):
        # Use fixed outer/inner eye corners (never move during blinks/squints)
        x0, x1 = lm[outer].x, lm[inner].x
        y_mid = (lm[outer].y + lm[inner].y) * 0.5
        dx = x1 - x0
        if abs(dx) < 1e-4:
            return None
        rx = (lm[iris].x - x0) / dx
        ry = (lm[iris].y - y_mid) / max(1e-4, abs(dx) * 0.35)
        return rx, ry

    l_open = ear_l > EAR_CLOSE
    r_open = ear_r > EAR_CLOSE
    ratios = []
    if l_open:
        r = eye_ratio(L_OUTER, L_INNER, L_IRIS)
        if r is not None:
            ratios.append(r)
    if r_open:
        r = eye_ratio(R_INNER, R_OUTER, R_IRIS)
        if r is not None:
            ratios.append(r)

    if not ratios:
        return None, ear_l, ear_r

    rx = sum(r[0] for r in ratios) / len(ratios)
    ry = sum(r[1] for r in ratios) / len(ratios)

    # Head-pose proxy relative to inter-ocular span
    eye_mid_x = (lm[L_OUTER].x + lm[R_OUTER].x) * 0.5
    eye_mid_y = (lm[L_OUTER].y + lm[R_OUTER].y) * 0.5
    span = max(1e-4, _dist2d(lm[L_OUTER], lm[R_OUTER]))
    yaw = (lm[NOSE_TIP].x - eye_mid_x) / span
    pitch = (lm[NOSE_TIP].y - eye_mid_y) / span

    # Linear + stable head-compensated features (avoids quadratic edge blow-up)
    feat = [rx, ry, yaw, pitch, 1.0]
    return feat, ear_l, ear_r


def fit_polynomial_model(samples: list[tuple[list[float], float, float]]):
    """Fits standardized Ridge mapping so small natural eye movements reach full screen."""
    by_target = {}
    for feat, tx, ty in samples:
        by_target.setdefault((tx, ty), []).append(feat)

    X_rows, Yx_rows, Yy_rows = [], [], []
    for (tx, ty), feats in by_target.items():
        med = np.median(np.array(feats, dtype=np.float64), axis=0)
        X_rows.append(med[:-1])  # drop bias; standardize the 4 physical features
        Yx_rows.append(tx)
        Yy_rows.append(ty)

    X_raw = np.array(X_rows, dtype=np.float64)
    mean = X_raw.mean(axis=0)
    std = np.maximum(1e-4, X_raw.std(axis=0))
    Xn = (X_raw - mean) / std
    X = np.hstack([Xn, np.ones((Xn.shape[0], 1))])

    Yx = np.array(Yx_rows, dtype=np.float64)
    Yy = np.array(Yy_rows, dtype=np.float64)
    reg = np.eye(X.shape[1], dtype=np.float64) * 0.02
    reg[-1, -1] = 0.0
    A = X.T @ X + reg
    wx = np.linalg.solve(A, X.T @ Yx)
    wy = np.linalg.solve(A, X.T @ Yy)
    return {"wx": wx.tolist(), "wy": wy.tolist(), "mean": mean.tolist(), "std": std.tolist()}


def save_calibration(model_dict: dict):
    CALIB_PATH.write_text(json.dumps(model_dict), encoding="utf-8")


def load_calibration():
    if CALIB_PATH.exists():
        try:
            d = json.loads(CALIB_PATH.read_text(encoding="utf-8"))
            if all(k in d for k in ("wx", "wy", "mean", "std")):
                return {k: np.array(d[k], dtype=np.float64) for k in ("wx", "wy", "mean", "std")}
        except Exception:
            pass
    return None


def find_magnetic_target(px: int, py: int, radius: int = 26):
    """Lightweight Windows button snap near (px, py) using EnumChildWindows."""
    fg = user32.GetForegroundWindow()
    if not fg:
        return None
    best = None
    best_d = radius
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        nonlocal best, best_d
        if not user32.IsWindowVisible(hwnd):
            return True
        r = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return True
        w = r.right - r.left
        h = r.bottom - r.top
        if 14 <= w <= 130 and 14 <= h <= 48:
            cx = (r.left + r.right) // 2
            cy = (r.top + r.bottom) // 2
            d = math.hypot(cx - px, cy - py)
            if d < best_d:
                best_d = d
                best = (cx, cy)
        return True

    try:
        user32.EnumChildWindows(fg, EnumProc(cb), 0)
    except Exception:
        pass
    return best


class EyeController:
    def __init__(self):
        self.enabled = False
        self.locked = False
        self.on_lock_change = None
        self.stop_event = threading.Event()
        self.calibrating = threading.Event()
        self._calib_samples = []
        self._calib_target = None  # (nx, ny)
        self._calib_lock = threading.Lock()
        self.model = load_calibration()
        self.cursor_x = 0.5
        self.cursor_y = 0.5
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def start_calibration(self, on_done=None):
        """Runs a 9-point (3x3) fullscreen Tkinter calibration in a thread."""
        def _run_ui():
            was_enabled = self.enabled
            self.enabled = True
            self.calibrating.set()
            with self._calib_lock:
                self._calib_samples.clear()

            root = tk.Tk()
            root.attributes("-fullscreen", True)
            root.attributes("-topmost", True)
            root.configure(bg="#0b1220")
            sw = root.winfo_screenwidth()
            sh = root.winfo_screenheight()
            c = tk.Canvas(root, width=sw, height=sh, bg="#0b1220", highlightthickness=0)
            c.pack(fill="both", expand=True)

            pts = [
                (0.5, 0.5), (0.15, 0.15), (0.5, 0.15), (0.85, 0.15),
                (0.85, 0.5), (0.85, 0.85), (0.5, 0.85), (0.15, 0.85), (0.15, 0.5),
            ]
            idx = [0]
            phase = ["settle"]
            phase_t = [time.monotonic()]
            aborted = [False]

            def cancel(_e=None):
                aborted[0] = True
                root.destroy()

            root.bind("<Escape>", cancel)

            def tick():
                if aborted[0]:
                    return
                now = time.monotonic()
                i = idx[0]
                if i >= len(pts):
                    with self._calib_lock:
                        samples = list(self._calib_samples)
                    if len(samples) >= 20:
                        md = fit_polynomial_model(samples)
                        self.model = {k: np.array(md[k], dtype=np.float64) for k in ("wx", "wy", "mean", "std")}
                        save_calibration(md)
                    root.destroy()
                    return

                nx, ny = pts[i]
                with self._calib_lock:
                    self._calib_target = (nx, ny) if phase[0] == "collect" else None

                c.delete("all")
                c.create_text(
                    sw // 2, 48,
                    text=f"Eye Calibration ({i + 1}/9) — Look directly at the glowing dot (Esc to cancel)",
                    fill="#e2e8f0", font=("Segoe UI", 16, "bold")
                )
                gx, gy = int(nx * sw), int(ny * sh)
                col = "#34d399" if phase[0] == "collect" else "#38bdf8"
                c.create_oval(gx - 22, gy - 22, gx + 22, gy + 22, outline=col, width=3)
                c.create_oval(gx - 9, gy - 9, gx + 9, gy + 9, fill=col, outline="#ffffff", width=2)

                elapsed = now - phase_t[0]
                if phase[0] == "settle" and elapsed >= 0.65:
                    phase[0] = "collect"
                    phase_t[0] = now
                elif phase[0] == "collect" and elapsed >= 0.85:
                    idx[0] += 1
                    phase[0] = "settle"
                    phase_t[0] = now

                root.after(30, tick)

            root.after(30, tick)
            root.mainloop()
            with self._calib_lock:
                self._calib_target = None
            self.calibrating.clear()
            if not was_enabled and self.model is None:
                self.enabled = False
            if on_done:
                on_done(self.model is not None)

        threading.Thread(target=_run_ui, daemon=True).start()

    def _loop(self):
        if not FACE_MODEL_PATH.exists():
            return
        base_options = mp_python.BaseOptions(model_asset_path=str(FACE_MODEL_PATH))
        options = mp_vision.FaceLandmarkerOptions(
            base_options=base_options,
            running_mode=mp_vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.55,
            min_face_presence_confidence=0.55,
            min_tracking_confidence=0.55,
        )
        landmarker = mp_vision.FaceLandmarker.create_from_options(options)

        cap = None
        last_ts_ms = 0
        lwink_at = rwink_at = both_closed_at = None
        both_toggled = False
        last_scroll_at = 0.0
        edge_since = None
        last_snap_at = 0.0
        cached_snap = None
        feat_buf = []
        last_gaze_t = time.monotonic()

        try:
            while not self.stop_event.is_set():
                if not self.enabled:
                    if cap is not None:
                        cap.release()
                        cap = None
                    lwink_at = rwink_at = both_closed_at = None
                    time.sleep(0.15)
                    continue

                if cap is None:
                    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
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

                frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                now = time.monotonic()
                ts_ms = max(last_ts_ms + 1, int(now * 1000))
                last_ts_ms = ts_ms

                res = landmarker.detect_for_video(mp_img, ts_ms)
                if not res.face_landmarks:
                    continue
                lm = res.face_landmarks[0]
                parsed = extract_eye_features(lm)
                if parsed is None:
                    continue
                feat, ear_l, ear_r = parsed

                # Calibration sample collection
                if self.calibrating.is_set():
                    if feat is not None and ear_l > EAR_OPEN and ear_r > EAR_OPEN:
                        with self._calib_lock:
                            if self._calib_target is not None:
                                tx, ty = self._calib_target
                                self._calib_samples.append((feat, tx, ty))
                    continue

                # Both eyes closed (1.5s) -> Sleep / Wake Lock
                if ear_l < EAR_CLOSE and ear_r < EAR_CLOSE:
                    if both_closed_at is None:
                        both_closed_at = now
                        both_toggled = False
                    elif not both_toggled and now - both_closed_at >= LOCK_HOLD_S:
                        both_toggled = True
                        self.locked = not self.locked
                        if self.on_lock_change:
                            self.on_lock_change()
                else:
                    both_closed_at = None
                    both_toggled = False

                if self.locked:
                    lwink_at = rwink_at = None
                    continue

                # Left / Right Eye Wink -> Left / Right Click (normal fast blinks <0.20s ignored)
                if ear_l < EAR_CLOSE and ear_r > EAR_OPEN:
                    if lwink_at is None:
                        lwink_at = now
                elif lwink_at is not None and ear_l > EAR_OPEN:
                    dur = now - lwink_at
                    lwink_at = None
                    if WINK_MIN_S <= dur <= WINK_MAX_S:
                        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

                if ear_r < EAR_CLOSE and ear_l > EAR_OPEN:
                    if rwink_at is None:
                        rwink_at = now
                elif rwink_at is not None and ear_r > EAR_OPEN:
                    dur = now - rwink_at
                    rwink_at = None
                    if WINK_MIN_S <= dur <= WINK_MAX_S:
                        user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
                        user32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)

                # Gaze cursor movement (5-frame median pre-filter + smooth One-Euro filter)
                if feat is not None and lwink_at is None and rwink_at is None:
                    feat_buf.append(feat)
                    if len(feat_buf) > 5:
                        feat_buf.pop(0)
                    med_feat = np.median(np.array(feat_buf, dtype=np.float64), axis=0)

                    if isinstance(self.model, dict):
                        xn = (med_feat[:-1] - self.model["mean"]) / self.model["std"]
                        fv = np.append(xn, 1.0)
                        gx = float(fv @ self.model["wx"])
                        gy = float(fv @ self.model["wy"])
                        # 1.12x comfort boost so small natural eye range reaches screen edges
                        raw_x = float(np.clip(0.5 + (gx - 0.5) * 1.12, 0.0, 1.0))
                        raw_y = float(np.clip(0.5 + (gy - 0.5) * 1.12, 0.0, 1.0))
                    else:
                        raw_x = max(0.0, min(1.0, (float(med_feat[0]) - 0.25) / 0.5))
                        raw_y = max(0.0, min(1.0, (float(med_feat[1]) + 0.15) / 0.3))

                    dt_g = max(0.008, min(0.1, now - last_gaze_t))
                    last_gaze_t = now
                    dist = math.hypot(raw_x - self.cursor_x, raw_y - self.cursor_y)
                    if dist < 0.008:
                        alpha = 0.0  # strong deadzone removes micro-jitter
                    else:
                        # Continuous One-Euro style cutoff (no sudden alpha jump)
                        speed = dist / dt_g
                        cutoff = 0.55 + 1.8 * min(1.0, speed / 1.2)
                        tau = 1.0 / (2.0 * math.pi * cutoff)
                        alpha = 1.0 / (1.0 + tau / dt_g)

                    if alpha > 0:
                        self.cursor_x += alpha * (raw_x - self.cursor_x)
                        self.cursor_y += alpha * (raw_y - self.cursor_y)

                    px = max(0, min(SCREEN_W - 1, int(round(self.cursor_x * (SCREEN_W - 1)))))
                    py = max(0, min(SCREEN_H - 1, int(round(self.cursor_y * (SCREEN_H - 1)))))

                    # Gentle Magnetic UI snap only when truly fixated
                    if dist < 0.015:
                        if now - last_snap_at > 0.15:
                            last_snap_at = now
                            cached_snap = find_magnetic_target(px, py)
                        if cached_snap is not None:
                            px, py = cached_snap
                    else:
                        cached_snap = None

                    user32.SetCursorPos(px, py)

                    # Top / Bottom edge gaze scroll
                    if self.cursor_y < SCROLL_EDGE or self.cursor_y > (1.0 - SCROLL_EDGE):
                        if edge_since is None:
                            edge_since = now
                        elif now - edge_since >= 0.35 and now - last_scroll_at >= SCROLL_INTERVAL_S:
                            last_scroll_at = now
                            user32.mouse_event(
                                MOUSEEVENTF_WHEEL, 0, 0,
                                SCROLL_STEP if self.cursor_y < SCROLL_EDGE else -SCROLL_STEP, 0
                            )
                    else:
                        edge_since = None
        finally:
            if cap is not None:
                cap.release()
            landmarker.close()
