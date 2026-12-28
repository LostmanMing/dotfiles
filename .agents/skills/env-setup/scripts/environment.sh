#!/usr/bin/env bash
set -uo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P) || exit 1
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../../../.." && pwd -P) || exit 1
[[ "${HOME:-}" == /* && -d "$HOME" ]] || { printf 'FAIL HOME must be an existing absolute directory\n' >&2; exit 1; }
BUILD_ROOT=${DOTFILES_BUILD_ROOT:-$ROOT/tmp_build}
DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}
PLATFORM=$(uname -s)
SHELL_KIND=${DOTFILES_SHELL:-${SHELL:-bash}}
SHELL_KIND=${SHELL_KIND##*/}
MODULE=all
TSV=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --check) shift ;;
        --module) [[ $# -ge 2 ]] || exit 2; MODULE=$2; shift 2 ;;
        --tsv) TSV=1; shift ;;
        --help|-h)
            printf '%s\n' 'Usage: environment.sh [--check] [--module all|minimal|build|shell|git|tmux|nvim|clangd] [--tsv]' 'Read-only inventory; never installs packages, sources rc, starts Neovim or modifies configuration.' 'TSV: module, id, status, label, detail, installation hint.'
            exit 0 ;;
        *) exit 2 ;;
    esac
done
case "$MODULE" in all|minimal|build|shell|git|tmux|nvim|clangd) ;; *) exit 2 ;; esac
case "$SHELL_KIND" in bash|zsh) ;; *) SHELL_KIND=bash ;; esac
FAILURES=0
STATUS=""
DETAIL=""

version_ok() {
    local value=$1 wanted=$2 major minor patch suffix minimum_major minimum_minor minimum_patch minimum_suffix
    [[ "$value" =~ ([0-9]+)\.([0-9]+)(\.([0-9]+))?([a-z]*) ]] || return 1
    major=${BASH_REMATCH[1]}; minor=${BASH_REMATCH[2]}; patch=${BASH_REMATCH[4]:-0}; suffix=${BASH_REMATCH[5]}
    [[ "$wanted" =~ ([0-9]+)\.([0-9]+)(\.([0-9]+))?([a-z]*) ]] || return 1
    minimum_major=${BASH_REMATCH[1]}; minimum_minor=${BASH_REMATCH[2]}; minimum_patch=${BASH_REMATCH[4]:-0}; minimum_suffix=${BASH_REMATCH[5]}
    (( major > minimum_major )) && return 0
    (( major < minimum_major )) && return 1
    (( minor > minimum_minor )) && return 0
    (( minor < minimum_minor )) && return 1
    (( patch > minimum_patch )) && return 0
    (( patch < minimum_patch )) && return 1
    [[ -z "$minimum_suffix" ]] && return 0
    [[ "$suffix" > "$minimum_suffix" ]] || [[ "$suffix" == "$minimum_suffix" && "$value" != *"$major.$minor$suffix-"* ]]
}

link_ok() { [[ -e "$1" && "$1" -ef "$2" ]]; }
probe() {
    local id=$1 command=$2 minimum=$3 value path
    DETAIL=""
    case "$id" in
        shell.fzf|shell.starship|tmux.fzf) local PATH="${DOTFILES_BIN_DIR:-/usr/local/bin}:$HOME/.local/bin:$PATH" ;;
    esac
    case "$id" in
        minimal.tmux-config) link_ok "$HOME/.config/tmux/tmux.conf" "$ROOT/.config/tmux/tmux.conf" && { STATUS=ok; return; } ;;
        minimal.nvim-config) [[ -f "$HOME/.config/nvim/init.lua" ]] && { STATUS=ok; return; } ;;
        shell.rc)
            printf -v path '%q' "$SCRIPT_DIR/shell-integration.sh"
            [[ -f "$HOME/.${SHELL_KIND}rc" ]] && grep -Fxq "[[ -r $path ]] && source $path" "$HOME/.${SHELL_KIND}rc" 2>/dev/null && { STATUS=ok; DETAIL='configured; verify in a real interactive Shell'; return; }
            STATUS=inactive; DETAIL="~/.${SHELL_KIND}rc lacks managed integration"; return ;;
        shell.aliases) link_ok "$HOME/.aliases" "$ROOT/.aliases" && { STATUS=ok; return; } ;;
        shell.prompt) link_ok "$HOME/.config/starship.toml" "$ROOT/.config/starship.toml" && { STATUS=ok; return; } ;;
        shell.blerc) link_ok "$HOME/.blerc" "$ROOT/.blerc" && { STATUS=ok; return; } ;;
        shell.autosuggestions|shell.highlighting)
            if [[ "$id" == shell.autosuggestions ]]; then path=zsh-autosuggestions; else path=zsh-syntax-highlighting; fi
            for value in "$BUILD_ROOT/src/$path/$path.zsh" "$HOME/.oh-my-zsh/custom/plugins/$path/$path.zsh" "$HOME/Codes/repos/$path/$path.zsh"; do
                [[ -r "$value" ]] && { STATUS=ok; DETAIL=$value; return; }
            done ;;
        shell.ble) [[ -r "$HOME/.local/share/blesh/ble.sh" ]] && { STATUS=ok; return; } ;;
        shell.completion)
            for path in /usr/share/bash-completion/bash_completion /opt/homebrew/etc/profile.d/bash_completion.sh /usr/local/etc/profile.d/bash_completion.sh; do
                [[ -r "$path" ]] && { STATUS=ok; return; }
            done ;;
        git.config)
            value=$(git config --global --get core.pager 2>/dev/null || true)
            if [[ "$value" == 'delta || less -FRX' ]] &&
                [[ "$(git config --global --get delta.side-by-side 2>/dev/null)" == true ]] &&
                [[ "$(git config --global --get delta.line-numbers 2>/dev/null)" == true ]] &&
                [[ "$(git config --global --get delta.navigate 2>/dev/null)" == true ]] &&
                [[ "$(git config --global --get delta.syntax-theme 2>/dev/null)" == TwoDark ]] &&
                [[ "$(git config --global --get delta.true-color 2>/dev/null)" == always ]]; then STATUS=ok; return; fi
            STATUS=inactive; DETAIL='personal Git include not effective'; return ;;
        tmux.tpm) [[ -x "$HOME/.tmux/plugins/tpm/tpm" ]] && { STATUS=ok; return; } ;;
        tmux.jump) [[ -f "$HOME/.tmux/plugins/tmux-jump/scripts/tmux-jump.sh" ]] && { STATUS=ok; return; } ;;
        nvim.plugins)
            python3 - "$HOME/.config/nvim/lazy-lock.json" "$DATA_HOME/nvim/lazy" <<'PY' >/dev/null 2>&1 && { STATUS=ok; DETAIL='plugin directories present; verify startup and native builds separately'; return; }
import json, pathlib, sys
lock = json.loads(pathlib.Path(sys.argv[1]).read_text())
root = pathlib.Path(sys.argv[2])
raise SystemExit(not all((root / name / ".git").exists() for name in lock))
PY
            ;;
        nvim.mason.*)
            path=${id#nvim.mason.}
            [[ -f "$DATA_HOME/nvim/mason/packages/$path/mason-receipt.json" ]] && { STATUS=ok; DETAIL='receipt present; verify server executable and real LSP attachment'; return; } ;;
        nvim.parser.*)
            path=${id#nvim.parser.}
            [[ -f "$DATA_HOME/nvim/site/parser/$path.so" || -f "$DATA_HOME/nvim/lazy/nvim-treesitter/parser/$path.so" ]] && { STATUS=ok; DETAIL='parser file present; verify language.add in Neovim'; return; } ;;
        nvim.debugpy) PYTHONDONTWRITEBYTECODE=1 python3 -c 'import debugpy' >/dev/null 2>&1 && { STATUS=ok; DETAIL='available in the Python selected by python3'; return; } ;;
        nvim.font)
            STATUS=manual
            if command -v fc-list >/dev/null 2>&1 && fc-list : family 2>/dev/null | grep -i 'Nerd Font' >/dev/null; then DETAIL='font installed; confirm terminal font selection'; else DETAIL='install/select a Nerd Font in the terminal'; fi
            return ;;
        nvim.ptrace) STATUS=manual; DETAIL='container attach needs CAP_SYS_PTRACE; do not change host permissions automatically'; return ;;
        clangd.config) link_ok "$HOME/.config/clangd" "$ROOT/.config/clangd" && { STATUS=ok; return; } ;;
        build.libevent|build.ncurses) pkg-config --exists "$command" >/dev/null 2>&1 && { STATUS=ok; return; } ;;
        *)
            if [[ "$id" == shell.bat ]]; then command=$(command -v bat >/dev/null 2>&1 && printf bat || printf batcat); fi
            if [[ "$id" == shell.fd ]]; then command=$(command -v fd >/dev/null 2>&1 && printf fd || printf fdfind); fi
            if [[ "$id" == nvim.lldb ]]; then
                command=""
                for path in lldb-vscode lldb-vscode-14; do command -v "$path" >/dev/null 2>&1 && { command=$path; break; }; done
                if [[ -z "$command" ]]; then
                    path=$(command -v lldb-dap 2>/dev/null || true)
                    if [[ -z "$path" && "$PLATFORM" == Darwin ]]; then
                        path=$(xcrun --find lldb-dap 2>/dev/null || true)
                    fi
                    if [[ -n "$path" && -x "$path" ]]; then
                        STATUS=manual; DETAIL='lldb-dap exists but current config expects lldb-vscode; verify compatibility first'; return
                    fi
                fi
            fi
            if [[ -n "$command" ]] && command -v "$command" >/dev/null 2>&1; then
                if [[ -z "$minimum" ]]; then STATUS=ok; return; fi
                if [[ "$id" == minimal.tmux ]]; then value=$("$command" -V 2>/dev/null); else value=$("$command" --version 2>/dev/null); fi
                value=${value%%$'\n'*}
                if version_ok "$value" "$minimum"; then STATUS=ok; DETAIL=$value; return; fi
                STATUS=outdated; DETAIL="$value; require >= $minimum"; return
            fi ;;
    esac
    STATUS=missing
}

item() {
    local module=$1 id=$2 label=$3 command=$4 minimum=$5 hint=$6
    [[ "$MODULE" == all || "$MODULE" == "$module" ]] || return 0
    probe "$id" "$command" "$minimum"
    DETAIL=${DETAIL//$'\t'/ }
    DETAIL=${DETAIL//$'\n'/ }
    if (( TSV )); then
        printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$module" "$id" "$STATUS" "$label" "$DETAIL" "$hint"
    else
        case "$STATUS" in ok) printf '[x]' ;; manual) printf '[-]' ;; *) printf '[ ]' ;; esac
        printf ' %-8s %-28s %s' "$module" "$label" "$STATUS"
        [[ -z "$DETAIL" ]] || printf ' — %s' "$DETAIL"
        [[ "$STATUS" == ok ]] || printf ' (%s)' "$hint"
        printf '\n'
    fi
    [[ "$STATUS" == ok || "$STATUS" == manual ]] || FAILURES=$((FAILURES + 1))
}

item minimal minimal.git Git git '' 'system package manager'
item minimal minimal.tmux 'tmux >= 3.8a' tmux 3.8a 'install.sh --apply; source build'
item minimal minimal.nvim 'Neovim >= 0.13' nvim 0.13 'install.sh --apply; source build'
item minimal minimal.tmux-config 'tmux configuration' '' '' 'bootstrap.sh --apply; preserve collisions'
item minimal minimal.nvim-config 'Neovim configuration' '' '' 'bootstrap.sh --apply; reuse standalone or pinned submodule'
item minimal shell.interpreter "$SHELL_KIND" "$SHELL_KIND" '' 'system Shell package'
item minimal minimal.python 'Python 3 for Shell setup' python3 '' 'system Python package'
item minimal shell.fzf 'fzf >= 0.59' fzf 0.59 'activate-shell.sh --apply'
item minimal shell.starship Starship starship '' 'activate-shell.sh --apply'
item minimal shell.aliases 'shared aliases' '' '' 'activate-shell.sh --apply; preserve collisions'
item minimal shell.prompt 'Starship configuration' '' '' 'activate-shell.sh --apply; preserve collisions'
item minimal shell.rc 'Shell feature activation' '' '' 'append/source managed shell-integration.sh without overwriting rc'
item build build.make Make make '' 'brew make / apt build-essential'
item build build.compiler 'C compiler' cc '' 'macOS CLT / apt build-essential'
item build build.autoconf Autoconf autoconf '' 'brew/apt autoconf'
item build build.automake Automake automake '' 'brew/apt automake'
if [[ "$PLATFORM" == Darwin ]]; then
    item build build.libtool 'GNU libtool' glibtoolize '' 'brew libtool'
else
    item build build.libtool 'GNU libtool' libtoolize '' 'apt libtool'
fi
item build build.pkgconfig pkg-config pkg-config '' 'brew pkgconf / apt pkg-config'
item build build.libevent 'libevent development files' libevent '' 'brew libevent / apt libevent-dev'
item build build.ncurses 'ncurses development files' ncurses '' 'brew ncurses / apt libncurses-dev'
item build build.bison Bison bison '' 'brew/apt bison'
item build build.cmake CMake cmake '' 'brew/apt cmake'
item build build.ninja Ninja ninja '' 'brew ninja / apt ninja-build'
item build build.gettext gettext msgfmt '' 'brew/apt gettext'
item build build.curl curl curl '' 'brew/apt curl and CA certificates'
item build build.unzip unzip unzip '' 'brew/apt unzip'
item shell shell.zoxide zoxide zoxide '' 'brew/apt zoxide'
item shell shell.eza eza eza '' 'brew eza / cargo on Ubuntu 22.04'
item shell shell.bat bat bat '' 'brew bat / apt bat (batcat)'
item shell shell.fd fd fd '' 'brew fd / apt fd-find (fdfind)'
item shell shell.rg ripgrep rg '' 'brew/apt ripgrep'
item shell shell.awk awk awk '' 'system awk or gawk'
item shell shell.file file file '' 'system package file'
item shell shell.tree tree tree '' 'brew/apt tree'
item shell shell.less less less '' 'system package less'
item shell shell.tar tar tar '' 'system tar'
item shell shell.gzip gzip gzip '' 'system gzip'
item shell shell.bzip2 bzip2 bzip2 '' 'system bzip2'
item shell shell.unzip unzip unzip '' 'system unzip'
item shell shell.xz xz xz '' 'brew xz / apt xz-utils'
item shell shell.7zip '7-Zip extraction' 7z '' 'brew sevenzip / apt p7zip-full'
item shell shell.rar 'RAR extraction' 7z '' 'reuse sevenzip / p7zip-full'
if [[ "$SHELL_KIND" == zsh ]]; then
    item shell shell.autosuggestions zsh-autosuggestions '' '' 'clone official zsh-users source, source its .zsh file'
    item shell shell.highlighting zsh-syntax-highlighting '' '' 'clone official zsh-users source, load after other widgets'
else
    item shell shell.completion bash-completion '' '' 'brew bash-completion@2 / apt bash-completion'
    item shell shell.ble ble.sh '' '' 'compile akinomyoga/ble.sh; install PREFIX=~/.local'
    item shell shell.blerc '.blerc configuration' '' '' 'safe link to repository .blerc'
fi
item git git.delta delta delta '' 'brew git-delta / cargo install git-delta'
item git git.config 'Git personal include' '' '' 'append/include repository .gitconfig; preserve identity and network settings'
item tmux tmux.tpm TPM '' '' 'clone tmux-plugins/tpm; do not replace existing checkout'
item tmux tmux.ruby Ruby ruby '' 'brew/apt ruby'
item tmux tmux.jump tmux-jump '' '' 'TPM installs schasse/tmux-jump on a private server first'
item tmux tmux.fzf 'fzf >= 0.59' fzf 0.59 'reuse Shell fzf'
item tmux tmux.tldr tldr tldr '' 'brew/apt tldr; first cache initialization with tldr --update'
item tmux tmux.yazi Yazi yazi '' 'brew yazi / official platform release; do not use deprecated cargo packages'
item nvim nvim.node 'Node.js >= 18' node 18.0 'system package or existing Node manager; avoid replacing user environments'
item nvim nvim.npm npm npm '' 'Node distribution'
item nvim nvim.python Python python3 '' 'system Python; do not disable PEP 668 protection'
item nvim nvim.tree-sitter 'tree-sitter >= 0.26.1' tree-sitter 0.26.1 'system package/cargo; never npm'
item nvim nvim.shellcheck 'Bash LSP: ShellCheck' shellcheck '' 'brew/apt shellcheck'
item nvim nvim.shfmt 'Bash LSP: shfmt' shfmt '' 'brew/apt shfmt'
item nvim nvim.plugins 'plugins from lazy-lock' '' '' 'Lazy install missing plugins only; preserve lazy-lock.json and existing plugin pins'
for server in lua-language-server bash-language-server pyright clangd neocmakelsp marksman json-lsp yaml-language-server; do
    item nvim "nvim.mason.$server" "Mason: $server" '' '' 'install only missing Mason package, wait and verify receipt/executable'
done
for language in c cpp python lua bash cmake markdown markdown_inline vim vimdoc query; do
    item nvim "nvim.parser.$language" "parser: $language" '' '' 'Treesitter install missing parser; wait and verify language.add'
done
item nvim nvim.debugpy debugpy '' '' 'install into Python used by dap-python; never force system pip'
item nvim nvim.lldb 'LLDB DAP adapter' lldb-vscode '' 'apt lldb-14; macOS verify lldb-dap compatibility before changing adapter'
item nvim nvim.font 'Nerd Font / terminal selection' '' '' 'user verifies font selection; file presence alone is not a completed test'
[[ "$PLATFORM" != Linux ]] || item nvim nvim.ptrace 'container attach permission' '' '' 'request required container capability separately'
item clangd clangd.binary clangd clangd '' 'brew llvm (PATH) / apt clangd'
item clangd clangd.config 'clangd user configuration' '' '' 'safe link to repository .config/clangd'
(( FAILURES == 0 ))
