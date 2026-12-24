#pragma once
#ifndef FIXTURE_PUBLIC
#error Consumer requires the package's public macro
#endif
inline const char* fixture_header() { return __FILE__; }
void draw_pixels(unsigned*);
