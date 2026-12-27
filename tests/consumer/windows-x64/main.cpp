#include "drawing.hpp"

#if !defined(_M_X64) || defined(_DLL) || defined(_DEBUG)
#error "Build the x64 sample with Release /MT"
#endif

int main() {
    std::array<std::uint32_t, image_size * image_size> pixels{};
    return draw(pixels);
}
