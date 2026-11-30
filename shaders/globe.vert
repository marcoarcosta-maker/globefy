#version 440

// The quad that covers the item. A ShaderEffect fills ONE uniform buffer for
// both stages, so this block is a byte-for-byte copy of the fragment block —
// tools/build-shaders.sh refuses to bake a mismatched pair.

layout(location = 0) in vec4 qt_Vertex;
layout(location = 1) in vec2 qt_MultiTexCoord0;

layout(location = 0) out vec2 qt_TexCoord0;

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

void main()
{
    qt_TexCoord0 = qt_MultiTexCoord0;
    gl_Position = ubuf.qt_Matrix * qt_Vertex;
}
