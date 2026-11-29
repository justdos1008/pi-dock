// Saves an app's icon as a 128x128 PNG.
// Run with: osascript -l JavaScript icon.js /Applications/Foo.app /tmp/foo.png
ObjC.import('AppKit');

function run(argv) {
  var appPath = argv[0];
  var outPath = argv[1];
  var size = 128;
  var img = $.NSWorkspace.sharedWorkspace.iconForFile(appPath);
  img.setSize($.NSMakeSize(size, size));

  var rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
    null, size, size, 8, 4, true, false, $.NSDeviceRGBColorSpace, 0, 0);

  $.NSGraphicsContext.saveGraphicsState;
  $.NSGraphicsContext.setCurrentContext($.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep));
  // 2 = NSCompositingOperationSourceOver; zero rect = whole source image
  img.drawInRectFromRectOperationFraction($.NSMakeRect(0, 0, size, size), $.NSMakeRect(0, 0, 0, 0), 2, 1.0);
  $.NSGraphicsContext.restoreGraphicsState;

  // 4 = NSBitmapImageFileTypePNG
  var png = rep.representationUsingTypeProperties(4, $());
  if (!png.writeToFileAtomically(outPath, true)) throw new Error('Could not write icon');
  return 'ok';
}
