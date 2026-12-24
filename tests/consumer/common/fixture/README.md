# Minimal CMake consumer

The fixture models an extracted package. Its public CMake target supplies the
include directory, macro and library. Select the target toolchain, configure
this sample with the package root on CMAKE_PREFIX_PATH, build and run consumer.
The expected background and interior pixels are 0xff0000ff and 0xff00ff00.

The package verifier reads bindings.txt from the build directory. The three
lines identify the executable, the imported library and the resolved CMake
package directory. The program reports its observed header and pixels in JSON.
