cmake_minimum_required(VERSION 3.20)
project(PackageConsumer LANGUAGES CXX)
find_package(SkiaFactory CONFIG REQUIRED)
add_executable(consumer main.cpp)
target_link_libraries(consumer PRIVATE SkiaFactory::skia)
file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/bindings.txt"
     CONTENT "$<TARGET_FILE:consumer>\n$<TARGET_FILE:SkiaFactory::skia>\n${SkiaFactory_DIR}\n")
