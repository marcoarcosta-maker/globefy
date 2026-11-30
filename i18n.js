.pragma library

// The panel's words, in one place, so a string cannot exist in one language and
// be missing in the other without being visible here. Keys are dotted by area;
// `%1`, `%2`, `%3` are the substitutions.
//
// Technical nouns that are the same word in both languages stay as they are
// (ETOPO1, WGS84, p95, Datum, Tile); everything a person reads as a sentence is
// translated.

var strings = {
  en: {
    "search.placeholder": "search a station, country or place",
    "help.title": "Keyboard",
    "help.tooltip": "Keyboard shortcuts (?)",

    "key.type": "type",
    "key.updown": "up / down",
    "key.enter": "enter",
    "key.click": "click",
    "key.drag": "drag",
    "key.help": "?",

    "help.type": "search a station, a country or a place",
    "help.updown": "walk through the results",
    "help.enter": "open the chosen station and play it",
    "help.click": "a station mark, or anywhere on the globe",
    "help.drag": "turn the globe  ·  wheel: zoom",
    "help.help": "this list  ·  esc: close",

    "footer": "%1 km · drag to turn · wheel to zoom · ? for keys · Esc to close",

    "hud.point": "Point",
    "hud.elevation": "Elevation",
    "hud.source": "Source",
    "hud.resolution": "Resolution",
    "hud.datum": "Datum",
    "hud.tile": "Tile",
    "hud.sea": "sea",
    "hud.land": "land",

    "res.error": "%1 km — median error %2 m, p95 %3 m",
    "res.sample": "%1 km — 1 arc-minute sample",
    "src.tile": "ETOPO1 (NOAA/NCEI), 1' tile",
    "src.grid": "ETOPO1 (NOAA/NCEI), 0.25° grid",
    "datum.geoid": "Mean sea level (geoid), not the WGS84 ellipsoid",
    "datum.unknown": "reference not stated",

    "audio.starting": "starting…",
    "audio.playing": "playing",
    "audio.paused": "paused",
    "audio.muted": "muted",
    "audio.unmuted": "unmuted",
    "audio.stopped": "stopped",
    "audio.refused": "the player refused (exit %1)",

    "row.near": "Near %1 · %2",
    "row.matches": "Stations matching the name",
    "card.estimated": "coordinates are a country-centroid estimate",
    "card.nobitrate": "bitrate not published",

    "btn.prev": "Previous station in the list",
    "btn.next": "Next station in the list",
    "btn.play": "Play",
    "btn.pause": "Pause",
    "btn.mute": "Mute",
    "btn.unmute": "Unmute",
    "btn.close": "Close"
  },

  pt: {
    "search.placeholder": "buscar estação, país ou lugar",
    "help.title": "Teclado",
    "help.tooltip": "Atalhos de teclado (?)",

    "key.type": "digitar",
    "key.updown": "cima / baixo",
    "key.enter": "enter",
    "key.click": "clique",
    "key.drag": "arrastar",
    "key.help": "?",

    "help.type": "buscar uma estação, um país ou um lugar",
    "help.updown": "percorrer os resultados",
    "help.enter": "abrir a estação escolhida e tocá-la",
    "help.click": "uma marca de estação, ou qualquer ponto do globo",
    "help.drag": "girar o globo  ·  roda: zoom",
    "help.help": "esta lista  ·  esc: fechar",

    "footer": "%1 km · arraste para girar · roda para zoom · ? para atalhos · Esc para fechar",

    "hud.point": "Ponto",
    "hud.elevation": "Altitude",
    "hud.source": "Fonte",
    "hud.resolution": "Resolução",
    "hud.datum": "Datum",
    "hud.tile": "Recorte",
    "hud.sea": "mar",
    "hud.land": "terra",

    "res.error": "%1 km — erro mediano %2 m, p95 %3 m",
    "res.sample": "%1 km — amostra de 1 minuto de arco",
    "src.tile": "ETOPO1 (NOAA/NCEI), recorte de 1′",
    "src.grid": "ETOPO1 (NOAA/NCEI), grade de 0,25°",
    "datum.geoid": "Nível médio do mar (geoide), não o elipsoide WGS84",
    "datum.unknown": "referência não declarada",

    "audio.starting": "iniciando…",
    "audio.playing": "tocando",
    "audio.paused": "pausado",
    "audio.muted": "sem som",
    "audio.unmuted": "com som",
    "audio.stopped": "parado",
    "audio.refused": "o player recusou (código %1)",

    "row.near": "Perto de %1 · %2",
    "row.matches": "Estações com o nome",
    "card.estimated": "coordenadas estimadas pelo centro do país",
    "card.nobitrate": "taxa não publicada",

    "btn.prev": "Estação anterior da lista",
    "btn.next": "Próxima estação da lista",
    "btn.play": "Tocar",
    "btn.pause": "Pausar",
    "btn.mute": "Sem som",
    "btn.unmute": "Com som",
    "btn.close": "Fechar"
  }
}

function tr(lang, key) {
  var table = strings[lang] || strings.en
  var s = table[key]
  if (s === undefined) s = strings.en[key]
  if (s === undefined) return key
  for (var i = 2; i < arguments.length; i++) {
    if (arguments[i] === undefined) continue
    s = s.replace("%" + (i - 1), String(arguments[i]))
  }
  return s
}

function languages() { return ["en", "pt"] }
