#pragma once

#include "include/core/SkCanvas.h"
#include "include/core/SkColor.h"
#include "include/core/SkImageInfo.h"
#include "include/core/SkPaint.h"
#include "include/core/SkRect.h"
#include "include/core/SkSurface.h"

#include <array>
#include <cstdint>
inline constexpr int image_size = 4;

inline const char* drawing_header()
{
    return __FILE__;
}

inline int draw(std::array<std::uint32_t, image_size * image_size>& pixels)
{
    const auto info = SkImageInfo::MakeN32Premul(image_size, image_size);
    const auto surface = SkSurfaces::Raster(info);
    if (!surface)
        return 1;

    auto* canvas = surface->getCanvas();
    canvas->clear(SK_ColorBLUE);
    SkPaint paint;
    paint.setColor(SK_ColorGREEN);
    canvas->drawRect(SkRect::MakeXYWH(1, 1, 2, 2), paint);
    if (!surface->readPixels(info, pixels.data(), info.minRowBytes(), 0, 0)
        || pixels[0] != SK_ColorBLUE || pixels[5] != SK_ColorGREEN)
        return 2;

    return 0;
}
