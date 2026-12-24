#include <fixture_pixels.hpp>
#include <iomanip>
#include <iostream>

int main()
{
    unsigned image[16]{};
    draw_pixels(image);
    std::cout << "{\"width\":4,\"height\":4,\"background\":" << image[0]
              << ",\"interior\":" << image[5]
              << ",\"actual_backend\":\"cpu\",\"executed\":1,\"header\":"
              << std::quoted(fixture_header()) << "}\n";
}
