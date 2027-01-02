/* Linux test-only write fault. Match only the requested output's AtomicFile
 * staging descriptor; driver/cache writes and all other outputs pass through. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int is_staging_fd(int fd, const char *output) {
    const char *name = strrchr(output, '/');
    if (!name) return 0;
    char prefix[PATH_MAX], link[64], path[PATH_MAX];
    int length = snprintf(prefix, sizeof(prefix), "%.*s/.%s.blood-tmp-%ld-",
                          (int)(name - output), output, name + 1, (long)getpid());
    if (length < 0 || (size_t)length >= sizeof(prefix)) return 0;
    snprintf(link, sizeof(link), "/proc/self/fd/%d", fd);
    ssize_t n = readlink(link, path, sizeof(path) - 1);
    if (n <= length || (size_t)n >= sizeof(path) - 1) return 0;
    path[n] = '\0';
    return strncmp(path, prefix, (size_t)length) == 0 &&
           strspn(path + length, "0123456789") == (size_t)(n - length);
}

ssize_t write(int fd, const void *buffer, size_t size) {
    int saved_errno = errno;
    ssize_t (*real_write)(int, const void *, size_t) = dlsym(RTLD_NEXT, "write");
    if (!real_write) _exit(125);
    const char *output = getenv("BF_TEST_WRITE_OUTPUT");
    const char *after = getenv("BF_TEST_WRITE_AFTER");
    if (fd > STDERR_FILENO && size && output && after && is_staging_fd(fd, output)) {
        off_t offset = lseek(fd, 0, SEEK_CUR);
        long long boundary = strtoll(after, NULL, 10);
        if (offset >= 0 && offset >= boundary) {
            static _Thread_local int interrupted;
            if (boundary > 0 && offset == boundary && !interrupted) {
                interrupted = 1;
                dprintf(STDERR_FILENO, "write fault: EINTR at %lld\n", (long long)offset);
                errno = EINTR;
                return -1;
            }
            if (boundary > 0 && offset == boundary && size > 7) {
                errno = saved_errno;
                ssize_t written = real_write(fd, buffer, 7);
                if (written > 0) {
                    int write_errno = errno;
                    dprintf(STDERR_FILENO, "write fault: short write at %lld: %zd bytes\n",
                            (long long)offset, written);
                    errno = write_errno;
                }
                return written;
            }
            struct stat st;
            int absent = lstat(output, &st) < 0 && errno == ENOENT;
            dprintf(STDERR_FILENO, "write fault: ENOSPC at %lld (destination %s)\n",
                    (long long)offset, absent ? "absent" : "not absent");
            errno = ENOSPC;
            return -1;
        }
    }
    errno = saved_errno;
    return real_write(fd, buffer, size);
}