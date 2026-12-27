// LLVM's Wasm SjLj ABI in the .NET 10 wasm-tools workload.
// See https://github.com/dotnet/runtime/issues/129266.
// The 3.1.56 runtime supplies __wasm_longjmp. The compiler stores the
// invocation identifier and the nonzero continuation label in jmp_buf.
#include <emscripten/version.h>
#include <setjmp.h>
#include <stdint.h>
#include <string.h>

#if !defined(__wasm32__) || __EMSCRIPTEN_major__ != 3 || __EMSCRIPTEN_minor__ != 1 || __EMSCRIPTEN_tiny__ != 56
#error "This helper is specific to the Emscripten 3.1.56 workload"
#endif

_Static_assert(sizeof(jmp_buf) >= 2 * sizeof(uint32_t), "jmp_buf cannot hold a wasm32 continuation");

void __wasm_setjmp(void *storage, uint32_t destination, void *invocation)
{
    const uint32_t words[2] = {(uintptr_t)invocation, destination};
    if (!invocation || !destination)
        __builtin_trap();
    memcpy(storage, words, sizeof words);
}

uint32_t __wasm_setjmp_test(void *storage, void *invocation)
{
    uint32_t words[2];
    memcpy(words, storage, sizeof words);
    if (!invocation || !words[1])
        __builtin_trap();
    return words[0] == (uintptr_t)invocation ? words[1] : 0;
}
