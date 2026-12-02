"""Transparent Always-On-Top Overlay Studio for Windows (toggled via Shift+A).

Uses original Studio gestures when Shift+A is active (isolated from normal Laptop Control):
- Fingertip across strings: pluck glowing musical strings (with Karplus-Strong audio).
- Pinch & drag on Shared Window card: move card; two-hand pinch: resize card.
- Double thumb+index pinch inside Shared Window card: focus & click inside that window.
- Open-hand sideways swipe: toggle strings.
"""

import ctypes
from ctypes import wintypes
import io
import math
import random
import struct
import threading
import time
import tkinter as tk
import wave
import winsound

from PIL import Image, ImageTk

TRANSPARENT_BG = "#010203"
STRING_NOTES = [
    ("C4", 261.63),
    ("D4", 293.66),
    ("E4", 329.63),
    ("G4", 392.00),
    ("A4", 440.00),
    ("C5", 523.25),
    ("D5", 587.33),
    ("E5", 659.25),
]
STRING_COLORS = ["#38bdf8", "#34d399", "#a78bfa", "#f472b6", "#fbbf24", "#60a5fa", "#2dd4bf", "#fb7185"]

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

SW_RESTORE = 9
SW_MINIMIZE = 6
PW_RENDERFULLCONTENT = 2
SRCCOPY = 0x00CC0020
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

PINCH_ON = 0.34
PINCH_OFF = 0.39
DOUBLE_PINCH_S = 0.90


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def _dist2d(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _pinch_gap(lm) -> float:
    hs = max(1e-4, _dist2d(lm[0], lm[9]))
    return _dist2d(lm[4], lm[8]) / hs


def _is_open(lm) -> bool:
    w = lm[0]
    return (
        _dist2d(w, lm[8]) > _dist2d(w, lm[6]) * 1.25
        and _dist2d(w, lm[12]) > _dist2d(w, lm[10]) * 1.25
        and _dist2d(w, lm[16]) > _dist2d(w, lm[14]) * 1.25
    )


def _synth_pluck_wav(freq: float, duration: float = 0.9, rate: int = 22050) -> bytes:
    """Karplus-Strong plucked string synthesizer -> in-memory WAV bytes."""
    n_samples = int(rate * duration)
    period = max(2, int(rate / freq))
    ring = [random.uniform(-1.0, 1.0) for _ in range(period)]
    samples = bytearray()
    idx = 0
    for i in range(n_samples):
        nxt = (idx + 1) % period
        val = 0.496 * (ring[idx] + ring[nxt])
        ring[idx] = val
        idx = nxt
        fade = 1.0 - (i / n_samples) ** 2
        s16 = max(-32767, min(32767, int(val * fade * 26000)))
        samples += struct.pack("<h", s16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(samples))
    return buf.getvalue()


def list_open_windows(exclude_hwnd: int = 0):
    """Returns [(hwnd, title)] for visible top-level windows."""
    results = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lparam):
        if hwnd == exclude_hwnd or not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title and title not in ("Program Manager", "Windows Input Experience"):
            results.append((hwnd, title))
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return results


def capture_window_image(hwnd: int, target_w: int, target_h: int):
    """Captures a window (even if covered) using PrintWindow and returns a resized PIL Image."""
    if not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
        return None
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w <= 10 or h <= 10:
        return None

    hwnd_dc = user32.GetWindowDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
    bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
    old = gdi32.SelectObject(mem_dc, bmp)
    ok = user32.PrintWindow(hwnd, mem_dc, PW_RENDERFULLCONTENT)
    if not ok:
        ok = gdi32.BitBlt(mem_dc, 0, 0, w, h, hwnd_dc, 0, 0, SRCCOPY)

    img = None
    if ok:
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h  # top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0
        raw = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mem_dc, bmp, 0, h, raw, ctypes.byref(bmi), 0)
        img = Image.frombuffer("RGBA", (w, h), raw, "raw", "BGRA", 0, 1)
        img = img.resize((max(40, target_w), max(30, target_h)), Image.BILINEAR)

    gdi32.SelectObject(mem_dc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem_dc)
    user32.ReleaseDC(hwnd, hwnd_dc)
    return img


def click_in_shared_window(hwnd: int, rel_x: float, rel_y: float):
    """Restores/focuses the shared window and clicks at normalized (rel_x, rel_y) inside it."""
    if not user32.IsWindow(hwnd):
        return
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.06)
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return
    tx = int(rect.left + max(0.02, min(0.98, rel_x)) * (rect.right - rect.left))
    ty = int(rect.top + max(0.02, min(0.98, rel_y)) * (rect.bottom - rect.top))
    user32.SetCursorPos(tx, ty)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


class OverlayStudio:
    """Thread-safe controller for the transparent Tkinter overlay window."""

    def __init__(self):
        self.active = False
        self._lock = threading.Lock()
        self._hands = [None, None]  # [{"tip": (nx, ny), "pinch": (nx, ny), "gap": float, "open": bool, "palm_x": float}]
        self._wavs = [_synth_pluck_wav(freq) for _, freq in STRING_NOTES]
        self._root = None
        self._thread = None
        self._on_close_cb = None

    def set_on_close(self, cb):
        self._on_close_cb = cb

    def update_hands(self, right_lm, left_lm):
        parsed = [None, None]
        for idx, lm in enumerate((right_lm, left_lm)):
            if lm is None:
                continue
            px = 1.0 - (lm[4].x + lm[8].x) * 0.5
            py = (lm[4].y + lm[8].y) * 0.5
            parsed[idx] = {
                "tip": (1.0 - lm[8].x, lm[8].y),
                "pinch": (px, py),
                "gap": _pinch_gap(lm),
                "open": _is_open(lm),
                "palm_x": 1.0 - lm[9].x,
            }
        with self._lock:
            self._hands = parsed

    def toggle(self):
        if self.active:
            self.hide()
        else:
            self.show()

    def show(self):
        if self.active:
            return
        self.active = True
        self._thread = threading.Thread(target=self._run_ui, daemon=True)
        self._thread.start()

    def hide(self):
        self.active = False
        if self._root is not None:
            try:
                self._root.after(0, self._root.destroy)
            except Exception:
                pass

    def _play_note(self, idx: int):
        try:
            winsound.PlaySound(self._wavs[idx], winsound.SND_MEMORY | winsound.SND_ASYNC)
        except Exception:
            pass

    def _run_ui(self):
        root = tk.Tk()
        self._root = root
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()

        root.title("AI Overlay Studio")
        root.overrideredirect(True)
        root.geometry(f"{sw}x{sh}+0+0")
        root.configure(bg=TRANSPARENT_BG)
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", TRANSPARENT_BG)

        canvas = tk.Canvas(root, width=sw, height=sh, bg=TRANSPARENT_BG, highlightthickness=0)
        canvas.pack(fill="both", expand=True)

        state = {
            "strings_on": True,
            "prev_tips": [None, None],
            "vib": [0.0] * len(STRING_NOTES),
            "last_pluck": [0.0] * len(STRING_NOTES),
            "share_hwnd": 0,
            "share_title": "",
            "card_x": int(sw * 0.58),
            "card_y": int(sh * 0.16),
            "card_w": 440,
            "card_h": 280,
            "photo": None,
            "drag_mode": None,
            "drag_ox": 0,
            "drag_oy": 0,
            # Hand gesture state inside Overlay Studio
            "pinch_down": [False, False],
            "first_pinch_at": [0.0, 0.0],
            "grab_hand": -1,
            "grab_ox": 0.0,
            "grab_oy": 0.0,
            "resize_dist": 0.0,
            "resize_w": 0,
            "swipe_hist": [],
            "last_swipe": 0.0,
            "badge": "",
            "badge_until": 0.0,
        }

        # --- Top floating toolbar ---
        bar = tk.Frame(root, bg="#0f172a", highlightbackground="#334155", highlightthickness=1)
        bar.place(relx=0.5, y=14, anchor="n")

        tk.Label(
            bar, text="OVERLAY STUDIO", fg="#34d399", bg="#0f172a",
            font=("Segoe UI", 9, "bold"), padx=10, pady=5
        ).pack(side="left")

        str_btn = tk.Button(
            bar, text="Strings: ON", fg="#e2e8f0", bg="#1e293b", bd=0,
            font=("Segoe UI", 9), padx=10, pady=4, cursor="hand2"
        )
        str_btn.pack(side="left", padx=3, pady=3)

        def toggle_strings():
            state["strings_on"] = not state["strings_on"]
            str_btn.config(text=f"Strings: {'ON' if state['strings_on'] else 'OFF'}")

        str_btn.config(command=toggle_strings)

        # --- Window Picker Popup ---
        picker = [None]

        def open_picker():
            if picker[0] is not None and picker[0].winfo_exists():
                picker[0].destroy()
                return
            pop = tk.Toplevel(root)
            picker[0] = pop
            pop.overrideredirect(True)
            pop.attributes("-topmost", True)
            pop.configure(bg="#0f172a", highlightbackground="#38bdf8", highlightthickness=1)
            pop.geometry(f"360x280+{sw // 2 - 180}+60")

            hdr = tk.Frame(pop, bg="#1e293b")
            hdr.pack(fill="x")
            tk.Label(hdr, text="Select Window to Share", fg="#f8fafc", bg="#1e293b", font=("Segoe UI", 9, "bold"), padx=8, pady=5).pack(side="left")
            tk.Button(hdr, text="X", fg="#94a3b8", bg="#1e293b", bd=0, command=pop.destroy, padx=8).pack(side="right")

            lb = tk.Listbox(pop, bg="#0f172a", fg="#e2e8f0", selectbackground="#0284c7", bd=0, font=("Segoe UI", 9))
            lb.pack(fill="both", expand=True, padx=6, pady=6)

            wins = list_open_windows(exclude_hwnd=root.winfo_id())
            for _, title in wins:
                lb.insert("end", title[:55])

            def pick(_evt=None):
                sel = lb.curselection()
                if not sel:
                    return
                hwnd, title = wins[sel[0]]
                state["share_hwnd"] = hwnd
                state["share_title"] = title
                if user32.IsIconic(hwnd):
                    user32.ShowWindow(hwnd, SW_RESTORE)
                pop.destroy()

            lb.bind("<Double-Button-1>", pick)
            tk.Button(pop, text="Share Selected", bg="#0284c7", fg="#ffffff", bd=0, pady=5, command=pick).pack(fill="x", padx=6, pady=(0, 6))

        tk.Button(
            bar, text="Share Window", fg="#e2e8f0", bg="#0284c7", bd=0,
            font=("Segoe UI", 9, "bold"), padx=10, pady=4, cursor="hand2", command=open_picker
        ).pack(side="left", padx=3, pady=3)

        def close_overlay():
            self.active = False
            root.destroy()
            if self._on_close_cb:
                self._on_close_cb()

        tk.Button(
            bar, text="Close (Shift+A)", fg="#fca5a5", bg="#1e293b", bd=0,
            font=("Segoe UI", 9), padx=10, pady=4, cursor="hand2", command=close_overlay
        ).pack(side="left", padx=3, pady=3)

        # --- Mouse interaction on canvas ---
        def on_mouse_down(e):
            hwnd = state["share_hwnd"]
            if hwnd:
                cx, cy, cw, ch = state["card_x"], state["card_y"], state["card_w"], state["card_h"]
                if cx <= e.x <= cx + cw and cy <= e.y <= cy + 28:
                    if e.x >= cx + cw - 28:
                        state["share_hwnd"] = 0
                        return
                    if e.x >= cx + cw - 66:
                        user32.ShowWindow(hwnd, SW_MINIMIZE)
                        return
                    if e.x >= cx + cw - 116:
                        user32.ShowWindow(hwnd, SW_RESTORE)
                        user32.SetForegroundWindow(hwnd)
                        return
                    state["drag_mode"] = "move"
                    state["drag_ox"] = e.x - cx
                    state["drag_oy"] = e.y - cy
                    return
                if cx + cw - 18 <= e.x <= cx + cw and cy + ch - 18 <= e.y <= cy + ch:
                    state["drag_mode"] = "resize"
                    state["drag_ox"] = e.x
                    state["drag_oy"] = e.y
                    return
                if cx <= e.x <= cx + cw and cy + 28 <= e.y <= cy + ch:
                    rel_x = (e.x - cx) / max(1, cw)
                    rel_y = (e.y - (cy + 28)) / max(1, ch - 28)
                    threading.Thread(target=click_in_shared_window, args=(hwnd, rel_x, rel_y), daemon=True).start()
                    return

        def on_mouse_move(e):
            if state["drag_mode"] == "move":
                state["card_x"] = max(0, min(sw - state["card_w"], e.x - state["drag_ox"]))
                state["card_y"] = max(50, min(sh - state["card_h"], e.y - state["drag_oy"]))
            elif state["drag_mode"] == "resize":
                dx = e.x - state["drag_ox"]
                dy = e.y - state["drag_oy"]
                state["drag_ox"] = e.x
                state["drag_oy"] = e.y
                state["card_w"] = max(240, min(sw - state["card_x"], state["card_w"] + dx))
                state["card_h"] = max(160, min(sh - state["card_y"], state["card_h"] + dy))

        def on_mouse_up(_e):
            state["drag_mode"] = None

        canvas.bind("<Button-1>", on_mouse_down)
        canvas.bind("<B1-Motion>", on_mouse_move)
        canvas.bind("<Motion>", on_mouse_move)
        canvas.bind("<ButtonRelease-1>", on_mouse_up)

        last_cap = [0.0]

        def tick():
            if not self.active:
                try:
                    root.destroy()
                except Exception:
                    pass
                return

            now = time.monotonic()
            canvas.delete("all")

            with self._lock:
                hs = [dict(h) if h else None for h in self._hands]

            # Update pinch states + card gestures (grab, resize, double-pinch click inside shared window)
            cx, cy, cw, ch = state["card_x"], state["card_y"], state["card_w"], state["card_h"]
            hwnd = state["share_hwnd"]

            for hi in (0, 1):
                h = hs[hi]
                if not h:
                    state["pinch_down"][hi] = False
                    if state["grab_hand"] == hi:
                        state["grab_hand"] = -1
                    continue
                px, py = h["pinch"][0] * sw, h["pinch"][1] * sh
                if not state["pinch_down"][hi] and h["gap"] < PINCH_ON:
                    state["pinch_down"][hi] = True
                    # Double-pinch inside shared window card -> click inside shared window
                    if hwnd and cx <= px <= cx + cw and cy + 28 <= py <= cy + ch:
                        if now - state["first_pinch_at"][hi] <= DOUBLE_PINCH_S:
                            state["first_pinch_at"][hi] = 0.0
                            rel_x = (px - cx) / max(1, cw)
                            rel_y = (py - (cy + 28)) / max(1, ch - 28)
                            state["badge"] = "CLICKED WINDOW"
                            state["badge_until"] = now + 0.7
                            threading.Thread(target=click_in_shared_window, args=(hwnd, rel_x, rel_y), daemon=True).start()
                        else:
                            state["first_pinch_at"][hi] = now
                            state["badge"] = "PINCH 1/2"
                            state["badge_until"] = now + DOUBLE_PINCH_S
                    # Single pinch on card header -> grab/move card
                    elif hwnd and cx - 20 <= px <= cx + cw + 20 and cy - 20 <= py <= cy + 40 and state["grab_hand"] == -1:
                        state["grab_hand"] = hi
                        state["grab_ox"] = px - cx
                        state["grab_oy"] = py - cy
                elif state["pinch_down"][hi] and h["gap"] > PINCH_OFF:
                    state["pinch_down"][hi] = False
                    if state["grab_hand"] == hi:
                        state["grab_hand"] = -1

            # Two-hand pinch on card -> resize card
            if hwnd and state["pinch_down"][0] and state["pinch_down"][1] and hs[0] and hs[1]:
                p0 = (hs[0]["pinch"][0] * sw, hs[0]["pinch"][1] * sh)
                p1 = (hs[1]["pinch"][0] * sw, hs[1]["pinch"][1] * sh)
                dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                if state["resize_dist"] <= 0:
                    state["resize_dist"] = max(40.0, dist)
                    state["resize_w"] = cw
                else:
                    scale = dist / state["resize_dist"]
                    new_w = int(max(240, min(sw - cx, state["resize_w"] * scale)))
                    state["card_w"] = new_w
                    state["card_h"] = int(new_w * 0.63)
            else:
                state["resize_dist"] = 0.0
                if state["grab_hand"] in (0, 1) and hs[state["grab_hand"]] and state["pinch_down"][state["grab_hand"]]:
                    gh = hs[state["grab_hand"]]
                    state["card_x"] = int(max(0, min(sw - cw, gh["pinch"][0] * sw - state["grab_ox"])))
                    state["card_y"] = int(max(50, min(sh - ch, gh["pinch"][1] * sh - state["grab_oy"])))

            # Open-hand sideways swipe -> toggle strings
            if hs[0] and hs[0]["open"] and not state["pinch_down"][0] and now - state["last_swipe"] > 1.2:
                state["swipe_hist"].append((now, hs[0]["palm_x"]))
                state["swipe_hist"] = [(t, x) for t, x in state["swipe_hist"] if now - t <= 0.35]
                if len(state["swipe_hist"]) >= 4 and abs(state["swipe_hist"][-1][1] - state["swipe_hist"][0][1]) > 0.28:
                    state["last_swipe"] = now
                    state["swipe_hist"].clear()
                    toggle_strings()
            else:
                state["swipe_hist"].clear()

            # 1. Draw & pluck 8 horizontal musical strings
            if state["strings_on"]:
                sx1 = int(sw * 0.08)
                sx2 = int(sw * 0.54)
                top_y = int(sh * 0.22)
                gap_y = int((sh * 0.60) / max(1, len(STRING_NOTES) - 1))

                for i, (note_name, _) in enumerate(STRING_NOTES):
                    sy = top_y + i * gap_y
                    for hi in (0, 1):
                        h = hs[hi]
                        pt = state["prev_tips"][hi]
                        if h and pt is not None:
                            tx, ty = h["tip"][0] * sw, h["tip"][1] * sh
                            _, py = pt
                            if sx1 <= tx <= sx2 and (py <= sy <= ty or ty <= sy <= py) and now - state["last_pluck"][i] > 0.12:
                                state["last_pluck"][i] = now
                                state["vib"][i] = 14.0
                                self._play_note(i)

                    amp = state["vib"][i]
                    state["vib"][i] *= 0.86
                    if amp < 0.3:
                        state["vib"][i] = 0.0
                    offset = amp * math.sin(now * 55.0 + i)
                    mid_x = (sx1 + sx2) / 2
                    col = STRING_COLORS[i % len(STRING_COLORS)]
                    canvas.create_line(
                        sx1, sy, mid_x, sy + offset, sx2, sy,
                        smooth=True, fill=col, width=3 if amp > 1 else 2
                    )
                    canvas.create_text(sx1 - 22, sy, text=note_name, fill=col, font=("Segoe UI", 9, "bold"))

            for hi in (0, 1):
                h = hs[hi]
                state["prev_tips"][hi] = (h["tip"][0] * sw, h["tip"][1] * sh) if h else None

            # Draw fingertip & pinch cursors
            for hi in (0, 1):
                h = hs[hi]
                if not h:
                    continue
                tx, ty = h["tip"][0] * sw, h["tip"][1] * sh
                col = "#38bdf8" if state["pinch_down"][hi] else "#34d399"
                canvas.create_oval(tx - 8, ty - 8, tx + 8, ty + 8, fill=col, outline="#ffffff", width=2)

            if state["badge"] and now < state["badge_until"]:
                canvas.create_text(sw // 2, 68, text=state["badge"], fill="#38bdf8", font=("Segoe UI", 11, "bold"))

            # 2. Draw floating live shared window card
            if hwnd:
                if not user32.IsWindow(hwnd):
                    state["share_hwnd"] = 0
                else:
                    cx, cy, cw, ch = state["card_x"], state["card_y"], state["card_w"], state["card_h"]
                    canvas.create_rectangle(cx, cy, cx + cw, cy + ch, fill="#0f172a", outline="#38bdf8", width=2)
                    canvas.create_rectangle(cx, cy, cx + cw, cy + 28, fill="#1e293b", outline="")
                    title_txt = state["share_title"][:34]
                    if user32.IsIconic(hwnd):
                        title_txt += " (Minimized)"
                    canvas.create_text(cx + 10, cy + 14, text=title_txt, anchor="w", fill="#f8fafc", font=("Segoe UI", 9, "bold"))
                    canvas.create_text(cx + cw - 90, cy + 14, text="Focus", fill="#38bdf8", font=("Segoe UI", 8, "bold"))
                    canvas.create_text(cx + cw - 46, cy + 14, text="Min", fill="#fbbf24", font=("Segoe UI", 8, "bold"))
                    canvas.create_text(cx + cw - 14, cy + 14, text="X", fill="#f87171", font=("Segoe UI", 9, "bold"))

                    if now - last_cap[0] > 0.08:
                        last_cap[0] = now
                        pil_img = capture_window_image(hwnd, cw - 8, ch - 36)
                        if pil_img is not None:
                            state["photo"] = ImageTk.PhotoImage(pil_img)

                    if state["photo"] is not None:
                        canvas.create_image(cx + 4, cy + 32, image=state["photo"], anchor="nw")
                    else:
                        canvas.create_text(
                            cx + cw // 2, cy + ch // 2,
                            text="Window is minimized.\nDouble-pinch here or click 'Focus' to use.",
                            fill="#94a3b8", font=("Segoe UI", 10), justify="center"
                        )
                    canvas.create_polygon(
                        cx + cw - 14, cy + ch, cx + cw, cy + ch - 14, cx + cw, cy + ch,
                        fill="#38bdf8"
                    )

            root.after(25, tick)

        root.after(25, tick)
        try:
            root.mainloop()
        finally:
            self._root = None
            self.active = False
