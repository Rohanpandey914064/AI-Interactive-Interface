"""Local Gesture Control Dashboard server (http://127.0.0.1:4818).

Lets users toggle built-in gestures ON/OFF, capture custom hand poses live from
the running HandController, bind no-code actions, and start/pause tracking.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
import webbrowser

from gesture_config import BUILTIN_GESTURES, load_config, save_config

GESTURE_IMG_DIR = Path(__file__).resolve().parent / "public" / "gestures"

DASHBOARD_PORT = 4818
DASHBOARD_URL = f"http://127.0.0.1:{DASHBOARD_PORT}"

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Laptop Control — Gesture Dashboard</title>
<style>
  :root { color-scheme: dark; --bg:#000000; --card:#0a0a0a; --tile:#111111; --border:#222222; --accent:#10b981; --blue:#38bdf8; --text:#f5f5f5; --muted:#888888; }
  * { box-sizing: border-box; }
  body { margin:0; font-family: system-ui, -apple-system, Segoe UI, sans-serif; background:var(--bg); color:var(--text); }
  .wrap { max-width: 980px; margin: 0 auto; padding: 32px 20px 64px; }
  header { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:14px; margin-bottom:28px; padding-bottom:18px; border-bottom:1px solid var(--border); }
  h1 { margin:0; font-size:22px; font-weight:600; letter-spacing:-0.02em; }
  .sub { color:var(--muted); font-size:13px; margin-top:4px; }
  .bar { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  button { cursor:pointer; border:none; border-radius:8px; padding:9px 14px; font-weight:600; font-size:13px; transition:.15s; }
  .btn-primary { background:var(--accent); color:#022c22; }
  .btn-primary:hover { filter:brightness(1.1); }
  .btn-blue { background:#18181b; color:var(--blue); border:1px solid #27272a; }
  .btn-blue:hover { border-color:var(--blue); }
  .btn-ghost { background:#111111; color:var(--text); border:1px solid var(--border); }
  .btn-ghost:hover { border-color:#444; }
  .btn-danger { background:transparent; color:#f87171; border:1px solid #3f1d1d; padding:6px 10px; font-size:12px; }
  .pill { padding:5px 11px; border-radius:999px; font-size:11px; font-weight:600; letter-spacing:0.03em; }
  .pill-on { background:rgba(16,185,129,.12); color:#34d399; border:1px solid rgba(16,185,129,.35); }
  .pill-off { background:#111111; color:#a1a1aa; border:1px solid var(--border); }
  .section { background:var(--card); border:1px solid var(--border); border-radius:14px; padding:20px; margin-bottom:20px; }
  .sec-head { display:flex; justify-content:space-between; align-items:center; gap:12px; margin-bottom:16px; flex-wrap:wrap; }
  .sec-head h2 { margin:0; font-size:16px; font-weight:600; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(290px, 1fr)); gap:10px; }
  .gcard { background:var(--tile); border:1px solid var(--border); border-radius:10px; padding:10px 12px; display:flex; justify-content:space-between; align-items:center; gap:10px; }
  .gcard:hover { border-color:#333333; }
  .gleft { display:flex; align-items:center; gap:12px; min-width:0; }
  .gthumb { width:56px; height:56px; border-radius:8px; object-fit:cover; background:#000; border:1px solid var(--border); flex-shrink:0; }
  .ginfo { min-width:0; }
  .ginfo h3 { margin:0 0 2px; font-size:14px; font-weight:600; }
  .ginfo p { margin:0; font-size:12px; color:var(--muted); line-height:1.35; }
  .tag { display:inline-block; font-size:10px; font-weight:600; text-transform:uppercase; letter-spacing:0.04em; color:var(--muted); margin-bottom:2px; }
  .switch { position:relative; width:40px; height:22px; flex-shrink:0; }
  .switch input { opacity:0; width:0; height:0; }
  .slider { position:absolute; inset:0; background:#27272a; border-radius:999px; transition:.2s; cursor:pointer; }
  .slider:before { content:""; position:absolute; width:16px; height:16px; left:3px; top:3px; background:#fff; border-radius:50%; transition:.2s; }
  input:checked + .slider { background:var(--accent); }
  input:checked + .slider:before { transform:translateX(18px); }
  .form-row { display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:10px; margin-bottom:12px; }
  label { display:block; font-size:12px; color:var(--muted); margin-bottom:5px; }
  input[type=text], input[type=number], select { width:100%; padding:9px 11px; border-radius:8px; border:1px solid var(--border); background:#000000; color:var(--text); font-size:13px; }
  .toast { position:fixed; bottom:20px; right:20px; background:#111111; border:1px solid var(--accent); color:#d1fae5; padding:10px 16px; border-radius:10px; font-size:13px; display:none; z-index:99; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>AI Laptop Control — Gesture Dashboard</h1>
      <div class="sub">Choose which hand gestures to enable, or create your own custom gestures without writing any code.</div>
    </div>
    <div class="bar">
      <span id="statusPill" class="pill pill-off">CHECKING...</span>
      <button class="btn-primary" onclick="runControl(true)">Save &amp; Run in Background</button>
      <button class="btn-ghost" onclick="runControl(false)">Pause Tracking</button>
    </div>
  </header>

  <section class="section">
    <div class="sec-head">
      <h2>1. Built-in Hand Gestures</h2>
      <div class="bar">
        <button class="btn-ghost" onclick="setAll(true)">Enable All</button>
        <button class="btn-ghost" onclick="setAll(false)">Disable All</button>
      </div>
    </div>
    <div id="builtinGrid" class="grid"></div>
  </section>

  <section class="section">
    <div class="sec-head">
      <h2>2. Create Custom Hand Gesture (No Code)</h2>
    </div>
    <div class="form-row">
      <div>
        <label>Gesture Name</label>
        <input id="cName" type="text" placeholder="e.g. Open YouTube / Copy">
      </div>
      <div>
        <label>Which Hand</label>
        <select id="cHand">
          <option value="right">Right Hand</option>
          <option value="left">Left Hand</option>
        </select>
      </div>
      <div>
        <label>Hold Time (seconds)</label>
        <input id="cHold" type="number" step="0.1" min="0.1" max="3.0" value="0.3">
      </div>
    </div>
    <div class="form-row">
      <div>
        <label>Action Type</label>
        <select id="cType" onchange="updateActionPresets()">
          <option value="hotkey">Keyboard Shortcut (Hotkey)</option>
          <option value="media">Media / Volume Key</option>
          <option value="mouse">Mouse Click</option>
          <option value="open">Open Website / App</option>
        </select>
      </div>
      <div>
        <label>Preset / Quick Pick</label>
        <select id="cPreset" onchange="applyPreset()"></select>
      </div>
      <div>
        <label>Action Value (editable)</label>
        <input id="cValue" type="text" value="ctrl+c" placeholder="e.g. ctrl+c or https://youtube.com">
      </div>
    </div>
    <div class="bar" style="margin-bottom:14px;">
      <button class="btn-blue" onclick="capturePose()">1. Capture Live Pose from Camera</button>
      <span id="poseStatus" class="sub">Hold your custom hand pose in front of the camera, then click Capture.</span>
    </div>
    <button class="btn-primary" onclick="addCustom()">2. Save Custom Gesture</button>

    <div id="customGrid" class="grid" style="margin-top:18px;"></div>
  </section>
</div>
<div id="toast" class="toast"></div>

<script>
let state = { enabled: {}, custom: [], running: false, locked: false, builtins: [] };
let capturedSig = null;

const PRESETS = {
  hotkey: [
    ['Copy (Ctrl+C)', 'ctrl+c'],
    ['Paste (Ctrl+V)', 'ctrl+v'],
    ['New Tab (Ctrl+T)', 'ctrl+t'],
    ['Close Tab (Ctrl+W)', 'ctrl+w'],
    ['Reopen Tab (Ctrl+Shift+T)', 'ctrl+shift+t'],
    ['File Explorer (Win+E)', 'win+e'],
    ['Close Window (Alt+F4)', 'alt+f4'],
    ['Space', 'space'],
    ['Enter', 'enter'],
    ['Escape', 'esc'],
  ],
  media: [
    ['Play / Pause', 'play_pause'],
    ['Next Track', 'next_track'],
    ['Previous Track', 'prev_track'],
    ['Volume Up', 'vol_up'],
    ['Volume Down', 'vol_down'],
    ['Mute / Unmute', 'vol_mute'],
  ],
  mouse: [
    ['Left Click', 'left_click'],
    ['Right Click', 'right_click'],
    ['Double Click', 'double_click'],
  ],
  open: [
    ['YouTube', 'https://youtube.com'],
    ['Google', 'https://google.com'],
    ['Notepad', 'notepad.exe'],
    ['Calculator', 'calc.exe'],
  ],
};

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.display = 'block';
  clearTimeout(window._tt);
  window._tt = setTimeout(() => { el.style.display = 'none'; }, 2400);
}

function updateActionPresets() {
  const t = document.getElementById('cType').value;
  const sel = document.getElementById('cPreset');
  sel.innerHTML = '';
  for (const [label, val] of PRESETS[t]) {
    const o = document.createElement('option');
    o.value = val;
    o.textContent = label;
    sel.appendChild(o);
  }
  applyPreset();
}

function applyPreset() {
  document.getElementById('cValue').value = document.getElementById('cPreset').value;
}

async function loadState() {
  const res = await fetch('/api/config');
  state = await res.json();
  render();
}

function render() {
  const pill = document.getElementById('statusPill');
  if (!state.running) {
    pill.textContent = 'PAUSED (OFF)';
    pill.className = 'pill pill-off';
  } else if (state.locked) {
    pill.textContent = 'LOCKED (NAMASTE TO WAKE)';
    pill.className = 'pill pill-off';
  } else {
    pill.textContent = 'RUNNING IN BACKGROUND';
    pill.className = 'pill pill-on';
  }

  const bg = document.getElementById('builtinGrid');
  bg.innerHTML = '';
  for (const g of state.builtins) {
    const on = state.enabled[g.id] !== false;
    const card = document.createElement('div');
    card.className = 'gcard';
    card.innerHTML = `
      <div class="gleft">
        <img class="gthumb" src="/gestures/${g.img}" alt="${g.name}">
        <div class="ginfo">
          <span class="tag">${g.hand}</span>
          <h3>${g.name}</h3>
          <p>${g.desc}</p>
        </div>
      </div>
      <label class="switch">
        <input type="checkbox" ${on ? 'checked' : ''} onchange="toggleBuiltin('${g.id}', this.checked)">
        <span class="slider"></span>
      </label>`;
    bg.appendChild(card);
  }

  const cg = document.getElementById('customGrid');
  cg.innerHTML = '';
  for (const c of state.custom) {
    const card = document.createElement('div');
    card.className = 'gcard';
    card.innerHTML = `
      <div class="ginfo">
        <span class="tag">${c.hand.toUpperCase()} &bull; ${c.holdSec}s</span>
        <h3>${c.name}</h3>
        <p>${c.action.type}: <b>${c.action.value}</b></p>
      </div>
      <div style="display:flex;align-items:center;gap:8px;">
        <label class="switch">
          <input type="checkbox" ${c.enabled !== false ? 'checked' : ''} onchange="toggleCustom('${c.id}', this.checked)">
          <span class="slider"></span>
        </label>
        <button class="btn-danger" onclick="deleteCustom('${c.id}')">Del</button>
      </div>`;
    cg.appendChild(card);
  }
}

async function saveConfig() {
  await fetch('/api/config', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ enabled: state.enabled, custom: state.custom }),
  });
}

async function toggleBuiltin(id, on) {
  state.enabled[id] = on;
  await saveConfig();
  toast('Saved!');
}

async function setAll(on) {
  for (const g of state.builtins) state.enabled[g.id] = on;
  await saveConfig();
  render();
  toast(on ? 'All gestures enabled' : 'All gestures disabled');
}

async function runControl(enable) {
  await saveConfig();
  const res = await fetch('/api/control', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ enabled: enable }),
  });
  const j = await res.json();
  state.running = j.enabled;
  render();
  toast(enable ? 'Running in System Tray! You can close this tab anytime.' : 'Tracking paused.');
}

async function capturePose() {
  const hand = document.getElementById('cHand').value;
  const st = document.getElementById('poseStatus');
  st.textContent = 'Capturing in 1.5s... hold your pose!';
  await new Promise(r => setTimeout(r, 1500));
  const res = await fetch('/api/live-pose?hand=' + encodeURIComponent(hand));
  const j = await res.json();
  if (!j.ok || !j.signature) {
    st.textContent = j.error || 'Hand not detected. Make sure tracking is ON and hand is visible.';
    return;
  }
  capturedSig = j.signature;
  st.textContent = 'Pose captured! Ready to save.';
  toast('Hand pose captured!');
}

async function addCustom() {
  const name = document.getElementById('cName').value.trim();
  const hand = document.getElementById('cHand').value;
  const holdSec = Math.max(0.1, parseFloat(document.getElementById('cHold').value) || 0.3);
  const type = document.getElementById('cType').value;
  const value = document.getElementById('cValue').value.trim();
  if (!name) return toast('Enter a gesture name');
  if (!value) return toast('Enter an action value');
  if (!capturedSig) return toast('Capture your hand pose from camera first!');
  state.custom.push({
    id: 'c_' + Date.now(),
    name,
    hand,
    holdSec,
    signature: capturedSig,
    action: { type, value },
    enabled: true,
  });
  capturedSig = null;
  document.getElementById('cName').value = '';
  document.getElementById('poseStatus').textContent = 'Saved! Capture another pose to add more.';
  await saveConfig();
  render();
  toast('Custom gesture added & active!');
}

async function toggleCustom(id, on) {
  const item = state.custom.find(c => c.id === id);
  if (item) item.enabled = on;
  await saveConfig();
  toast('Updated!');
}

async function deleteCustom(id) {
  state.custom = state.custom.filter(c => c.id !== id);
  await saveConfig();
  render();
  toast('Deleted!');
}

updateActionPresets();
loadState();
</script>
</body>
</html>
"""


def start_dashboard_server(ctrl, on_state_change=None):
    """Starts the local Gesture Dashboard HTTP server in a daemon thread."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def _send_json(self, code: int, obj: dict):
            data = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/" or self.path.startswith("/?"):
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/config":
                cfg = load_config()
                self._send_json(200, {
                    "enabled": cfg["enabled"],
                    "custom": cfg["custom"],
                    "builtins": BUILTIN_GESTURES,
                    "running": ctrl.enabled,
                    "locked": ctrl.locked,
                })
            elif self.path.startswith("/gestures/"):
                fname = Path(self.path.split("?", 1)[0]).name
                img_path = GESTURE_IMG_DIR / fname
                if img_path.is_file():
                    data = img_path.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Cache-Control", "max-age=86400")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_response(404)
                    self.end_headers()
            elif self.path.startswith("/api/live-pose"):
                hand = "left" if "hand=left" in self.path else "right"
                sig = ctrl.get_live_signature(hand)
                if sig is None:
                    self._send_json(200, {"ok": False, "error": f"{hand.title()} hand not visible. Turn tracking ON and show your hand."})
                else:
                    self._send_json(200, {"ok": True, "signature": sig})
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(min(length, 65536))
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except Exception:
                return self._send_json(400, {"ok": False, "error": "invalid json"})

            if self.path == "/api/config":
                cfg = load_config()
                if isinstance(body.get("enabled"), dict):
                    cfg["enabled"] = {str(k): bool(v) for k, v in body["enabled"].items()}
                if isinstance(body.get("custom"), list):
                    cfg["custom"] = body["custom"]
                save_config(cfg)
                ctrl.reload_config()
                return self._send_json(200, {"ok": True})

            if self.path == "/api/control":
                ctrl.enabled = bool(body.get("enabled", True))
                if on_state_change:
                    on_state_change()
                return self._send_json(200, {"ok": True, "enabled": ctrl.enabled})

            self.send_response(404)
            self.end_headers()

    try:
        server = ThreadingHTTPServer(("127.0.0.1", DASHBOARD_PORT), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server
    except OSError:
        return None


def open_dashboard():
    webbrowser.open(DASHBOARD_URL)
