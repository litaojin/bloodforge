#ifndef BF_PREVIEW_MATERIAL_H
#define BF_PREVIEW_MATERIAL_H
#include <stdint.h>

#define BF_PREVIEW_TEXTURE_LIMIT 256u
#define BF_PREVIEW_TEXELS_LIMIT (32u * 1024 * 1024)
/* Borrow already-decoded RGB until the material scene is destroyed. Returns
 * the 1-based image ID, not a material ID; zero denotes no texture. */
uint32_t bf_preview_texture_view(uint64_t scene, uint32_t material, const uint8_t **rgb, int *w, int *h);
uint32_t bf_preview_image_view(uint64_t scene, uint32_t index, const uint8_t **rgb, int *w, int *h);
#endif
