# Magic Hand (AI Interactive Interface)

Control your Windows laptop hands-free from the System Tray, or use the Browser Studio for AI-generated diagrams and air music.

---

## Magic Hand — Windows Laptop Control (Background Tray App)

Runs silently in the background with a System Tray icon (no terminal or browser window needed).

### Step-by-Step Setup

1. **Download / Clone the project:**
   ```powershell
   git clone https://github.com/Rohanpandey914064/AI-Interactive-Interface.git
   cd AI-Interactive-Interface
   ```
2. **Install Python 3.10+** (tested on Python 3.12) from [python.org](https://www.python.org/downloads/) (check **"Add Python to PATH"** during install).
3. **Install required Python packages (one-time):**
   ```powershell
   pip install mediapipe opencv-python pystray pillow
   ```
4. **Create Desktop & Start Menu App Icon (one-time):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File ".\Install App Shortcut.ps1"
   ```
   This creates **`Magic Hand`** on your Desktop and Start Menu, and enables **Start with Windows**.

### How to Use

1. **Launch:** Double-click **`Magic Hand`** on your Desktop (or `Start Laptop Control.bat`).
   - This opens the **Gesture Dashboard** (`http://127.0.0.1:4818`) where you can:
     - **Toggle any built-in gesture ON / OFF** (only enabled gestures will run).
     - **Create Custom Hand Gestures (No Code):** Hold any unique hand pose in front of the camera, click **Capture Live Pose**, pick an action (Keyboard Shortcut, Media/Volume key, Mouse Click, or Open Website/App), and click **Save**.
     - Click **Save & Run in Background** — you can close the browser tab and it keeps running in the System Tray!
2. **Control from System Tray (bottom-right near Clock / Wi-Fi):**
   - **Green icon:** Active (hand tracking ON).
   - **Amber icon:** Sleep-Locked (gestures paused; hold Namaste for 2s to wake).
   - **Gray icon:** OFF (camera released, webcam LED turns off).
   - **Right-click the icon** to **Open Gesture Dashboard**, **Turn ON / OFF**, toggle **Start with Windows**, or **Quit**.
3. **Use Hand Gestures** (see **[`GESTURES_GUIDE.pdf`](GESTURES_GUIDE.pdf)** for illustrations):

| Hand | Gesture | What It Does |
|---|---|---|
| **Right** | Closed Fist (Mutthi) | Move mouse cursor (Enhance Pointer Precision) |
| **Right** | Open Hand | Pause cursor right where it is |
| **Right** | Double Thumb + Index Pinch | Left Click (2 quick pinches within 0.9s) |
| **Right** | Hold Thumb + Index (`> 0.35s`) | Hold & Drag windows, files, or text |
| **Right** | Double Thumb + Middle Pinch | Right Click |
| **Right** | Thumb + Ring Pinch | Double Click (open folders/files) |
| **Right** | Thumb + Pinky Pinch + Up/Down (or Quick Pinch) | Volume Up / Down (Quick Pinch = Mute) |
| **Right** | Open-Hand Sideways Swipe | Switch Windows (`Alt+Tab`) |
| **Right** | 3-Finger Swipe Up / Down | Task View (`Win+Tab`) / Show Desktop (`Win+D`) |
| **Right** | Victory (`✌️`) Tap (`< 0.7s`) | Play / Pause media (YouTube, Spotify, VLC) |
| **Left** | Victory (`✌️`) Hold (`1.0s`) | Take Screenshot (`Win+Shift+S`) |
| **Both** | Namaste 🙏 Hold (`2.0s`) | Sleep / Wake Gesture Lock |
| **Left** | Hold Thumb + Index Pinch | Smooth Scroll UP |
| **Left** | Hold Thumb + Middle Pinch | Smooth Scroll DOWN |
| **Left** | 3-Finger Move Up / Down | Screen Brightness Up / Down |
| **Both** | Pinch In / Out | Zoom In / Out (`Ctrl+Scroll`) |
| **Eye** | Right Eye Double Wink | Left Click (wink right eye twice within 0.9s) |

---
