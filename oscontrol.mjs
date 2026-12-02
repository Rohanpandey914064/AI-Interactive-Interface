// Windows OS mouse & keyboard bridge using a persistent PowerShell process
// with user32.dll P/Invoke (zero npm dependencies).

import { spawn } from 'node:child_process';

let ps = null;
let ready = false;
let screenSize = { w: 1920, h: 1080 };

const PS_SCRIPT = `
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class WinInput {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, int dx, int dy, int dwData, UIntPtr dwExtraInfo);
  [DllImport("user32.dll")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
  [DllImport("user32.dll")] public static extern int GetSystemMetrics(int nIndex);
}
"@
$w = [WinInput]::GetSystemMetrics(0)
$h = [WinInput]::GetSystemMetrics(1)
[Console]::Out.WriteLine("SIZE $w $h")
[Console]::Out.Flush()

while ($null -ne ($line = [Console]::In.ReadLine())) {
  $parts = $line.Trim().Split(' ')
  $cmd = $parts[0]
  try {
    switch ($cmd) {
      'M' {
        $x = [int]$parts[1]; $y = [int]$parts[2]
        [WinInput]::SetCursorPos($x, $y) | Out-Null
      }
      'LD' { [WinInput]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero) }
      'LU' { [WinInput]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero) }
      'RD' { [WinInput]::mouse_event(0x0008, 0, 0, 0, [UIntPtr]::Zero) }
      'RU' { [WinInput]::mouse_event(0x0010, 0, 0, 0, [UIntPtr]::Zero) }
      'RC' {
        [WinInput]::mouse_event(0x0008, 0, 0, 0, [UIntPtr]::Zero)
        [WinInput]::mouse_event(0x0010, 0, 0, 0, [UIntPtr]::Zero)
      }
      'WH' {
        $delta = [int]$parts[1]
        [WinInput]::mouse_event(0x0800, 0, 0, $delta, [UIntPtr]::Zero)
      }
      'K' {
        $vk = [byte]$parts[1]
        [WinInput]::keybd_event($vk, 0, 0, [UIntPtr]::Zero)
        [WinInput]::keybd_event($vk, 0, 2, [UIntPtr]::Zero)
      }
      'ALTTAB' {
        [WinInput]::keybd_event(0x12, 0, 0, [UIntPtr]::Zero)
        Start-Sleep -Milliseconds 35
        [WinInput]::keybd_event(0x09, 0, 0, [UIntPtr]::Zero)
        Start-Sleep -Milliseconds 35
        [WinInput]::keybd_event(0x09, 0, 2, [UIntPtr]::Zero)
        Start-Sleep -Milliseconds 25
        [WinInput]::keybd_event(0x12, 0, 2, [UIntPtr]::Zero)
      }
      'ALTSHIFTTAB' {
        [WinInput]::keybd_event(0x12, 0, 0, [UIntPtr]::Zero)
        [WinInput]::keybd_event(0x10, 0, 0, [UIntPtr]::Zero)
        Start-Sleep -Milliseconds 35
        [WinInput]::keybd_event(0x09, 0, 0, [UIntPtr]::Zero)
        Start-Sleep -Milliseconds 35
        [WinInput]::keybd_event(0x09, 0, 2, [UIntPtr]::Zero)
        Start-Sleep -Milliseconds 25
        [WinInput]::keybd_event(0x10, 0, 2, [UIntPtr]::Zero)
        [WinInput]::keybd_event(0x12, 0, 2, [UIntPtr]::Zero)
      }
    }
  } catch {}
}
`;

function ensureStarted() {
  if (process.platform !== 'win32') return false;
  if (ps && !ps.killed) return true;
  ready = false;
  const encoded = Buffer.from(PS_SCRIPT, 'utf16le').toString('base64');
  ps = spawn('powershell.exe', ['-NoLogo', '-NoProfile', '-NonInteractive', '-OutputFormat', 'Text', '-EncodedCommand', encoded], {
    stdio: ['pipe', 'pipe', 'pipe'],
    windowsHide: true,
  });
  let buf = '';
  ps.stdout.on('data', (chunk) => {
    buf += chunk.toString('utf8');
    const lines = buf.split(/\r?\n/);
    buf = lines.pop();
    for (const line of lines) {
      if (line.startsWith('SIZE ')) {
        const [, w, h] = line.split(' ').map(Number);
        if (w > 0 && h > 0) screenSize = { w, h };
        ready = true;
      }
    }
  });
  ps.stderr.on('data', (d) => {
    const msg = d.toString('utf8').trim();
    if (msg) console.error('[oscontrol]', msg);
  });
  ps.on('exit', () => {
    ps = null;
    ready = false;
  });
  return true;
}

function sendCmd(cmd) {
  if (!ensureStarted()) return false;
  if (!ready || !ps || ps.killed) return false;
  ps.stdin.write(cmd + '\n');
  return true;
}

/** Executes a single OS control action from normalized [0..1] coordinates or gesture events. */
export function runOsAction(msg) {
  if (process.platform !== 'win32') {
    return { ok: false, error: 'OS control is currently implemented for Windows.' };
  }
  ensureStarted();
  if (!msg || typeof msg !== 'object') return { ok: false, error: 'invalid payload' };
  const clamp01 = (v) => Math.max(0, Math.min(1, Number(v) || 0));

  switch (msg.type) {
    case 'init':
      return { ok: true, ready, screen: screenSize };
    case 'move': {
      const px = Math.round(clamp01(msg.x) * (screenSize.w - 1));
      const py = Math.round(clamp01(msg.y) * (screenSize.h - 1));
      sendCmd(`M ${px} ${py}`);
      return { ok: true };
    }
    case 'leftDown':
      sendCmd('LD');
      return { ok: true };
    case 'leftUp':
      sendCmd('LU');
      return { ok: true };
    case 'rightClick':
      sendCmd('RC');
      return { ok: true };
    case 'scroll': {
      const delta = Math.max(-600, Math.min(600, Math.round(Number(msg.delta) || 0)));
      if (delta !== 0) sendCmd(`WH ${delta}`);
      return { ok: true };
    }
    case 'altTab':
      sendCmd(msg.reverse ? 'ALTSHIFTTAB' : 'ALTTAB');
      return { ok: true };
    case 'key': {
      const vk = Number(msg.vk) | 0;
      if (vk > 0 && vk < 255) sendCmd(`K ${vk}`);
      return { ok: true };
    }
    default:
      return { ok: false, error: `unknown action: ${msg.type}` };
  }
}

export function stopOsControl() {
  if (ps && !ps.killed) {
    try { ps.stdin.end(); } catch {}
    try { ps.kill(); } catch {}
  }
  ps = null;
  ready = false;
}
