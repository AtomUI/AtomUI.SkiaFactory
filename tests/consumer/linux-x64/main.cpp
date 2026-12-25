#include "drawing.hpp"

#include <iomanip>
#include <iostream>

int main()
{
    std::array<std::uint32_t, image_size * image_size> pixels{};
    if (const int status = draw(pixels))
        return status;

    std::cout << "{\"width\":" << image_size << ",\"height\":" << image_size
              << ",\"background\":" << pixels[0] << ",\"interior\":" << pixels[5]
              << ",\"actual_backend\":\"cpu\",\"executed\":1,\"header\":"
              << std::quoted(drawing_header()) << "}\n";
}
