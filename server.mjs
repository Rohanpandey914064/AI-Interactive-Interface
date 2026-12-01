// Local server for the gesture presenter: serves the page and turns a spoken
// topic into diagram JSON by calling the Gemini API.
// Start it with ./go on Mac and Linux, or with "node server.mjs" on Windows.
// Needs Node 18 or newer. No npm install: only Node's own modules are used.

import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runOsAction } from './oscontrol.mjs';

const PORT = Number(process.env.PORT) || 4817;
const ROOT = path.dirname(fileURLToPath(import.meta.url));
const GEMINI_MODEL = process.env.GEMINI_MODEL || 'gemini-2.5-flash';
const AGY_MODEL = process.env.AGY_MODEL || 'flash_lite';
const CALL_TIMEOUT_MS = 25000;

const NOT_FOUND = 'No AI backend configured. Run from Antigravity or set GEMINI_API_KEY in .env to ask your own questions.';

/** Loads .env from the project root if present, without overriding existing env vars. */
function loadDotEnv() {
  try {
    const raw = readFileSync(path.join(ROOT, '.env'), 'utf8');
    for (const line of raw.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith('#')) continue;
      const eq = trimmed.indexOf('=');
      if (eq <= 0) continue;
      const key = trimmed.slice(0, eq).trim();
      let val = trimmed.slice(eq + 1).trim();
      if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
        val = val.slice(1, -1);
      }
      if (!(key in process.env)) process.env[key] = val;
    }
  } catch { /* .env is optional */ }
}
loadDotEnv();

function getApiKey() {
  return (process.env.GEMINI_API_KEY || process.env.GOOGLE_API_KEY || '').trim();
}

function getAntigravityConfig() {
  const addr = (process.env.ANTIGRAVITY_LS_ADDRESS || '').trim();
  const csrf = (process.env.ANTIGRAVITY_CSRF_TOKEN || '').trim();
  return addr && csrf ? { addr, csrf } : null;
}

const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.wasm': 'application/wasm',
  '.task': 'application/octet-stream',
};

const SYSTEM_PROMPT = `You turn a spoken topic into a small flow diagram for a video explainer.
Output ONLY one JSON object. No prose, no code fences.
Shape: {"title": string, "boxes": [{"id": "b1", "label": string}], "links": [{"from": "b1", "to": "b2"}]}
Rules:
- title: at most 5 words.
- 4 to 7 boxes, listed in the order the process flows. ids are b1, b2, b3 and so on.
- Every label is 1, 2 or 3 words. NEVER 4 or more words. Plain words a viewer knows, Title Case.
  Good: "Compressor", "Token Splitting", "Next Token Guess". Bad: "Hot Refrigerant Releases Heat".
- 3 to 8 links, each from and to an existing id, no link from a box to itself.
- Prefer a simple chain, plus at most two extra links where they really help.`;

/** Checks the model output at the system boundary. Returns an error string or null. */
function validate(d) {
  if (!d || typeof d !== 'object') return 'not an object';
  if (typeof d.title !== 'string') return 'missing title';
  if (!Array.isArray(d.boxes) || d.boxes.length < 4 || d.boxes.length > 7) return 'need 4 to 7 boxes';
  const ids = new Set();
  for (const b of d.boxes) {
    if (!b || typeof b.id !== 'string' || typeof b.label !== 'string') return 'box without id or label';
    const words = b.label.trim().split(/\s+/).filter(Boolean).length;
    if (words < 1 || words > 3) return `label "${b.label}" is not 1 to 3 words`;
    if (b.label.length > 32) return `label "${b.label}" is too long`;
    if (ids.has(b.id)) return `duplicate id ${b.id}`;
    ids.add(b.id);
  }
  if (!Array.isArray(d.links) || d.links.length < 1 || d.links.length > 12) return 'need 1 to 12 links';
  for (const l of d.links) {
    if (!l || !ids.has(l.from) || !ids.has(l.to)) return 'link to an unknown box';
    if (l.from === l.to) return 'self link';
  }
  return null;
}

/** Strips anything around the outermost JSON object and parses it. */
function parseLoose(text) {
  const a = text.indexOf('{');
  const b = text.lastIndexOf('}');
  if (a < 0 || b <= a) throw new Error('no JSON object in model output');
  return JSON.parse(text.slice(a, b + 1));
}

/** Calls the Gemini API to generate a diagram JSON string for the given prompt. */
async function runGemini(userPrompt) {
  const apiKey = getApiKey();
  if (!apiKey) throw new Error(NOT_FOUND);
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(GEMINI_MODEL)}:generateContent?key=${encodeURIComponent(apiKey)}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), CALL_TIMEOUT_MS);
  try {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: controller.signal,
      body: JSON.stringify({
        systemInstruction: { parts: [{ text: SYSTEM_PROMPT }] },
        contents: [{ role: 'user', parts: [{ text: userPrompt }] }],
        generationConfig: {
          responseMimeType: 'application/json',
          temperature: 0.4,
          maxOutputTokens: 1024,
        },
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = data?.error?.message || `HTTP ${res.status}`;
      if (res.status === 401 || res.status === 403 || /api key/i.test(msg)) {
        throw new Error('Gemini API key is invalid or unauthorized. Check GEMINI_API_KEY and try again.');
      }
      if (res.status === 429) {
        throw new Error('Gemini API rate limit reached. Wait a moment and try again.');
      }
      throw new Error(`Gemini could not answer: ${msg.slice(0, 160)}`);
    }
    const text = data?.candidates?.[0]?.content?.parts?.map((p) => p.text || '').join('') || '';
    if (!text) throw new Error('Gemini returned an empty response.');
    return text;
  } catch (e) {
    if (e.name === 'AbortError') throw new Error('Gemini took too long to answer. Try again.');
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

/** Calls Antigravity's local ConversationService when running inside an Antigravity session. */
async function runAntigravity(userPrompt) {
  const agy = getAntigravityConfig();
  if (!agy) throw new Error(NOT_FOUND);
  const call = async (method, body) => {
    const res = await fetch(`http://${agy.addr}/product.v1.ConversationService/${method}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Connect-Protocol-Version': '1',
        'x-antigravity-csrf-token': agy.csrf,
      },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data?.message || `Antigravity HTTP ${res.status}`);
    return data;
  };
  const combinedPrompt = `${SYSTEM_PROMPT}\n\n${userPrompt}\n\nDo not call any tools. Output ONLY the single JSON object.`;
  const created = await call('CreateConversation', {
    title: 'Diagram generator',
    model: AGY_MODEL,
    tags: ['gesture-presenter'],
    prompt: [{ text: combinedPrompt }],
  });
  const id = created?.conversation?.id;
  if (!id) throw new Error('Antigravity did not return a conversation id.');
  const deadline = Date.now() + CALL_TIMEOUT_MS;
  try {
    while (Date.now() < deadline) {
      await new Promise((r) => setTimeout(r, 350));
      const conv = await call('GetConversation', { conversationId: id });
      const state = conv?.state?.runState;
      if (state === 'RUN_STATE_IDLE') break;
      if (state === 'RUN_STATE_CANCELLING') throw new Error('Antigravity request was cancelled.');
    }
    const transcriptPath = path.join(os.homedir(), '.gemini', 'antigravity', 'brain', id, '.system_generated', 'logs', 'transcript.jsonl');
    const raw = await readFile(transcriptPath, 'utf8');
    let reply = '';
    for (const line of raw.split(/\r?\n/)) {
      if (!line.trim()) continue;
      const entry = JSON.parse(line);
      if (entry?.type === 'PLANNER_RESPONSE' && typeof entry.content === 'string') {
        reply = entry.content;
      }
    }
    if (!reply) throw new Error('Antigravity returned an empty response.');
    return reply;
  } finally {
    call('DeleteConversation', { conversationId: id }).catch(() => {});
  }
}

function runModel(userPrompt) {
  if (getApiKey()) return runGemini(userPrompt);
  if (getAntigravityConfig()) return runAntigravity(userPrompt);
  return Promise.reject(new Error(NOT_FOUND));
}

/** Prompt for a top-level topic, or for one box inside it when path is given. */
function promptFor(topic, path) {
  if (!path.length) return `Topic: ${topic}`;
  const label = path[path.length - 1];
  return `Topic: ${label}\nContext: this is one part of a bigger diagram about "${topic}" (path: ${[topic, ...path].join(' > ')}).\n` +
    `Make a diagram that zooms into "${label}": its own inner steps or parts, in that context. Do not repeat the parent diagram.`;
}

/** Topic (and optional path) to validated diagram. One retry with the problem named, since small models sometimes overrun the word limit. */
async function makeDiagram(topic, path) {
  const base = promptFor(topic, path);
  let prompt = base;
  let problem = '';
  for (let attempt = 0; attempt < 2; attempt++) {
    const raw = await runModel(prompt);
    let d;
    try { d = parseLoose(raw); problem = validate(d); } catch (e) { problem = e.message; }
    if (!problem) return { diagram: d, attempts: attempt + 1 };
    prompt = `${base}\nYour previous answer was rejected: ${problem}. Fix it and follow every rule.`;
  }
  throw new Error(`model returned a bad diagram: ${problem}`);
}

// Background prefetches run at most MAX_PARALLEL at a time. A request the presenter
// is waiting for (priority) starts at once, and pulls its key out of the queue if
// a prefetch for it was still waiting there.
const MAX_PARALLEL = 2;
const cache = new Map();   // key -> promise of { diagram, ms, attempts }
const queue = [];          // jobs not started yet: { key, run }
let running = 0;

function pump() {
  while (running < MAX_PARALLEL && queue.length) queue.shift().run();
}

// A root topic the presenter asks again must really call the model again (an instant
// answer with a 0 s timer looks fake on camera), and its old sub-diagrams belong to the
// old answer. So a fresh root ask drops every cached entry of that topic, and fails any
// of its prefetches still waiting in the queue. A root call still running is reused.
function forgetTopic(topic) {
  const t = topic.toLowerCase();
  const ofTopic = (key) => JSON.parse(key)[0] === t;
  for (const key of [...cache.keys()]) if (ofTopic(key)) cache.delete(key);
  for (let i = queue.length - 1; i >= 0; i--) {
    if (ofTopic(queue[i].key)) queue.splice(i, 1)[0].reject(new Error('replaced by a new answer'));
  }
}

function getDiagram(topic, path, priority, fresh) {
  const key = JSON.stringify([topic.toLowerCase(), ...path]);
  if (fresh && !path.length && !(cache.has(key) && cache.get(key).pending)) forgetTopic(topic);
  const queued = queue.findIndex((j) => j.key === key);
  if (queued >= 0 && priority) queue.splice(queued, 1)[0].run();
  if (cache.has(key)) return cache.get(key);
  let run, fail;
  const promise = new Promise((resolve, reject) => {
    fail = reject;
    run = () => {
      running++;
      const t0 = performance.now();
      makeDiagram(topic, path)
        .then((r) => {
          r.ms = Math.round(performance.now() - t0);
          console.log(`${priority ? 'diagram' : 'prefetch'} ${key} ${r.ms} ms, ${r.attempts} attempt(s)`);
          promise.pending = false;
          resolve(r);
        })
        .catch((e) => {
          promise.pending = false;
          // A failure is not cached, so a later request tries again. Only this call's own
          // entry: a fresh root ask may have replaced it with a newer call meanwhile.
          if (cache.get(key) === promise) cache.delete(key);
          console.log(`failed ${key}: ${e.message}`);
          reject(e);
        })
        .finally(() => { running--; pump(); });
    };
  });
  promise.pending = true;
  cache.set(key, promise);
  if (priority) run();
  else { queue.push({ key, run, reject: fail }); pump(); }
  return promise;
}

function sendJson(res, status, obj) {
  res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(obj));
}

async function handleDiagram(req, res) {
  let body = '';
  for await (const c of req) {
    body += c;
    if (body.length > 4000) return sendJson(res, 413, { error: 'request too large' });
  }
  let topic, path, prefetch, fresh;
  try {
    const j = JSON.parse(body);
    topic = String(j.topic || '').trim();
    path = Array.isArray(j.path) ? j.path.map((p) => String(p).trim()).filter(Boolean) : [];
    prefetch = j.prefetch === true;
    fresh = j.fresh === true;
  } catch { return sendJson(res, 400, { error: 'bad request JSON' }); }
  if (!topic || topic.length > 300) return sendJson(res, 400, { error: 'topic must be 1 to 300 characters' });
  if (path.length > 6 || path.some((p) => p.length > 40)) return sendJson(res, 400, { error: 'path too deep or too long' });
  const t0 = performance.now();
  try {
    const r = await getDiagram(topic, path, !prefetch, fresh);
    sendJson(res, 200, { diagram: r.diagram, ms: r.ms, attempts: r.attempts, waitedMs: Math.round(performance.now() - t0) });
  } catch (e) {
    sendJson(res, 502, { error: e.message });
  }
}

async function serveStatic(req, res) {
  const url = new URL(req.url, 'http://x');
  let p = decodeURIComponent(url.pathname);
  if (p === '/') p = '/public/index.html';
  const file = path.normalize(path.join(ROOT, p));
  // Only the page and the vendored MediaPipe files are served.
  const allowed = [path.join(ROOT, 'public') + path.sep, path.join(ROOT, 'vendor') + path.sep];
  if (!allowed.some((dir) => file.startsWith(dir))) { res.writeHead(404); return res.end(); }
  try {
    const data = await readFile(file);
    res.writeHead(200, { 'Content-Type': TYPES[path.extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-cache' });
    res.end(data);
  } catch {
    res.writeHead(404);
    res.end();
  }
}

async function handleOs(req, res) {
  let body = '';
  for await (const c of req) {
    body += c;
    if (body.length > 2000) return sendJson(res, 413, { error: 'request too large' });
  }
  try {
    const j = JSON.parse(body || '{}');
    const result = runOsAction(j);
    return sendJson(res, result.ok ? 200 : 400, result);
  } catch {
    return sendJson(res, 400, { error: 'bad request JSON' });
  }
}

const server = http.createServer((req, res) => {
  if (req.url === '/api/ping') return sendJson(res, 200, { app: 'gesture-presenter', pid: process.pid });
  if (req.url === '/api/diagram' && req.method === 'POST') return handleDiagram(req, res);
  if (req.url === '/api/os' && req.method === 'POST') return handleOs(req, res);
  if (req.method === 'GET') return serveStatic(req, res);
  res.writeHead(405);
  res.end();
});
server.on('error', (e) => {
  console.error(e.code === 'EADDRINUSE' ? `Port ${PORT} is already in use. Close the other copy of the app, or start with another PORT.` : e.message);
  process.exit(1);
});
server.listen(PORT, '127.0.0.1', () => {
  console.log(`AI interactive interface is running. Open http://localhost:${PORT} in Chrome.`);
  if (getApiKey()) console.log(`Using Gemini API (${GEMINI_MODEL}).`);
  else if (getAntigravityConfig()) console.log(`Using Antigravity (${AGY_MODEL}).`);
  else console.log(`${NOT_FOUND} Music mode and the built in diagrams work without it.`);
});
