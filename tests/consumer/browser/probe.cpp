#include <cstdio>
#include <emscripten/html5.h>
#include <GLES3/gl3.h>
#include <wasm_simd128.h>

extern "C" int jump_probe(void);

int main()
{
    auto n = wasm_i32x4_splat(jump_probe());
    try {
        throw wasm_i32x4_extract_lane(n, 0);
    } catch (int value) {
        if (value != 7) {
            return 1;
        }
    }

    EmscriptenWebGLContextAttributes attributes;
    emscripten_webgl_init_context_attributes(&attributes);
    attributes.majorVersion = 2;
    auto context = emscripten_webgl_create_context("#canvas", &attributes);
    if (context <= 0 || emscripten_webgl_make_context_current(context) != EMSCRIPTEN_RESULT_SUCCESS) {
        return 2;
    }

    glClearColor(1, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    unsigned char rgba[4] = {};
    glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
    const auto* device = glGetString(GL_RENDERER);
    if (device == nullptr || glGetError() != GL_NO_ERROR) {
        emscripten_webgl_destroy_context(context);
        return 3;
    }
    std::printf("SKIA_PROBE WebGL2 %02x%02x%02x%02x %s\n", rgba[0], rgba[1], rgba[2], rgba[3],
                reinterpret_cast<const char*>(device));
    emscripten_webgl_destroy_context(context);
    return 0;
}
