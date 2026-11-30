import QtQuick
import "../.."

// Bench: turn the globe every frame and report frames and CPU time per frame.
// Driven by FrameAnimation (one tick per rendered frame), so the number is the
// real frame rate, not a timer's.
//
//   qml bench.qml -- <width> <height> <seconds>
Item {
  id: root
  readonly property var argv: Qt.application.arguments
  readonly property int w: Number(argv[3] || 1440)
  readonly property int h: Number(argv[4] || 1440)
  readonly property int secs: Number(argv[5] || 6)
  width: w
  height: h

  property int frames: 0
  property bool running: true

  Rectangle { anchors.fill: parent; color: "#05070c" }

  GlobeView {
    id: view
    anchors.fill: parent
    centerLat: 5
    centerLon: 0
    visibleKm: 20000
  }

  FrameAnimation {
    running: root.running
    onTriggered: {
      root.frames++
      view.centerLon = (view.centerLon + 0.35 > 180) ? -180 : view.centerLon + 0.35
    }
  }

  Timer {
    interval: root.secs * 1000
    running: true
    onTriggered: {
      root.running = false
      console.log("bench-globe: frames=" + root.frames + " size=" + root.w + "x" + root.h
                  + " visibleKm=" + Math.round(view.visibleKm))
      Qt.quit()
    }
  }

  Component.onCompleted: console.log("bench-globe: start " + root.w + "x" + root.h + " " + root.secs + "s")
}
