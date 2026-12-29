# Vendored image decoder

`stb_image.h` is stb_image v2.30 from upstream commit
[`5c205738c191bcb0abc65c4febfa9bd25ff35234`](https://github.com/nothings/stb/blob/5c205738c191bcb0abc65c4febfa9bd25ff35234/stb_image.h).
The upstream notices and license text remain in the header. Keep these local
changes when updating it:

- Memory-backed PNG parsing checks the chunk header, payload and CRC field fit
  in the input before consuming the chunk or growing IDAT storage. This checks
  the CRC field's presence, not its checksum.
- PNG inflate uses a fixed buffer sized to the IHDR dimensions, channel count,
  bit depth and interlace method. It sums the rounded row byte counts plus one
  filter byte per row in each nonempty Adam7 pass. Extra inflated bytes
  (including nonstandard padding upstream accepted) are rejected. Stored
  DEFLATE block bounds use remaining-length comparisons before forming pointers.
- JPEG can charge the padded image area before each entropy scan via
  `STBI_JPEG_SCAN_BUDGET`, including for progressive images with repeated scans.

`beauty.c` enables PNG/JPEG only and caps live stb heap requests per decode at
336 MiB, including output, allocator bookkeeping, and both blocks during a
resize. This is not a process-wide memory limit. The prior limits still apply:
32 MiB of packed input and 16 Mi pixels per texture, 8192 pixels per axis, and
32 Mi pixels / 256 textures retained per scene. Rejected textures do not use a
scene slot or pixel quota. Color video separately caps the whole job at 256
decode attempts, 128 MiB of attempted packed input, and 128 Mi pixel-work
units (image area before full decode, plus padded area per JPEG entropy scan).
Decode errors do not refund those charges. Work-limit rejections use the same
untextured fallback as other rejected textures. Snapshots and beauty retain
the per-image and retained-texture limits without the video work quota.
