import QtQuick
import qs.Commons
import qs.Ui

// The bar pill: a globe glyph and, when there is an answer, a count — of radio
// stations near your location if one is set, of the whole catalogue if not.
// Left or right click asks for a refresh until the globe panel exists (E6);
// the text changes only when a new answer arrives, never on a timer of its own.
BarWidget {
  id: root
  moduleName: "io.github.marcoarcosta-maker.globefy"

  // The service is created by the shell when the plugin is enabled, and can be
  // recreated on hot reload, so look it up until it is there.
  property var service: null
  function lookupService() {
    var shell = root.bar && root.bar.shell ? root.bar.shell : null
    var s = shell && typeof shell.serviceFor === "function" ? shell.serviceFor(root.moduleName) : null
    if (s !== service) service = s
  }
  Timer {
    interval: 400
    repeat: true
    running: !root.service
    triggeredOnStart: true
    onTriggered: root.lookupService()
  }
  onBarChanged: { lookupService(); injectPanel() }
  onServiceChanged: { pushSettings(); injectPanel() }
  onSettingsChanged: { pushSettings(); injectPanel() }

  function pushSettings() {
    if (service) service.settings = root.settings || ({})
  }

  // ---- popout -----------------------------------------------------------
  // The bar looks for opened/open/close/toggle on the widget root to route
  // shell.summon/toggle and popout switching, exactly as it does for the clock
  // and the weather pill.
  readonly property bool opened: panelLoader.item ? panelLoader.item.opened === true : false
  function open() { if (panelLoader.item) panelLoader.item.openFromHotkey() }
  function close() { if (panelLoader.item) panelLoader.item.close() }
  function toggle() { if (panelLoader.item) panelLoader.item.toggle() }
  readonly property bool popoutSwitchClosing: panelLoader.item ? panelLoader.item.popoutSwitchClosing === true : false
  function closeForPopoutSwitch() { if (panelLoader.item) panelLoader.item.closeForPopoutSwitch() }

  function injectPanel() {
    var target = panelLoader.item
    if (!target) return
    if ("bar" in target) target.bar = root.bar
    if ("settings" in target) target.settings = root.settings
    if ("anchorItem" in target) target.anchorItem = button
    if ("hostWidget" in target) target.hostWidget = root
    if ("service" in target) target.service = root.service
  }

  Loader {
    id: panelLoader
    active: true
    source: Qt.resolvedUrl("Panel.qml")
    visible: false
    onLoaded: {
      root.injectPanel()
      Qt.callLater(root.injectPanel)
    }
  }

  readonly property int count: service ? service.shownCount : -1
  readonly property bool hasHome: service ? service.hasHome === true : false
  readonly property bool loading: service ? service.status === "loading" : false
  readonly property bool failed: service ? service.status === "error" : false

  // Same glyph the World Clock (Elsewhen) pill uses — U+F01E7, the filled
  // "earth" of the Nerd Font — written as a surrogate pair so a re-encoding of
  // this file cannot break it.
  readonly property string icon: "\udb80\udde7"
  readonly property string label: {
    if (failed) return icon + " !"
    if (loading && count < 0) return icon + " …"
    if (count < 0) return icon
    return icon + " " + count
  }

  function compass(deg) {
    var points = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return points[Math.round((((Number(deg) % 360) + 360) % 360) / 45) % 8]
  }

  readonly property string tooltip: {
    if (!service) return "Globefy"
    if (failed) return "Globefy · " + service.errorText
    if (loading && count < 0) return "Globefy · reading the catalogue…"
    if (count < 0) return "Globefy · no answer yet"
    var lines = []
    if (hasHome) {
      lines.push((count === 1 ? "1 station" : count + " stations")
        + " within " + Math.round(service.radiusKm) + " km of your location")
      for (var i = 0; i < Math.min(3, service.nearList.length); i++) {
        var s = service.nearList[i]
        lines.push("  " + s.name + " · " + s.km + " km " + compass(s.brg))
      }
    } else {
      lines.push(count + " stations in the catalogue")
      lines.push("set \"home\" to \"lat,lon\" to count the ones near you")
    }
    if (service.updatedMs > 0)
      lines.push("as of " + Qt.formatTime(new Date(service.updatedMs), "hh:mm")
        + (service.fromCache ? " · cached" : ""))
    return lines.join("\n")
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.label
    labelVisible: !root.vertical
    hasVisualContent: true
    pressFeedbackButtons: Qt.LeftButton | Qt.RightButton
    tooltipText: root.tooltip
    onPressed: function(b) {
      // Left click opens the globe; right click asks for a fresh count.
      if (b === Qt.RightButton) { if (root.service) root.service.refresh(); return }
      root.toggle()
    }
  }
}
