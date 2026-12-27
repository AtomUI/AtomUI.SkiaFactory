#include "drawing.hpp"

#if !defined(__arm64__)
#error "Choose the arm64 macOS SDK archive"
#endif

int main() {
    std::array<std::uint32_t, image_size * image_size> pixels{};
    return draw(pixels);
}
