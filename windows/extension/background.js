// Pi Dock browser extension (Opera / Chrome / Edge on Windows).
//
// It only talks to the Pi Dock helper on this PC (http://127.0.0.1), never to the Pi or
// the internet. It sends the helper your open tabs whenever they change, and waits for
// the dock's requests: switch to, reload, duplicate, open a new tab, or close tabs.
// config.js is written by windows/install.ps1 with the helper's port and token.
import { PORT, TOKEN } from './config.js';

const BASE = `http://127.0.0.1:${PORT}/ext`;
const HEADERS = { 'X-Ext-Token': TOKEN, 'Content-Type': 'application/json' };
const UA = navigator.userAgent;
const BROWSER = /OPR\//.test(UA) ? { id: 'opera', name: 'Opera' }
  : /Edg\//.test(UA) ? { id: 'edge', name: 'Edge' }
  : { id: 'chrome', name: 'Chrome' };

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------- send the tab list
let pushTimer = null;
function schedulePush(delay = 150) {
  clearTimeout(pushTimer);
  pushTimer = setTimeout(push, delay);
}

async function push() {
  try {
    const wins = await chrome.windows.getAll({ populate: true, windowTypes: ['normal'] });
    const tabs = [];
    wins.forEach((w, i) => (w.tabs || []).forEach((t) => tabs.push({
      windowId: String(w.id), windowOrder: i, tabId: String(t.id),
      title: t.title || '', url: t.url || '', active: !!t.active,
    })));
    await fetch(`${BASE}/tabs?browser=${BROWSER.id}`, {
      method: 'POST', headers: HEADERS, body: JSON.stringify({ name: BROWSER.name, tabs }),
    });
  } catch (e) { /* helper not running; try again on the next change */ }
}

// ---------- run the dock's requests
async function focus(windowId) {
  const w = await chrome.windows.get(windowId);
  if (w.state === 'minimized') await chrome.windows.update(windowId, { state: 'normal' });
  await chrome.windows.update(windowId, { focused: true });
}

async function run(cmd) {
  const tabId = Number(cmd.tabId);
  const windowId = Number(cmd.windowId);
  switch (cmd.action) {
    case 'open':
      await chrome.tabs.update(tabId, { active: true });
      await focus(windowId);
      break;
    case 'reload':
      await chrome.tabs.reload(tabId);
      break;
    case 'close':
      await chrome.tabs.remove(tabId);
      break;
    case 'duplicate':
      await chrome.tabs.duplicate(tabId);
      await focus(windowId);
      break;
    case 'new-tab':
      await chrome.tabs.create({ windowId });
      await focus(windowId);
      break;
    case 'close-others':
    case 'close-right': {
      const tab = await chrome.tabs.get(tabId);
      const all = await chrome.tabs.query({ windowId });
      const ids = all.filter((t) => t.id !== tabId && (cmd.action === 'close-others' || t.index > tab.index))
        .map((t) => t.id);
      if (ids.length) await chrome.tabs.remove(ids);
      break;
    }
  }
}

// Long-poll: the helper answers when you tap something on the dock, or after ~20 seconds.
let looping = false;
async function loop() {
  if (looping) return;
  looping = true;
  while (true) {
    try {
      const r = await fetch(`${BASE}/wait?browser=${BROWSER.id}`, { headers: HEADERS });
      if (!r.ok) { await sleep(3000); continue; }
      const { commands = [] } = await r.json();
      for (const c of commands) {
        try { await run(c); } catch (e) { /* tab already gone */ }
      }
      if (commands.length) schedulePush(100);
    } catch (e) {
      await sleep(3000); // helper not running yet
    }
  }
}

// ---------- keep the tab list fresh
['onCreated', 'onRemoved', 'onActivated', 'onMoved', 'onAttached', 'onDetached', 'onReplaced']
  .forEach((ev) => chrome.tabs[ev].addListener(() => schedulePush()));
chrome.tabs.onUpdated.addListener((id, info) => {
  if (info.title || info.url || info.status === 'complete') schedulePush(300);
});
chrome.windows.onCreated.addListener(() => schedulePush());
chrome.windows.onRemoved.addListener(() => schedulePush());

// Browsers put idle extension workers to sleep. A tiny extension call every 20 seconds keeps
// this one awake while the browser is open, and an alarm restarts it if it was stopped anyway.
setInterval(() => chrome.runtime.getPlatformInfo(() => {}), 20000);
setInterval(push, 30000);
chrome.alarms.create('pi-dock-wake', { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener(() => { loop(); push(); });
chrome.runtime.onStartup.addListener(() => { loop(); push(); });
chrome.runtime.onInstalled.addListener(() => { loop(); push(); });

loop();
push();
