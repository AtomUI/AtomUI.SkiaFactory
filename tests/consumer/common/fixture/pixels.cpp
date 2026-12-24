void draw_pixels(unsigned* pixels)
{
    for (int i = 0; i < 16; ++i) {
        pixels[i] = 0xff0000ff;
    }
    for (int y = 1; y < 3; ++y) {
        for (int x = 1; x < 3; ++x) {
            pixels[y * 4 + x] = 0xff00ff00;
        }
    }
}
