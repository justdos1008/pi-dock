// Brings a specific Chrome tab to the front.
// Run with: osascript -l JavaScript activate_tab.js <windowId> <tabId> [browserBundleId]
// IDs are compared as text: some Chrome versions report them as strings, others as numbers.
function run(argv) {
  var winId = String(argv[0]);
  var tabId = String(argv[1]);
  var chrome = Application(argv[2] || 'com.google.Chrome');

  var winIds = chrome.windows.id().map(String);
  var w = winIds.indexOf(winId);
  if (w < 0) throw new Error('Window not found');
  var win = chrome.windows[w];

  var t = win.tabs.id().map(String).indexOf(tabId);
  if (t < 0) throw new Error('Tab not found');

  try { if (win.minimized()) win.minimized = false; } catch (e) {}
  win.activeTabIndex = t + 1;
  win.index = 1;
  chrome.activate();
  return 'ok';
}
