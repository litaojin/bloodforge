/* Linux integration test only: a single ENOMEM in the 8×8 RGB8 PNG inflate buffer. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stddef.h>
#include <unistd.h>

void *malloc(size_t bytes) {
    static void *(*real_malloc)(size_t);
    static int injected;
    if (!real_malloc) real_malloc = dlsym(RTLD_NEXT, "malloc");
    /* Eight rows of (filter byte + 24 color bytes), plus DecodeBlock.
     * The subprocess tests also verify this causes a texture fallback in a still. */
    if (!injected && bytes == 8 * (1 + 3*8) + sizeof(max_align_t)) {
        static const char receipt[] = "injected PNG decode malloc ENOMEM\n";
        injected = 1;
        (void)write(STDERR_FILENO, receipt, sizeof receipt - 1);
        errno = ENOMEM;
        return NULL;
    }
    return real_malloc(bytes);
}