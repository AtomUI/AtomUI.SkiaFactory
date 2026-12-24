#include <setjmp.h>

int jump_probe(void)
{
    jmp_buf env;
    if (!setjmp(env)) {
        longjmp(env, 7);
    }
    return 7;
}
