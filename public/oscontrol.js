// Maps hand gestures to Windows OS mouse & keyboard actions via /api/os.
// Primary hand moves the cursor, thumb+index pinches for left click/drag,
// thumb+middle pinches for right click; second hand pinch scrolls, open-hand swipe switches windows.

import { hands, PINCH_ON, PINCH_OFF, setBackgroundDetect } from './tracking.js';
import { checkSwipe } from './swipe.js';
import { play } from './sound.js';

export const osControl = {
  on: false,
  action: '',
  actionUntil: 0,
  cursorX: 0.5,
  cursorY: 0.5,
};

let bgTimer = 0;
let pipWin = null;
let pipStatusEl = null;

async function openPipWindow(onExit) {
  if (!('documentPictureInPicture' in window) || pipWin) return;
  try {
    pipWin = await window.documentPictureInPicture.requestWindow({ width: 240, height: 120 });
    pipWin.document.body.style.cssText = 'margin:0;background:#0f172a;color:#e2e8f0;font-family:system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;height:100vh;user-select:none;';
    const title = pipWin.document.createElement('div');
    title.textContent = 'LAPTOP CONTROL';
    title.style.cssText = 'font-size:12px;font-weight:700;letter-spacing:.08em;color:#34d399;';
    pipStatusEl = pipWin.document.createElement('div');
    pipStatusEl.textContent = 'Tracking hands...';
    pipStatusEl.style.cssText = 'font-size:13px;color:#cbd5e1;';
    const btn = pipWin.document.createElement('button');
    btn.textContent = 'Stop (E)';
    btn.style.cssText = 'padding:4px 12px;border-radius:6px;border:1px solid #334155;background:#1e293b;color:#f8fafc;cursor:pointer;font-size:12px;';
    btn.onclick = () => { if (onExit) onExit(); };
    pipWin.document.body.append(title, pipStatusEl, btn);
    pipWin.addEventListener('pagehide', () => { pipWin = null; pipStatusEl = null; });
  } catch { /* user gesture or PiP unavailable */ }
}

function closePipWindow() {
  if (pipWin) { try { pipWin.close(); } catch {} pipWin = null; pipStatusEl = null; }
}

const MARGIN_X = 0.14;
const MARGIN_Y = 0.14;
const SMOOTH = 0.45;
const MOVE_INTERVAL_MS = 16;
const SCROLL_GAIN = 2600;

let leftHeld = false;
let middleHeld = false;
let scrollPinch = false;
let scrollLastY = 0;
let lastMoveAt = 0;
let moveInFlight = false;
let lastSentX = -1;
let lastSentY = -1;
let lastAltTabAt = 0;

function postOs(payload) {
  return fetch('/api/os', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }).catch(() => {});
}

function sendMove(nx, ny) {
  const now = performance.now();
  if (moveInFlight || now - lastMoveAt < MOVE_INTERVAL_MS) return;
  if (Math.abs(nx - lastSentX) < 0.0015 && Math.abs(ny - lastSentY) < 0.0015) return;
  lastMoveAt = now;
  lastSentX = nx;
  lastSentY = ny;
  moveInFlight = true;
  postOs({ type: 'move', x: nx, y: ny }).finally(() => {
    moveInFlight = false;
  });
}

function setAction(label, ms = 650) {
  osControl.action = label;
  osControl.actionUntil = performance.now() + ms;
  if (pipStatusEl) pipStatusEl.textContent = label;
}

function releaseButtons() {
  if (leftHeld) {
    leftHeld = false;
    postOs({ type: 'leftUp' });
  }
  middleHeld = false;
  scrollPinch = false;
}

function mapCoord(val, size, margin) {
  const norm = val / Math.max(1, size);
  const mapped = (norm - margin) / (1 - 2 * margin);
  return Math.max(0, Math.min(1, mapped));
}

function middleGap(hand) {
  const tx = hand.pts[8];   // landmark 4: thumb tip
  const ty = hand.pts[9];
  const mx = hand.pts[24];  // landmark 12: middle tip
  const my = hand.pts[25];
  return Math.hypot(tx - mx, ty - my) / Math.max(1, hand.size);
}

export function enterOsControl(stageW = 1280, stageH = 720, onExit = null) {
  osControl.on = true;
  osControl.action = 'READY';
  osControl.actionUntil = performance.now() + 1200;
  lastSentX = -1;
  lastSentY = -1;
  setBackgroundDetect(true);
  postOs({ type: 'init' });
  openPipWindow(onExit);
  clearInterval(bgTimer);
  bgTimer = setInterval(() => {
    if (osControl.on && document.hidden) updateOsControl(performance.now(), stageW, stageH);
  }, 33);
}

export function leaveOsControl() {
  osControl.on = false;
  setBackgroundDetect(false);
  clearInterval(bgTimer);
  bgTimer = 0;
  closePipWindow();
  releaseButtons();
  osControl.action = '';
}

export function updateOsControl(now, W, H) {
  if (!osControl.on) return false;

  const primary = hands[0].visible ? hands[0] : (hands[1].visible ? hands[1] : null);
  const secondary = hands[0].visible && hands[1].visible ? hands[1] : null;

  if (!primary) {
    releaseButtons();
    return false;
  }

  // Smoothly map primary hand position to [0..1] screen coordinates
  const rawX = mapCoord(primary.x, W, MARGIN_X);
  const rawY = mapCoord(primary.y, H, MARGIN_Y);
  osControl.cursorX += SMOOTH * (rawX - osControl.cursorX);
  osControl.cursorY += SMOOTH * (rawY - osControl.cursorY);
  sendMove(osControl.cursorX, osControl.cursorY);

  // Left click / drag: thumb + index pinch
  if (primary.pinching && !leftHeld) {
    leftHeld = true;
    postOs({ type: 'leftDown' });
    play('grab');
    setAction('LEFT CLICK');
  } else if (!primary.pinching && leftHeld) {
    leftHeld = false;
    postOs({ type: 'leftUp' });
    play('release');
  }

  // Right click: thumb + middle pinch (when index is not pinching)
  const mGap = middleGap(primary);
  if (!primary.pinching) {
    if (!middleHeld && mGap < PINCH_ON + 0.04) {
      middleHeld = true;
      postOs({ type: 'rightClick' });
      play('tick');
      setAction('RIGHT CLICK');
    } else if (middleHeld && mGap > PINCH_OFF) {
      middleHeld = false;
    }
  } else {
    middleHeld = false;
  }

  // Second hand pinch + vertical move: scroll wheel
  if (secondary) {
    if (secondary.pinching) {
      if (!scrollPinch) {
        scrollPinch = true;
        scrollLastY = secondary.y;
      } else {
        const dy = (secondary.y - scrollLastY) / Math.max(1, H);
        if (Math.abs(dy) > 0.008) {
          const delta = Math.round(-dy * SCROLL_GAIN);
          if (delta !== 0) {
            postOs({ type: 'scroll', delta });
            setAction(delta > 0 ? 'SCROLL UP' : 'SCROLL DOWN', 400);
          }
          scrollLastY = secondary.y;
        }
      }
    } else {
      scrollPinch = false;
    }
  } else {
    scrollPinch = false;
  }

  // Open-hand horizontal swipe: Alt+Tab window switch
  if (!leftHeld && !scrollPinch && now - lastAltTabAt > 900) {
    const dir = checkSwipe(now, W);
    if (dir !== 0) {
      lastAltTabAt = now;
      postOs({ type: 'altTab', reverse: dir < 0 });
      play('open');
      setAction(dir > 0 ? 'NEXT WINDOW' : 'PREV WINDOW', 800);
    }
  }

  return true;
}

export function drawOsControl(ctx, now, W, H, fs) {
  if (!osControl.on) return;
  const x = osControl.cursorX * W;
  const y = osControl.cursorY * H;

  ctx.save();
  ctx.strokeStyle = leftHeld ? '#38bdf8' : '#34d399';
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.arc(x, y, leftHeld ? 12 : 16, 0, Math.PI * 2);
  ctx.stroke();

  if (osControl.action && now < osControl.actionUntil) {
    ctx.font = `600 ${Math.round(fs * 0.72)}px system-ui, sans-serif`;
    ctx.textAlign = 'center';
    ctx.fillStyle = 'rgba(15, 23, 42, 0.78)';
    const tw = ctx.measureText(osControl.action).width + 20;
    ctx.fillRect(x - tw / 2, y - 42, tw, 24);
    ctx.fillStyle = '#e2e8f0';
    ctx.fillText(osControl.action, x, y - 25);
  }
  ctx.restore();
}
