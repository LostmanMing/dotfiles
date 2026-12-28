#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
TMP=$(mktemp -d "${TMPDIR:-/tmp}/verify-source-install.XXXXXX")
trap 'rm -rf -- "$TMP"' EXIT
fail() { printf 'FAIL %s\n' "$*" >&2; exit 1; }
pass() { printf 'OK %s\n' "$*"; }
mkdir -p "$TMP/scripts" "$TMP/bin" "$TMP/home" "$TMP/system-bin"
cp "$SCRIPT_DIR/install.sh" "$TMP/scripts/install.sh"
bash -n "$TMP/scripts/install.sh"
cat > "$TMP/scripts/activate-shell.sh" <<'EOF'
#!/usr/bin/env bash
printf 'activate-shell %s\n' "$*" >> "$TEST_LOG"
EOF
cat > "$TMP/scripts/bootstrap.sh" <<'EOF'
#!/usr/bin/env bash
printf 'bootstrap %s\n' "$*" >> "$TEST_LOG"
EOF
cat > "$TMP/bin/mock" <<'EOF'
#!/usr/bin/env bash
set -e
name=${0##*/}
emit_binary() {
    mkdir -p "$1/bin"
    printf '#!/usr/bin/env bash\nprintf "%%s\\n" "%s"\n' "$3" > "$1/bin/$2"
    chmod +x "$1/bin/$2"
}
case "$name" in
    uname) printf '%s\n' "${TEST_PLATFORM:-Darwin}" ;;
    tmux) printf 'tmux 3.8a\n' ;;
    nvim) printf 'NVIM v0.13.0\n' ;;
    xcrun) printf '/usr/bin/clang\n' ;;
    sudo) exec "$@" ;;
    brew)
        printf 'brew %s\n' "$*" >> "$TEST_LOG"
        case "$1" in
            list) [[ "${TEST_MISSING_PACKAGE:-}" != "$3" ]] ;;
            install) [[ "${TEST_PACKAGE_FAILURE:-0}" == 0 ]] ;;
            --prefix) printf '%s\n' "$HOME/brew" ;;
        esac
        ;;
    apt-get) printf 'apt-get %s\n' "$*" >> "$TEST_LOG" ;;
    git)
        printf 'git %s\n' "$*" >> "$TEST_LOG"
        if [[ "$1" == clone ]]; then
            for arg in "$@"; do target=$arg; done
            mkdir -p "$target"
            printf '%s\n' "${5}" > "$target/.tag"
            printf '%s\n' "${6}" > "$target/.origin"
            printf '#!/bin/sh\nexit 0\n' > "$target/autogen.sh"
            cat > "$target/configure" <<'CONFIGURE'
#!/usr/bin/env bash
printf '%s\n' "${1#--prefix=}" > .prefix
CONFIGURE
            chmod +x "$target/configure"
        elif [[ "$1" == -C ]]; then
            path=$2
            shift 2
            case "$1" in
                rev-parse)
                    if [[ "$2" == --show-toplevel ]]; then printf '%s\n' "$path"; else printf 'fixture-commit\n'; fi
                    ;;
                remote) /bin/cat "$path/.origin" ;;
                status) [[ "${TEST_DIRTY_SOURCE:-0}" == 0 ]] || printf ' M user-file\n' ;;
                show-ref) [[ "$(/bin/cat "$path/.tag")" == "${4#refs/tags/}" ]] ;;
                fetch) printf '%s\n' "${5#refs/tags/}" | cut -d: -f1 > "$path/.tag" ;;
                switch) printf '%s\n' "$3" > "$path/.tag" ;;
            esac
        fi
        ;;
    make)
        printf 'make %s cwd=%s\n' "$*" "$PWD" >> "$TEST_LOG"
        [[ "${TEST_BUILD_FAILURE:-0}" == 0 ]] || exit 1
        if [[ "${PWD##*/}" == tmux ]]; then
            if [[ "$1" == install ]]; then emit_binary "$(/bin/cat .prefix)" tmux "tmux $TMUX_VERSION"; fi
            touch build-retained
        else
            mkdir -p build .deps
            for arg in "$@"; do
                case "$arg" in CMAKE_EXTRA_FLAGS=*) printf '%s\n' "${arg#CMAKE_EXTRA_FLAGS=-DCMAKE_INSTALL_PREFIX=}" > build/.prefix ;; esac
            done
            touch build/build-retained .deps/cache-retained
        fi
        ;;
    cmake)
        printf 'cmake %s cwd=%s\n' "$*" "$PWD" >> "$TEST_LOG"
        emit_binary "$(/bin/cat build/.prefix)" nvim "NVIM v$NVIM_VERSION"
        ;;
esac
EOF
chmod +x "$TMP/bin/mock"
for tool in uname tmux nvim xcrun sudo brew apt-get git make cmake; do ln -s mock "$TMP/bin/$tool"; done
export TEST_LOG="$TMP/calls.log" HOME="$TMP/home" PATH="$TMP/bin:$PATH"
export DOTFILES_BUILD_ROOT="$HOME/builds" DOTFILES_BIN_DIR="$TMP/system-bin" TMUX_VERSION=3.8a NVIM_VERSION=0.13.0
: > "$TEST_LOG"
if bash "$TMP/scripts/install.sh" --check > "$TMP/check.out"; then fail 'missing source builds passed check'; fi
[[ ! -e "$DOTFILES_BUILD_ROOT" ]] || fail 'check created build directories'
[[ ! -e "$DOTFILES_BIN_DIR/tmux" ]] || fail 'check created binary links'
[[ "$(<"$TEST_LOG")" == $'activate-shell --check\nbootstrap --check' ]] || fail 'check installed packages or fetched sources'
pass 'source installer check is read-only'

DEFAULT_ROOT="$TMP/default-root"
mkdir -p "$DEFAULT_ROOT/.agents/skills/env-setup/scripts"
DEFAULT_ROOT=$(CDPATH= cd -- "$DEFAULT_ROOT" && pwd -P)
cp "$TMP/scripts/install.sh" "$TMP/scripts/bootstrap.sh" "$TMP/scripts/activate-shell.sh" "$DEFAULT_ROOT/.agents/skills/env-setup/scripts/"
if (cd "$HOME" && env -u DOTFILES_BUILD_ROOT bash "$DEFAULT_ROOT/.agents/skills/env-setup/scripts/install.sh" --check) > "$TMP/default-root.out"; then
    fail 'missing default source builds passed check'
fi
grep -Fq "$DEFAULT_ROOT/tmp_build/src/tmux" "$TMP/default-root.out" || fail 'default build root did not resolve to repository tmp_build'
grep -Fq "$DEFAULT_ROOT/tmp_build/src/neovim" "$TMP/default-root.out" || fail 'Neovim default build root is wrong'
[[ ! -e "$DEFAULT_ROOT/tmp_build" ]] || fail 'default check created tmp_build'
pass 'default tmp_build is relative to the repository, not HOME or working directory'

: > "$TEST_LOG"
bash "$TMP/scripts/install.sh" --apply --source-active-tmux > "$TMP/apply.out"
[[ -x "$DOTFILES_BUILD_ROOT/install/tmux-3.8a/bin/tmux" ]] || fail 'tmux was not built'
[[ -x "$DOTFILES_BUILD_ROOT/install/nvim-0.13.0/bin/nvim" ]] || fail 'Neovim was not built'
[[ -f "$DOTFILES_BUILD_ROOT/src/neovim/build/build-retained" && -f "$DOTFILES_BUILD_ROOT/src/neovim/.deps/cache-retained" ]] || fail 'Neovim build cache was not retained'
[[ -f "$DOTFILES_BUILD_ROOT/src/tmux/build-retained" ]] || fail 'tmux build was not retained'
[[ "$(readlink "$DOTFILES_BIN_DIR/nvim")" == "$DOTFILES_BUILD_ROOT/install/nvim-0.13.0/bin/nvim" ]] || fail 'nvim runtime link is wrong'
grep -Fq 'bootstrap --apply --source-active-tmux' "$TEST_LOG" || fail 'explicit source approval was lost'
if grep -q 'brew install \(tmux\|neovim\)' "$TEST_LOG"; then fail 'tools used binary formulas'; fi
pass 'both tools are source-built with retained directories and system-style executable links'
logs=("$DOTFILES_BUILD_ROOT/logs/"env-setup-*.log)
[[ -f "${logs[0]}" ]] || fail 'source installation log was not created'
grep -Fq 'tmux-source-and-build' "${logs[0]}" || fail 'source build stage missing from log'
grep -Fq 'exit=0' "${logs[0]}" || fail 'installation result missing from log'
pass 'source installation retains phase and result logs'

: > "$TEST_LOG"
bash "$TMP/scripts/install.sh" --apply > "$TMP/reuse.out"
[[ "$(<"$TEST_LOG")" == $'activate-shell --check\nbootstrap --check\nactivate-shell --apply\nbootstrap --apply' ]] || fail 'repeat apply rebuilt or fetched sources'
pass 'repeat apply reuses built executables'

rm "$DOTFILES_BIN_DIR/tmux" "$DOTFILES_BIN_DIR/nvim"
: > "$TEST_LOG"
bash "$TMP/scripts/install.sh" --link-only > "$TMP/relink.out"
[[ -x "$DOTFILES_BIN_DIR/tmux" && -x "$DOTFILES_BIN_DIR/nvim" ]] || fail 'relink did not restore executables'
[[ ! -s "$TEST_LOG" ]] || fail 'relink fetched, compiled or activated configuration'
pass 'link-only restores both tools without network, build dependencies or activation'

: > "$TEST_LOG"
TMUX_VERSION=3.9 bash "$TMP/scripts/install.sh" --apply > "$TMP/upgrade.out"
grep -Fq 'fetch --depth 1 origin refs/tags/3.9:refs/tags/3.9' "$TEST_LOG" || fail 'upgrade did not fetch selected tag'
[[ "$(readlink "$DOTFILES_BIN_DIR/tmux")" == "$DOTFILES_BUILD_ROOT/install/tmux-3.9/bin/tmux" ]] || fail 'upgrade did not update managed link'
[[ -x "$DOTFILES_BUILD_ROOT/install/tmux-3.8a/bin/tmux" ]] || fail 'upgrade removed previous build'
[[ "$(grep -c '^git clone' "$TEST_LOG" || true)" == 0 ]] || fail 'upgrade cloned sources again'
pass 'version upgrade reuses sources and preserves the previous runtime'

: > "$TEST_LOG"
if TEST_DIRTY_SOURCE=1 TMUX_VERSION=3.10 bash "$TMP/scripts/install.sh" --apply > "$TMP/dirty.out" 2>&1; then fail 'dirty source was changed'; fi
if grep -q '^git .*\(fetch\|switch\)' "$TEST_LOG"; then fail 'dirty source was fetched or switched'; fi
pass 'tracked source changes are preserved'

rm "$DOTFILES_BIN_DIR/nvim"
printf 'user executable\n' > "$DOTFILES_BIN_DIR/nvim"
: > "$TEST_LOG"
if bash "$TMP/scripts/install.sh" --link-only > "$TMP/collision.out" 2>&1; then fail 'executable collision was replaced'; fi
[[ "$(<"$DOTFILES_BIN_DIR/nvim")" == 'user executable' && ! -s "$TEST_LOG" ]] || fail 'collision was modified or installation started'
rm "$DOTFILES_BIN_DIR/nvim"
ln -s "$TMP/elsewhere" "$DOTFILES_BIN_DIR/nvim"
if bash "$TMP/scripts/install.sh" --apply > "$TMP/wrong-link.out" 2>&1; then fail 'unrelated symlink was replaced'; fi
[[ "$(readlink "$DOTFILES_BIN_DIR/nvim")" == "$TMP/elsewhere" ]] || fail 'unrelated symlink changed'
rm "$DOTFILES_BIN_DIR/nvim"
pass 'regular executables and unrelated links are never overwritten'

: > "$TEST_LOG"
if NVIM_VERSION=0.14.0 bash "$TMP/scripts/install.sh" --link-only > "$TMP/missing.out" 2>&1; then fail 'missing runtime accepted by link-only'; fi
[[ ! -L "$DOTFILES_BIN_DIR/nvim" ]] || fail 'missing runtime linked'
pass 'link-only rejects missing runtimes before changing either link'

: > "$TEST_LOG"
TEST_PLATFORM=Linux NVIM_VERSION=0.14.0 bash "$TMP/scripts/install.sh" --apply > "$TMP/linux.out"
grep -q '^apt-get install .*cmake ninja-build gettext' "$TEST_LOG" || fail 'Linux build dependencies not installed'
[[ "$(readlink "$DOTFILES_BIN_DIR/nvim")" == "$DOTFILES_BUILD_ROOT/install/nvim-0.14.0/bin/nvim" ]] || fail 'Linux source installation failed'
pass 'Linux source installation uses apt only for build dependencies'

: > "$TEST_LOG"
if TEST_MISSING_PACKAGE=cmake TEST_PACKAGE_FAILURE=1 NVIM_VERSION=0.15.0 bash "$TMP/scripts/install.sh" --apply > "$TMP/package-fail.out" 2>&1; then fail 'package failure was ignored'; fi
if grep -q '^bootstrap\|^make' "$TEST_LOG"; then fail 'package failure continued to build or activation'; fi
pass 'dependency failure stops build and activation'

: > "$TEST_LOG"
if TEST_BUILD_FAILURE=1 NVIM_VERSION=0.15.0 bash "$TMP/scripts/install.sh" --apply > "$TMP/build-fail.out" 2>&1; then fail 'build failure was ignored'; fi
[[ "$(readlink "$DOTFILES_BIN_DIR/nvim")" == "$DOTFILES_BUILD_ROOT/install/nvim-0.14.0/bin/nvim" ]] || fail 'failed build changed executable link'
if grep -q '^bootstrap' "$TEST_LOG"; then fail 'failed build activated configuration'; fi
pass 'build failure preserves executable links and source directories'
if ! grep -Fl 'exit=1' "$DOTFILES_BUILD_ROOT/logs/"env-setup-*.log | while IFS= read -r log; do
    grep -Fq 'stage=neovim-source-and-build' "$log" && exit 0
done; then fail 'failed installation did not retain its stage and exit code'; fi
pass 'failed build logs identify the phase and exit code'

if bash "$TMP/scripts/install.sh" --link-only --source-active-tmux > "$TMP/flags.out" 2>&1; then fail 'link-only allowed active source'; fi
for version in 3.7c 3.8 3.8-rc2 3.8a-rc1; do
    if TMUX_VERSION="$version" bash "$TMP/scripts/install.sh" --check > "$TMP/minimum-$version.out" 2>&1; then
        fail "installer accepted tmux target $version below 3.8a"
    fi
    grep -Fq 'tmux source target must be >= 3.8a' "$TMP/minimum-$version.out" || fail 'installer tmux minimum failure was unclear'
done
pass 'installer refuses tmux source targets below 3.8a'
if NVIM_VERSION=0.12.5 bash "$TMP/scripts/install.sh" --check > "$TMP/version.out" 2>&1; then fail 'Neovim target below 0.13 accepted'; fi
if NVIM_VERSION='0.13.0;touch bad' bash "$TMP/scripts/install.sh" --apply > "$TMP/invalid.out" 2>&1; then fail 'invalid version accepted'; fi
pass 'invalid modes and versions are rejected'
