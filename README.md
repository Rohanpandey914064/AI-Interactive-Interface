# AI Interactive Interface

Control your **entire Windows laptop** hands-free from the System Tray, interact with floating **AI diagrams** through your webcam, and play **virtual strings** in the air.

## Two Ways to Use It

1. **Windows Background App (System Tray)** — Control mouse cursor, clicks, scroll, and window switching across your entire laptop with zero browser or terminal window open.
2. **Interactive Browser Studio** — Ask questions out loud (or by typing) to generate interactive flow diagrams, share live windows, or switch to Air Music mode.

---

## 1. Windows Laptop Control (Background Tray App)

Runs silently in the background with a System Tray icon (like Wi-Fi) so you can toggle hand control **ON / OFF** anytime.

### Setup (One-Time)

1. Make sure **Python 3.10+** (tested on Python 3.12) and a **webcam** are available.
2. Install the required Python packages:
   ```powershell
   pip install mediapipe opencv-python pystray pillow
   ```
3. Create the **Desktop & Start Menu App Icon** and enable **Start with Windows**:
   ```powershell
   powershell -ExecutionPolicy Bypass -File ".\Install App Shortcut.ps1"
   ```
4. Double-click **`AI Laptop Control`** on your Desktop (or **`Start Laptop Control.bat`** / **`Launch Laptop Control.vbs`** in this folder).

### System Tray Controls

Look for the circle icon in the Windows System Tray (bottom-right near the clock / Wi-Fi):
- **Green icon**: Hand control is **ON**.
- **Gray icon**: Hand control is **OFF** (webcam is released and camera LED turns off).
- **Right-click / Click the icon**:
  - **Turn ON / Turn OFF** — Toggle hand tracking anytime.
  - **Start with Windows** — Auto-start silently when Windows boots.
  - **Quit** — Exit the background app completely.

### Laptop Control Hand Gestures

> Visual PDF guide with realistic hand illustrations: open [`GESTURES_GUIDE.pdf`](GESTURES_GUIDE.pdf)

![AI Laptop Control Hand Gestures Guide](GESTURES_GUIDE.png)

- **Right hand, closed fist**: Move the Windows mouse cursor smoothly (Enhance Pointer Precision).
- **Right hand, open hand**: Pause cursor movement right where it is.
- **Right hand (open), double thumb + index pinch**: Left click.
- **Right hand (open), hold thumb + index pinch (`> 0.35s`) and move**: Hold & drag (grab windows, files, text selection, sliders; release pinch to drop).
- **Right hand (open), double thumb + middle pinch**: Right click.
- **Right hand (open), thumb + ring pinch**: Double click (open folders/files).
- **Right hand, open-hand sideways swipe**: Switch windows (`Alt+Tab` / `Alt+Shift+Tab`).
- **Right hand, 3-finger swipe up / down**: Task View (`Win+Tab`) / Show Desktop (`Win+D`).
- **Right hand, Victory (`✌️`) tap (`< 0.7s`)**: Media Play / Pause.
- **Right hand, Victory (`✌️`) hold (`1.0s`)**: Screenshot (`Win+Shift+S`).
- **Right hand, 5-finger claw hold (`2.0s`)**: Sleep / Wake Gesture Lock (Amber tray icon).
- **Left hand, hold thumb + index pinch**: Smooth scroll UP.
- **Left hand, hold thumb + middle pinch**: Smooth scroll DOWN.
- **Left hand, 3-finger move up / down**: Screen Brightness Up / Down.
- **Both hands, pinch & pull apart / push together**: Zoom In / Out (`Ctrl + Scroll`).

---

## 2. Interactive Browser Studio (Diagrams & Music)

New here? Open `GUIDE.pdf` in this folder for a one-page visual guide to the diagram & music gestures.

### What You Need

- **Google Chrome** or another Chromium browser (Edge, Brave, Arc).
- **Webcam** (microphone optional for claps and voice questions).
- **Node.js 18+** (no `npm install` needed; uses built-in Node modules only).
- **For AI-generated diagrams**: Set `GEMINI_API_KEY=...` in a `.env` file in the project root (or run inside Antigravity). Music mode and built-in diagrams (`D`, `W`) work without any API key.
- Speaking a question uses Chrome's speech recognition (requires internet). Hand tracking runs 100% locally on your computer.

## Install and start

### Mac

1. Unzip the file you downloaded. You get a folder called `ai-interactive-interface`.
2. Open Terminal and go into the folder: type `cd ` (with a space), drag the folder into the Terminal window, press Enter.
3. Run `./go`
4. Chrome opens at http://localhost:4817

If macOS says the file cannot be opened, run `chmod +x go` once, then `./go` again.

### Linux

1. Unzip the file you downloaded.
2. In a terminal: `cd ai-interactive-interface`
3. Run `./go` (it needs `curl`, which most systems have).
4. Chrome or Chromium opens at http://localhost:4817. If nothing opens, open that address yourself.

### Windows

1. Unzip the file you downloaded.
2. Open PowerShell or Command Prompt in the `ai-interactive-interface` folder.
3. Run `node server.mjs`
4. Open http://localhost:4817 in Chrome yourself. Keep the window open while you use the app.

Windows support is written into the code but was not tested on a Windows machine.

### Stopping it

Mac and Linux: `./go stop`. Windows: press Ctrl+C in the window where it runs.

Port 4817 taken? Mac and Linux: `PORT=4818 ./go`. Windows PowerShell: `$env:PORT=4818; node server.mjs`. Then use that port in the address.

## Allow camera and microphone

The first time, Chrome asks for the camera. Click Allow. The microphone is asked for
on your first key press or click (it listens for claps). Click Allow there too.

If you clicked Block by accident: click the icon left of the address bar, set Camera
and Microphone to Allow, and reload the page.

The status line at the bottom of the key legend says `camera on, hands tracking` when it works.

## Try this first

1. Clap once with both hands in view. Music mode turns on (you see MUSIC). Pressing K does the same.
2. Pinch thumb and index finger with both hands, pull them apart, and let go. That is a string. Shorter strings play higher.
3. Swipe one fingertip across the string to pluck it. Press 5 for the heavy metal voice and pluck again.
4. Press K to go back to diagrams.
5. Press W. The built in "How this works" diagram appears. Pinch a pane with both hands and pull your hands apart to open it.
6. Hold Space, ask something like "how does a heat pump work", and let go. Or press T, type it, and press Enter. A diagram arrives in a few seconds.
7. Pinch one pane and move it. Let go while moving to throw it. Swipe an open hand sideways to clear everything.
8. Press Shift+S and pick a window to share. Then make an L with thumb and index finger on both hands, like framing a photo, and hold it for a moment. The live window appears inside your frame.

## Gestures

Diagram mode:

- **Pinch on a pane**: grab and move it. Let go while moving to throw it.
- **Both hands pinch one pane, pull apart**: open it into its own diagram.
- **Two pinches on empty space, pushed together**: back. **Pulled apart**: forward.
- **Open hand swiped sideways across the frame**: clear everything.
- **Both hands pinch the live window, then move apart or together**: resize it. Throw it out of the frame to hide it.
- **Two L shapes (thumb and index) held for about half a second**: show the window you armed with Shift+S inside that frame.
- **Step by step reveal (R on)**: hold a still pinch until the ring fills to show the next pane. A quick pinch on empty space also works.
- **Clap**: music mode on or off. Works from the camera or the microphone.

Music mode:

- **Two pinches on empty space, pulled apart, released**: a new string. Its length sets the note.
- **Fingertip across a string**: pluck. Leave the finger resting on the string after a pluck to hold the note.
- **Pinch on a string**: move it, or throw it.
- **Open hand swiped sideways**: all strings fly away.
- **Clap**: back to diagram mode.

Laptop Control mode (Windows, press `E` to toggle):

- **Right hand, closed fist**: relative touchpad-style cursor movement (open hand to pause).
- **Right hand, double thumb + index pinch**: left click.
- **Right hand, double thumb + middle pinch**: right click.
- **Left hand, hold thumb + index pinch**: smooth scroll up.
- **Left hand, hold thumb + middle pinch**: smooth scroll down.
- **Open hand swiped sideways**: switch windows (`Alt+Tab`).

### Background System Tray App (No Browser / No Terminal)

Run Laptop Control invisibly in the Windows background with a System Tray toggle (like Wi-Fi):

1. Install Python dependencies once: `pip install mediapipe opencv-python pystray pillow`
2. Double-click `Launch Laptop Control.vbs` (runs silently with no terminal or browser window).
3. Use the green/gray icon in your Windows System Tray (bottom-right near the clock) to **Turn ON / OFF** or enable **Start with Windows**.

The mouse works too: pressing the left button is a pinch.

## Keys

| Key | What it does |
|---|---|
| Space (hold) | speak a question, release to send (diagram mode) |
| T | type a question, Enter to send, Esc to close |
| D | demo diagram (how an LLM works) |
| W | built in "How this works" diagram |
| C | clear the diagrams (music mode: clear the strings) |
| B or Backspace | back |
| F | forward |
| S | share a window as a live screen, again to stop |
| Shift+S | arm a window for the frame gesture, again to end it |
| S (after Shift+S) | show or hide the armed window |
| R | step by step reveal on or off |
| Right arrow or Enter | next step in reveal |
| Left arrow | hide the last step |
| O | flow pulses on the arrows on or off |
| U | look: glass or clean |
| G | glass blur on or off |
| I | explain layer (labels on hands and gestures) |
| H | hand skeletons and a debug readout |
| L | hide or show the key legend |
| X | record mode: mirrors the stage, for flipping a recording in the edit |
| K | music mode on or off |
| E | laptop control mode on or off (Windows mouse, click, scroll, Alt+Tab) |
| P | music mode: a set of eight tuned harp strings |
| 1 to 7 | music mode: string voice (clean guitar, singing lead, analog synth, doom, metal, lead, dark synth) |
| V | next string voice |
| A | music mode: phrase on or off for this voice |
| Y | string sound: trippy or dry |
| J | drone on or off |
| Z | music look: fire, arc, spectrum |
| N | next interface sound set |
| M | sound off or on |

## Troubleshooting

- **Camera not found** (status says `camera unavailable`): close other apps that use the camera (Zoom, FaceTime, OBS), check the camera permission in Chrome, reload. On a Mac also check System Settings, Privacy and Security, Camera, and allow Chrome.
- **Nothing happens on a clap**: press any key once so the microphone starts, and allow it. Keep both hands in view and clap clearly. K always works.
- **Speech does not work**: press T and type instead. Speech needs Chrome and the internet.
- **Questions fail**: make sure `GEMINI_API_KEY` is set in `.env` (or run from Antigravity). Check the message on screen for details.
- **Tray app doesn't start**: verify Python packages are installed (`pip install mediapipe opencv-python pystray pillow`) and check `laptop_control.log` in this folder.
- **It lags**: close other apps and browser tabs, press G to turn the glass blur off, or U for the clean look.
- **Page does not load**: check that the terminal says the app is running, and that you use the same port in the address.

## Good to know

- Everything runs on your computer. The server only listens on your own machine.
- The hand tracking library (Google MediaPipe) may send anonymous usage stats to Google when you are online. Hand tracking itself works offline.
- See `LICENSE.txt` for the license and the third party notice.
