#ifndef BF_VULKAN_RUNTIME_H
#define BF_VULKAN_RUNTIME_H

#include <stddef.h>

/* GCC/Clang on Linux support the POSIX dlsym function-pointer conversion. */
void *bf_vk_loader(char *info, size_t size);
void bf_vk_quarantine(void);
int bf_vk_is_quarantined(void);

#endif
