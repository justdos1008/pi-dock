// Runs an action on one browser tab.
// Run with: osascript -l JavaScript tab_action.js <windowId> <tabId> <browserBundleId> <action>
// Actions: reload, close, close-others, close-right, duplicate, new-tab, url
// IDs are compared as text: some browsers report them as strings, others as numbers.
function run(argv) {
  var winId = String(argv[0]);
  var tabId = String(argv[1]);
  var app = Application(argv[2]);
  var action = argv[3];

  var w = app.windows.id().map(String).indexOf(winId);
  if (w < 0) throw new Error('Window not found');
  var win = app.windows[w];
  var ids = win.tabs.id().map(String);
  var t = ids.indexOf(tabId);
  if (t < 0) throw new Error('Tab not found');
  var tab = win.tabs[t];

  if (action === 'url') return tab.url();
  if (action === 'reload') { tab.reload(); return 'ok'; }
  if (action === 'close') { tab.close(); return 'ok'; }

  if (action === 'close-others' || action === 'close-right') {
    // Close from the end so the positions of the remaining tabs don't shift
    for (var i = ids.length - 1; i >= 0; i--) {
      if (i === t) continue;
      if (action === 'close-right' && i < t) continue;
      win.tabs[i].close();
    }
    return 'ok';
  }

  if (action === 'duplicate' || action === 'new-tab') {
    var props = action === 'duplicate' ? { url: tab.url() } : {};
    win.tabs.push(app.Tab(props));
    win.activeTabIndex = win.tabs.length;
    win.index = 1;
    app.activate();
    return 'ok';
  }

  throw new Error('Unknown action: ' + action);
}
