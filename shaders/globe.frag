#version 440

// Globefy's globe, corte 1: a sphere cast per pixel, an equirectangular base
// map, an antialiased coastline and a graticule. No relief (E7), no sun, no
// atmosphere (corte 2) — those are separate layers of work, not of code.
//
// Geometry: the camera looks straight at the centre of the globe (orthographic),
// so a fragment at (x, y) inside the disc has the surface normal
// (x, y, sqrt(1 - x² - y²)) in the camera frame. Rotating that frame by the
// centre latitude/longitude gives the geographic point, which is all the globe
// needs: no mesh, no texture coordinates, no vertices to update while dragging.

layout(location = 0) in vec2 qt_TexCoord0;

layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 itemSize;
    vec2 centerPx;
    float radiusPx;
    vec2 centerLatLon;     // degrees
    float gridDeg;
    float showGrid;
    vec4 oceanColor;
    vec4 landColor;
    vec4 iceColor;
    vec4 coastColor;
    vec4 gridColor;
    vec4 spaceColor;
    vec4 haloColor;
    vec4 borderColor;
    vec4 nightColor;
    vec3 sunVector;        // unit vector in ECEF, pointing at the sun
    float nightStrength;
    // S2: one vec4 rather than three floats. A vec3 followed by several floats
    // made Qt's runtime packing and qsb's std140 disagree: the sun vector stopped
    // arriving and every view rendered as night. A vec4 has no ambiguity.
    vec4 relief;           // x = showRelief, y = showIsobaths, z = reliefFade, w = 0
    vec4 radio;            // x = showRadio, y = density fade, z/w reserved
    vec4 radioTint;        // the layer's own colour (a signal, not a terrain shade)
    // State and city boundaries, drawn from distance fields so the line keeps the
    // width we ask for in degrees — one screen pixel's worth — at any zoom.
    vec4 division;         // x = state fade, y = retired (was the urban footprint), z/w = half width
    vec4 division2;        // x/y = the field's range in degrees, z = antialias width
    vec4 divisionInk;      // rgb = ink, a = strength for states
    // Fine geography tile (2026-11-30): the coast and the municipal lines cut
    // from the source vectors, in the fragment's own degrees. x = weight, y/z =
    // the tile's south-west corner, w = its span.
    vec4 geo;
    vec4 geo2;             // x = municipal half width in texels, z = the tile has any
} ubuf;

layout(binding = 1) uniform sampler2D basemap;
layout(binding = 2) uniform sampler2D terrain;   // S2: R hillshade, G depth, B elevation
layout(binding = 3) uniform sampler2D radioDensity;   // E8: log2 station count per 1° cell
layout(binding = 4) uniform sampler2D statesSdf;      // distance to the nearest first-level line
layout(binding = 5) uniform sampler2D geoTile;        // R land mask, G municipal distance

const float PI = 3.14159265359;

float hash21(vec2 p)
{
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

// S2: the hypsometric ramp, and the ONLY place in the plugin where a colour is
// not taken from the theme. A legend tinted by the theme stops being a legend.
// Closed list of half-open bands, metres, low to high; the same table lives in
// docs/specs/S2-elevation-layer.md.
vec3 hypsometric(float m, float aa)
{
    vec3 c = vec3(0.0392, 0.1686, 0.2902);   // -11000 .. -6000  #0a2b4a abyssal
    c = mix(c, vec3(0.0784, 0.2706, 0.4196), smoothstep(-6000.0 - aa, -6000.0 + aa, m)); // #14456b
    c = mix(c, vec3(0.1137, 0.3961, 0.5686), smoothstep(-3000.0 - aa, -3000.0 + aa, m)); // #1d6591
    c = mix(c, vec3(0.1686, 0.5255, 0.7020), smoothstep(-1000.0 - aa, -1000.0 + aa, m)); // #2b86b3
    c = mix(c, vec3(0.3373, 0.6549, 0.7882), smoothstep(-200.0 - aa, -200.0 + aa, m));   // #56a7c9 shelf
    c = mix(c, vec3(0.3098, 0.5608, 0.2706), smoothstep(-aa, aa, m));                    // #4f8f45 lowland
    c = mix(c, vec3(0.4980, 0.6824, 0.3529), smoothstep(200.0 - aa, 200.0 + aa, m));     // #7fae5a
    c = mix(c, vec3(0.7647, 0.7843, 0.4157), smoothstep(500.0 - aa, 500.0 + aa, m));     // #c3c86a
    c = mix(c, vec3(0.8471, 0.7059, 0.4157), smoothstep(1000.0 - aa, 1000.0 + aa, m));   // #d8b46a
    c = mix(c, vec3(0.7255, 0.5412, 0.3529), smoothstep(2000.0 - aa, 2000.0 + aa, m));   // #b98a5a
    c = mix(c, vec3(0.5882, 0.3882, 0.2902), smoothstep(3000.0 - aa, 3000.0 + aa, m));   // #96634a
    c = mix(c, vec3(0.5412, 0.4980, 0.4902), smoothstep(4500.0 - aa, 4500.0 + aa, m));   // #8a7f7d
    c = mix(c, vec3(0.9490, 0.9569, 0.9686), smoothstep(6000.0 - aa, 6000.0 + aa, m));   // #f2f4f7 ice
    return c;
}

void main()
{
    // Item-local pixels, from the NORMALISED coordinate, not gl_FragCoord:
    // inside a ShaderEffect gl_FragCoord is relative to the render surface (the
    // whole window), so a panel that is not at the window's origin drew the
    // sphere shifted by its own position — the popout showed the limb at a third
    // of the card. qt_TexCoord0 is item-relative and already accounts for the
    // device pixel ratio, so itemSize and radiusPx stay in QML units.
    // y is flipped because the texture coordinate's origin is top-left and the
    // globe's "up" wants bottom-left.
    vec2 fragPx = vec2(qt_TexCoord0.x, 1.0 - qt_TexCoord0.y) * ubuf.itemSize;
    vec2 p = (fragPx - ubuf.centerPx) / ubuf.radiusPx;

    float r2 = dot(p, p);

    if (r2 > 1.0) {
        // space, a faint halo, and stars that stay put while the globe turns
        vec2 uv = fragPx / max(ubuf.itemSize, vec2(1.0));
        float star = step(0.9975, hash21(floor(uv * ubuf.itemSize * 0.5)));
        vec3 col = ubuf.spaceColor.rgb + star * 0.35 * ubuf.haloColor.rgb;
        float halo = smoothstep(1.20, 1.0, sqrt(r2));
        col += ubuf.haloColor.rgb * halo * 0.22 * ubuf.haloColor.a;
        fragColor = vec4(col, ubuf.spaceColor.a + halo * ubuf.haloColor.a) * ubuf.qt_Opacity;
        return;
    }

    float z = sqrt(max(0.0, 1.0 - r2));
    vec3 cameraFrame = vec3(p.x, p.y, z);

    // Rotate the camera frame so that p == 0 lands on the centre coordinate.
    float lat0 = radians(ubuf.centerLatLon.x);
    float lon0 = radians(ubuf.centerLatLon.y);
    vec3 up = vec3(-sin(lat0) * cos(lon0), -sin(lat0) * sin(lon0), cos(lat0));
    vec3 east = vec3(-sin(lon0), cos(lon0), 0.0);
    vec3 front = vec3(cos(lat0) * cos(lon0), cos(lat0) * sin(lon0), sin(lat0));
    vec3 normal = normalize(cameraFrame.x * east + cameraFrame.y * up + cameraFrame.z * front);

    float lat = degrees(asin(clamp(normal.z, -1.0, 1.0)));
    float lon = degrees(atan(normal.y, normal.x));

    vec2 uv = vec2(fract((lon + 180.0) / 360.0), (90.0 - lat) / 180.0);
    // The base map is not a power of two, so wrap u by hand and never mipmap.
    vec4 base = texture(basemap, uv);

    // --- the fine geography tile, when the panel lends us one --------------
    // Its box is carried in degrees, so the sample uses this fragment's own
    // latitude and longitude: no projection, no seam on the sphere. Outside the
    // box the base map answers, which is where the tile has nothing to say.
    vec2 geoUV = vec2((lon - ubuf.geo.y) / ubuf.geo.w,
                      (ubuf.geo.z + ubuf.geo.w - lat) / ubuf.geo.w);
    float inside = step(0.0, geoUV.x) * step(geoUV.x, 1.0)
                 * step(0.0, geoUV.y) * step(geoUV.y, 1.0);
    float geoW = ubuf.geo.w > 0.0 ? ubuf.geo.x * inside : 0.0;
    vec4 geo = texture(geoTile, clamp(geoUV, 0.0, 1.0));

    // The mask that decides land, sea and the shoreline: the tile's where it
    // governs, the base map's elsewhere. It is a threshold on an antialiased
    // mask at both ends, so the coast stays one pixel at any magnification.
    float mask = mix(base.r, geo.r, geoW);
    float aa = max(fwidth(mask) * 0.75, 1e-5);
    float land = smoothstep(0.5 - aa, 0.5 + aa, mask);

    vec3 col = mix(ubuf.oceanColor.rgb, ubuf.landColor.rgb, land);

    // --- S2: hypsometric relief and bathymetry ----------------------------
    // Painted, never measured: the 8-bit channels are a legend, not a number.
    // relief.z (palette) and relief.w (hillshade) come from QML, both derived from
    // the texture footprint: the colour survives a coarse texel, the shading does
    // not, and one number for both turned the land black when zoomed in.
    if (ubuf.relief.x > 0.5 && ubuf.relief.z > 0.001) {
        vec3 terr = texture(terrain, uv).rgb;
        float elevM = 6000.0 * terr.b * terr.b;      // elev_m = 6000*t^2
        float depthM = -8000.0 * terr.g * terr.g;    // depth_m = 8000*t^2
        float m = mix(depthM, elevM, land);
        float mAA = max(fwidth(m) * 0.75, 1e-4);   // metres per pixel of detail
        vec3 band = hypsometric(m, mAA);
        // The hillshade is baked into R at the source resolution (128 = flat,
        // sea = 128); recomputing a light vector here would cost the render
        // thread and claim a resolution the data does not have.
        // The hillshade fades with the footprint (relief.w); the colour does not
        // (relief.z), because the band a place sits in survives magnification.
        band *= mix(1.0, mix(0.62, 1.28, terr.r), land * ubuf.relief.w);
        if (ubuf.relief.y > 0.5) {
            float w = clamp(mAA, 0.5, 400.0);
            float iso = 0.0;
            iso = max(iso, 1.0 - smoothstep(0.0, 1.6 * w, abs(m + 200.0)));
            iso = max(iso, 1.0 - smoothstep(0.0, 1.6 * w, abs(m + 2000.0)));
            iso = max(iso, 1.0 - smoothstep(0.0, 1.6 * w, abs(m + 4000.0)));
            iso = max(iso, 1.0 - smoothstep(0.0, 1.6 * w, abs(m + 6000.0)));
            // 200 m of depth must span at least a few pixels or the lines are mush
            iso *= (1.0 - land) * (1.0 - smoothstep(50.0, 150.0, mAA));
            band = mix(band, ubuf.gridColor.rgb, iso * 0.5);
        }
        col = mix(col, band, ubuf.relief.z);
    }
    col = mix(col, ubuf.iceColor.rgb, base.g * land * ubuf.iceColor.a);

    // Coastline: the band where the mask crosses half, measured in pixels so it
    // stays one pixel wide at every zoom and fades before it can shimmer.
    float edge = abs(mask - 0.5) / aa;
    float coast = 1.0 - smoothstep(0.6, 1.0, edge);
    coast *= (1.0 - smoothstep(0.06, 0.16, aa));   // too small on screen: drop it
    col = mix(col, ubuf.coastColor.rgb, coast * ubuf.coastColor.a);

    // Political borders: rasterised at one texel in basemap.b. Fade them out when
    // a texel covers less than about a pixel, or they turn into noise — and
    // entirely where the fine tile governs, because at that magnification a
    // one-texel border is a fifty-pixel smear, not a border.
    float borders = base.b;
    borders *= 1.0 - smoothstep(0.35, 0.9, max(fwidth(lon), fwidth(lat)));
    borders *= 1.0 - geoW;
    col = mix(col, ubuf.borderColor.rgb, borders * ubuf.borderColor.a * land);

    if (ubuf.showGrid > 0.5) {
        float stepDeg = max(ubuf.gridDeg, 1.0);
        vec2 perPixel = vec2(fwidth(lon), fwidth(lat));
        float dLon = abs(fract(lon / stepDeg + 0.5) - 0.5) * stepDeg;
        float dLat = abs(fract(lat / stepDeg + 0.5) - 0.5) * stepDeg;
        float lineLon = 1.0 - smoothstep(0.18, 0.55, dLon / max(perPixel.x, 1e-6) * 0.5);
        float lineLat = 1.0 - smoothstep(0.18, 0.55, dLat / max(perPixel.y, 1e-6) * 0.5);
        // Meridians crowd together at the poles and read as a fan; parallels do
        // not, so only the meridians are faded out there. (Fading the whole grid
        // left the fan visible at 22 % opacity — measured, not assumed.)
        lineLon *= smoothstep(0.10, 0.28, cos(radians(lat)));
        float grid = max(lineLon, lineLat);
        // where a cell is smaller than a few pixels the grid is noise, not help
        grid *= smoothstep(2.5, 6.0, stepDeg / max(perPixel.x, 1e-6));
        col = mix(col, ubuf.gridColor.rgb, grid * ubuf.gridColor.a * ubuf.showGrid);
    }

    // The sun: what faces away is night, with a soft twilight band and a warm
    // edge where the light grazes the surface.
    float sun = dot(normal, normalize(ubuf.sunVector));
    float day = smoothstep(-0.10, 0.10, sun);
    float twilight = (1.0 - abs(sun)) * day * 0.55;
    col = mix(col, ubuf.nightColor.rgb, (1.0 - day) * ubuf.nightStrength);
    col += ubuf.haloColor.rgb * twilight * 0.25;

    // --- state and city boundaries ----------------------------------------
    // The field holds the distance to the nearest line in texels; the shader
    // turns it into degrees and compares with the half width it was given, which
    // the QML side computes from the zoom. That is what keeps the line one pixel
    // wide at every scale instead of growing into a band.
    {
        float aa = max(ubuf.division2.z, 0.00005);
        if (ubuf.division.x > 0.001) {
            float d = texture(statesSdf, uv).r * ubuf.division2.x;
            float a = 1.0 - smoothstep(ubuf.division.z, ubuf.division.z + aa, d);
            col = mix(col, ubuf.divisionInk.rgb, a * ubuf.division.x * ubuf.divisionInk.a);
        }
        // The urban footprint that used to live here was a built-up AREA at
        // 4.9 km per texel — at close range a grey smear that covered the sea as
        // readily as the town. The municipal outline from the fine tile replaces
        // it (2026-11-30); `division.y` is kept as a slot so the block does not
        // shift, and the project no longer ships that texture.
    }

    // --- municipal boundaries, from the same tile --------------------------
    // Two jurisdictions meeting: the line the owner asked for instead of the
    // built-up footprint. Half width in the tile's texels, so it stays one
    // screen pixel however far the tile is magnified.
    if (ubuf.geo2.z > 0.5 && geoW > 0.01) {
        float dm = geo.g * 16.0;
        float halfW = max(ubuf.geo2.x, 0.02);   // "half" is reserved in GLSL
        float aaM = max(fwidth(dm) * 0.75, 0.10);
        float a = 1.0 - smoothstep(halfW, halfW + aaM, dm);
        col = mix(col, ubuf.divisionInk.rgb, a * geoW * ubuf.divisionInk.a * 0.85);
    }

    // --- E8: radio density ------------------------------------------------
    // One texel per 1° cell, value min(255, 20·log2(1+count))/255. Measured on
    // the shipped texture: only 3.3 % of the cells hold a station, the median
    // non-empty cell reads 0.125 and the densest 0.58 — hence a ramp tuned to
    // 0.01..0.25 rather than to full white, or the layer is invisible.
    // It is applied AFTER the night mix on purpose: a station cluster is
    // worth seeing when the terminator has moved over it.
    if (ubuf.radio.x > 0.5 && ubuf.radio.y > 0.001) {
        float d = texture(radioDensity, uv).r;
        float a = smoothstep(0.01, 0.22, d) * 0.38 * ubuf.radio.y;
        // Additive: a glow over whatever is underneath, so the layer never
        // hides the relief and never reads as terrain (the hypsometric palette
        // has no violet in it).
        col += ubuf.radioTint.rgb * a;
    }

    // The limb: a soft darkening so the disc reads as a ball, and a thin
    // atmosphere inside the edge.
    float rim = smoothstep(0.90, 1.0, sqrt(r2));
    col *= 1.0 - 0.35 * rim;
    float atmosphere = smoothstep(0.80, 1.0, sqrt(r2)) * (1.0 - smoothstep(0.985, 1.0, sqrt(r2)));
    col += ubuf.haloColor.rgb * atmosphere * 0.09;
    col += ubuf.haloColor.rgb * pow(rim, 3.0) * ubuf.haloColor.a * 0.30;

    fragColor = vec4(col, ubuf.qt_Opacity);
}
