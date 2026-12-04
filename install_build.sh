#!/usr/bin/env bash
# install_build.sh — installs the Platform L dependencies that are NOT in
# Ubuntu's archive. Run after install_apt.sh (which brings the toolchain and
# -dev packages these builds need), as root:
#
#   sudo bash ./install_build.sh
#
#   wrk2               built from github.com/giltene/wrk2 -> /usr/local/bin/wrk2
#                      (the same source and install path Platform S used)
#   memtier_benchmark  built from github.com/RedisLabs/memtier_benchmark at its
#                      newest release tag, by the README's autoreconf/configure/make
#   olredis            the open-loop redis client of this repo (redis-openloop/client)
#                      -> /usr/local/bin/olredis, with a build stamp
#   otelcol-contrib    upstream release tarball, pinned to 0.161.0 to match
#                      Platform S, into /opt/otelcol (the tarball rather than
#                      the .deb, because the .deb installs and starts a systemd
#                      service — a background collector during every run)
#   docker images      nginx:1.24 (Platform S's image) and redis:7.4, each
#                      fixed to the image id pinned in common/config.env
#                      (pulled by that digest, never by the moving tag)
#
# Each step is skipped if its tool is already installed at the right version,
# so the script is safe to re-run after a partial failure. Build trees go in a
# temp dir that is removed on exit.

set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "run as root: sudo bash $0" >&2; exit 1; }

OTELCOL_VERSION="0.161.0"
OTELCOL_DIR="/opt/otelcol"
# Image names and pinned ids come from common/config.env, the same values the
# preflight checks, so the two cannot drift apart.
LAPTOP_ROOT="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=common/config.env
source "$LAPTOP_ROOT/common/config.env"

BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT
log() { printf '\n=== %s\n' "$*"; }

# Ubuntu 26.04 ships GCC 15, which defaults to C23 and (since GCC 14) turns
# implicit declarations and int/pointer mismatches into errors. Older C such as
# wrk2's bundled LuaJIT may trip on that. A plain build is tried first; only if
# it fails is it retried in gnu11 with those errors downgraded to warnings.
LEGACY_CC="gcc -std=gnu11 -fpermissive"

# ---------- wrk2 ----------
# wrk2 has no --version, and prints its usage with exit status 1. So the usage
# is captured into a variable before grepping: piping it straight into grep
# under `set -o pipefail` fails on that exit 1 even when the text matches.
has_rate_flag() { local u; u="$("$1" 2>&1 || true)"; [[ "$u" == *"-R, --rate"* ]]; }

# Help text is not enough: on new binutils, LuaJIT 2.0's `luajit -b` emits an
# ELF bytecode.o that ld calls corrupt ("string table [3] is corrupt") yet still
# links, and the bad object only shows at run time, when wrk's Lua script loads.
# So the binary has to drive a real request against a throwaway local server.
WRK2_TEST_PORT=18089
wrk2_works() {  # wrk2_works BINARY
  local srv out
  python3 -m http.server "$WRK2_TEST_PORT" --bind 127.0.0.1 --directory "$BUILD" >/dev/null 2>&1 &
  srv=$!
  sleep 1
  out="$("$1" -t1 -c1 -d2s -R10 "http://127.0.0.1:$WRK2_TEST_PORT/" 2>&1 || true)"
  kill "$srv" 2>/dev/null; wait "$srv" 2>/dev/null || true
  [[ "$out" == *"Requests/sec"* ]] || { echo "$out" | tail -5; return 1; }
}

# wrk2 vendors an old Redis ae.c whose aeProcessEvents mis-computes the epoll
# timeout for a timer that is already overdue: tv_sec goes to -1 and is clamped
# to 0, but tv_usec keeps (when_ms + 1000 - now_ms) * 1000, so the thread sleeps
# up to ~1 s instead of firing the timer. That is the ~1.00 s stall (stall
# diagnostic run 3: 31 of 31 long off-CPU sleeps were 998-1000 ms in ep_poll).
# The fix zeroes both fields once tv_sec goes negative, as later Redis does.
# A stamp file marks a patched install, so an unpatched wrk2 is rebuilt.
WRK2_STAMP=/usr/local/share/wrk2-ae-timeout-fix
patch_ae() {  # patch_ae WRK2_SRC_DIR
  local f="$1/src/ae.c"
  perl -0pi -e 's/if \(tvp->tv_sec < 0\) tvp->tv_sec = 0;/if (tvp->tv_sec < 0) { tvp->tv_sec = 0; tvp->tv_usec = 0; }/' "$f"
  grep -q 'tvp->tv_sec = 0; tvp->tv_usec = 0; }' "$f" || {
    echo "ae.c timeout clamp not found; wrk2 source changed. Relevant lines:" >&2
    grep -n 'tv_sec\|tv_usec' "$f" >&2; exit 1; }
  echo "ae.c patched: overdue timers now give a zero epoll timeout"
}

if [[ -f "$WRK2_STAMP" ]] && command -v wrk2 >/dev/null 2>&1 && has_rate_flag wrk2 && wrk2_works wrk2; then
  log "wrk2 already installed and working: $(command -v wrk2)"
else
  log "building wrk2"
  W="$BUILD/wrk2"
  git clone --depth 1 https://github.com/giltene/wrk2.git "$W"
  echo "wrk2 commit: $(git -C "$W" rev-parse HEAD)"
  patch_ae "$W"
  if ! make -C "$W" -j"$(nproc)"; then
    log "plain build failed; retrying with CC='$LEGACY_CC'"
    make -C "$W" clean || true
    make -C "$W" -j"$(nproc)" CC="$LEGACY_CC"
  fi
  if ! wrk2_works "$W/wrk"; then
    # Fallback for the bad-ELF case: have the bundled luajit write the
    # bytecode as C source instead, compile that with the system compiler, and
    # relink. Same script, same exported luaJIT_BC_wrk symbol; only the object
    # file is produced by gcc rather than by LuaJIT's ELF writer.
    log "wrk2 built but does not run; regenerating bytecode.o via C source"
    (cd "$W/deps/luajit/src" && ./luajit -b "$W/src/wrk.lua" "$W/obj/bytecode.c")
    gcc -c "$W/obj/bytecode.c" -o "$W/obj/bytecode.o"
    rm -f "$W/wrk"
    make -C "$W"
    wrk2_works "$W/wrk" || { echo "wrk2 still fails its run test" >&2; exit 1; }
  fi
  install -m 0755 "$W/wrk" /usr/local/bin/wrk2
  mkdir -p "$(dirname "$WRK2_STAMP")"
  echo "$(git -C "$W" rev-parse HEAD) ae.c overdue-timer fix" > "$WRK2_STAMP"
fi
has_rate_flag wrk2 || { echo "installed wrk2 has no -R option" >&2; exit 1; }
echo "wrk2 OK ($(command -v wrk2)): constant-rate test request succeeded"

# ---------- memtier_benchmark ----------
if command -v memtier_benchmark >/dev/null 2>&1; then
  log "memtier_benchmark already installed: $(memtier_benchmark --version 2>&1 | head -1)"
else
  log "building memtier_benchmark"
  # Newest release tag (x.y.z), so the build is a named version, not whatever
  # is on master today.
  TAG="$(git ls-remote --tags --refs https://github.com/RedisLabs/memtier_benchmark.git \
        | sed 's|.*refs/tags/||' | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1)"
  [[ -n "$TAG" ]] || { echo "could not find a memtier release tag" >&2; exit 1; }
  echo "memtier tag: $TAG"
  git clone --depth 1 --branch "$TAG" https://github.com/RedisLabs/memtier_benchmark.git "$BUILD/memtier"
  (
    cd "$BUILD/memtier"
    autoreconf -ivf
    ./configure
    if ! make -j"$(nproc)"; then
      echo "plain build failed; retrying with CC='$LEGACY_CC'"
      make clean || true
      ./configure CC="$LEGACY_CC"
      make -j"$(nproc)"
    fi
    make install
  )
fi
memtier_benchmark --version 2>&1 | head -1

# ---------- olredis (open-loop redis client, this repo) ----------
# redis-openloop/client/olredis.c -> /usr/local/bin/olredis. Plain gcc first,
# then the gnu11 -fpermissive fallback (as above). A stamp file records the
# source hash, compiler and flags, so the binary's provenance is traceable: the
# run's provenance file also records the binary's own sha256 (OLREDIS_SHA256).
OLREDIS_STAMP=/usr/local/share/olredis-build
OLREDIS_SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/redis-openloop/client"
OLREDIS_SRC_SHA="$(sha256sum "$OLREDIS_SRC/olredis.c" | cut -d' ' -f1)"
olredis_works() {  # a real schedule and percentile run, no server needed
  [[ "$("$1" --dry-schedule --rate 100 --duration 2 2>&1)" == *'"sends": 200'* ]]
}
if [[ -f "$OLREDIS_STAMP" ]] && grep -q "source_sha256=$OLREDIS_SRC_SHA" "$OLREDIS_STAMP" \
   && [[ -x /usr/local/bin/olredis ]] && olredis_works /usr/local/bin/olredis; then
  log "olredis already installed and current: /usr/local/bin/olredis"
else
  log "building olredis"
  O="$BUILD/olredis"; mkdir -p "$O"; cp "$OLREDIS_SRC/olredis.c" "$OLREDIS_SRC/Makefile" "$O/"
  OL_CC="gcc"
  if ! make -C "$O" CC="$OL_CC" CFLAGS="-O2 -Wall -Wextra"; then
    echo "plain build failed; retrying with CC='$LEGACY_CC'"
    make -C "$O" clean || true
    OL_CC="$LEGACY_CC"
    make -C "$O" CC="$OL_CC" CFLAGS="-O2 -Wall -Wextra"
  fi
  olredis_works "$O/olredis" || { echo "olredis built but fails its schedule test" >&2; exit 1; }
  install -m 0755 "$O/olredis" /usr/local/bin/olredis
  mkdir -p "$(dirname "$OLREDIS_STAMP")"
  {
    echo "source_sha256=$OLREDIS_SRC_SHA"
    echo "binary_sha256=$(sha256sum /usr/local/bin/olredis | cut -d' ' -f1)"
    echo "compiler=$OL_CC ($($OL_CC --version | head -1))"
    echo "cflags=-O2 -Wall -Wextra"
  } > "$OLREDIS_STAMP"
fi
olredis_works /usr/local/bin/olredis || { echo "installed olredis fails its schedule test" >&2; exit 1; }
echo "olredis OK (/usr/local/bin/olredis): $(sha256sum /usr/local/bin/olredis | cut -c1-16)…"

# ---------- otelcol-contrib ----------
OTELCOL_BIN="$OTELCOL_DIR/otelcol-contrib"
if [[ -x "$OTELCOL_BIN" ]] && [[ "$("$OTELCOL_BIN" --version 2>&1 || true)" == *"$OTELCOL_VERSION"* ]]; then
  log "otelcol-contrib $OTELCOL_VERSION already at $OTELCOL_BIN"
else
  log "installing otelcol-contrib $OTELCOL_VERSION into $OTELCOL_DIR"
  BASE="https://github.com/open-telemetry/opentelemetry-collector-releases/releases/download/v${OTELCOL_VERSION}"
  TGZ="otelcol-contrib_${OTELCOL_VERSION}_linux_amd64.tar.gz"
  curl -fsSL --retry 3 -o "$BUILD/$TGZ" "$BASE/$TGZ"
  # Verify against the release's per-file checksum. Releases ship no combined
  # checksums file; each artifact has its own "<artifact>.sha256" (signed via
  # a matching .sha256.sigstore.json). Its first field is the hex digest. A
  # missing .sha256 is reported; a mismatch aborts.
  GOT="$(sha256sum "$BUILD/$TGZ" | cut -d' ' -f1)"
  echo "tarball sha256: $GOT"
  if curl -fsSL --retry 3 -o "$BUILD/$TGZ.sha256" "$BASE/$TGZ.sha256"; then
    WANT="$(grep -oE '[0-9a-f]{64}' "$BUILD/$TGZ.sha256" | head -1)"
    [[ "$GOT" == "$WANT" ]] || { echo "sha256 MISMATCH: got $GOT, release says $WANT" >&2; exit 1; }
    echo "sha256 matches $BASE/$TGZ.sha256"
  else
    echo "WARNING: $BASE/$TGZ.sha256 not found; tarball not verified"
  fi
  tar -xzf "$BUILD/$TGZ" -C "$BUILD" otelcol-contrib
  install -d "$OTELCOL_DIR"
  install -m 0755 "$BUILD/otelcol-contrib" "$OTELCOL_BIN"
fi
"$OTELCOL_BIN" --version

# ---------- docker images ----------
log "pinning docker images"
# pin_image TAG ID — make TAG point at the pinned image ID. Never `docker pull
# TAG`: upstream moves tags such as redis:7.4 to new builds (2026-11-11, and
# again before 2026-12-04), and the preflight then refuses every run. With
# Docker's containerd image store the image id is the registry digest (the
# 2026-10-13 install log shows the same sha256 for both), so REPO@ID pulls
# exactly the pinned build. A moved tag leaves the old image on disk without a
# tag; if it is still there, it is re-tagged with no network access.
pin_image() {
  local tag=$1 id=$2 got
  if docker image inspect "$id" >/dev/null 2>&1; then
    echo "$tag: pinned image $id is on disk; tagging it"
  else
    echo "$tag: pulling the pinned image ${tag%%:*}@$id"
    docker pull "${tag%%:*}@$id"
  fi
  docker tag "$id" "$tag"
  got=$(docker image inspect --format '{{.Id}}' "$tag")
  if [[ $got != "$id" ]]; then
    echo "ERROR: $tag is $got, not the pinned $id" >&2
    echo "  Do not repin common/config.env without a README timeline entry." >&2
    exit 1
  fi
}
pin_image "$NGINX_IMAGE" "$NGINX_IMAGE_ID"
pin_image "$REDIS_IMAGE" "$REDIS_IMAGE_ID"
docker image inspect --format '{{.RepoTags}} {{.Id}} {{.RepoDigests}}' "$NGINX_IMAGE" "$REDIS_IMAGE"

log "done. re-run: sudo bash ./probe_laptop.sh"
