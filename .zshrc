# If you come from bash you might have to change your $PATH.
# export PATH=$HOME/bin:$HOME/.local/bin:/usr/local/bin:$PATH

# Path to your Oh My Zsh installation.
export ZSH="$HOME/.oh-my-zsh"

# Set name of the theme to load --- if set to "random", it will
# load a random theme each time Oh My Zsh is loaded, in which case,
# to know which specific one was loaded, run: echo $RANDOM_THEME
# See https://github.com/ohmyzsh/ohmyzsh/wiki/Themes
ZSH_THEME="robbyrussell"

# Set list of themes to pick from when loading at random
# Setting this variable when ZSH_THEME=random will cause zsh to load
# a theme from this variable instead of looking in $ZSH/themes/
# If set to an empty array, this variable will have no effect.
# ZSH_THEME_RANDOM_CANDIDATES=( "robbyrussell" "agnoster" )

# Uncomment the following line to use case-sensitive completion.
# CASE_SENSITIVE="true"

# Uncomment the following line to use hyphen-insensitive completion.
# Case-sensitive completion must be off. _ and - will be interchangeable.
# HYPHEN_INSENSITIVE="true"

# Uncomment one of the following lines to change the auto-update behavior
# zstyle ':omz:update' mode disabled  # disable automatic updates
# zstyle ':omz:update' mode auto      # update automatically without asking
# zstyle ':omz:update' mode reminder  # just remind me to update when it's time

# Uncomment the following line to change how often to auto-update (in days).
# zstyle ':omz:update' frequency 13

# Uncomment the following line if pasting URLs and other text is messed up.
# DISABLE_MAGIC_FUNCTIONS="true"

# Uncomment the following line to disable colors in ls.
# DISABLE_LS_COLORS="true"

# Uncomment the following line to disable auto-setting terminal title.
# DISABLE_AUTO_TITLE="true"

# Uncomment the following line to enable command auto-correction.
# ENABLE_CORRECTION="true"

# Uncomment the following line to display red dots whilst waiting for completion.
# You can also set it to another string to have that shown instead of the default red dots.
# e.g. COMPLETION_WAITING_DOTS="%F{yellow}waiting...%f"
# Caution: this setting can cause issues with multiline prompts in zsh < 5.7.1 (see #5765)
# COMPLETION_WAITING_DOTS="true"

# Uncomment the following line if you want to disable marking untracked files
# under VCS as dirty. This makes repository status check for large repositories
# much, much faster.
# DISABLE_UNTRACKED_FILES_DIRTY="true"

# Uncomment the following line if you want to change the command execution time
# stamp shown in the history command output.
# You can set one of the optional three formats:
# "mm/dd/yyyy"|"dd.mm.yyyy"|"yyyy-mm-dd"
# or set a custom format using the strftime function format specifications,
# see 'man strftime' for details.
# HIST_STAMPS="mm/dd/yyyy"

# Would you like to use another custom folder than $ZSH/custom?
# ZSH_CUSTOM=/path/to/new-custom-folder

# Which plugins would you like to load?
# Standard plugins can be found in $ZSH/plugins/
# Custom plugins may be added to $ZSH_CUSTOM/plugins/
# Example format: plugins=(rails git textmate ruby lighthouse)
# Add wisely, as too many plugins slow down shell startup.
plugins=(git web-search)

source $ZSH/oh-my-zsh.sh

# Znap - fast plugin manager
[[ -r ~/Codes/repos/znap/znap.zsh ]] ||
    git clone --depth 1 -- \
        https://github.com/marlonrichert/zsh-snap.git ~/Codes/repos/znap
source ~/Codes/repos/znap/znap.zsh

# User configuration

# export MANPATH="/usr/local/man:$MANPATH"

# You may need to manually set your language environment
# export LANG=en_US.UTF-8

# Preferred editor
export EDITOR='nvim'
export VISUAL='nvim'

# Compilation flags
# export ARCHFLAGS="-arch $(uname -m)"

# Set personal aliases, overriding those provided by Oh My Zsh libs,
# plugins, and themes. Aliases can be placed here, though Oh My Zsh # users are encouraged to define aliases within a top-level file in
# the $ZSH_CUSTOM folder, with .zsh extension. Examples:
# - $ZSH_CUSTOM/aliases.zsh
# - $ZSH_CUSTOM/macos.zsh
# For a full list of active aliases, run `alias`.
#
# Example aliases
# alias zshconfig="mate ~/.zshrc"
# alias ohmyzsh="mate ~/.oh-my-zsh"
znap source zsh-users/zsh-syntax-highlighting
znap source zsh-users/zsh-autosuggestions

# >>> conda initialize >>>
# !! Contents within this block are managed by 'conda init' !!
__conda_setup="$('/Users/zhaogm/anaconda3/bin/conda' 'shell.zsh' 'hook' 2> /dev/null)"
if [ $? -eq 0 ]; then
    eval "$__conda_setup"
else
    if [ -f "/Users/zhaogm/anaconda3/etc/profile.d/conda.sh" ]; then
        . "/Users/zhaogm/anaconda3/etc/profile.d/conda.sh"
    else
        export PATH="/Users/zhaogm/anaconda3/bin:$PATH"
    fi
fi
unset __conda_setup
# <<< conda initialize <<<

export PATH="/usr/local/bin:$PATH"

# opencode
export PATH=/Users/zhaogm/.opencode/bin:$PATH
export PATH="$HOME/.local/bin:$PATH"

# npm 全局包（dsh 等）
export PATH="$HOME/.npm-global/bin:$PATH"

# 所有 cmake 构建自动生成 compile_commands.json（clangd 找头文件用，CMake ≥3.17）
export CMAKE_EXPORT_COMPILE_COMMANDS=1

# colors
export LS_COLORS='di=38;5;75:ex=38;5;114:fi=0'
export EZA_COLORS='di=38;5;75:ex=38;5;114:fi=0:da=38;5;244:sn=38;5;244:sb=38;5;244:uu=38;5;244:un=38;5;244:gu=38;5;244:gn=38;5;244:ur=38;5;244:uw=38;5;244:ux=38;5;244:gr=38;5;244:gw=38;5;244:gx=38;5;244:tr=38;5;244:tw=38;5;244:tx=38;5;244:ga=38;5;244:gm=38;5;244:gd=38;5;244:gv=38;5;244:gt=38;5;244:gi=38;5;244:gc=38;5;244'

# aliases (shared with bash)
[[ -f ~/.aliases ]] && . ~/.aliases
command -v eza >/dev/null && (( $+functions[compdef] )) && compdef eza=ls

# fzf
[[ -r /usr/share/doc/fzf/examples/completion.zsh ]] && source /usr/share/doc/fzf/examples/completion.zsh
[[ -r /usr/share/doc/fzf/examples/key-bindings.zsh ]] && source /usr/share/doc/fzf/examples/key-bindings.zsh

# directory jumping
command -v zoxide >/dev/null && eval "$(zoxide init zsh)"

# starship 提示符（配置 ~/.config/starship.toml，与 bash 共用）；未安装则用 omz 默认主题
command -v starship >/dev/null && eval "$(starship init zsh)"

# Claude Code（未配置 .claude 的机器跳过）
[[ -f ~/.claude/integration.sh ]] && source ~/.claude/integration.sh
[[ -f ~/.claude/integration-providers.sh ]] && source ~/.claude/integration-providers.sh

# Ctrl-Z 留给 tmux，不触发终端或行编辑器挂起。
if [[ -o interactive ]]; then
    [[ -t 0 ]] && stty susp undef
    bindkey -M emacs '^Z' undefined-key
    bindkey -M viins '^Z' undefined-key
    bindkey -M vicmd '^Z' undefined-key
fi
