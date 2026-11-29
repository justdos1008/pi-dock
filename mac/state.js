// Lists regular (Dock-visible) apps and every tab in supported browsers.
// Run with: osascript -l JavaScript state.js
ObjC.import('AppKit');

// Chromium-based browsers that share Chrome's scripting commands, in display order
var BROWSERS = [
  { id: 'com.operasoftware.Opera', name: 'Opera' },
  { id: 'com.google.Chrome', name: 'Chrome' },
  { id: 'com.google.Chrome.beta', name: 'Chrome Beta' },
  { id: 'com.google.Chrome.dev', name: 'Chrome Dev' },
  { id: 'com.google.Chrome.canary', name: 'Chrome Canary' }
];

function unwrap(v) {
  try { return ObjC.unwrap(v); } catch (e) { return undefined; }
}

function run() {
  var ws = $.NSWorkspace.sharedWorkspace;
  var frontPid = -1;
  try { frontPid = ws.frontmostApplication.processIdentifier; } catch (e) {}

  var apps = [];
  var runningIds = {};
  var running = ws.runningApplications;
  var total = Number(running.count);
  for (var i = 0; i < total; i++) {
    var a = running.objectAtIndex(i);
    var bid = unwrap(a.bundleIdentifier);
    if (bid) runningIds[bid] = true;
    if (Number(a.activationPolicy) !== 0) continue; // 0 = regular app with a Dock icon
    var path = null;
    try { path = unwrap(a.bundleURL.path) || null; } catch (e) {}
    apps.push({
      name: unwrap(a.localizedName) || '',
      bundleId: bid || null,
      pid: a.processIdentifier,
      path: path,
      active: a.processIdentifier === frontPid,
      hidden: (function () { try { return Boolean(a.hidden); } catch (e) { return false; } })()
    });
  }

  var tabs = [];
  var browsers = [];
  var errors = [];
  BROWSERS.forEach(function (b) {
    if (!runningIds[b.id]) return; // never launch a browser that isn't open
    browsers.push(b);
    try {
      var app = Application(b.id);
      // Bulk reads: one Apple event per property instead of one per tab
      var winIds = app.windows.id();
      var titles = app.windows.tabs.title();
      var urls = app.windows.tabs.url();
      var tabIds = app.windows.tabs.id();
      var activeIdx = app.windows.activeTabIndex();
      for (var w = 0; w < winIds.length; w++) {
        var ids = tabIds[w] || [];
        for (var t = 0; t < ids.length; t++) {
          tabs.push({
            browser: b.id,
            browserName: b.name,
            windowId: String(winIds[w]),
            windowOrder: w,
            tabId: String(ids[t]),
            title: (titles[w] && titles[w][t]) || '',
            url: (urls[w] && urls[w][t]) || '',
            active: activeIdx[w] === t + 1
          });
        }
      }
    } catch (e) {
      errors.push(b.name + ': ' + String(e));
    }
  });

  return JSON.stringify({
    apps: apps,
    tabs: tabs,
    browsers: browsers,
    chromeRunning: browsers.length > 0,
    chromeId: browsers.length ? browsers[0].id : null,
    chromeError: errors.length ? errors.join(' | ') : null
  });
}
