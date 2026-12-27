VARYING vec2 along;
VARYING vec4 tint;
void MAIN()
{
    along = UV0;
    tint = COLOR;
    POSITION = MODELVIEWPROJECTION_MATRIX * vec4(VERTEX, 1.0);
}
