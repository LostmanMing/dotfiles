#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
    printf '%s\n' \
        'Usage: install.sh --check | --apply [--source-active-tmux] | --link-only' \
        '--check: inspect sources, installed builds and link collisions without changes.' \
        '--apply: build tmux and Neovim, install minimum Shell tools, then activate.' \
        '--link-only: restore executable links from existing builds; no network or configuration changes.' \
        '--source-active-tmux: with --apply, explicitly reload the active server; never restart it.' \
        'Defaults: TMUX_VERSION=3.8a NVIM_VERSION=0.13.0' \
        'DOTFILES_BUILD_ROOT=<dotfiles>/tmp_build DOTFILES_BIN_DIR=/usr/local/bin'
}

MODE=""
SOURCE_ACTIVE_TMUX=0
for arg in "$@"; do
    case "$arg" in
        --check|--apply|--link-only)
            [[ -z "$MODE" ]] || { usage >&2; exit 2; }
            MODE=${arg#--}
            ;;
        --source-active-tmux) SOURCE_ACTIVE_TMUX=1 ;;
        --help|-h) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done
[[ -n "$MODE" ]] || { usage >&2; exit 2; }
if (( SOURCE_ACTIVE_TMUX )) && [[ "$MODE" != apply ]]; then
    usage >&2
    exit 2
fi

fail() { printf 'FAIL %s\n' "$*" >&2; exit 1; }
[[ "${HOME:-}" == /* && -d "$HOME" ]] || fail 'HOME must be an existing absolute directory'
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
DOTFILES_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../../../.." && pwd -P)
BUILD_ROOT=${DOTFILES_BUILD_ROOT:-$DOTFILES_ROOT/tmp_build}
BIN_DIR=${DOTFILES_BIN_DIR:-/usr/local/bin}
TMUX_VERSION=${TMUX_VERSION:-3.8a}
NVIM_VERSION=${NVIM_VERSION:-0.13.0}
[[ "$BUILD_ROOT" == /* && "$BIN_DIR" == /* ]] || fail 'build and executable directories must be absolute'
# Neovim 的 Makefile 会展开安装前缀，只接受无需 Shell 转义的路径。
[[ "$BUILD_ROOT" =~ ^/[[:alnum:]_./-]+$ ]] || fail 'build directory must contain only letters, numbers, underscores, dots, slashes and hyphens'
[[ "$TMUX_VERSION" =~ ^[0-9]+\.[0-9]+[a-z]?(-rc[0-9]+)?$ ]] || fail 'invalid TMUX_VERSION'
[[ "$NVIM_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail 'invalid NVIM_VERSION'

version_at_least() {
    local output=$1 minimum_major=$2 minimum_minor=$3 minimum_suffix=${4:-} major minor suffix
    [[ "$output" =~ ([0-9]+)\.([0-9]+)([a-z]*) ]] || return 1
    major=${BASH_REMATCH[1]}
    minor=${BASH_REMATCH[2]}
    suffix=${BASH_REMATCH[3]}
    (( major > minimum_major || (major == minimum_major && minor > minimum_minor) )) || {
        (( major == minimum_major && minor == minimum_minor )) && {
            [[ -z "$minimum_suffix" || "$suffix" > "$minimum_suffix" ]] ||
                [[ "$suffix" == "$minimum_suffix" && "$output" != *"$major.$minor$suffix-"* ]]
        }
    }
}
version_at_least "$TMUX_VERSION" 3 8 a || fail 'tmux source target must be >= 3.8a'
version_at_least "$NVIM_VERSION" 0 13 || fail 'Neovim source target must be >= 0.13'
STEP=preflight
LOG_FILE=""
if [[ "$MODE" != check ]]; then
    LOG_DIR="$BUILD_ROOT/logs"
    old_umask=$(umask)
    umask 077
    mkdir -p "$LOG_DIR"
    LOG_FILE="$LOG_DIR/env-setup-$(date +%Y%m%d-%H%M%S)-$$.log"
    (set -o noclobber; : > "$LOG_FILE")
    umask "$old_umask"
    exec > >(tee -a "$LOG_FILE") 2>&1
    trap 'result=$?; printf "[END] %s stage=%s exit=%s log=%s\n" "$(date -u +%FT%TZ)" "$STEP" "$result" "$LOG_FILE"' EXIT
    trap 'printf "[ERROR] %s stage=%s line=%s\n" "$(date -u +%FT%TZ)" "$STEP" "$LINENO"' ERR
    printf '[START] %s mode=%s tmux=%s nvim=%s build=%s bin=%s log=%s\n' "$(date -u +%FT%TZ)" "$MODE" "$TMUX_VERSION" "$NVIM_VERSION" "$BUILD_ROOT" "$BIN_DIR" "$LOG_FILE"
fi
stage() { STEP=$1; printf '[STEP] %s %s\n' "$(date -u +%FT%TZ)" "$STEP"; }

INSTALL_ROOT="$BUILD_ROOT/install"
TMUX_SOURCE="$BUILD_ROOT/src/tmux"
NVIM_SOURCE="$BUILD_ROOT/src/neovim"
TMUX_PREFIX="$INSTALL_ROOT/tmux-$TMUX_VERSION"
NVIM_PREFIX="$INSTALL_ROOT/nvim-$NVIM_VERSION"

ready_tmux() {
    [[ -x "$TMUX_PREFIX/bin/tmux" ]] && [[ "$("$TMUX_PREFIX/bin/tmux" -V 2>/dev/null)" == "tmux $TMUX_VERSION" ]]
}
ready_nvim() {
    local output
    [[ -x "$NVIM_PREFIX/bin/nvim" ]] || return 1
    output=$("$NVIM_PREFIX/bin/nvim" --version 2>/dev/null) || return 1
    [[ "${output%%$'\n'*}" == "NVIM v$NVIM_VERSION" ]]
}

check_binary_link() {
    local tool=$1 prefix=$2 link="$BIN_DIR/$1" target
    if [[ -L "$link" ]]; then
        target=$(readlink "$link")
        if [[ "$target" == "$prefix/bin/$tool" ]]; then
            printf 'OK executable link: %s\n' "$link"
            return
        fi
        case "$target" in
            "$INSTALL_ROOT/$tool-"*/bin/"$tool") ;;
            *) fail "refusing to replace unrelated link: $link -> $target" ;;
        esac
    elif [[ -e "$link" ]]; then
        fail "refusing to replace existing executable: $link"
    fi
    printf 'PLAN link %s -> %s/bin/%s\n' "$link" "$prefix" "$tool"
}

check_source() {
    local path=$1 url=$2 top actual
    [[ -e "$path" || -L "$path" ]] || return 0
    command -v git >/dev/null 2>&1 || fail "Git is required to inspect existing source: $path"
    top=$(git -C "$path" rev-parse --show-toplevel 2>/dev/null) || fail "not a source worktree: $path"
    actual=$(CDPATH= cd -- "$path" && pwd -P)
    [[ "$(CDPATH= cd -- "$top" && pwd -P)" == "$actual" ]] || fail "not a source worktree root: $path"
    [[ "$(git -C "$path" remote get-url origin)" == "$url" ]] || fail "unexpected source remote: $path"
    [[ -z "$(git -C "$path" status --porcelain --untracked-files=no)" ]] || fail "source has tracked changes; preserving it: $path"
}

check_prefix() {
    local prefix=$1
    [[ ! -L "$prefix" ]] || fail "installation directory is a symlink: $prefix"
    if [[ -e "$prefix" && ! -f "$prefix/.dotfiles-build" ]]; then
        fail "refusing to overwrite unmanaged installation: $prefix"
    fi
}

check_binary_link tmux "$TMUX_PREFIX"
check_binary_link nvim "$NVIM_PREFIX"
NEED_TMUX=0
NEED_NVIM=0
ready_tmux || NEED_TMUX=1
ready_nvim || NEED_NVIM=1
if (( NEED_TMUX )); then
    check_source "$TMUX_SOURCE" https://github.com/tmux/tmux.git
    check_prefix "$TMUX_PREFIX"
    printf 'PLAN build tmux %s from %s\n' "$TMUX_VERSION" "$TMUX_SOURCE"
fi
if (( NEED_NVIM )); then
    check_source "$NVIM_SOURCE" https://github.com/neovim/neovim.git
    check_prefix "$NVIM_PREFIX"
    printf 'PLAN build Neovim %s from %s\n' "$NVIM_VERSION" "$NVIM_SOURCE"
fi
if [[ "$MODE" != link-only ]]; then
    bash "$SCRIPT_DIR/activate-shell.sh" --check
fi
if [[ "$MODE" == check ]]; then
    if command -v git >/dev/null 2>&1 && command -v tmux >/dev/null 2>&1 && command -v nvim >/dev/null 2>&1; then
        bash "$SCRIPT_DIR/bootstrap.sh" --check
    fi
    (( ! NEED_TMUX && ! NEED_NVIM ))
    exit
fi
if [[ "$MODE" == link-only ]] && (( NEED_TMUX || NEED_NVIM )); then
    fail 'requested builds are missing; run --apply first (or select their existing versions)'
fi

as_root() {
    if (( EUID == 0 )); then
        "$@"
    else
        command -v sudo >/dev/null 2>&1 || fail 'sudo or root is required for system installation'
        sudo "$@"
    fi
}

if (( NEED_TMUX || NEED_NVIM )); then
    stage build-dependencies
    case "$(uname -s)" in
        Darwin)
            command -v brew >/dev/null 2>&1 || fail 'Homebrew is required for build dependencies on macOS'
            xcrun --find clang >/dev/null || fail 'install macOS Command Line Tools before building'
            packages=(git autoconf automake libtool pkgconf)
            (( ! NEED_TMUX )) || packages+=(libevent ncurses bison)
            (( ! NEED_NVIM )) || packages+=(cmake ninja gettext)
            for package in "${packages[@]}"; do
                if ! brew list --versions "$package" >/dev/null 2>&1; then
                    HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1 brew install "$package"
                fi
            done
            BREW_PREFIX=$(brew --prefix)
            export PATH="$BREW_PREFIX/opt/gettext/bin:$BREW_PREFIX/opt/bison/bin:$PATH"
            export PKG_CONFIG_PATH="$BREW_PREFIX/opt/libevent/lib/pkgconfig:$BREW_PREFIX/opt/ncurses/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
            ;;
        Linux)
            command -v apt-get >/dev/null 2>&1 || fail 'automatic build dependencies support Debian/Ubuntu and macOS only'
            packages=(git build-essential autoconf automake libtool pkg-config curl ca-certificates)
            (( ! NEED_TMUX )) || packages+=(libevent-dev libncurses-dev bison)
            (( ! NEED_NVIM )) || packages+=(cmake ninja-build gettext unzip)
            as_root apt-get update
            as_root apt-get install -y --no-install-recommends "${packages[@]}"
            ;;
        *) fail 'source installation supports Debian/Ubuntu and macOS only' ;;
    esac
fi

checkout_source() {
    local path=$1 url=$2 tag=$3
    if [[ ! -e "$path" ]]; then
        git clone --depth 1 --branch "$tag" "$url" "$path"
    else
        check_source "$path" "$url"
        if ! git -C "$path" show-ref --verify --quiet "refs/tags/$tag"; then
            git -C "$path" fetch --depth 1 origin "refs/tags/$tag:refs/tags/$tag"
        fi
        git -C "$path" switch --detach "$tag"
    fi
    printf 'OK source %s at %s\n' "$path" "$(git -C "$path" rev-parse HEAD)"
}

if (( NEED_TMUX || NEED_NVIM )); then
    mkdir -p "$BUILD_ROOT/src" "$INSTALL_ROOT"
fi
if (( NEED_TMUX )); then
    stage tmux-source-and-build
    checkout_source "$TMUX_SOURCE" https://github.com/tmux/tmux.git "$TMUX_VERSION"
    mkdir -p "$TMUX_PREFIX"
    printf '%s\n' "tmux $TMUX_VERSION" > "$TMUX_PREFIX/.dotfiles-build"
    (cd "$TMUX_SOURCE" && sh autogen.sh && ./configure --prefix="$TMUX_PREFIX" && make -j2 && make install)
    ready_tmux || fail 'tmux build did not produce the requested executable'
fi
if (( NEED_NVIM )); then
    stage neovim-source-and-build
    checkout_source "$NVIM_SOURCE" https://github.com/neovim/neovim.git "v$NVIM_VERSION"
    mkdir -p "$NVIM_PREFIX"
    printf '%s\n' "nvim $NVIM_VERSION" > "$NVIM_PREFIX/.dotfiles-build"
    (cd "$NVIM_SOURCE" && CMAKE_BUILD_PARALLEL_LEVEL=2 make -j2 CMAKE_BUILD_TYPE=Release "CMAKE_EXTRA_FLAGS=-DCMAKE_INSTALL_PREFIX=$NVIM_PREFIX" && cmake --install build)
    ready_nvim || fail 'Neovim build did not produce the requested executable'
fi

link_binaries() {
    local tool prefix link
    # 编译期间链接可能被用户修改，写入前再次检查两个目标。
    check_binary_link tmux "$TMUX_PREFIX"
    check_binary_link nvim "$NVIM_PREFIX"
    if [[ ! -d "$BIN_DIR" ]]; then
        if [[ -w "$(dirname -- "$BIN_DIR")" ]]; then mkdir -p "$BIN_DIR"; else as_root mkdir -p "$BIN_DIR"; fi
    fi
    for tool in tmux nvim; do
        if [[ "$tool" == tmux ]]; then prefix=$TMUX_PREFIX; else prefix=$NVIM_PREFIX; fi
        link="$BIN_DIR/$tool"
        if [[ -L "$link" && "$(readlink "$link")" == "$prefix/bin/$tool" ]]; then continue; fi
        if [[ -w "$BIN_DIR" ]]; then ln -sfn "$prefix/bin/$tool" "$link"; else as_root ln -sfn "$prefix/bin/$tool" "$link"; fi
    done
}
stage executable-links
link_binaries
printf 'OK binaries linked; sources, build directories and runtimes retained in %s\n' "$BUILD_ROOT"
if [[ "$MODE" == link-only ]]; then
    exit 0
fi
export PATH="$BIN_DIR:$PATH"
hash -r
[[ "$(command -v tmux)" == "$BIN_DIR/tmux" && "$(command -v nvim)" == "$BIN_DIR/nvim" ]] || fail 'requested executable directory is shadowed on PATH'
stage configuration-preflight
bash "$SCRIPT_DIR/bootstrap.sh" --check
stage minimum-shell
bash "$SCRIPT_DIR/activate-shell.sh" --apply
export PATH="$BIN_DIR:$HOME/.local/bin:$PATH"
args=(--apply)
(( ! SOURCE_ACTIVE_TMUX )) || args+=(--source-active-tmux)
stage configuration-activation
bash "$SCRIPT_DIR/bootstrap.sh" "${args[@]}"
printf 'OK minimum environment installed; optional configuration has not been installed\n'
printf 'NEXT source the managed rc in an interactive Shell and verify the minimum environment\n'
