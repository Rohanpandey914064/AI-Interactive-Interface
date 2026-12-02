// Maps hand gestures to Windows OS mouse & keyboard actions via /api/os.
// Right hand (hands[0]):
//   - Closed fist (hand band): relative touchpad-style cursor movement (palm center)
//   - Open hand: cursor paused (use double thumb+index pinch for Left Click, double thumb+middle pinch for Right Click)
// Left hand (hands[1]):
//   - Hold thumb+index pinch: smooth scroll UP
//   - Hold thumb+middle pinch: smooth scroll DOWN
// Open-hand horizontal swipe: Alt+Tab window switch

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

const EPP_MIN_GAIN = 0.55;     // sub-1x precision for very slow micro-aiming
const EPP_MAX_GAIN = 5.5;      // high gain for fast across-screen flicks
const EPP_V_LOW = 0.04;        // speed (stage/s) below which precision mode dominates
const EPP_V_HIGH = 0.42;       // speed (stage/s) where max flick gain is reached
const DEADZONE = 0.0003;       // tiny noise floor (One-Euro knuckle is already filtered)
const ALPHA_MIN = 0.24;        // heavy jitter smoothing when moving slowly
const ALPHA_MAX = 0.72;        // responsive low-lag smoothing on fast flicks
const MOVE_INTERVAL_MS = 12;   // ~80 Hz update cap for fluid cursor motion

function eppGain(speed) {
  if (speed <= EPP_V_LOW) {
    return EPP_MIN_GAIN + (1.0 - EPP_MIN_GAIN) * (speed / EPP_V_LOW) * 0.45;
  }
  const t = Math.min(1.0, (speed - EPP_V_LOW) / (EPP_V_HIGH - EPP_V_LOW));
  return 0.75 + (EPP_MAX_GAIN - 0.75) * Math.pow(t, 1.35);
}
const DOUBLE_PINCH_MS = 900;   // comfortable window between 2 pinches
const CLICK_PINCH_ON = 0.34;   // easy pinch threshold
const CLICK_PINCH_OFF = 0.39;  // small release resets immediately for 2nd pinch
const CLICK_FREEZE_MS = 160;   // freeze cursor briefly around clicks so it stays on target
const FAST_MOVE_VETO = 0.45;   // ignore clicks while hand is moving fast (W/s)
const SCROLL_INTERVAL_MS = 28; // smooth scroll tick rate (~35 Hz)
const SCROLL_STEP = 38;        // small wheel delta per tick for smooth scrolling

let bgTimer = 0;
let pipWin = null;
let pipStatusEl = null;

// Relative pointer state
let wasPointing = false;
let prevTipX = 0;
let prevTipY = 0;
let prevTipT = 0;
let smoothDx = 0;
let smoothDy = 0;
let lastMoveAt = 0;
let moveInFlight = false;
let lastSentX = -1;
let lastSentY = -1;

// Double-pinch click state (right hand)
let idxDown = false;
let idxFirstAt = 0;
let midDown = false;
let midFirstAt = 0;
let freezeCursorUntil = 0;

// Smooth scroll state (left hand)
let leftMidDown = false;
let lastScrollAt = 0;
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
  if (Math.abs(nx - lastSentX) < 0.0005 && Math.abs(ny - lastSentY) < 0.0005) return;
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

function distLm(pts, a, b) {
  return Math.hypot(pts[a * 2] - pts[b * 2], pts[a * 2 + 1] - pts[b * 2 + 1]);
}

function fingerGap(hand, tipLandmark) {
  return distLm(hand.pts, 4, tipLandmark) / Math.max(1, hand.size);
}

/** True when all 4 fingers (index, middle, ring, pinky) are curled into a closed fist. */
function isFist(hand) {
  if (!hand.visible) return false;
  const p = hand.pts;
  const wristTo = (i) => distLm(p, 0, i);
  return wristTo(8) < wristTo(6) * 1.15
    && wristTo(12) < wristTo(10) * 1.15
    && wristTo(16) < wristTo(14) * 1.15
    && wristTo(20) < wristTo(18) * 1.15;
}

async function openPipWindow(onExit) {
  if (!('documentPictureInPicture' in window) || pipWin) return;
  try {
    pipWin = await window.documentPictureInPicture.requestWindow({ width: 240, height: 120 });
    pipWin.document.body.style.cssText = 'margin:0;background:#0f172a;color:#e2e8f0;font-family:system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;height:100vh;user-select:none;';
    const title = pipWin.document.createElement('div');
    title.textContent = 'LAPTOP CONTROL';
    title.style.cssText = 'font-size:12px;font-weight:700;letter-spacing:.08em;color:#34d399;';
    pipStatusEl = pipWin.document.createElement('div');
    pipStatusEl.textContent = 'Fist to move, open to pause';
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

function resetState() {
  wasPointing = false;
  smoothDx = smoothDy = 0;
  idxDown = midDown = leftMidDown = false;
  idxFirstAt = midFirstAt = freezeCursorUntil = 0;
}

export function enterOsControl(stageW = 1280, stageH = 720, onExit = null) {
  osControl.on = true;
  osControl.action = 'READY';
  osControl.actionUntil = performance.now() + 1200;
  lastSentX = -1;
  lastSentY = -1;
  resetState();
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
  resetState();
  osControl.action = '';
}

export function updateOsControl(now, W, H) {
  if (!osControl.on) return false;

  const right = hands[0];
  const left = hands[1];

  // --- RIGHT HAND: closed fist = move cursor, open hand = pause + double-pinch clicks ---
  if (right.visible) {
    const fist = isFist(right);
    const iGap = fingerGap(right, 8);
    const mGap = fingerGap(right, 12);
    const fastMove = Math.hypot(right.palmVx || 0, right.palmVy || 0) / Math.max(1, W) > FAST_MOVE_VETO;

    // 1. Relative touchpad-style movement when hand is closed (fist)
    // Uses One-Euro smoothed middle-knuckle (landmark 9) + Windows Enhance Pointer Precision curve
    if (fist && now >= freezeCursorUntil) {
      const tx = right.pts[18];
      const ty = right.pts[19];
      if (!wasPointing) {
        wasPointing = true;
        prevTipX = tx;
        prevTipY = ty;
        prevTipT = now;
        smoothDx = smoothDy = 0;
      } else {
        const dt = Math.max(0.004, Math.min(0.1, (now - prevTipT) / 1000));
        let dx = (tx - prevTipX) / Math.max(1, W);
        let dy = (ty - prevTipY) / Math.max(1, H);
        prevTipX = tx;
        prevTipY = ty;
        prevTipT = now;
        let step = Math.hypot(dx, dy);
        if (step < DEADZONE) { dx = 0; dy = 0; step = 0; }
        const speed = step / dt;
        const gain = eppGain(speed);
        const alpha = ALPHA_MIN + (ALPHA_MAX - ALPHA_MIN) * Math.min(1, speed / EPP_V_HIGH);
        smoothDx += alpha * (dx * gain - smoothDx);
        smoothDy += alpha * (dy * gain - smoothDy);
        if (Math.abs(smoothDx) > 0.00005 || Math.abs(smoothDy) > 0.00005) {
          osControl.cursorX = Math.max(0, Math.min(1, osControl.cursorX + smoothDx));
          osControl.cursorY = Math.max(0, Math.min(1, osControl.cursorY + smoothDy));
          sendMove(osControl.cursorX, osControl.cursorY);
        }
      }
    } else {
      wasPointing = false;
      smoothDx = smoothDy = 0;
    }

    // 2. Double thumb+index pinch -> Left Click (only when hand is NOT in a fist)
    if (!fist && !fastMove && !midDown) {
      if (!idxDown && iGap < CLICK_PINCH_ON) {
        idxDown = true;
        freezeCursorUntil = now + CLICK_FREEZE_MS;
        if (now - idxFirstAt <= DOUBLE_PINCH_MS) {
          idxFirstAt = 0;
          postOs({ type: 'leftDown' }).then(() => postOs({ type: 'leftUp' }));
          play('grab');
          setAction('LEFT CLICK');
        } else {
          idxFirstAt = now;
          play('tick');
          setAction('PINCH 1/2', DOUBLE_PINCH_MS);
        }
      } else if (idxDown && iGap > CLICK_PINCH_OFF) {
        idxDown = false;
        freezeCursorUntil = now + CLICK_FREEZE_MS;
      }
    } else if (fist) {
      idxDown = false;
    }

    // 3. Double thumb+middle pinch -> Right Click (only when hand is NOT in a fist)
    if (!fist && !fastMove && !idxDown) {
      if (!midDown && mGap < CLICK_PINCH_ON + 0.02) {
        midDown = true;
        freezeCursorUntil = now + CLICK_FREEZE_MS;
        if (now - midFirstAt <= DOUBLE_PINCH_MS) {
          midFirstAt = 0;
          postOs({ type: 'rightClick' });
          play('tick');
          setAction('RIGHT CLICK');
        } else {
          midFirstAt = now;
          setAction('R-PINCH 1/2', DOUBLE_PINCH_MS);
        }
      } else if (midDown && mGap > CLICK_PINCH_OFF + 0.02) {
        midDown = false;
        freezeCursorUntil = now + CLICK_FREEZE_MS;
      }
    } else if (fist) {
      midDown = false;
    }
  } else {
    wasPointing = false;
    idxDown = midDown = false;
  }

  // --- LEFT HAND: hold thumb+index pinch (scroll UP), hold thumb+middle pinch (scroll DOWN) ---
  if (left.visible) {
    const lmGap = fingerGap(left, 12);
    if (!left.pinching) {
      if (!leftMidDown && lmGap < PINCH_ON + 0.04) leftMidDown = true;
      else if (leftMidDown && lmGap > PINCH_OFF) leftMidDown = false;
    } else {
      leftMidDown = false;
    }

    if ((left.pinching || leftMidDown) && now - lastScrollAt >= SCROLL_INTERVAL_MS) {
      lastScrollAt = now;
      const delta = left.pinching ? SCROLL_STEP : -SCROLL_STEP;
      postOs({ type: 'scroll', delta });
      setAction(delta > 0 ? 'SCROLL UP' : 'SCROLL DOWN', 300);
    }
  } else {
    leftMidDown = false;
  }

  // --- Open-hand horizontal swipe: Alt+Tab window switch ---
  if (!idxDown && !midDown && !left.pinching && !leftMidDown && now - lastAltTabAt > 900) {
    const dir = checkSwipe(now, W);
    if (dir !== 0) {
      lastAltTabAt = now;
      postOs({ type: 'altTab', reverse: dir < 0 });
      play('open');
      setAction(dir > 0 ? 'NEXT WINDOW' : 'PREV WINDOW', 800);
    }
  }

  return right.visible || left.visible;
}

export function drawOsControl(ctx, now, W, H, fs) {
  if (!osControl.on) return;
  const x = osControl.cursorX * W;
  const y = osControl.cursorY * H;

  ctx.save();
  ctx.strokeStyle = wasPointing ? '#34d399' : '#94a3b8';
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.arc(x, y, wasPointing ? 15 : 11, 0, Math.PI * 2);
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
