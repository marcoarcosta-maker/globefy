import QtQuick
import "../.."

// Offscreen render for the globe: one PNG per invocation, no window mapped on
// the desktop. Run through tests/offscreen/render.sh, which passes arguments.
//
// The root is an Item, not a Window: under eglfs a mapped Window wants a real
// DRM page flip, which the session's compositor refuses; an Item renders
// through grabToImage without ever mapping.
Item {
  id: root

  readonly property var argv: Qt.application.arguments
  // argv: [qml, render.qml, "--", out, lat, lon, km, size]
  readonly property string outPath: argv[3] || "/tmp/globe.png"
  readonly property real lat: Number(argv[4] || 0)
  readonly property real lon: Number(argv[5] || 0)
  readonly property real km: Number(argv[6] || 20000)
  readonly property int size: Number(argv[7] || 900)
  // the last positional argument, if it is a path to a density texture
  readonly property string densityArg: {
    for (var i = 11; i < argv.length; i++) {
      if (/\.(png|jpg)$/i.test(String(argv[i]))) return String(argv[i])
    }
    return ""
  }

  width: size
  height: size

  Rectangle {
    anchors.fill: parent
    color: "#05070c"
  }

  Globe {
    id: globe
    anchors.fill: parent
    centerLat: root.lat
    centerLon: root.lon
    visibleKm: root.km
    // optional: --sun <lat> <lon>, to prove the terminator reaches the shader
    showGrid: root.argv[10] !== "nogrid"
    // flags, anywhere after "--": norelief (prove the layer is additive),
    // isobaths (draw them), norgrid is spelled nogrid above for history
    showRelief: root.argv.indexOf("norelief") < 0
    showIsobaths: root.argv.indexOf("isobaths") >= 0
    showRadio: root.argv.indexOf("noradio") < 0
    // optional: the density PNG to paint, e.g. $XDG_RUNTIME_DIR/globefy/radio-density.png
    densityPath: root.densityArg !== "" ? "file://" + root.densityArg : ""
    sunFromClock: root.argv[8] === undefined || root.argv[8] === ""
    sunVector: (root.argv[8] !== undefined && root.argv[8] !== "")
      ? Qt.vector3d(Math.cos(Number(root.argv[8]) * Math.PI / 180) * Math.cos(Number(root.argv[9]) * Math.PI / 180),
                    Math.cos(Number(root.argv[8]) * Math.PI / 180) * Math.sin(Number(root.argv[9]) * Math.PI / 180),
                    Math.sin(Number(root.argv[8]) * Math.PI / 180))
      : root.sunDefault
  }
  readonly property var sunDefault: globe.sunVectorFor(new Date())

  Component.onCompleted: console.log("globe-render: argv " + JSON.stringify(root.argv))

  Timer {
    interval: 1500
    running: true
    repeat: false
    onTriggered: {
      if (!globe.ready) {
        console.log("globe-render: texture not ready")
        Qt.exit(2)
        return
      }
      globe.grabToImage(function(result) {
        var ok = result.saveToFile(root.outPath)
        console.log("globe-render: " + root.outPath + " " + (ok ? "ok" : "failed"))
        Qt.exit(ok ? 0 : 3)
      })
    }
  }
}
