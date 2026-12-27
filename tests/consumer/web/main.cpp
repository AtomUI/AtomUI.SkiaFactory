#include "include/core/SkCanvas.h"
#include "include/core/SkColorSpace.h"
#include "include/core/SkSurface.h"
#include "include/gpu/ganesh/GrBackendSurface.h"
#include "include/gpu/ganesh/GrDirectContext.h"
#include "include/gpu/ganesh/SkSurfaceGanesh.h"
#include "include/gpu/ganesh/gl/GrGLBackendSurface.h"
#include "include/gpu/ganesh/gl/GrGLDirectContext.h"
#include "include/gpu/ganesh/gl/GrGLTypes.h"
#include <GLES3/gl3.h>
#include <emscripten/html5.h>
#include <cstdio>

extern "C" int jump_probe();

int main() {
    try {
        throw jump_probe();
    } catch (int value) {
        if (value != 7) return 1;
    }
    EmscriptenWebGLContextAttributes options;
    emscripten_webgl_init_context_attributes(&options);
    options.majorVersion = 2;
    options.stencil = true;
    options.antialias = false;
    const auto context = emscripten_webgl_create_context("#canvas", &options);
    if (context <= 0 || emscripten_webgl_make_context_current(context) != EMSCRIPTEN_RESULT_SUCCESS)
        return 2;
    auto gpu = GrDirectContexts::MakeGL();
    if (!gpu) return 3;
    GrGLFramebufferInfo info{};
    info.fFormat = GL_RGBA8;
    auto target = GrBackendRenderTargets::MakeGL(256, 256, 0, 8, info);
    auto surface = SkSurfaces::WrapBackendRenderTarget(gpu.get(), target, kBottomLeft_GrSurfaceOrigin,
        kRGBA_8888_SkColorType, nullptr, nullptr);
    if (!surface) return 4;
    surface->getCanvas()->clear(SK_ColorRED);
    gpu->flushAndSubmit();
    unsigned char rgba[4]{};
    glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
    const auto* renderer = glGetString(GL_RENDERER);
    if (!renderer || glGetError() != GL_NO_ERROR || rgba[0] != 255 || rgba[1] || rgba[2] || rgba[3] != 255)
        return 5;
    std::printf("SKIA_PROBE WebGL2 ff0000ff %s\n", reinterpret_cast<const char*>(renderer));
    return 0;
}
