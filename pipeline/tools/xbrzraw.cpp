// Thin raw-RGBA wrapper around Zenju's xBRZ (GPL-3.0 external tool).
// Protocol: stdin = int32 width, int32 height, then width*height RGBA bytes.
//           stdout = int32 scaled_width, int32 scaled_height, then RGBA bytes.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include "xbrz.h"

int main(int argc, char** argv) {
    if (argc != 2) {
        std::fprintf(stderr, "usage: xbrzraw <factor 2..6>\n");
        return 2;
    }
    int factor = std::atoi(argv[1]);
    if (factor < 2 || factor > 6) {
        std::fprintf(stderr, "factor must be 2..6\n");
        return 2;
    }
    int32_t w = 0, h = 0;
    if (std::fread(&w, 4, 1, stdin) != 1 || std::fread(&h, 4, 1, stdin) != 1) {
        std::fprintf(stderr, "short input header\n");
        return 1;
    }
    if (w <= 0 || h <= 0 || (int64_t)w * h > 100000000) {
        std::fprintf(stderr, "bad dimensions\n");
        return 1;
    }
    std::vector<uint8_t> rgba((size_t)w * h * 4);
    if (std::fread(rgba.data(), 1, rgba.size(), stdin) != rgba.size()) {
        std::fprintf(stderr, "short input pixels\n");
        return 1;
    }
    std::vector<uint32_t> src((size_t)w * h);
    for (size_t i = 0; i < src.size(); i++) {
        uint32_t r = rgba[4 * i], g = rgba[4 * i + 1], b = rgba[4 * i + 2], a = rgba[4 * i + 3];
        src[i] = (a << 24) | (r << 16) | (g << 8) | b;
    }
    int ow = w * factor, oh = h * factor;
    std::vector<uint32_t> dst((size_t)ow * oh);
    xbrz::scale(factor, src.data(), dst.data(), w, h, xbrz::ColorFormat::ARGB);
    int32_t ow32 = ow, oh32 = oh;
    std::fwrite(&ow32, 4, 1, stdout);
    std::fwrite(&oh32, 4, 1, stdout);
    std::vector<uint8_t> out((size_t)ow * oh * 4);
    for (size_t i = 0; i < dst.size(); i++) {
        uint32_t p = dst[i];
        out[4 * i] = (p >> 16) & 0xFF;
        out[4 * i + 1] = (p >> 8) & 0xFF;
        out[4 * i + 2] = p & 0xFF;
        out[4 * i + 3] = (p >> 24) & 0xFF;
    }
    std::fwrite(out.data(), 1, out.size(), stdout);
    return 0;
}
