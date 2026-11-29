// Hides or quits a running app. Uses macOS's normal app commands, so quitting
// still asks you to save unsaved work, just like Cmd+Q.
// Run with: osascript -l JavaScript app_action.js <bundleId> <hide|quit>
ObjC.import('AppKit');

function run(argv) {
  var bundleId = argv[0];
  var action = argv[1];
  var list = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(bundleId);
  var count = Number(list.count);
  if (count === 0) throw new Error('App not running');
  for (var i = 0; i < count; i++) {
    var a = list.objectAtIndex(i);
    if (action === 'hide') a.hide;
    else if (action === 'quit') a.terminate;
    else throw new Error('Unknown action: ' + action);
  }
  return 'ok';
}
