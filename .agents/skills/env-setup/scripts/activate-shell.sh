#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 && ( "$1" == --check || "$1" == --apply ) ]] || {
    printf 'Usage: activate-shell.sh --check|--apply (DOTFILES_SHELL=bash|zsh)\n' >&2
    exit 2
}
MODE=${1#--}
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
[[ "${HOME:-}" == /* && -d "$HOME" ]] || exit 1
SHELL_KIND=${DOTFILES_SHELL:-${SHELL:-bash}}
SHELL_KIND=${SHELL_KIND##*/}
case "$SHELL_KIND" in bash|zsh) ;; *) printf 'FAIL select DOTFILES_SHELL=bash or zsh\n' >&2; exit 1 ;; esac
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../../../.." && pwd -P)
fail() { printf 'FAIL %s\n' "$*" >&2; exit 1; }
command -v "$SHELL_KIND" >/dev/null || fail "$SHELL_KIND is required"
command -v python3 >/dev/null || fail 'python3 is required'
RC="$HOME/.${SHELL_KIND}rc"
MARKER='# dotfiles managed shell integration'
printf -v SOURCE '%q' "$SCRIPT_DIR/shell-integration.sh"
LINE="[[ -r $SOURCE ]] && source $SOURCE"
APPEND_RC=0
if [[ -f "$RC" ]] && grep -Fxq "$LINE" "$RC" 2>/dev/null; then
    printf 'OK managed Shell integration already configured in %s\n' "$RC"
else
    [[ ! -L "$RC" && ( ! -e "$RC" || ( -f "$RC" && -w "$RC" ) ) ]] || fail "existing rc must be reviewed: $RC"
    if grep -Fq "$MARKER" "$RC" 2>/dev/null; then
        fail "existing managed block points elsewhere; preserve and review $RC"
    fi
    APPEND_RC=1
    printf 'PLAN append managed Shell integration to %s\n' "$RC"
fi

check_link() {
    local target=$1 source=$2
    [[ -r "$source" ]] || fail "missing shared configuration: $source"
    if [[ "$target" -ef "$source" ]]; then
        printf 'OK shared configuration: %s\n' "$target"
    elif [[ -e "$target" || -L "$target" ]]; then
        fail "existing configuration preserved: $target"
    else
        printf 'PLAN link %s -> %s\n' "$target" "$source"
    fi
}
[[ ! -e "$HOME/.config" && ! -L "$HOME/.config" || -d "$HOME/.config" ]] || fail "not a configuration directory: $HOME/.config"
check_link "$HOME/.aliases" "$ROOT/.aliases"
check_link "$HOME/.config/starship.toml" "$ROOT/.config/starship.toml"

for tool in fzf starship; do
    DOTFILES_SHELL="$SHELL_KIND" python3 -I "$SCRIPT_DIR/complete-item.py" "shell.$tool" "--$MODE"
done

if [[ "$MODE" == apply ]]; then
    mkdir -p "$HOME/.config"
    [[ "$HOME/.aliases" -ef "$ROOT/.aliases" ]] || ln -s "$ROOT/.aliases" "$HOME/.aliases"
    [[ "$HOME/.config/starship.toml" -ef "$ROOT/.config/starship.toml" ]] || ln -s "$ROOT/.config/starship.toml" "$HOME/.config/starship.toml"
    if (( APPEND_RC )); then
        printf '\n%s\n%s\n' "$MARKER" "$LINE" >> "$RC"
    fi
    printf 'OK minimum Shell tools and configuration are ready\n'
fi
printf 'SOURCE source %q\n' "$RC"
printf 'NOTE run SOURCE in the current terminal; a child process cannot change its parent Shell\n'
