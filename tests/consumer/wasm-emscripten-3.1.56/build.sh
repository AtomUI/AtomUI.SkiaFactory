#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
emcc --version | grep -F ' 3.1.56'
flags=(-msimd128 -sSUPPORT_LONGJMP=wasm)
emcc "${flags[@]}" -c jump.c -o jump.o
emcc "${flags[@]}" -c workload_sjlj.c -o workload_sjlj.o
em++ "${flags[@]}" -std=c++20 -fwasm-exceptions -I../../include/skia \
  -DSK_GL -DSK_GANESH -DSK_ASSUME_WEBGL=1 -DSK_FORCE_8_BYTE_ALIGNMENT -DSKVX_DISABLE_SIMD \
  main.cpp jump.o workload_sjlj.o ../../out/Release-wasm-emscripten-3.1.56/*.a \
  -sMIN_WEBGL_VERSION=2 -sMAX_WEBGL_VERSION=2 -sALLOW_MEMORY_GROWTH=1 -sEXIT_RUNTIME=1 -o drawing.js
