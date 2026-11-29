// Example of the dock's settings file. install.sh writes the real one, pi/www/config.js,
// with this Mac's name, addresses and secret token. config.js is never committed to git.
//
// To control more than one Mac, run install.sh on each Mac, then put both entries in
// ~/pi-dock/www/config.js on the Pi. A switcher appears at the top of the dock.
window.DOCK_MACS = [
  {
    name: "MacBook Pro",
    token: "paste-the-token-install.sh-generated",
    // Tried in order: the Mac's Bonjour name first, then its IP address
    urls: ["http://MacBook-Pro.local:8765", "http://192.168.1.20:8765"]
  }
];
