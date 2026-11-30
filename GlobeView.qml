import QtQuick
import "Geo.js" as Geo

// The camera: drag to turn the globe, wheel to zoom, release with speed for
// inertia. It owns no drawing — Globe.qml draws from these properties, and the
// same camera will feed the pointer readout in E7.
//
// The mapping is the one an orthographic globe implies: one pixel of drag turns
// the sphere by (180/π)/radiusPx degrees, more in longitude near the poles
// because a degree of longitude is shorter there.
Item {
  id: root

  property alias centerLat: globeSurface.centerLat
  property alias centerLon: globeSurface.centerLon
  property alias visibleKm: globeSurface.visibleKm
  property alias globe: globeSurface
  property alias showRadio: globeSurface.showRadio
  property alias densityPath: globeSurface.densityPath
  property alias radioColor: globeSurface.radioColor

  readonly property real minKm: 150
  // The whole Earth is the limit: 20015 km is the arc from limb to limb, and
  // asking for more asks the orthographic disc to show more than a hemisphere.
  readonly property real maxKm: 20015

  function clampLat(v) { return Math.max(-85, Math.min(85, v)) }
  function wrapLon(v) {
    var x = ((v + 180) % 360 + 360) % 360 - 180
    return x
  }
  function clampKm(v) { return Math.max(minKm, Math.min(maxKm, v)) }

  function turnBy(dxPixels, dyPixels) {
    var r = Math.max(4, globeSurface.radiusPx)
    var degPerPx = (180 / Math.PI) / r
    var cosLat = Math.max(0.05, Math.cos(centerLat * Math.PI / 180))
    centerLon = wrapLon(centerLon - dxPixels * degPerPx / cosLat)
    centerLat = clampLat(centerLat + dyPixels * degPerPx)
    cameraMoved()
  }

  function zoomBy(factor) {
    visibleKm = clampKm(visibleKm * factor)
    cameraMoved()
  }

  function flyTo(lat, lon, km) {
    centerLat = clampLat(lat)
    centerLon = wrapLon(lon)
    if (km !== undefined) visibleKm = clampKm(km)
    cameraMoved()
  }

  Globe {
    id: globeSurface
    anchors.fill: parent
  }

  // ---- interaction ------------------------------------------------------
  // A click is a press and a release in nearly the same place: anything else is a
  // drag, and a drag must never choose a station.
  signal clicked(real px, real py)
  property real pressX: 0
  property real pressY: 0
  property double pressMs: 0

  property real velocityLon: 0
  property real velocityLat: 0
  property real lastX: 0
  property real lastY: 0
  property double lastMs: 0

  // Where the pointer is, for the HUD (E7 corte 2). Kept on the camera item so
  // the reading never has to reach into the panel's internals.
  property real hoverX: 0
  property real hoverY: 0
  property bool hovering: false
  signal pointerMoved()
  // Emitted whenever the camera changes, so the panel can refresh what it derives
  // from it (stations, readings) after the gesture settles, not during it.
  signal cameraMoved()
  property bool dragging: false

  MouseArea {
    id: drag
    anchors.fill: parent
    acceptedButtons: Qt.LeftButton
    preventStealing: true
    hoverEnabled: true
    onEntered: root.hovering = true
    onExited: root.hovering = false
    onPressed: function(mouse) {
      root.dragging = true
      inertia.stop()
      root.lastX = mouse.x
      root.lastY = mouse.y
      root.lastMs = Date.now()
      root.velocityLon = 0
      root.velocityLat = 0
      root.pressX = mouse.x
      root.pressY = mouse.y
      root.pressMs = Date.now()
    }

    onPositionChanged: function(mouse) {
      // Track the pointer whether or not a button is held: the HUD reads here.
      root.hoverX = mouse.x
      root.hoverY = mouse.y
      root.pointerMoved()
      // …but turn the globe ONLY while the button is down. Without this guard a
      // pointer merely passing over the card dragged the camera, which is how the
      // first version of the HUD came to read its own drift.
      if (!drag.pressed) {
        root.lastX = mouse.x
        root.lastY = mouse.y
        root.lastMs = Date.now()
        return
      }
      var dx = mouse.x - root.lastX
      var dy = mouse.y - root.lastY
      var now = Date.now()
      var dt = Math.max(1, now - root.lastMs)
      root.turnBy(dx, dy)
      // degrees per millisecond, for the throw
      root.velocityLon = -dx / dt
      root.velocityLat = dy / dt
      root.lastX = mouse.x
      root.lastY = mouse.y
      root.lastMs = now
    }

    onReleased: function(mouse) {
      root.dragging = false
      root.cameraMoved()
      var moved = Math.sqrt(Math.pow(mouse.x - root.pressX, 2) + Math.pow(mouse.y - root.pressY, 2))
      if (moved < 5 && Date.now() - root.pressMs < 600) root.clicked(mouse.x, mouse.y)
      if (Math.abs(root.velocityLon) > 0.0005 || Math.abs(root.velocityLat) > 0.0005)
        inertia.restart()
    }

    // A wheel notch zooms by a fixed ratio, not a fixed distance: the same
    // gesture then feels the same at every scale.
    onWheel: function(wheel) {
      root.zoomBy(wheel.angleDelta.y > 0 ? 0.85 : 1 / 0.85)
    }
  }

  // Inertia: the throw decays geometrically, and stops on its own.
  Timer {
    id: inertia
    interval: 16
    repeat: true
    onTriggered: {
      var decay = 0.92
      root.turnBy(root.velocityLon * 16, root.velocityLat * 16)
      root.velocityLon *= decay
      root.velocityLat *= decay
      if (Math.abs(root.velocityLon) < 0.0002 && Math.abs(root.velocityLat) < 0.0002) {
        root.velocityLon = 0
        root.velocityLat = 0
        stop()
      }
    }
  }
}
