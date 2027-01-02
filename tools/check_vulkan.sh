#!/usr/bin/env bash
# Shared standalone verification entry point for CI and local Linux x86-64.
set -euo pipefail
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$source_dir"
: "${1:?supply a new absolute receipt directory}"
[[ $1 == /* ]]
umask 077
mkdir -- "$1"
root=$(realpath "$1")
compiler=${BLOOD_CC:-$(command -v clang)}
blood_exe=$(realpath "$(command -v blood)")
version=$("$blood_exe" --version)
read -r name installed _ <<< "$version"
[[ $name == blood && $installed == "${BLOOD_CI_VERSION:-0.0.26}" ]] || {
  printf 'Unexpected Blood version: %s\n' "$version" >&2
  exit 1
}
printf '%s\n' "$version"
"$compiler" --version
valid_manifest() {
  [[ $1 == /* && $1 != *:* && $1 != *$'\n'* && -f $1 && -r $1 && -s $1 ]]
}
if [[ ${BLOODFORGE_TEST_VULKAN_SINGLE_ICD+x} ]]; then
  # Explicit opt-in for a non-package layout; supply one known software ICD.
  icd=$BLOODFORGE_TEST_VULKAN_SINGLE_ICD
  if ! valid_manifest "$icd"; then
    printf 'Software Vulkan ICD: set BLOODFORGE_TEST_VULKAN_SINGLE_ICD to one nonempty, readable absolute manifest path.\n' >&2
    exit 1
  fi
else
  manifests=()
  if files=$(dpkg-query -L mesa-vulkan-drivers:amd64 2>/dev/null); then
    while IFS= read -r candidate; do
      case "$candidate" in
        /*/vulkan/icd.d/lvp_icd.json|/*/vulkan/icd.d/lvp_icd.x86_64.json)
          if valid_manifest "$candidate"; then manifests+=("$candidate"); fi ;;
      esac
    done <<< "$files"
  fi
  if [[ ${#manifests[@]} != 1 ]]; then
    printf 'Software Vulkan ICD: expected one readable lavapipe manifest from mesa-vulkan-drivers:amd64; install the package or explicitly set BLOODFORGE_TEST_VULKAN_SINGLE_ICD.\n' >&2
    exit 1
  fi
  icd=${manifests[0]}
fi
printf 'Software Vulkan ICD: %s\n' "$icd"
loader=${BLOODFORGE_TEST_REAL_VULKAN_LOADER:-/usr/lib/x86_64-linux-gnu/libvulkan.so.1}
test -r "$loader"
for tool in ffmpeg ffprobe readelf strace ldd; do command -v "$tool"; done
export BLOODFORGE_TEST_NO_LOADER_SANDBOX=${BLOODFORGE_TEST_NO_LOADER_SANDBOX-bwrap}
printf 'No-loader sandbox: %s\n' "$BLOODFORGE_TEST_NO_LOADER_SANDBOX"
case "$BLOODFORGE_TEST_NO_LOADER_SANDBOX" in
  docker) docker version --format '{{.Server.Version}}' ;;
  bwrap) bwrap --unshare-all --ro-bind / / /bin/true ;;
  *) printf 'No-loader sandbox must be docker or bwrap.\n' >&2; exit 1 ;;
esac
build() {
  local lane="$1" source="$2"; shift 2
  mkdir -p "$lane/home" "$lane/tmp" "$lane/product"
  HOME="$lane/home" XDG_CACHE_HOME="$lane/home/.cache" TMPDIR="$lane/tmp" \
    BLOOD_CC="$compiler" make -C "$source" vulkan \
    BLOOD="$blood_exe" VULKAN_EXE="$lane/product/bloodforge" "$@"
  test "$(printf '%s\n' "$lane/product/"*)" = "$lane/product/bloodforge"
}
mkdir -p "$root/independent/source"
cp -a Makefile core tools "$root/independent/source/"
build "$root/primary" "$source_dir"
build "$root/independent" "$root/independent/source"
primary=$root/primary/product/bloodforge
independent=$root/independent/product/bloodforge
cmp "$primary" "$independent"
sha256sum "$primary" "$independent"
build "$root/retile" "$source_dir" VULKAN_CPPFLAGS="${VULKAN_CPPFLAGS:-} -DBF_VKF_TILE_ROWS=9"
export BLOODFORGE_CORE="$primary" BLOODFORGE_TEST_VULKAN_LAYOUT=embedded
export BLOODFORGE_TEST_VULKAN_SINGLE_REBUILD="$independent"
export BLOODFORGE_TEST_VULKAN_SINGLE_RETILE="$root/retile/product/bloodforge"
export BLOODFORGE_TEST_VULKAN_SINGLE_ICD="$icd" BLOODFORGE_TEST_VULKAN_ICD="$icd"
export BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD="$icd" BLOODFORGE_TEST_REAL_VULKAN_LOADER="$loader"
unset VK_ADD_DRIVER_FILES
export VK_DRIVER_FILES="$icd" VK_ICD_FILENAMES="$icd"
python3 -m unittest discover -s core/tests -p 'test_vulkan_*.py' -v
python3 -m unittest discover -s core/tests -p test_capabilities.py -v
