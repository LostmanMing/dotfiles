# 保留用户原有 rc，只加载已经安装的功能；重复 source 不重复注册 Zsh 插件。
if [ -n "${BASH_VERSION:-}" ]; then
    _dotfiles_file=${BASH_SOURCE[0]}
elif [ -n "${ZSH_VERSION:-}" ]; then
    eval '_dotfiles_file=${(%):-%x}'
else
    return 0
fi
_dotfiles_root=$(CDPATH= cd -- "$(dirname -- "$_dotfiles_file")/../../../.." && pwd -P)
export PATH="${DOTFILES_BIN_DIR:-/usr/local/bin}:$HOME/.local/bin:$PATH"
export EDITOR=nvim VISUAL=nvim CMAKE_EXPORT_COMPILE_COMMANDS=1
[[ -f "$HOME/.aliases" ]] && . "$HOME/.aliases"

if [ -n "${ZSH_VERSION:-}" ] && [[ -o interactive ]]; then
    [[ -t 0 ]] && stty susp undef
    bindkey -M emacs '^Z' undefined-key
    bindkey -M viins '^Z' undefined-key
    bindkey -M vicmd '^Z' undefined-key
    if (( ! $+functions[compdef] )); then
        autoload -Uz compinit
        compinit
    fi
    if command -v fzf >/dev/null 2>&1 && [[ -z "${_DOTFILES_FZF_ZSH:-}" ]]; then
        source <(fzf --zsh)
        _DOTFILES_FZF_ZSH=1
    fi
    command -v zoxide >/dev/null 2>&1 && eval "$(zoxide init zsh)"
    command -v starship >/dev/null 2>&1 && eval "$(starship init zsh)"
    _dotfiles_plugins="${DOTFILES_BUILD_ROOT:-$_dotfiles_root/tmp_build}/src"
    if [[ -z "${_DOTFILES_AUTOSUGGESTIONS:-}" ]]; then
        for _dotfiles_plugin in "$_dotfiles_plugins/zsh-autosuggestions/zsh-autosuggestions.zsh" "$HOME/.oh-my-zsh/custom/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh" "$HOME/Codes/repos/zsh-autosuggestions/zsh-autosuggestions.zsh"; do
            if [[ -r "$_dotfiles_plugin" ]]; then source "$_dotfiles_plugin"; _DOTFILES_AUTOSUGGESTIONS=1; break; fi
        done
    fi
    if [[ -z "${_DOTFILES_SYNTAX_HIGHLIGHTING:-}" ]]; then
        for _dotfiles_plugin in "$_dotfiles_plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh" "$HOME/.oh-my-zsh/custom/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh" "$HOME/Codes/repos/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh"; do
            if [[ -r "$_dotfiles_plugin" ]]; then source "$_dotfiles_plugin"; _DOTFILES_SYNTAX_HIGHLIGHTING=1; break; fi
        done
    fi
elif [ -n "${BASH_VERSION:-}" ] && [[ $- == *i* ]]; then
    [[ -t 0 ]] && stty susp undef
    bind -m emacs-standard '"\C-z": ""'
    bind -m vi-insert '"\C-z": ""'
    bind -m vi-command '"\C-z": ""'
    for _dotfiles_completion in /usr/share/bash-completion/bash_completion /opt/homebrew/etc/profile.d/bash_completion.sh /usr/local/etc/profile.d/bash_completion.sh; do
        [[ -r "$_dotfiles_completion" ]] && . "$_dotfiles_completion" && break
    done
    command -v zoxide >/dev/null 2>&1 && eval "$(zoxide init bash)"
    command -v starship >/dev/null 2>&1 && eval "$(starship init bash)"
    if [[ -r "$HOME/.local/share/blesh/ble.sh" ]]; then
        [[ -n "${BLE_VERSION:-}" ]] || . "$HOME/.local/share/blesh/ble.sh"
    elif command -v fzf >/dev/null 2>&1; then
        eval "$(fzf --bash)"
    fi
fi
unset _dotfiles_file _dotfiles_root _dotfiles_plugins _dotfiles_plugin _dotfiles_completion
