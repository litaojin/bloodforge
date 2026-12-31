# Candidate package validation ([#49](https://github.com/litaojin/bloodforge/issues/49))

Unreleased candidates from `b500a3754ff352842eae9f5d853af11923a51e54` (tree `c6fee584a5539683838e4505421f67b0e25044c5`). The target list is the existing v0.7.0 list; those release binaries were not used as candidate evidence. Nothing was released, tagged or uploaded.

| Target | Evidence for the unpacked executable | Remaining gate |
| --- | --- | --- |
| Linux x86-64 | **Native pass.** Ubuntu Base 24.04.4 amd64, glibc 2.39, isolated with Bubblewrap on a Linux x86-64 host. CPU inspection, stills, Beauty, both motion encodes and both absent-encoder controls passed. | No GPU or broader distro claim. |
| Linux ARM64 | **Emulated pass only.** Ubuntu Base 24.04.4 arm64, glibc 2.39, under QEMU user-mode 6.2 in Bubblewrap. ARM64 BloodForge rendered all outputs; the two MP4 routes spawned the isolated **x86-64** FFmpeg, not a native ARM64 encoder. Both absent-encoder controls exited 1 and left no output or staging file, but emitted `ffmpeg stopped accepting preview frames` rather than the native x86-64 `ffmpeg is required for MP4 encoding`. | Native ARM64 clean-runtime execution, native ARM64 FFmpeg and the native missing-encoder diagnostic are unverified. |
| macOS ARM64 | **Cross-build and unpacked archive audit only.** Thin ARM64 Mach-O; deployment target 15.0, SDK field 15.1, `/usr/lib/dyld` and `/usr/lib/libSystem.B.dylib`. The signature metadata marks it ad hoc. | No native macOS execution, `codesign --verify`, Gatekeeper assessment or notarization. Inspection, stills, Beauty and video remain unverified on this target. |

No matching native ARM64 or Apple Silicon test host was accessed: current authorization for this work could not be established. Neither row is a native support claim.

Both Linux lanes checked JSON inspection on Blender 5.2.6 raw and native Zstandard saves, decoded Clay and Color stills (160×96), and decoded a non-uniform Beauty PNG on the tracked `beauty-point.blend` (160×107). The authored location-key fixture moves within both shots and switches saved cameras at frame 4. Both Clay and Color MP4s decoded as H.264, 160×96, six frames, with exact clip-relative timestamps `0, 1/24, …, 5/24` seconds. Marker bounds and inset coverage matched the reopened Blender projection oracle, including across the cut. For each tested mode, raw and Zstandard decoded outputs matched; the two Linux lanes also produced identical decoded RGB for these cases. Fixture SHA-256 values were unchanged. Beauty is a live decode/non-uniformity smoke test, not a path-tracing fidelity oracle. GPU, Metal and new platforms were not part of this gate.

## Archive and build records

Each `bloodforge-candidate-b500a37-<target>.tar.gz` contains one regular `bloodforge` executable (0755, uid/gid 0); no launcher, fixtures, private scenes, encoder, compiler, Python, Blender, or other payload. The inspected executable bytes came from the unpacked archives. The Linux ELFs use their respective system loaders, need only `libm.so.6` and `libc.so.6`, and have no RPATH/RUNPATH or packed relative relocations. The highest versioned GLIBC requirement is `GLIBC_2.35` for both, not a claim that both ran against that baseline. Scans for absolute workstation/build paths and known job prefixes found none; the one remapped source identifier on Linux x86-64 is relative (`BloodForge/…`). These checks complement the clean committed source input; a string scan by itself is not proof of content provenance.

| Target | Executable size (bytes) | Archive SHA-256 |
| --- | ---: | --- |
| `linux-x86_64` | 2447792 | `58f3c3373530e9b76facb58d3343b8943c2eacd2bea8ea95999892771b7f0c99` |
| `linux-arm64` | 1983840 | `6352ba7e3cc366a003a97626bab68b9b0c894a0f15f2a4261a0c34070336e1fd` |
| `macos-arm64` | 1978168 | `2d2cac56260f3b5723dda44c9e642858bf362f047169b99f01bce1f95b854255` |

All builds used Blood 0.0.26 (`9278c48e`, store `33f2e756`) and its default `build` profile without runtime source edits. Linux x86-64 used Clang 18.1.8 on Ubuntu 22.04.5 (glibc 2.35). The two cross-builds used Zig 0.14.1 `zig cc` (Clang 19.1.7) on Linux x86-64. Source `blood check`, `blood lint` and all 31 source tests passed. A separate developer-environment CLI suite against the unpacked x86-64 executable passed 262 tests, with 23 skips. Neither source tests nor that suite substitute for isolated package execution or hosted CI.

## Reproduce locally

Use a new private job directory and a checksum-verified Blood 0.0.26 compiler/standard library on `PATH`. Confirm `blood --version` before building. Use an absolute `JOB` and run the first block from a repository checkout. Do not copy the checkout, ignored files or scene collections into the build input.

```bash
rev=b500a3754ff352842eae9f5d853af11923a51e54
mkdir -p "$JOB"/{source,build,home,cache,config,tmp,dist}
git archive "$rev" > "$JOB/source.tar"
test "$(git get-tar-commit-id < "$JOB/source.tar")" = "$rev"
tar -xf "$JOB/source.tar" -C "$JOB/source"
export SOURCE_DATE_EPOCH=$(git show -s --format=%ct "$rev")
export HOME="$JOB/home" XDG_CACHE_HOME="$JOB/cache" XDG_CONFIG_HOME="$JOB/config" TMPDIR="$JOB/tmp"
```

Set `BLOOD_CC` to a job-local compiler wrapper. For the native x86-64 build use the real Clang 18.1.8 (the handoff environment provides it separately from Blood), passing `-g0`, `-ffile-prefix-map=$JOB/source=BloodForge`, `-ffile-prefix-map=$JOB=BloodForgeBuild` and `-Wl,-z,nopack-relative-relocs` for links, not C compilation. For cross-builds, verify the upstream [Zig 0.14.1 archive](https://ziglang.org/download/) (`zig-x86_64-linux-0.14.1.tar.xz`, SHA-256 `24aeeec8af16c381934a6cd7d95c807a8cb2cf7df9fa40d359aa884195c4716c`). Use a private `ZIG_GLOBAL_CACHE_DIR`; the Zig wrapper applies the same path maps and `-g0` and uses these argument adapters for this Blood revision:

| Target | Blood options | Zig `cc` adapter |
| --- | --- | --- |
| Linux x86-64 | no `--target` | Native Clang as above. |
| Linux ARM64 | `BLOOD_CPU=generic`; `--target aarch64-unknown-linux-gnu` | `-target aarch64-linux-gnu.2.35`. Drop Blood's own `--target=…`, standalone `--` for compiler-generated arguments, and the unsupported `-Wl,--push-state`, `-Wl,--pop-state`, `-Wl,-z,nopack-relative-relocs`; keep `--as-needed` and verify the resulting dependencies and absence of `DT_RELR`. Run bare `zig cc --version` for the one-argument compiler version probe (Zig's Clang probe rejects the glibc-version suffix even though actual compile/link supports it). |
| macOS ARM64 | `--target arm64-apple-macosx15.0` | `-target aarch64-macos.15.0`. Drop Blood's own `--target=…` and standalone `--` for compiler-generated arguments, translate `-mcpu=apple-m1` to `-mcpu=apple_m1`, and omit `-Wl,-no_deduplicate` if supplied. |

Run `blood --db "$JOB/db-$target" build [target options] -o "$JOB/build/$output"` from `$JOB/source/core`. The built basenames for these receipts were `bloodforge`, `arm64` and `macos-arm64`, respectively. Stage a copy named `bloodforge`, then create and verify the archive (GNU tar/gzip):

```bash
mkdir "$JOB/stage-$target"
install -m 0755 "$JOB/build/$output" "$JOB/stage-$target/bloodforge"
a="bloodforge-candidate-${rev:0:7}-$target.tar.gz"
tar --format=ustar --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 --numeric-owner --mode=0755 \
    -C "$JOB/stage-$target" -cf - bloodforge | gzip -n > "$JOB/dist/$a"
(cd "$JOB/dist" && tar -tvzf "$a" && sha256sum "$a")
```

Keep the checksum independently from the transfer and verify it at the destination before extraction. Audit the unpacked executable with `file`, `strings -a`, and `readelf -W -hlVd` (Linux) or `otool -l`/`otool -L` (macOS). Reject workstation-path remnants, unexpected archive entries, and development-runtime dependencies. Keep the CPU and encoder executables separate. A checksum identifies an archive; the recipe is not a promise of bit-identical archives with different toolchains or sysroots.

### Fixture authoring and runtime

Use the official Blender 5.2.6 Linux x86-64 tarball pinned in [CI](../.github/workflows/ci.yml), SHA-256 `cb46b4a3f2cb033e4a1813d024ca5b184bd8738194e5aca8e6d313cd8a4cde4e`. Run Blender only on the authoring side, not in the runtime root:

```bash
mkdir "$JOB/author" "$JOB/author-home"
env -i PATH=/usr/bin:/bin LC_ALL=C HOME="$JOB/author-home" \
  XDG_CONFIG_HOME="$JOB/author-home/config" XDG_CACHE_HOME="$JOB/author-home/cache" \
  XDG_DATA_HOME="$JOB/author-home/data" TMPDIR="$JOB/tmp" \
  "$BLENDER_526" --background --factory-startup --disable-autoexec --threads 2 \
  --python-exit-code 71 --python "$JOB/source/core/tests/fixtures/author_blender_lts.py" \
  -- "$JOB/author" 5.2.6
```

Use a fresh [Ubuntu Base 24.04.4](https://cdimage.ubuntu.com/ubuntu-base/releases/24.04.4/release/) root of the correct architecture. Verify `SHA256SUMS.gpg` over `SHA256SUMS` with the Ubuntu image keyring, then compare the selected archive with that manifest (amd64 `c1e67ef7b17a6300e136118bd1dc04725009cb376c1aad10abcf8cd453628d58`; arm64 `04207713ece899c3740823d33690441ad3a7f0ded1101aca744e2b0f37ac7ff2`). Extract as an unprivileged user into an empty directory with `tar --no-same-owner --exclude='./dev/*' -xzf "$BASE_TARBALL" -C "$ROOT"`. The harness uses Bubblewrap with private namespaces, no network, a read-only root, an unrelated cwd, a cleared environment, synthetic `/dev`, and only one writable output binding. It audits runtime filenames and package inventory before staging. For encoding add only a read-only bind of a static `ffmpeg` with `libx264`. The x86-64 test encoder was FFmpeg 7.0.2-static from the verified `imageio_ffmpeg-0.6.0-py3-none-manylinux2014_x86_64.whl` (SHA-256 `c7e46fcec401dd990405049d2e2f475e2b397779df2519b544b8aab515195282`); extract the binary without installing the wheel. The independent host decoders here were FFmpeg/FFprobe 4.4.2.

```bash
python3 docs/verify-candidate-linux.py "$ARCHIVE" "$ROOT" "$JOB/author" \
  "$JOB/source/core/tests/fixtures/beauty-point.blend" "$STATIC_FFMPEG" "$ARCHIVE_SHA256"
```

On an x86-64 host testing the ARM64 archive under emulation, append `--qemu "$QEMU_AARCH64_STATIC"` and use the host-architecture static encoder. The tested Ubuntu `qemu-user-static` package version was `1:6.2+dfsg-2ubuntu6.32` (amd64 `.deb` SHA-256 `7a714bfa6e67ace04af7110ac28469639cb4194e4d4863f4b23784bd57a13ae5`); extract locally with `dpkg-deb -x`. Do not register a host binfmt handler or count this as native ARM64 coverage. For a native ARM64 run, use the same harness on ARM64 without `--qemu` and supply ARM64 FFmpeg. For macOS, use a clean authorized Apple Silicon environment, verify signature with `codesign --verify --strict --verbose`, and repeat the same inspection, still, Beauty and motion commands from an unrelated directory with the actual unpacked binary. Stage only public fixtures and optional FFmpeg there; decode and compare outside the test environment. Do not alter Gatekeeper or claim notarization from an ad hoc signature.
