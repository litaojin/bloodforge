#!/usr/bin/env bash
# Install one pinned Linux fixture author and print only its executable path.
set -euo pipefail

version="$1" digest="$2" cache_dir="$3"
: "${RUNNER_TEMP:?set the runner scratch directory}"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$digest" =~ ^[a-f0-9]{64}$ ]] || {
  printf 'Invalid Blender version or SHA-256 pin\n' >&2
  exit 1
}

stem="blender-$version-linux-x64"
archive="$stem.tar.xz"
cached="$cache_dir/$archive"
mkdir -p -- "$cache_dir"
test ! -L "$cache_dir"

verified() {
  [[ -f "$1" && ! -L "$1" ]] &&
    printf '%s  %s\n' "$digest" "$1" | sha256sum --check --strict - >&2
}

download='' install_dir=''
cleanup() {
  if [[ -n "$download" ]]; then rm -f -- "$download"; fi
  if [[ -n "$install_dir" ]]; then rm -rf -- "$install_dir"; fi
}
trap cleanup EXIT

if verified "$cached"; then
  printf 'Using verified Blender %s cached archive\n' "$version" >&2
  input="$cached"
else
  if [[ -e "$cached" || -L "$cached" ]]; then
    printf 'Discarding invalid Blender %s cached archive\n' "$version" >&2
    rm -f -- "$cached"
  fi
  download=$(mktemp "$cache_dir/.$archive.XXXXXX")
  path="release/Blender${version%.*}/$archive"
  # Bound retries for transient transport failures; HTTP 403 goes straight to fallback.
  curl_opts=(--disable --proto '=https' --proto-redir '=https' --fail --silent --show-error
             --location --max-redirs 5 --connect-timeout 15 --max-time 120
             --retry 1 --retry-delay 2 --retry-max-time 15)
  printf 'Downloading %s from download.blender.org\n' "$archive" >&2
  if curl "${curl_opts[@]}" "https://download.blender.org/$path" -o "$download"; then
    :
  else
    curl_status=$?
    case "$curl_status" in
      # DNS/connect, HTTP/2, partial transfer, HTTP refusal, timeout, empty reply, send/receive.
      5|6|7|16|18|22|28|52|55|56|92) ;;
      *) exit "$curl_status" ;; # Local, TLS, and other failures are terminal.
    esac
    # Blender-listed mirror: https://projects.blender.org/infrastructure/mirror/wiki
    printf 'Blender origin unavailable for %s; trying the UC Berkeley OCF mirror\n' "$archive" >&2
    rm -f -- "$download"
    curl "${curl_opts[@]}" "https://mirrors.ocf.berkeley.edu/blender/$path" -o "$download"
  fi
  # A successful HTTP transfer with wrong bytes is an integrity failure, not a retry signal.
  verified "$download"
  input="$download"
fi

install_dir=$(mktemp -d "$RUNNER_TEMP/blender-lts.XXXXXX")
tar -xJf "$input" -C "$install_dir"
blender="$install_dir/$stem/blender"
if [[ ! -f "$blender" || ! -x "$blender" ]]; then
  printf 'Missing Blender %s executable in verified archive\n' "$version" >&2
  exit 1
fi
if [[ -n "$download" ]]; then
  mv -fT -- "$download" "$cached"
  download=''
fi
printf '%s\n' "$blender"
install_dir=''
