# AI Interactive Interface

Control your Windows laptop hands-free from the System Tray, or use the Browser Studio for AI-generated diagrams and air music.

---

## 1. Windows Laptop Control (Background Tray App)

Runs silently in the background with a System Tray icon (no terminal or browser window needed).

### Setup

1. Install Python 3.10+ (tested on 3.12) and run once:
   ```powershell
   pip install mediapipe opencv-python pystray pillow
   ```
2. Create the Desktop/Start Menu app icon and enable auto-start:
   ```powershell
   powershell -ExecutionPolicy Bypass -File ".\Install App Shortcut.ps1"
   ```
3. Double-click **`AI Laptop Control`** on your Desktop (or `Start Laptop Control.bat`).

### System Tray Icon

- **Green:** Active (hand tracking ON)
- **Amber:** Locked (paused via 5-finger claw hold)
- **Gray:** OFF (webcam released, camera LED off)
- **Menu:** **Turn ON / OFF**, **Start with Windows**, **Quit**

### Hand Gestures

> Visual PDF guide with illustrations: **[`GESTURES_GUIDE.pdf`](GESTURES_GUIDE.pdf)**

| Hand | Gesture | Action |
|---|---|---|
| **Right** | Closed Fist | Move cursor (Enhance Pointer Precision) |
| **Right** | Open Hand | Pause cursor |
| **Right** | Double Thumb + Index Pinch | Left Click |
| **Right** | Hold Thumb + Index (`> 0.35s`) | Hold & Drag |
| **Right** | Double Thumb + Middle Pinch | Right Click |
| **Right** | Thumb + Ring Pinch | Double Click |
| **Right** | Open-Hand Sideways Swipe | Switch Windows (`Alt+Tab`) |
| **Right** | 3-Finger Swipe Up / Down | Task View (`Win+Tab`) / Desktop (`Win+D`) |
| **Right** | Victory (`✌️`) Tap | Play / Pause media |
| **Right** | Victory (`✌️`) Hold (`1s`) | Screenshot (`Win+Shift+S`) |
| **Right** | 5-Finger Claw Hold (`2s`) | Sleep / Wake Gesture Lock |
| **Left** | Hold Thumb + Index Pinch | Smooth Scroll UP |
| **Left** | Hold Thumb + Middle Pinch | Smooth Scroll DOWN |
| **Left** | 3-Finger Move Up / Down | Screen Brightness Up / Down |
| **Both** | Pinch In / Out | Zoom In / Out (`Ctrl+Scroll`) |

---

## 2. Browser Studio (AI Diagrams & Air Music)

### Start

1. Run `node server.mjs` (Node.js 18+, no `npm install` needed).
2. Open `http://localhost:4817` in Chrome/Edge and allow Camera (+ Mic for claps/voice).
3. *(Optional)* Set `GEMINI_API_KEY=your_key` in `.env` to ask custom AI diagram questions.

### Main Keys

| Key | Action |
|---|---|
| `Space` (hold) / `T` | Speak or type a topic to draw an AI diagram |
| `D` / `W` | Demo diagram / Built-in "How this works" diagram |
| `K` (or Clap) | Toggle Air Music mode |
| `E` | Toggle Browser Laptop Control mode |
| `S` / `Shift+S` | Share a window / Arm window for two-hand L-frame |
| `C` / `M` | Clear screen / Mute sound |
