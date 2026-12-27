// along.x is the flow's own travel time in seconds, so a mark moves at the local flow speed.
VARYING vec2 along;
VARYING vec4 tint;
void MAIN()
{
    float f = fract(along.x / period - phase);
    float mark = smoothstep(0.15, 0.85, f) * (1.0 - smoothstep(0.93, 1.0, f));
    float side = 1.0 - abs(2.0 * along.y - 1.0);
    FRAGCOLOR = vec4(tint.rgb, tint.a * mark * smoothstep(0.0, 0.5, side)) * vec4(vec3(tint.a * mark * smoothstep(0.0, 0.5, side)), 1.0);
}
