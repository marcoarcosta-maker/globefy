pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Ui
import "Geo.js" as Geo
import "i18n.js" as I18n

// The popout. The `Panel` base is only the open/close state and the IPC
// surface; the window itself is a `KeyboardPanel`, which is the layer-shell
// popup anchored under the bar widget. Without it the panel "opens" in the
// state and draws nothing at all — that was the bug this file had.
Panel {
  id: root
  moduleName: "io.github.marcoarcosta-maker.globefy"
  ipcTarget: "io.github.marcoarcosta-maker.globefy"
  manageIpc: false

  property var anchorItem: null
  property var hostWidget: null
  // The data engine, injected by the bar widget: the density texture lives in
  // its runtime dir and changes with every revision.
  property var service: null
  readonly property var barIdentity: hostWidget || root

  readonly property int cardSize: Style.space(860)

  KeyboardPanel {
    id: panel
    anchorItem: root.anchorItem
    owner: root.barIdentity
    bar: root.bar
    open: root.opened
    centerOnBar: false
    contentWidth: root.cardSize
    contentHeight: root.cardSize

    Rectangle {
      anchors.fill: parent
      color: Color.background
      // Nothing of the card may paint outside it. The panel's layer-shell window
      // covers the screen and only the card is drawn, so an unclipped child —
      // a place name, at a zoom where the projected disc outgrows the card —
      // appears over the desktop instead of vanishing.
      clip: true

      GlobeView {
        id: view
        anchors.fill: parent
        // rev in the query string: a new revision is a new URL, which is how the
        // Image is told to read the file again.
        radioColor: root.radioColor
        densityPath: root.service && root.service.runtimeDir
          ? "file://" + root.service.runtimeDir + "/radio-density.png?rev=" + root.service.rev
          : ""
        onClicked: function(px, py) { root.selectAt(px, py) }
      }

      // E8 corte 2: individual stations, at region zoom, as marks on the sphere.
      // They are hidden while the globe is being dragged and recomputed on
      // settle: their positions come from Geo.project() once per gesture, never
      // once per frame.
      Item {
        anchors.fill: parent
        visible: !view.dragging
        Repeater {
          model: root.stationDots
          delegate: Rectangle {
            required property var modelData
            width: Style.space(4)
            height: width
            radius: width / 2
            x: modelData.x - width / 2
            y: modelData.y - height / 2
            color: root.radioColor
            opacity: modelData.est ? 0.45 : 0.9   // estimated coordinates read quieter
            antialiasing: true
            MouseArea {
              // A mark is small; the touch target is not. Clicking one opens its
              // card, which is where the play button lives.
              anchors.centerIn: parent
              width: Style.space(16)
              height: Style.space(16)
              onClicked: root.selectStationByIdx(modelData.idx)
            }
          }
        }
      }


      // ---- place names -----------------------------------------------------
      // Silent while the globe turns: names are placed once per gesture, never
      // per frame, and a name adrift over the wrong country is worse than none.
      Item {
        anchors.fill: parent
        visible: !view.dragging && !root.helpOpen
        Repeater {
          model: root.placedLabels
          delegate: Item {
            required property var modelData
            width: 0
            height: 0

            // The city's disc: white, fixed in screen units, sized by population,
            // with a dark rim so it survives over sand or ice.
            Rectangle {
              visible: modelData.kind === "city"
              x: modelData.x - modelData.dotR
              y: modelData.y - modelData.dotR
              width: modelData.dotR * 2
              height: width
              radius: width / 2
              color: "#ffffff"
              antialiasing: true
              border.width: 1
              border.color: Qt.rgba(0, 0, 0, 0.55)
            }

            Text {
              // The disc sits on the coordinate; the name starts beside it.
              x: modelData.kind === "city" ? modelData.textX : (modelData.x - width / 2)
              y: modelData.y - height / 2
              // Cities keep the gazetteer's own spelling — "São Caetano do Sul",
              // not "são caetano do sul". The data is already cased; the panel was
              // the only place that undid it.
              text: modelData.kind === "city" ? modelData.name : modelData.name.toUpperCase()
              color: Color.foreground
              opacity: modelData.kind === "country" ? 0.92 : (modelData.kind === "state" ? 0.70 : 0.90)
              font.family: Style.font.family
              font.pixelSize: modelData.size
              font.bold: modelData.kind === "country"
              font.letterSpacing: modelData.kind === "country" ? 1.4 : (modelData.kind === "state" ? 0.9 : 0)
              // An outline, because a name over ice or desert would otherwise vanish.
              style: Text.Outline
              styleColor: Qt.rgba(0, 0, 0, 0.55)
              textFormat: Text.PlainText
            }
          }
        }
      }

      // ---- the title bar ---------------------------------------------------
      // The search box used to float over the globe with no home; it now lives in
      // a bar that says what this thing is, with the icon the pill carries and a
      // way to ask for the keys.
      Rectangle {
        id: titleBar
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: Style.space(36)
        color: Qt.rgba(0, 0, 0, 0.34)

        Rectangle {
          anchors.bottom: parent.bottom
          anchors.left: parent.left
          anchors.right: parent.right
          height: 1
          color: Qt.rgba(1, 1, 1, 0.09)
        }

        Row {
          anchors.left: parent.left
          anchors.leftMargin: Style.space(14)
          anchors.verticalCenter: parent.verticalCenter
          spacing: Style.space(8)

          Text {
            // The same glyph as the pill: U+F01E7, the filled Earth of the bar.
            text: "\udb80\udde7"
            font.family: Style.font.family
            font.pixelSize: Style.space(14)
            color: Color.foreground
            opacity: 0.92
          }
          Text {
            text: "Globefy"
            font.family: Style.font.family
            font.pixelSize: Style.space(12)
            font.bold: true
            font.letterSpacing: 0.4
            color: Color.foreground
            opacity: 0.94
          }
        }

        Button {
          anchors.right: parent.right
          anchors.rightMargin: Style.space(9)
          anchors.verticalCenter: parent.verticalCenter
          iconText: "\uf059"          // question-circle
          tooltipText: root.t("help.tooltip")
          implicitWidth: Style.space(28)
          implicitHeight: Style.space(26)
          onClicked: root.toggleHelp()
        }
      }

      // ---- help --------------------------------------------------------------
      Item {
        id: helpLayer
        anchors.fill: parent
        visible: root.helpOpen
        z: 60
        focus: root.helpOpen
        Keys.onEscapePressed: root.toggleHelp()

        // A scrim, so the map behind stops competing with the text.
        Rectangle {
          anchors.fill: parent
          color: Qt.rgba(0, 0, 0, 0.42)
        }

        // Clicking anywhere outside the card closes it, the way a popover should.
        MouseArea {
          anchors.fill: parent
          onClicked: root.toggleHelp()
        }

        Rectangle {
          anchors.centerIn: parent
          width: Style.space(340)
          height: helpColumn.implicitHeight + Style.space(26)
          color: Qt.rgba(0, 0, 0, 0.97)
          radius: Style.space(10)
          border.width: 1
          border.color: Qt.rgba(1, 1, 1, 0.16)

          Column {
            id: helpColumn
            anchors.centerIn: parent
            width: parent.width - Style.space(30)
            spacing: Style.space(7)

            Text {
              text: root.t("help.title")
              font.family: Style.font.family
              font.pixelSize: Style.space(11)
              font.bold: true
              font.letterSpacing: 1.2
              color: Color.foreground
              opacity: 0.55
            }

            Repeater {
              model: root.shortcuts
              delegate: Row {
                required property var modelData
                width: helpColumn.width
                spacing: Style.space(10)

                Text {
                  width: Style.space(74)
                  text: modelData.k
                  font.family: Style.font.family
                  font.pixelSize: Style.space(10)
                  font.bold: true
                  color: Color.foreground
                  opacity: 0.95
                  elide: Text.ElideRight
                }
                Text {
                  width: helpColumn.width - Style.space(84)
                  text: modelData.a
                  font.family: Style.font.family
                  font.pixelSize: Style.space(10)
                  color: Color.foreground
                  opacity: 0.72
                  wrapMode: Text.WordWrap
                }
              }
            }
          }
        }
      }

      // ---- E8 corte 3: search, results and the station card ----------------
      Item {
        id: radio
        anchors.right: parent.right
        anchors.rightMargin: Style.space(52)
        anchors.top: parent.top
        anchors.topMargin: Style.space(6)
        width: Style.space(300)

        Rectangle {
          id: searchBox
          width: parent.width
          height: Style.space(26)
          color: Qt.rgba(0, 0, 0, 0.45)
          radius: Style.space(6)
          border.width: 1
          // The card's own border, brighter while typing — the station violet here
          // read as magenta against the theme.
          border.color: Qt.rgba(1, 1, 1, input.activeFocus ? 0.30 : 0.10)

          TextInput {
            id: input
            anchors.fill: parent
            anchors.leftMargin: Style.space(8)
            anchors.rightMargin: Style.space(8)
            verticalAlignment: TextInput.AlignVCenter
            color: Color.foreground
            font.family: Style.font.family
            font.pixelSize: Style.space(11)
            selectByMouse: true
            clip: true
            onTextChanged: { searchDebounce.restart(); root.choice = -1 }
            // Arrow keys walk the dropdown, Enter takes the highlighted row, Esc
            // clears. Without this the list could only be used with the mouse.
            onAccepted: {
              if (root.choice >= 0 && root.searchRows[root.choice]) root.selectStation(root.searchRows[root.choice])
              else if (root.playOrder.length > 0) root.selectStation(root.playOrder[0])
            }
            Keys.onPressed: function(event) {
              // "?" is the shortcut, but the field is where typing happens: only
              // take it when nothing is being typed.
              if (event.text === "?" && input.text === "") {
                root.toggleHelp()
                event.accepted = true
              }
            }
            Keys.onDownPressed: root.moveChoice(1)
            Keys.onUpPressed: root.moveChoice(-1)
            Keys.onEscapePressed: { text = ""; root.searchRows = []; root.choice = -1 }

            Text {
              anchors.fill: parent
              verticalAlignment: Text.AlignVCenter
              visible: input.text === ""
              text: root.t("search.placeholder")
              color: Color.foreground
              opacity: 0.38
              font: input.font
            }
          }
        }

        // The dropdown sits on the same dark veil as the HUD; before, the rows
        // were bare translucent rectangles and the light read as a white slab.
        Rectangle {
          id: resultsBackdrop
          anchors.fill: results
          visible: results.visible
          z: -1
          color: Qt.rgba(0, 0, 0, 0.55)
          radius: Style.space(8)
          border.width: 1
          border.color: Qt.rgba(1, 1, 1, 0.10)
        }

        // Up to eight matches: enough to pick from, short enough to read.
        Column {
          id: results
          anchors.top: searchBox.bottom
          anchors.topMargin: Style.space(6)
          width: parent.width
          visible: root.selectedStation === null && root.searchRows.length > 0
          Repeater {
            model: root.searchRows
            delegate: Rectangle {
              required property var modelData
              // With `pragma ComponentBehavior: Bound` the delegate must declare
              // this; without it `index` throws, the colour binding dies and the
              // Rectangle falls back to its default white.
              required property int index
              width: results.width
              height: Style.space(22)
              color: (modelData.header === undefined && (index === root.choice || rowMouse.containsMouse))
                     ? Qt.rgba(1, 1, 1, 0.14) : "transparent"
              radius: Style.space(4)
              Text {
                anchors.fill: parent
                anchors.leftMargin: Style.space(6)
                anchors.rightMargin: Style.space(6)
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
                text: modelData.header !== undefined
                  ? modelData.header
                  : (modelData.name + "  ·  " + (modelData.cc || modelData.country)
                     + (modelData.km !== undefined ? "  ·  " + modelData.km + " km"
                                                   : (modelData.kbps ? "  ·  " + modelData.kbps + "k" : "")))
                color: Color.foreground
                opacity: modelData.header !== undefined ? 0.55 : 0.9
                font.bold: modelData.header !== undefined
                font.family: Style.font.family
                font.pixelSize: Style.space(10)
                textFormat: Text.PlainText
              }
              MouseArea {
                id: rowMouse
                anchors.fill: parent
                hoverEnabled: true
                onClicked: if (modelData.header === undefined) root.selectStation(modelData)
              }
            }
          }
        }
      }

      // The station card: the only place where pressing something starts audio.
      Rectangle {
        id: stationCard
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: Style.space(14)
        anchors.bottomMargin: Style.space(34)
        width: Style.space(300)
        height: visible ? Style.space(150) : 0
        visible: root.selectedStation !== null
        color: Qt.rgba(0, 0, 0, 0.55)
        radius: Style.space(8)
        border.width: 1
        border.color: Qt.rgba(1, 1, 1, 0.10)

        Column {
          anchors.fill: parent
          anchors.margins: Style.space(12)
          spacing: Style.space(6)

          Text {
            width: parent.width
            text: root.selectedStation ? root.selectedStation.name : ""
            color: Color.foreground
            font.family: Style.font.family
            font.pixelSize: Style.space(12)
            font.bold: true
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            textFormat: Text.PlainText
          }
          Text {
            width: parent.width
            text: {
              var s = root.selectedStation
              if (!s) return ""
              var where = [s.country, s.cc].filter(function (x) { return x }).join(" · ")
              var rate = s.kbps ? s.kbps + " kbps" : root.t("card.nobitrate")
              return where + "  ·  " + rate + (s.codec ? "  ·  " + s.codec : "")
            }
            color: Color.foreground
            opacity: 0.75
            font.family: Style.font.family
            font.pixelSize: Style.space(10)
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
          }
          Text {
            width: parent.width
            visible: root.selectedStation !== null && root.selectedStation.est
            text: root.t("card.estimated")
            color: Color.foreground
            opacity: 0.55
            font.family: Style.font.family
            font.pixelSize: Style.space(9)
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
          }

          Row {
            spacing: Style.space(2)
            // Radio Atlas's transport row: prev, play/pause, next, stop, mute,
            // qs.Ui Buttons with Font Awesome glyphs at a fixed size.
            Button {
              iconText: "\uf048"
              tooltipText: root.t("btn.prev")
              enabled: root.playOrder.length > 0
              implicitWidth: Style.space(34); implicitHeight: Style.space(26)
              onClicked: root.stepStation(-1)
            }
            Button {
              iconText: (root.audioPlaying && !root.audioPaused) ? "\uf04c" : "\uf04b"
              tooltipText: root.t((root.audioPlaying && !root.audioPaused) ? "btn.pause" : "btn.play")
              implicitWidth: Style.space(34); implicitHeight: Style.space(26)
              onClicked: root.togglePause()
            }
            Button {
              iconText: "\uf051"
              tooltipText: root.t("btn.next")
              enabled: root.playOrder.length > 0
              implicitWidth: Style.space(34); implicitHeight: Style.space(26)
              onClicked: root.stepStation(1)
            }
            Button {
              iconText: "\uf04d"
              tooltipText: "Stop"
              implicitWidth: Style.space(34); implicitHeight: Style.space(26)
              onClicked: root.stopAudio()
            }
            Button {
              iconText: root.muted ? "\uf026" : "\uf028"
              tooltipText: root.t(root.muted ? "btn.unmute" : "btn.mute")
              implicitWidth: Style.space(34); implicitHeight: Style.space(26)
              onClicked: root.toggleMute()
            }
            Button {
              iconText: "\uf00d"
              tooltipText: root.t("btn.close")
              implicitWidth: Style.space(30); implicitHeight: Style.space(26)
              onClicked: root.selectedStation = null
            }
          }

          Text {
            width: parent.width
            visible: root.audioStatus !== ""
            text: root.audioStatus
            color: Color.foreground
            opacity: 0.6
            font.family: Style.font.family
            font.pixelSize: Style.space(9)
            elide: Text.ElideRight
            textFormat: Text.PlainText
          }
        }
      }

      // The reading (E7 corte 2, S3): fixed in the card's corner, never
      // following the pointer. Every number here names its resolution and its
      // vertical reference, exactly as `globefy query` does.
      // A dark wash behind the reading: the limb runs bright along the bottom
      // edge and text straight on it is unreadable.
      Rectangle {
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.leftMargin: Style.space(14)
        anchors.bottomMargin: Style.space(34)
        // Hug the text. The box is derived from the text, never the reverse:
        // giving the Text a fixed width made it WIDER than its own content, and
        // centring then pushed the glyphs outside the box by half the difference.
        width: hud.width + Style.space(20)
        height: hud.height + Style.space(14)
        visible: hud.text !== ""
        color: Qt.rgba(0, 0, 0, 0.45)
        radius: Style.space(6)

        Text {
          id: hud
          anchors.horizontalCenter: parent.horizontalCenter
          anchors.verticalCenter: parent.verticalCenter
          // Natural width until the card runs out, then wrap: a note can be long
          // ("tile unavailable: …") and must never overflow the card.
          width: Math.min(implicitWidth, root.cardSize - Style.space(48))
          text: root.hudText
          visible: text !== ""
          color: Color.foreground
          opacity: 0.92
          font.family: Style.font.family
          font.pixelSize: Style.space(11)
          textFormat: Text.PlainText
          wrapMode: Text.WrapAtWordBoundaryOrAnywhere
          lineHeight: 1.15
        }
      }

      // Until E8 there is nothing to click on the globe, so the panel says what
      // it is and how to leave. This line goes when the layer UI arrives.
      Text {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Style.space(10)
        // The bar already says Globefy; repeating it here was noise.
        text: root.t("footer", Math.round(view.visibleKm))
        color: Color.foreground
        opacity: 0.55
        font.family: Style.font.family
        font.pixelSize: Style.space(11)
        textFormat: Text.PlainText
      }
    }
  }


  // ---- the reading under the pointer (E7 corte 2) -------------------------
  // The panel does not read the 2 MB grid: QML cannot read a binary off the local
  // filesystem, and base64 on the GUI thread would be worse. A long-lived helper
  // keeps the grid in memory and answers one line per pointed cell, which also
  // keeps Geo.js the single implementation of the maths (bin/globefy-serve).
  readonly property string servePath: Qt.resolvedUrl("bin/globefy-serve").toString().replace(/^file:\/\//, "")
  property var reading: null
  property string requestedKey: ""

  // E8 corte 2: the stations in view, already projected to this item's pixels.
  property var stationDots: []
  // Place names, chosen by zoom in the helper and placed here: the helper knows
  // the atlas, only the panel knows where a name would land on screen.
  property var labelItems: []
  property var placedLabels: []

  // E8 corte 3: search, the chosen station, and what the player last said.
  property var searchResults: []
  // One list for the dropdown: a header row, the stations nearest the matched
  // place ("near Curitiba"), then the name/country matches. The user asked for a
  // city and expects the closest stations, not a station called "Curitiba".
  property var searchRows: []
  property var selectedStation: null
  onSelectedStationChanged: if (selectedStation) refreshStatus()
  property string audioStatus: ""
  // What the player is doing, as far as the card can know: the CLI answers with
  // a line, and the buttons mirror it. playOrder is the list prev/next walk.
  property bool audioPlaying: false
  property bool audioPaused: false
  property bool muted: false
  property bool helpOpen: false
  // The keys, in one place. The footer already says the two obvious gestures; this
  // is what the ? answer is for.
  readonly property var shortcuts: [
    { k: root.t("key.type"), a: root.t("help.type") },
    { k: root.t("key.updown"), a: root.t("help.updown") },
    { k: root.t("key.enter"), a: root.t("help.enter") },
    { k: root.t("key.click"), a: root.t("help.click") },
    { k: root.t("key.drag"), a: root.t("help.drag") },
    { k: root.t("key.help"), a: root.t("help.help") }
  ]

  function toggleHelp() {
    helpOpen = !helpOpen
    if (!helpOpen && input) input.forceActiveFocus()
  }
  property var playOrder: []
  property int choice: -1
  readonly property string cliPath: servePath.replace(/globefy-serve$/, "globefy")

  // Two languages, chosen by the owner's setting or, failing that, by the session
  // locale. The catalogue is i18n.js; nothing here writes a sentence twice.
  readonly property string lang: {
    var v = root.service && root.service.setting ? String(root.service.setting("language", "auto")) : "auto"
    if (v === "en" || v === "pt") return v
    return String(Qt.locale().name).toLowerCase().indexOf("pt") === 0 ? "pt" : "en"
  }
  function t(key, a, b, c) { return I18n.tr(root.lang, key, a, b, c) }
  // The station layer takes the theme's red, so switching theme moves it too.
  // `bright_red` is the red one can see; the ANSI `red` of several dark themes is
  // a grey and would vanish on the globe. Falls back to the shell's urgent hue.
  property string themeRed: ""
  readonly property color radioColor: root.themeRed !== "" ? root.themeRed : Color.urgent

  function parseThemeRed(txt) {
    var m = /^\s*bright_red\s*=\s*"([^"]+)"/m.exec(txt || "")
    if (!m) m = /^\s*red\s*=\s*"([^"]+)"/m.exec(txt || "")
    return m ? m[1] : ""
  }
  // Marks give way to the density layer at the screen width where they were
  // tuned: 4 000 in the old linear scale is 2 564 under the camera's law.
  readonly property real stationsMaxKm: 2563.8

  readonly property var pick: {
    if (!view.hovering || !panel.open) return null
    return Geo.pointerRay(view.width, view.height, view.hoverX, view.hoverY,
                          view.centerLat, view.centerLon, view.globe.radiusPx)
  }


  // One request per pointed degree and zoom bucket: a pointer moving inside the
  // same cell asks for nothing, and the camera moving re-asks for the same pixel.
  function requestReading() {
    if (!pick) { reading = null; requestedKey = ""; return }
    var key = Math.floor(pick.lat) + "/" + Math.floor(pick.lon) + "/" + Math.round(view.visibleKm / 100)
    if (key === requestedKey) return
    requestedKey = key
    reader.write(pick.lat.toFixed(5) + " " + pick.lon.toFixed(5) + " "
                 + Math.max(1, Math.round(view.visibleKm)) + "\n")
  }

  Timer {
    id: settle
    interval: 120
    onTriggered: root.requestReading()
  }

  // Fine geography (2026-11-30). The base map carries 0.088 deg per texel; at
  // the closest zoom that is 53 screen pixels and a town on the beach lands in
  // the gradient. Below GEO_ABOVE_KM the helper cuts a tile from the source
  // vectors for the ground being shown; above it the base map still answers.
  readonly property real geoAboveKm: 600
  // Wanted but not yet on hand: the request is repeated, because the first one
  // can arrive before the helper exists and a build answers "building" first.
  // Bounded, so a source that cannot be cut does not become a request every
  // second and a half for the life of the session.
  readonly property bool geoWanted: root.opened && view.visibleKm <= root.geoAboveKm
  property int geoAttempts: 0

  function requestGeoTile() {
    if (!root.opened || !reader.running) return
    if (view.visibleKm > root.geoAboveKm) {
      if (view.globe.geoTilePath !== "") view.globe.geoTilePath = ""
      geoAttempts = 0
      return
    }
    reader.write("geotile " + view.centerLat.toFixed(4) + " " + view.centerLon.toFixed(4) + "\n")
  }

  function applyGeoTile(r) {
    if (r.building === true) return          // the retry timer asks again
    if (r.ok !== true) return
    var g = view.globe
    g.geoLat0 = r.lat0
    g.geoLon0 = r.lon0
    g.geoSpan = r.span
    g.geoTilePath = r.path
  }

  Timer {
    id: stationSettle
    interval: 250
    onTriggered: {
      root.geoAttempts = 0                   // a new camera position, a new try
      root.requestStations()
      root.placeLabels()
      root.requestLabels()
      root.requestGeoTile()
    }
  }

  // Ask again while the tile is wanted and missing: six tries over nine
  // seconds, which covers a helper that has not started yet and a build that
  // says "building" first.
  Timer {
    interval: 1500
    running: root.geoWanted && view.globe.geoTilePath === "" && root.geoAttempts < 6
    repeat: true
    onTriggered: { root.geoAttempts++; root.requestGeoTile() }
  }

  Timer {
    id: searchDebounce
    interval: 220
    onTriggered: root.runSearch()
  }

  function runSearch() {
    if (!reader.running) return
    var q = String(input.text || "").replace(/\s+/g, " ").trim()
    if (q.length < 2) { searchResults = []; return }
    reader.write("search " + q + " 8\n")
  }

  function selectStation(s) {
    if (!s) return
    selectedStation = s
    // Choosing a station is an explicit order: it starts playing at once. The E9
    // rule forbids audio nobody asked for — an open panel, a hover — not this.
    // playOrder survives, so previous/next still walk the list just searched.
    searchResults = []
    searchRows = []
    playSelected()
  }

  // A click on the globe becomes a station: the ray gives the degree, the helper
  // gives the nearest station, and the tolerance is ten pixels' worth of ground so
  // the target grows when the view shrinks.
  function selectAt(px, py) {
    var ray = Geo.pointerRay(view.width, view.height, px, py,
                             view.centerLat, view.centerLon, view.globe.radiusPx)
    if (!ray) return
    if (!reader.running) return
    var kmPerPx = Geo.kmPerPixel(view.globe.radiusPx)
    var tol = Math.max(1, Math.round(10 * kmPerPx))
    reader.write("nearest " + ray.lat.toFixed(4) + " " + ray.lon.toFixed(4) + " " + tol + "\n")
  }

  // Greedy placement in screen space: the list arrives ordered by rank (country,
  // state, city) and by size, so the important name takes the space and the rest
  // yield. A name that would overlap an already placed one is dropped, not moved:
  // a label pointing at the wrong town is worse than no label.
  // A city's symbol: a white disc whose radius grows with the logarithm of the
  // population, in screen units — so it is comparable between cities and does not
  // swell when the globe is zoomed, exactly like the names around it.
  function cityDotRadius(pop) {
    var p = Math.max(20000, pop || 20000)
    var t = Math.log(p / 20000) / Math.log(500)          // 20 k -> 0, 10 M -> 1
    t = Math.max(0, Math.min(1, t))
    return Style.space(1.9 + 2.6 * t)                     // 1.9 .. 4.5 (radius)
  }

  function placeLabels() {
    var out = []
    if (!root.opened || labelItems.length === 0) { placedLabels = out; return }
    var boxes = []
    for (var i = 0; i < labelItems.length; i++) {
      var it = labelItems[i]
      var p = Geo.project(it.lat, it.lon, view.width, view.height,
                          view.centerLat, view.centerLon, view.globe.radiusPx)
      if (!p.visible) continue
      var size = it.kind === "country" ? 11 : (it.kind === "state" ? 9.5 : 8.5)
      // The estimate must include the letter spacing, or two names that look
      // apart on paper collide on screen and read as one word.
      var spacing = it.kind === "country" ? 1.4 : (it.kind === "state" ? 0.9 : 0)
      var textW = it.name.length * (size * 0.62 + spacing) + 10
      // A city is a disc with the name beside it, not a name over the place: the
      // dot marks the coordinate, the text must not cover it.
      var dotR = it.kind === "city" ? cityDotRadius(it.size) : 0
      var gap = it.kind === "city" ? Style.space(4) : 0
      var w = textW + 2 * dotR + gap
      var h = Math.max(size + 3, 2 * dotR)
      var x = it.kind === "city" ? p.x - dotR : p.x - w / 2
      var y = p.y - h / 2
      // Only a name that fits the card whole. Zoomed in, the sphere's projected
      // disc is many times the card, so points on the front side near the limb
      // project outside it: they are dropped here, never drawn and then clipped.
      if (!Geo.boxFits(view.width, view.height, x, y, w, h)) continue
      var clash = false
      for (var b = 0; b < boxes.length; b++) {
        var o = boxes[b]
        if (x < o.x + o.w && x + w > o.x && y < o.y + o.h && y + h > o.y) { clash = true; break }
      }
      if (clash) continue
      boxes.push({ x: x, y: y, w: w, h: h })
      out.push({ kind: it.kind, name: it.name, x: p.x, y: p.y, size: size,
                 dotR: dotR, textX: it.kind === "city" ? p.x + dotR + gap : p.x })
    }
    placedLabels = out
  }

  function selectStationByIdx(idx) {
    if (!reader.running) return
    reader.write("station " + idx + "\n")
  }

  // Audio only ever starts on a press, and it goes through the CLI so the player
  // daemon (mpv + MPRIS) stays the single owner of the stream.
  function playSelected() {
    if (!selectedStation) return
    audioStatus = root.t("audio.starting")
    audioPlaying = true
    audioPaused = false
    // The CLI wants "#57" for an index; a bare "57" is a TEXT query and plays
    // whatever station happens to have 57 in its name. It played one in Ghana.
    playProc.command = [root.cliPath, "play", "#" + selectedStation.idx]
    playProc.running = true
  }
  function stopAudio() {
    stopProc.running = true
    audioPlaying = false
    audioPaused = false
  }

  // One button for play and pause: it starts the chosen station when nothing is
  // playing, and toggles the player otherwise.
  // The player is the truth, not the button: `globefy status` answers with the
  // MPRIS state and the volume, and every action re-reads it. The flag was
  // guessed before, stayed false, and the pause button just restarted the stream.
  function refreshStatus() { statusProc.running = false; statusProc.running = true }

  function applyStatus(text) {
    const st = /'status':\s*<'([A-Za-z]+)'/.exec(text || "");
    if (!st) { audioPlaying = false; audioPaused = false; return; }   // "player  stopped"
    if (st) {
      const v = st[1].toLowerCase();
      audioPlaying = v === "playing" || v === "paused";
      audioPaused = v === "paused";
    }
    const vol = /'volume':\s*<?([0-9.]+)/.exec(text || "");
    if (vol) muted = Number(vol[1]) === 0;
  }

  function togglePause() {
    if (!audioPlaying) { if (selectedStation) playSelected(); return }
    pauseProc.command = [root.cliPath, audioPaused ? "resume" : "pause"]
    pauseProc.running = true
    audioStatus = root.t(audioPaused ? "audio.playing" : "audio.paused")
  }

  // Mute is the player's own volume, not the sink: the owner's sink stays where
  // he put it (100 %), and unmuting returns the stream to unity.
  function toggleMute() {
    muted = !muted
    volumeProc.command = [root.cliPath, "volume", muted ? "0" : "100"]
    volumeProc.running = true
    audioStatus = root.t(muted ? "audio.muted" : "audio.unmuted")
  }

  // Previous/next walk the list the card is showing, so the buttons mean what the
  // eye expects: the neighbour of what is on screen.
  function stepStation(delta) {
    if (playOrder.length === 0) return
    var at = 0
    for (var i = 0; i < playOrder.length; i++)
      if (selectedStation && playOrder[i].idx === selectedStation.idx) { at = i; break }
    var next = (at + delta + playOrder.length) % playOrder.length
    selectedStation = playOrder[next]
    playSelected()
  }

  // Arrow keys move through the dropdown; Enter takes the highlighted one.
  function moveChoice(delta) {
    if (searchRows.length === 0) return
    var i = choice
    for (var guard = 0; guard < searchRows.length + 1; guard++) {
      i = (i + delta + searchRows.length) % searchRows.length
      if (searchRows[i].header === undefined) { choice = i; return }
    }
  }

  Process {
    id: playProc
    running: false
    command: []
    onExited: function(code) {
      root.audioStatus = code === 0 ? root.t("audio.playing") : root.t("audio.refused", code)
      // The stream takes a moment to register; ask twice.
      root.refreshStatus(); statusAgain.restart()
    }
  }
  FileView {
    id: themeColors
    path: Color.home + "/.local/state/omarchy/current/theme/colors.toml"
    watchChanges: true
    printErrors: false
    onLoaded: root.themeRed = root.parseThemeRed(text())
    // text() is stale inside the change signal itself; reload then parse.
    onFileChanged: reload()
  }
  Process {
    id: statusProc
    running: false
    command: [root.cliPath, "status"]
    stdout: StdioCollector {
      // Parse on finish: a stream can deliver the line in pieces.
      waitForEnd: true
      onStreamFinished: root.applyStatus(text)
    }
  }
  Process {
    id: pauseProc
    running: false
    command: []
    onExited: function(code) {
      if (code !== 0) root.audioStatus = root.t("audio.refused", code)
      root.refreshStatus()
    }
  }
  Process {
    id: volumeProc
    running: false
    command: []
    onExited: function(code) {
      if (code !== 0) root.audioStatus = root.t("audio.refused", code)
      root.refreshStatus()
    }
  }
  Process {
    id: stopProc
    running: false
    command: [root.cliPath, "stop"]
    onExited: function(code) { root.audioStatus = root.t("audio.stopped"); root.audioPlaying = false; root.audioPaused = false }
  }
  Timer {
    id: statusAgain
    interval: 1500
    repeat: false
    onTriggered: root.refreshStatus()
  }
  Connections {
    target: view
    function onCameraMoved() { stationSettle.restart() }
  }
  onOpenedChanged: {
    if (opened) {
      Qt.callLater(function () { if (input) input.forceActiveFocus() })
      // Reopening the card re-runs the last query instead of showing an empty list
      // under a field that still holds text.
      if (input && String(input.text).trim().length >= 2) searchDebounce.restart()
    }
    if (!opened) {
      stationDots = []; reading = null; requestedKey = ""; searchResults = []
      selectedStation = null; labelItems = []; placedLabels = []
    } else {
      // One timer for both layers: the helper may still be starting, and this
      // retries until it answers.
      stationSettle.restart()
    }
  }

  // Markers only where marks can exist: a station behind the limb is not drawn.
  function requestLabels() {
    if (!root.opened) return
    if (!reader.running) return
    reader.write("labels " + view.centerLat.toFixed(4) + " " + view.centerLon.toFixed(4)
                 + " " + Math.round(view.visibleKm) + " 90\n")
  }

  function requestStations() {
    if (!root.opened) return
    var km = view.visibleKm
    if (km > root.stationsMaxKm) { stationDots = []; return }
    if (!reader.running) return
    reader.write("stations " + view.centerLat.toFixed(4) + " " + view.centerLon.toFixed(4)
                 + " " + Math.round(km) + "\n")
  }

  function applyStations(r) {
    var dots = []
    var R = view.globe.radiusPx
    for (var i = 0; i < r.stations.length; i++) {
      var st = r.stations[i]
      var p = Geo.project(st.lat, st.lon, view.width, view.height,
                          view.centerLat, view.centerLon, R)
      if (!p.visible) continue
      dots.push({ x: p.x, y: p.y, idx: st.idx, kbps: st.kbps, est: st.est })
    }
    stationDots = dots
  }
  onPickChanged: settle.restart()

  Process {
    id: reader
    // Only alive while the card is open: node's runtime costs ~46 MB RSS and a
    // closed panel must not pay for it. The first hover after opening waits for
    // the process (~50 ms), which the 120 ms settle already absorbs.
    running: root.opened
    stdinEnabled: true
    command: ["node", root.servePath]
    stdout: SplitParser {
      onRead: function(line) { root.applyReading(line) }
    }
    // One handler, two jobs: a helper that died must not leave the HUD frozen on
    // an old number, and a search typed in the same instant the helper starts
    // must not be dropped. Two onRunningChanged handlers in one Process is a
    // "Property value set multiple times" error, and the panel does not open.
    onRunningChanged: {
      if (running && input && String(input.text).trim().length >= 2) searchDebounce.restart()
      if (!running) root.reading = null
    }
  }

  function applyReading(line) {
    var r = null
    try { r = JSON.parse(line) } catch (e) { r = null }
    if (!r) return
    // Search replies carry `matches`; area replies carry `stations`. Two
    // different questions with the same answer shape once cost an hour.
    if (r.matches) {
      root.searchResults = r.matches
      var rows = []
      if (r.place && r.nearby && r.nearby.length) {
        rows.push({ header: root.t("row.near", r.place.name.replace(/^./, function (c) { return c.toUpperCase() }), r.place.cc) })
        for (var i = 0; i < r.nearby.length; i++) rows.push(r.nearby[i])
      }
      if (r.matches.length) {
        if (rows.length) rows.push({ header: root.t("row.matches") })
        for (var j = 0; j < r.matches.length; j++) rows.push(r.matches[j])
      }
      root.searchRows = rows
      var order = []
      for (var m2 = 0; m2 < rows.length; m2++) if (rows[m2].header === undefined) order.push(rows[m2])
      root.playOrder = order
      root.choice = order.length ? 0 : -1
      return
    }
    if (r.request === "geotile") { root.applyGeoTile(r); return }
    if (r.labels) { root.labelItems = r.labels; root.placeLabels(); return }
    if (r.stations) { root.applyStations(r); return }
    // Both the mark's click and the globe's click arrive here: one path, so the
    // card and the audio always agree.
    if (r.station !== undefined) { if (r.station) root.selectStation(r.station); return }
    if (r.ok !== true) { reading = null; return }
    reading = r
  }

  // The six lines of S3. The altitude is the cell's own value: never a mean,
  // never an interpolation, and always with its resolution and datum.
  readonly property string hudText: {
    var r = root.reading
    if (!r || !root.pick) return ""
    var tile = /tile/i.test(r.source)
    var fonte = root.t(tile ? "src.tile" : "src.grid")
    var res = (r.p95ErrorM !== null && r.p95ErrorM !== undefined)
      ? root.t("res.error", r.resolutionKm.toFixed(1), r.medianErrorM, r.p95ErrorM)
      : root.t("res.sample", r.resolutionKm.toFixed(1))
    // Labels are padded to a column so the values line up in any language.
    function col(k) {
      var s = root.t(k)
      return s.length >= 10 ? s + " " : s + " ".repeat(10 - s.length)
    }
    var ref = String(r.reference || "")
    var datum = /mean sea level|sea level|geoid|nível médio/i.test(ref)
      ? root.t("datum.geoid")
      : (ref ? ref : root.t("datum.unknown"))
    var lines = [
      col("hud.point") + Geo.formatLat(r.lat) + "  " + Geo.formatLon(r.lon),
      col("hud.elevation") + Geo.formatElevation(r.elevationM) + " m  (" + root.t(r.sea ? "hud.sea" : "hud.land") + ")",
      col("hud.source") + fonte,
      col("hud.resolution") + res,
      col("hud.datum") + datum
    ]
    if (r.tile) lines.push(col("hud.tile") + r.tile)
    return lines.join("\n")
  }

  function open() { openFromHotkey() }
  function openFromHotkey() { root.controller.show() }
  function close() { root.controller.hide() }
  function toggle() { if (root.opened) root.close(); else root.openFromHotkey() }
}
