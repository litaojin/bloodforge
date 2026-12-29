/* White-box harness: use the production decoder with an injected budget. */
#include "../native/beauty.c"
#include <assert.h>
#include <stdio.h>

int main(int argc, char **argv) {
   assert(argc == 3);
   unsigned char src[65536];
   FILE *fp = fopen(argv[2], "rb");
   assert(fp);
   size_t n = fread(src, 1, sizeof src, fp);
   assert(!ferror(fp) && feof(fp));
   fclose(fp);
   uint64_t id = bf_beauty_new();
   assert(id);
   if (!strcmp(argv[1], "budget")) {
      assert(bf_beauty_texture(id, src, n) == 1);
      assert(beauty_texture(id, src, n, 1) == 0 && "one-byte decode budget must reject a valid image");
      if (src[0] == 255) {
         size_t header_only = sizeof(stbi__jpeg) + sizeof(DecodeBlock);
         assert(beauty_texture(id, src, n, header_only) == 0 && "JPEG sample buffers must count against budget");
      }
      assert(bf_beauty_texture(id, src, n) == 2 && "failed decode must not consume a texture slot");
   } else if (!strcmp(argv[1], "truncated")) {
      assert(bf_beauty_texture(id, src, n - 1) == 0 && "incomplete IEND CRC must be rejected");
      assert(bf_beauty_texture(id, src, n - 17) == 0 && "incomplete IDAT payload must be rejected");
      assert(bf_beauty_texture(id, src, n) == 1);
   } else if (!strcmp(argv[1], "subbyte")) {
      assert(bf_beauty_texture(id, src, n) == 1);
      Scene *scene = (Scene *)(uintptr_t)id;
      assert(scene->tex[0].w == 9 && scene->tex[0].h == 1);
      for (int x = 0; x < 9; ++x)
         for (int c = 0; c < 3; ++c)
            assert(scene->tex[0].rgb[3 * x + c] == (x % 2 ? 0 : 255));
   } else if (!strcmp(argv[1], "adam7")) {
      /* One 4096-byte IDAT block and 130 bytes of Adam7 scanlines are
       * simultaneously live. A guessed buffer that must grow will not fit. */
      size_t limit = 4096 + 130 + 2 * sizeof(DecodeBlock);
      assert(beauty_texture(id, src, n, limit) == 1 && "exact Adam7 scanline allocation must fit");
      Scene *scene = (Scene *)(uintptr_t)id;
      assert(scene->tex[0].w == 3 && scene->tex[0].h == 5);
      for (int y = 0; y < 5; ++y)
         for (int x = 0; x < 3; ++x) {
            const unsigned char *rgb = scene->tex[0].rgb + (y * 3 + x) * 3;
            assert(rgb[0] == x + 20 && rgb[1] == y + 40 && rgb[2] == 60);
         }
      assert(beauty_texture(id, src, n, limit - 1) == 0);
   } else {
      assert(0 && "unknown case");
   }
   bf_beauty_free(id);
   return 0;
}
