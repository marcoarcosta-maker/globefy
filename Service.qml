import QtQuick
import Quickshell
import Quickshell.Io

// Globefy's single background service: the data engine the pill and, later, the
// globe read from. The shell creates it from the manifest's "service" entry
// point, so every monitor's pill shares one instance and the catalogue is
// fetched once.
//
// The chain is deliberately linear and one request wide:
//
//   probe (is the cache younger than 6 h?)  ->  curl  ->  mv  ->  helper  ->  summary
//
// Rules it keeps (docs/ARCHITECTURE.md, "Engine"):
//   - the GUI thread never parses a large JSON: curl writes the catalogue to
//     disk, the Python helper turns it into textures plus a small summary, and
//     only that summary is parsed here;
//   - the pill's count comes from the helper (--near), never from walking
//     10,240 rows in QML;
//   - failure backs off 15 min, doubling to 2 h, and never gives up.
Item {
  id: root

  // Host injection, as the shell does for every plugin entry point.
  property var shell: null
  property var manifest: null

  readonly property string pluginId: "io.github.marcoarcosta-maker.globefy"
  readonly property string version: manifest && manifest.version ? manifest.version : "dev"
  readonly property string userAgent: "Globefy/" + version + " (+https://github.com/marcoarcosta-maker/globefy)"
  readonly property string catalogUrl: "https://de1.api.radio-browser.info/json/stations/search"
    + "?hidebroken=true&has_geo_info=true&limit=20000&order=clickcount&reverse=true"

  function localPath(url) {
    return decodeURIComponent(url.toString().replace(/^file:\/\//, ""))
  }
  readonly property string feedPath: localPath(Qt.resolvedUrl("feeds/globefy-feed-radio"))

  // Transient files on tmpfs, the catalogue cache on disk. Neither in /tmp: a
  // shared directory lets another user plant symlinks before the helper checks it.
  readonly property string runtimeDir: {
    var base = String(Quickshell.env("XDG_RUNTIME_DIR") || "")
    return base ? base + "/globefy" : ""
  }
  readonly property string cacheDir: {
    var base = String(Quickshell.env("XDG_CACHE_HOME") || "")
    if (!base) base = String(Quickshell.env("HOME") || "") + "/.cache"
    return base + "/globefy/radio"
  }
  readonly property string catalogPath: cacheDir + "/catalog.json"

  // Inline shell.json entry of the bar widget, pushed in by BarWidget.qml.
  property var settings: ({})
  function setting(name, fallback) {
    var v = settings ? settings[name] : undefined
    return v === undefined || v === null || v === "" ? fallback : v
  }

  // "lat,lon" as a person types it. Anything else means "no home yet", and the
  // pill then shows the catalogue total instead of a circle around nowhere.
  readonly property string home: String(setting("home", "")).trim().slice(0, 64)
  readonly property bool hasHome: {
    if (!/^-?\d{1,2}(\.\d+)?,-?\d{1,3}(\.\d+)?$/.test(home)) return false
    var p = home.split(",")
    return Math.abs(Number(p[0])) <= 90 && Math.abs(Number(p[1])) <= 180
  }
  readonly property var homePoint: hasHome ? ({ lat: Number(home.split(",")[0]), lon: Number(home.split(",")[1]) }) : null
  readonly property real radiusKm: {
    var v = Number(setting("radiusKm", 100))
    return isFinite(v) ? Math.max(5, Math.min(2000, v)) : 100
  }

  // ---- state the pill reads --------------------------------------------
  property string status: "idle"       // idle | loading | ok | error
  property string errorText: ""
  property int totalCount: -1
  property int nearCount: -1
  property var nearList: []
  property double updatedMs: 0
  property int rev: 0
  property bool fromCache: false

  readonly property bool busy: probeProcess.running || fetchProcess.running
    || moveProcess.running || feedProcess.running
  readonly property int shownCount: hasHome ? nearCount : totalCount

  // ---- scheduling -------------------------------------------------------
  property int backoffMs: 0
  readonly property int baseIntervalMs: 6 * 60 * 60 * 1000

  Timer {
    id: schedule
    repeat: false
    onTriggered: root.refresh()
  }

  function arm(delayMs) {
    schedule.interval = Math.max(60000, Math.round(delayMs))
    schedule.restart()
  }

  function armNext() {
    if (backoffMs > 0) { arm(backoffMs); return }
    arm(baseIntervalMs * (0.9 + Math.random() * 0.2))
  }

  function refresh() {
    if (!runtimeDir) { status = "error"; errorText = "no XDG_RUNTIME_DIR"; return }
    if (busy) return
    status = "loading"
    errorText = ""
    probeProcess.running = true
  }

  // ---- probe: is the cached catalogue younger than six hours? -----------
  Process {
    id: probeProcess
    command: ["find", root.catalogPath, "-maxdepth", "0", "-mmin", "-360"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var fresh = String(text || "").trim().length > 0
        root.fromCache = fresh
        if (fresh) root.runFeed()
        else mkdirProcess.running = true
      }
    }
    onExited: function(code) {
      // find exits non-zero when the file is absent; the streaming handler above
      // has already decided what to do, so nothing is needed here.
    }
  }

  Process {
    id: mkdirProcess
    command: ["mkdir", "-p", root.cacheDir, root.runtimeDir]
    onExited: function(code) {
      if (code !== 0) { root.fail("cannot create the cache directory"); return }
      fetchProcess.running = true
    }
  }

  Process {
    id: fetchProcess
    command: ["curl", "-sS", "--max-time", "180", "--max-filesize", "60000000",
              "-A", root.userAgent, "-o", root.catalogPath + ".tmp", root.catalogUrl]
    stderr: StdioCollector { waitForEnd: true }
    onExited: function(code) {
      if (code !== 0) { root.fail("catalogue unreachable"); return }
      moveProcess.running = true
    }
  }

  Process {
    id: moveProcess
    command: ["mv", root.catalogPath + ".tmp", root.catalogPath]
    onExited: function(code) {
      if (code !== 0) { root.fail("cannot store the catalogue"); return }
      root.runFeed()
    }
  }

  function runFeed() {
    var args = [feedPath, "--in=" + catalogPath, "--out-dir=" + runtimeDir,
                "--rev=" + rev, "--source=radio-browser", "--keep-input"]
    if (root.homePoint) args.push("--near=" + root.homePoint.lat + "," + root.homePoint.lon + "," + root.radiusKm)
    feedProcess.command = args
    feedProcess.running = true
  }

  Process {
    id: feedProcess
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          var s = JSON.parse(String(text || ""))
          if (s && s.ok === true) root.accept(s)
          else root.fail(s && s.error ? String(s.error).slice(0, 160) : "helper failed")
        } catch (e) {
          root.fail("helper returned no usable summary")
        }
      }
    }
    onExited: function(code) {
      if (code !== 0 && root.status !== "ok") root.fail("helper exited " + code)
    }
  }

  function accept(summary) {
    rev = rev + 1
    totalCount = Number(summary.n) || 0
    if (summary.near) {
      nearCount = Number(summary.near.count) || 0
      nearList = summary.near.nearest || []
    } else {
      nearCount = -1
      nearList = []
    }
    updatedMs = Date.now()
    status = "ok"
    errorText = ""
    backoffMs = 0
    armNext()
  }

  function fail(reason) {
    status = "error"
    errorText = reason
    backoffMs = backoffMs === 0 ? 15 * 60 * 1000 : Math.min(120 * 60 * 1000, backoffMs * 2)
    arm(backoffMs)
  }

  Component.onCompleted: Qt.callLater(root.refresh)

  // A change of home or radius means the answer is stale by definition; refresh
  // once the user stops typing, not on every keystroke of a settings dialog.
  onSettingsChanged: debounce.restart()
  Timer {
    id: debounce
    interval: 1500
    repeat: false
    onTriggered: if (root.status !== "loading") root.refresh()
  }
}
