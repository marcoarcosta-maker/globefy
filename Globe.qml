import QtQuick
import QtQuick.Window
import "Geo.js" as Geo

// The globe surface. Corte 1 of E6: a sphere cast per pixel, an equirectangular
// base map, an antialiased coastline, a graticule and a limb. Relief (E7) and
// the sun/atmosphere (corte 2) are separate layers of work.
//
// The camera lives on this Item; the ShaderEffect child declares, in order, only
// the uniforms of shaders/globe.frag, because a ShaderEffect packs every value
// property into one std140 block in declaration order. Reordering one side
// silently shifts the rest — hence the wrapper.
Item {
  id: root

  property real centerLat: 0            // degrees, north positive
  property real centerLon: 0            // degrees, east positive
  property real visibleKm: 20015        // arc across the disc; 20015 km is the whole Earth
  property real gridDeg: 15
  property bool showGrid: true

  // S2: the elevation layer. Painted from assets/terrain.png, never measured —
  // the number under the pointer comes from Geo.js and the int16 grid.
  property bool showRelief: true
  property bool showIsobaths: false

  // E8: the radio layer. The panel passes the file the feeder wrote; an empty
  // path means "no layer", which is also what the offscreen harness uses when it
  // has nothing to show.
  property bool showRadio: true
  property string densityPath: ""
  // A station is a signal, not terrain: the layer gets its own colour instead of
  // borrowing the atmosphere's blue, which read as haze over the map.
  property color radioColor: "#8a4fd8"
  // State and city boundaries. The fields ship at 8192 x 4096 with 16 texels of
  // useful distance, which is 0.703125°; the shader needs that number to decode.
  readonly property real divisionsRangeDeg: 16.0 * 360.0 / 8192.0
  property color divisionColor: "#cfd8dd"
  property real divisionStrength: 0.42
  // Each rank appears on its own scale: a state line at the whole-Earth view is
  // noise, and a city outline appears only once the region is worth reading.
  // Both fade edges are the images of the widths that were tuned on screen under
  // the old linear scale (4 000→9 000 and 1 200→2 600) under the camera's own
  // law, km' = 2R·asin(km/20015), so each layer appears over the same ground it
  // appeared over before the scale was corrected.
  readonly property real stateFade: 1 - smoothstep(2563.8, 5942.7, visibleKm)
  // One density texel is one degree. When a degree covers more than ~24 screen
  // pixels the layer has become a region map, and individual stations (corte 2)
  // take over; it fades out over 24..48 px instead of turning into a wash.
  readonly property real radioFade: 1 - smoothstep(24, 48, degPerPixel > 0 ? 1 / degPerPixel : 0)

  // How much of the relief layer is truthful at the current zoom. A terrain texel
  // is 360/3072 = 0.117 deg; when one covers more than ~3 screen pixels the data
  // has nothing left to say and the layer fades back to the flat surface, so a
  // deep zoom never pretends to relief it does not have.
  readonly property real degPerTexel: terrainImage.sourceSize.width > 0
    ? 360 / terrainImage.sourceSize.width : 0.1171875
  // Degrees per pixel at the centre of the card, from the same radius the
  // shader draws with. It used to be (visibleKm / 111.32) / min(w,h) — a linear
  // scale belonging to a different projection, which drifted from the sphere as
  // the disc outgrew the card and mis-scaled every layer that fades by it.
  readonly property real degPerPixel: Geo.degPerPixel(radiusPx)
  readonly property real texelPixels: degPerPixel > 0 ? degPerTexel / degPerPixel : 0
  // Two weights, because they answer different questions. The palette (which band
  // of altitude or depth a place is in) stays true however coarse the texel is;
  // the baked hillshade does not — magnified, it invents slopes that are not there.
  // Using one number for both turned the land near-black at 1 800 km, as if the
  // terrain had nothing to say at that scale.
  readonly property real reliefPalette: Math.max(0.5, 1 - smoothstep(20.0, 60.0, texelPixels))
  readonly property real reliefShade: 1 - smoothstep(1.5, 3.0, texelPixels)

  function smoothstep(a, b, x) {
    var t = Math.max(0, Math.min(1, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)
  }

  property color oceanColor: "#0b1a2b"
  property color landColor: "#2e4034"
  property color iceColor: "#cfd8e6"
  property color coastColor: "#8fa3bd"
  property color gridColor: "#4a5b72"
  property color spaceColor: "#05070c"
  property color haloColor: "#7aa2f7"
  property color borderColor: "#3d4a5c"
  property color nightColor: "#050a12"
  property real nightStrength: 0.72

  // Sun direction as a unit vector in ECEF, recomputed once a minute: the
  // subsolar point moves 0.25 degrees per minute, so a faster clock would redraw
  // for nothing. This is the one timer the globe has, and the reason the placar
  // says "one frame per minute" instead of "zero".
  property vector3d sunVector: Qt.vector3d(1, 0, 0)

  function sunVectorFor(date) {
    var start = Date.UTC(date.getUTCFullYear(), 0, 0)
    var doy = (date.getTime() - start) / 86400000
    var decl = 23.44 * Math.PI / 180 * Math.sin(2 * Math.PI * (doy - 81) / 365.24)
    var hours = date.getUTCHours() + date.getUTCMinutes() / 60 + date.getUTCSeconds() / 3600
    var subLon = (12 - hours) * 15 * Math.PI / 180
    return Qt.vector3d(Math.cos(decl) * Math.cos(subLon),
                       Math.cos(decl) * Math.sin(subLon),
                       Math.sin(decl))
  }

  // The clock only drives the sun when nobody set it: a caller that passes an
  // explicit sunVector (the offscreen harness does, to hold the terminator
  // still) must not have it overwritten on the first tick. It was, silently,
  // for as long as this timer had `running: true`.
  property bool sunFromClock: true

  Timer {
    interval: 60000
    running: root.sunFromClock
    repeat: true
    triggeredOnStart: true
    onTriggered: root.sunVector = root.sunVectorFor(new Date())
  }

  property string baseMapPath: "assets/basemap.png"

  // ---- fine geography tile (2026-11-30) ----------------------------------
  // The base map carries 0.088 deg per texel; at the closest zoom one texel
  // covers 53 screen pixels and a town on the beach lands inside the gradient.
  // Below the zoom where that happens the panel lends us a tile cut from the
  // source vectors for this ground: R land mask, G distance to the nearest
  // municipal boundary. Empty means the base map still tells the truth.
  property string geoTilePath: ""
  property real geoLat0: 0          // south-west corner of the tile, degrees
  property real geoLon0: 0
  property real geoSpan: 8
  property int geoSize: 2048
  property bool geoMunicipal: false
  // Half the municipal line, in the tile's own texels: one screen pixel is
  // degPerPixel degrees, and one texel is geoSpan/geoSize of them.
  readonly property real geoMuniTexels: geoSpan > 0
    ? Math.max(0.30, degPerPixel * 0.5 * geoSize / geoSpan) : 0
  // Both textures must be in before the shader samples them: a missing terrain
  // would paint every land cell as sea level (elev 0) instead of saying nothing.
  readonly property bool ready: mapImage.status === Image.Ready
    && (!root.showRelief || terrainImage.status === Image.Ready)
    && (!root.showRadio || root.densityPath === "" || densityImage.status === Image.Ready)
    && (root.stateFade <= 0.001 || statesImage.status === Image.Ready)
    && (root.geoTilePath === "" || geoImage.status === Image.Ready)

  // Radius in pixels is what the shader needs; the camera thinks in kilometres
  // of surface across the disc, which is what a person judges when zooming.
  readonly property real radiusPx: {
    // Orthographic disc: visibleKm is the arc across the cap the disc shows
    // (20015 km for the whole Earth), and the radius follows from the sine.
    // Zooming in grows the disc past the item, which is exactly the
    // spherical-cap view, and the same ray maths keeps working.
    return Math.max(4, Geo.discRadiusPx(visibleKm, Math.min(width, height)))
  }

  ShaderEffect {
    id: shader
    anchors.fill: parent
    visible: root.ready

    // --- uniforms, in the exact order of shaders/globe.frag ---
    // Plain QML units: the shader derives its fragment position from the
    // normalised qt_TexCoord0, which is item-relative and DPR-aware, so nothing
    // here has to know about the screen scale or where the item sits.
    property vector2d itemSize: Qt.vector2d(root.width, root.height)
    property vector2d centerPx: Qt.vector2d(root.width / 2, root.height / 2)
    property real radiusPx: root.radiusPx
    property vector2d centerLatLon: Qt.vector2d(root.centerLat, root.centerLon)
    property real gridDeg: root.gridDeg
    property real showGrid: root.showGrid ? 1 : 0
    property color oceanColor: root.oceanColor
    property color landColor: root.landColor
    property color iceColor: root.iceColor
    property color coastColor: root.coastColor
    property color gridColor: root.gridColor
    property color spaceColor: root.spaceColor
    property color haloColor: root.haloColor
    property color borderColor: root.borderColor
    property color nightColor: root.nightColor
    property vector3d sunVector: root.sunVector
    property real nightStrength: root.nightStrength
    // S2, appended after nightStrength: the block is positional, and one vec4
    // is used instead of three floats because Qt's runtime packing and qsb's
    // std140 disagreed on the floats (the sun vector stopped arriving).
    property vector4d relief: Qt.vector4d(root.showRelief ? 1 : 0,
                                        root.showIsobaths ? 1 : 0,
                                        root.reliefPalette, root.reliefShade)

    // E8, appended after relief: the block is positional.
    property vector4d radio: Qt.vector4d(root.showRadio ? 1 : 0, root.radioFade, 0, 0)
    property vector4d radioTint: Qt.vector4d(root.radioColor.r, root.radioColor.g, root.radioColor.b, root.radioColor.a)

    // Division layer: half widths in degrees, so one screen pixel stays one pixel
    // at any zoom — the request that a line never becomes a band.
    // y carries nothing now: it was the urban footprint, replaced by the
    // municipal outline of the fine tile (2026-11-30).
    property vector4d division: Qt.vector4d(root.stateFade, 0,
                                           Math.max(0.00002, root.degPerPixel * 0.5),
                                           Math.max(0.00002, root.degPerPixel * 0.35))
    property vector4d division2: Qt.vector4d(root.divisionsRangeDeg, root.divisionsRangeDeg,
                                             Math.max(0.00002, root.degPerPixel * 0.8), 0)
    property vector4d divisionInk: Qt.vector4d(root.divisionColor.r, root.divisionColor.g,
                                               root.divisionColor.b, root.divisionStrength)

    // The fine geography tile: x = weight, y/z = its south-west corner, w = span;
    // then the municipal half width in texels, and whether the tile carries any.
    property vector4d geo: Qt.vector4d(root.geoTilePath !== "" ? 1 : 0,
                                       root.geoLon0, root.geoLat0, root.geoSpan)
    property vector4d geo2: Qt.vector4d(root.geoMuniTexels, 0,
                                        root.geoMunicipal ? 1 : 0, 0)

    property variant basemap: mapImage
    property variant terrain: terrainImage
    property variant radioDensity: densityImage
    property variant statesSdf: statesImage
    property variant geoTile: geoImage

    vertexShader: "shaders/globe.vert.qsb"
    fragmentShader: "shaders/globe.frag.qsb"
  }

  // S2's texture: R hillshade, G depth, B elevation. Same equirectangular uv as
  // the base map, so one coordinate serves both.
  Image {
    id: terrainImage
    source: "assets/terrain.png"
    visible: false
    asynchronous: false
    cache: false
    smooth: true
    onStatusChanged: if (status === Image.Error) console.warn("globefy: terrain failed to load:", source)
  }

  // The distance field of the first-level boundaries, baked by
  // tools/build-divisions.py. (The city footprint that used to sit beside it was
  // a blurred area at close range; the municipal outline replaces it.)
  Image {
    id: statesImage
    source: "assets/divisions-states.png"
    visible: false
    asynchronous: false
    cache: false
    smooth: true
    onStatusChanged: if (status === Image.Error) console.warn("globefy: state boundaries failed to load:", source)
  }

  // E8's density texture: the feeder's radio-density.png (Qt cannot decode the
  // PPM the same data ships as for tests and the CLI).
  Image {
    id: densityImage
    source: root.densityPath
    visible: false
    asynchronous: false
    cache: false
    smooth: true
    onStatusChanged: if (status === Image.Error) console.warn("globefy: radio density failed to load:", source)
  }

  Image {
    id: geoImage
    source: root.geoTilePath !== "" ? "file://" + root.geoTilePath : ""
    visible: false
    asynchronous: false
    cache: false
    smooth: true
    onStatusChanged: if (status === Image.Error) console.warn("globefy: geography tile failed to load:", source)
  }

  Image {
    id: mapImage
    source: root.baseMapPath
    visible: false
    asynchronous: false
    cache: false
    smooth: true
    onStatusChanged: if (status === Image.Error) console.warn("globefy: base map failed to load:", source)
  }
}
