#include "drawing.hpp"

#if !defined(__x86_64__)
#error "Choose the x86_64 macOS SDK archive"
#endif

int main() {
    std::array<std::uint32_t, image_size * image_size> pixels{};
    return draw(pixels);
}
