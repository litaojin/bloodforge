// Linux test shim: report a delayed EIO only after closing the real staging fd.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

int close(int fd) {
    int saved_errno = errno;
    int (*real_close)(int) = dlsym(RTLD_NEXT, "close");
    if (!real_close) _exit(125);

    const char *prefix = getenv("BLOODFORGE_TEST_DEPTH_STAGING_PREFIX");
    const char *output = getenv("BLOODFORGE_TEST_DEPTH_OUTPUT");
    char fd_path[64], path[PATH_MAX];
    snprintf(fd_path, sizeof(fd_path), "/proc/self/fd/%d", fd);
    ssize_t len = readlink(fd_path, path, sizeof(path) - 1);
    int staging = 0;
    if (prefix && output && len > 0) {
        path[len] = '\0';
        staging = strncmp(path, prefix, strlen(prefix)) == 0;
    }

    errno = saved_errno;
    int result = real_close(fd);
    if (!staging || result != 0) return result;

    // Record whether the CLI made the artifact visible before detecting EIO.
    struct stat st;
    const char *receipt = lstat(output, &st) < 0 && errno == ENOENT
        ? "injected staging close EIO (destination absent)\n"
        : "injected staging close EIO (destination not absent)\n";
    (void)write(STDERR_FILENO, receipt, strlen(receipt));
    errno = EIO;
    return -1;
}