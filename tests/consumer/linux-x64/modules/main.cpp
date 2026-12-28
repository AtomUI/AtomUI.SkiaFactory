#include "include/codec/SkJpegDecoder.h"
#include "include/core/SkCanvas.h"
#include "include/core/SkData.h"
#include "include/core/SkDocument.h"
#include "include/core/SkFontMgr.h"
#include "include/core/SkImageInfo.h"
#include "include/core/SkPixmap.h"
#include "include/core/SkStream.h"
#include "include/core/SkString.h"
#include "include/core/SkSurface.h"
#include "include/docs/SkPDFDocument.h"
#include "include/encode/SkJpegEncoder.h"
#include "include/encode/SkPngEncoder.h"
#include "include/ports/SkFontMgr_data.h"
#include "include/ports/SkFontScanner_FreeType.h"
#include "modules/skottie/include/Skottie.h"
#include "modules/skparagraph/include/FontCollection.h"
#include "modules/skparagraph/include/Paragraph.h"
#include "modules/skparagraph/include/ParagraphBuilder.h"
#include "modules/skparagraph/include/ParagraphStyle.h"
#include "modules/skparagraph/include/TextStyle.h"
#include "modules/skunicode/include/SkUnicode_icu.h"
#include "modules/svg/include/SkSVGDOM.h"

#include <array>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace {

void check(bool ok, const char* diagnostic)
{
    if (!ok)
        throw std::runtime_error(diagnostic);
}

void test_pdf()
{
    SkDynamicMemoryWStream output;
    SkPDF::Metadata metadata;
    metadata.jpegDecoder = [](sk_sp<const SkData> data) {
        return SkJpegDecoder::Decode(std::move(data), nullptr);
    };
    metadata.jpegEncoder = [](SkWStream* dst, const SkPixmap& pixels, int quality) {
        SkJpegEncoder::Options options;
        options.fQuality = quality;
        return SkJpegEncoder::Encode(dst, pixels, options);
    };
    auto document = SkPDF::MakeDocument(&output, metadata);
    check(document != nullptr, "PDF initialization failed");
    auto* page = document->beginPage(16, 16);
    check(page != nullptr, "PDF page initialization failed");
    page->clear(SK_ColorBLUE);
    document->endPage();
    document->close();
    auto bytes = output.detachAsData();
    check(bytes->size() > 32 && std::memcmp(bytes->data(), "%PDF-", 5) == 0,
          "PDF header or payload is missing");
}

void test_text(const char* font, SkCanvas* canvas)
{
    auto bytes = SkData::MakeFromFileName(font);
    check(bytes && SkFontScanner_Make_FreeType() != nullptr, "FreeType font input unavailable");
    sk_sp<SkData> fonts[] = {bytes};
    auto manager = SkFontMgr_New_Custom_Data(fonts);
    check(manager && manager->countFamilies() > 0, "FreeType did not load the font");
    SkString family;
    manager->getFamilyName(0, &family);
    auto collection = sk_make_sp<skia::textlayout::FontCollection>();
    collection->setDefaultFontManager(manager, family.c_str());
    auto unicode = SkUnicodes::ICU::Make();
    check(unicode != nullptr, "ICU initialization failed");
    skia::textlayout::ParagraphStyle style;
    skia::textlayout::TextStyle text_style;
    text_style.setFontFamilies({family});
    text_style.setFontSize(16);
    style.setTextStyle(text_style);
    auto builder = skia::textlayout::ParagraphBuilder::make(style, collection, unicode);
    check(builder != nullptr, "SkParagraph shaping initialization failed");
    builder->addText("office caf\xc3\xa9");
    auto paragraph = builder->Build();
    paragraph->layout(160);
    check(paragraph->getLongestLine() > 0 && paragraph->getHeight() > 0,
          "HarfBuzz layout returned no glyph extent");
    paragraph->paint(canvas, 0, 0);
}

void test_svg_and_png(SkSurface* surface)
{
    constexpr std::string_view svg =
        R"(<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16" fill="#00ff00"/></svg>)";
    auto source = SkMemoryStream::MakeDirect(svg.data(), svg.size());
    auto dom = SkSVGDOM::Builder().make(*source);
    check(dom != nullptr, "SVG parse failed");
    surface->getCanvas()->clear(SK_ColorBLACK);
    dom->render(surface->getCanvas());

    SkPixmap pixels;
    check(surface->peekPixels(&pixels) && pixels.getColor(4, 4) == SK_ColorGREEN,
          "SVG pixel did not match");
    auto png = SkPngEncoder::Encode(pixels, {});
    constexpr std::array<unsigned char, 8> signature{0x89, 'P', 'N', 'G', 13, 10, 26, 10};
    check(png && png->size() > signature.size()
          && std::memcmp(png->data(), signature.data(), signature.size()) == 0,
          "PNG signature or payload is missing");
}

void test_animation(SkSurface* surface)
{
    constexpr std::string_view solid = R"({
        "v":"5.7.4","w":16,"h":16,"fr":30,"ip":0,"op":60,
        "layers":[{"ty":1,"ind":1,"ip":0,"op":60,"st":0,"sr":1,
        "sw":16,"sh":16,"sc":"#0000ff","ks":{
        "o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[0,0]},
        "a":{"a":0,"k":[0,0]},"s":{"a":0,"k":[100,100]}}}]})";
    auto animation = skottie::Animation::Make(solid.data(), solid.size());
    check(animation != nullptr && animation->duration() > 0, "Skottie parse failed");
    surface->getCanvas()->clear(SK_ColorBLACK);
    animation->seek(0.5);
    animation->render(surface->getCanvas());
    SkPixmap pixels;
    check(surface->peekPixels(&pixels) && pixels.getColor(4, 4) == SK_ColorBLUE,
          "Skottie pixel did not match");
}

}  // namespace

int main(int argc, char** argv)
try {
    check(argc == 2, "usage: skia-modules <font-file>");
    auto surface = SkSurfaces::Raster(SkImageInfo::MakeN32Premul(16, 16));
    check(surface != nullptr, "raster surface initialization failed");
    test_pdf();
    test_text(argv[1], surface->getCanvas());
    test_svg_and_png(surface.get());
    test_animation(surface.get());
    std::cout << "PDF, PNG, SkParagraph/ICU/HarfBuzz, FreeType, SVG and Skottie passed\n";
}
catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
