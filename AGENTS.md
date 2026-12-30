# AGENTS.md — LostmanMing dotfiles

本文件供 AI Agent 在配置环境时作为 Skill 参考。

**重要**: 不要一次性安装所有配置。先向用户列出可选配置清单，让用户自行选择需要哪些。每个配置独立安装，互不依赖。

## 空机器快速启动顺序

空机器初始化、clone 后激活、tmux prefix 未生效、复用 `~/dotfiles-nvim` 或子模块 SSH 卡住时，统一使用 `/env-setup`。不要从 `git clone --recurse-submodules` 或 blanket recursive submodule update 开始，也不要手写 `ln -sfn` 覆盖已有配置。

该 skill 先运行 `scripts/environment.sh --check --module minimal`；已有合格的 Git、tmux 和 Neovim 时用 `activate-shell.sh --check/--apply` 与 `bootstrap.sh --check/--apply`，不检查缺失的源码缓存或重新编译。最小范围含 fzf >= 0.59、Starship、共享别名和提示符主题；`activate-shell.sh` 复用已有工具、拒绝覆盖冲突配置，只追加受管 rc 加载行。仅缺少运行时依赖时再运行 `install.sh --check`，获准后调用 `install.sh --apply`，不让 Agent 重写安装流程。macOS/Debian/Ubuntu 都从官方 Git 发布 tag 编译 tmux 3.8a 与 Neovim 0.13.0，tmux/Neovim 不用 Homebrew/apt 的预编译版本。源码、构建缓存和版本化安装保留在仓库内被 Git 忽略的 `tmp_build/` 目录，可执行文件链接到 `/usr/local/bin`；`install.sh --link-only` 可直接恢复链接，不重新编译、不激活配置。升级用 `TMUX_VERSION`/`NVIM_VERSION` 指定 tag；仅更新脚本管理的二进制链接，拒绝覆盖无关系统文件，不改 rc、不装可选组件。仅激活 tmux/Neovim 配置可运行 `bootstrap.sh --apply`（tmux 最低 3.8a，3.8/3.8-rc 不满足）。tmux 会先在私有 socket 验证；只有用户明确许可时才 source 当前 server，且不会 kill/restart。Neovim 优先复用有效的 `~/dotfiles-nvim`，否则只初始化 pinned `.config/nvim` 子模块，不启动配置或插件安装。

最小环境完成后必须立即告知用户并完成可执行的 source 验证；当前父 Shell 无法由子进程修改时，明确说明并给出对应 source 命令。随后用 AskUserQuestion 询问是否继续全量补全；用户同意后由 Agent 调用 `scripts/environment.sh --check`，按当前系统分模块列出所有依赖，逐项安装、复查、打勾。全量范围仅含 Shell、Git、tmux、Neovim/LSP/DAP 与 clangd，不包括 Claude 或 macOS 桌面组件。依赖缺失、版本过旧、已安装未激活与人工确认分开报告；每一步用 `scripts/run-step.sh` 留日志到忽略的 `tmp_build/logs/`，不得因命令返回 0 就把未验证功能标为完成。公共只读 submodule URL 默认用 HTTPS；需要 push 权限时只改对应工作树的本地 remote/config，不修改全局 Git config。

## 容器环境持久化

仓库放在持久卷时，复用忽略的 `tmp_build/src`、`tmp_build/install`；Agent 与开发环境状态用 `scripts/persist.py backup|restore`（位于 env-setup skill）保存到 `tmp_build/persist/`。用 `--env`、`--agent NAME`、`--path .PATH` 选择内容；默认只预览，只有明确要求迁移时才 `--apply`。先退出 Agent/编辑器，再备份；新容器先恢复缺失路径，再启动 Agent 和执行 `/env-setup`。恢复不覆盖现有文件，目录用软链、独立文件复制。备份可能含登录凭证和会话，禁止加入 Git 或上传；保持挂载路径、UID 和工作目录一致，详见 README。

## 开发 Skill 路由

通用项目技能位于 `.agents/skills/<skill-name>/SKILL.md`，供支持该目录的 Agent 直接发现；其他宿主按各自原生方式注册同一份技能。刷新与查看技能的命令以当前宿主为准。

维护本仓库时使用 `/develop-dotfiles`。涉及 Neovim（`.config/nvim/**` 或独立 `dotfiles-nvim` 仓库）必须进一步调用 `/develop-neovim`；涉及 `.config/tmux/**` 必须调用 `/develop-tmux`；跨 tmux/Neovim 的剪贴板或导航改动两者都调用。模块细节以各自 `AGENTS.md` 和代码为准。

交互验收统一调用 `python3 .agents/skills/env-setup/scripts/verify-runtime.py`，选择 `zsh`、`bash`、`tmux` 或 `nvim` 子命令，用模块的 `--help`/`--cases` 选择受影响场景；不再临时手写 PTY/Lua 驱动。未覆盖场景需扩展维护中的测试，跳过或缺依赖不得标为通过。

---

## 1. Claude Code

### 配置清单

```
.claude/
├── settings.json              # 主配置（插件、主题）
├── settings.local.json        # 本地敏感配置（API key，不入 git）
├── CLAUDE.md                  # 自定义指令
├── providers/
│   ├── anthropic.json
│   ├── deepseek.json
│   └── qwen.json
├── integration.sh
├── integration-providers.sh
└── setup.sh                   # API Key 设置脚本
```

### 安装

```bash
cd ~/dotfiles && git submodule update --init .claude
ln -sf ~/dotfiles/.claude ~/.claude
bash ~/.claude/setup.sh deepseek    # 输入 API Key
```

### Providers

| Provider | Model |
|----------|-------|
| `anthropic` | claude-sonnet-4-6 |
| `deepseek` | deepseek-v4-pro |
| `qwen` | qwen3-coder |

---

## 2. Shell

本仓库只保存个人追加配置，不全量覆盖。使用时**追加**到本地已有配置。

Ctrl-Z 固定留给 tmux 前缀：所有交互 Shell rc 都禁用 TTY suspend 和行编辑器的 Ctrl-Z，Bash 必须在加载 ble.sh 前设置 `stty susp undef`；ble.sh 各编辑模式绑定 nop，Neovim 各模式绑定 Nop。不要忽略整个 SIGTSTP 或关闭作业控制，显式 suspend/fg/bg 仍保留；不要修改 tmux 的 C-z 前缀来规避冲突。

### 依赖

Ubuntu/Debian：

```bash
apt-get update
apt-get install -y bash-completion fzf zoxide gawk git make fd-find ripgrep bat file tree tldr
tldr --update                 # 首次下载页面缓存；之后按需手动更新
```

`extract` 的 RAR 和 7z 分支统一使用 7-Zip：macOS 安装 `sevenzip`，Debian/Ubuntu 安装 `p7zip-full`；RAR 会解压到与压缩包同名的目录，不再单独依赖 `unrar`。

Ubuntu 22.04 apt 没有 `eza`，需要先有 Cargo/Rust 工具链，再用 Cargo 安装：

```bash
cargo install eza --locked
cargo install vivid --locked
```

`vivid` 可用于手动生成 `LS_COLORS`，但当前配置不用 vivid 主题，避免文件名颜色过多；`LS_COLORS` 只区分目录、普通文件、可执行文件，`EZA_COLORS` 只把目录/可执行文件和少量 metadata/git 状态压到低对比颜色，`ls` / `ll` / `la` / `l` / `tree` 用 `eza --color=auto`。默认 vivid 主题列表里没有 `eva`。Ubuntu 的 `bat` 命令名是 `batcat`，`.aliases` 会自动把 `bat` 和 `cat` 映射到可用命令。

Bash 的现代输入体验依赖 `ble.sh`（自动建议、语法高亮、补全增强），需要单独下载安装：

```bash
mkdir -p ~/Codes/repos
git clone --depth 1 https://github.com/akinomyoga/ble.sh.git ~/Codes/repos/ble.sh
make -C ~/Codes/repos/ble.sh install PREFIX="$HOME/.local"
```

`.bashrc` 已写成条件加载：如果 `~/.local/share/blesh/ble.sh` 不存在，不会影响 Bash 启动。启用 `ble.sh` 时，fzf 的 `**<Tab>` 补全和快捷键必须通过 `~/.blerc` 里的 `ble-import integration/fzf-completion` / `ble-import integration/fzf-key-bindings` 接入；不要在这种情况下直接 `eval "$(fzf --bash)"`，否则会被 `ble.sh` 接管后失效。

`zoxide` 只初始化 `z` 命令，不把 `cd` 强制替换成函数；如需智能跳转用 `z <关键词>`。Ubuntu 22.04 apt 里的 `zoxide 0.4.3` 不要用 `zoxide init bash --cmd cd`，会导致 `cd` 递归卡住。

### 安装

先确认当前终端类型（`echo $SHELL`），选择对应文件：

```bash
# Zsh 用户：追加 .zshrc
cat ~/dotfiles/.zshrc >> ~/.zshrc

# Bash 用户：追加 .bashrc
cat ~/dotfiles/.bashrc >> ~/.bashrc

# 通用别名（软链，bash/zsh 共用）
ln -sf ~/dotfiles/.aliases ~/.aliases

# ble.sh 极简配色（关闭语法/文件名/变量类型高亮，只保留灰色自动建议和补全菜单）
ln -sf ~/dotfiles/.blerc ~/.blerc

# starship 提示符配置（bash/zsh 统一使用，p10k 已移除）
ln -sf ~/dotfiles/.config/starship.toml ~/.config/starship.toml
# 需安装 starship 二进制（未安装则自动回落默认 PS1）：
# 从 GitHub Release 下载 starship-x86_64-unknown-linux-gnu.tar.gz，
# 解压后 install starship /usr/local/bin/（网络差走 ghfast.top 镜像）
```

---

## 3. Git

本仓库只保存个人追加配置，不全量覆盖。**追加**到本地已有的 `~/.gitconfig`：

```bash
cat ~/dotfiles/.gitconfig >> ~/.gitconfig
```

有意不收录、留在各机器本地的两段：

| 段 | 原因 |
|----|------|
| `[user]` name / email | 每人每机不同 |
| `[http]` version | 特定网络环境的兼容开关，不该无条件套用 |

配置内容是 delta（语法高亮 diff、词级差异、双栏、双列行号）。需要装二进制：

```bash
cargo install git-delta        # 或从 GitHub Release 下 delta 二进制
```

**没装也不会坏**：`core.pager` 写的是 `delta || less -FRX`，delta 缺失时回落到 less。
不加这个回落的话，git spawn 分页器失败后会静默降级成直接写终端——`git log`
把全部提交一次性倾泻出来、屏幕停在最老那条，且 git 不报任何错误。

追加后用 `git config --show-origin --get core.pager` 复核是否生效。

---

## 4. Neovim

> 详见 `.config/nvim/AGENTS.md`

根 dotfiles 集成统一运行 `/env-setup`；它会安全选择独立 checkout 或 pinned 子模块并拒绝覆盖 `~/.config/nvim`。基础阶段只检查 Neovim >= 0.13，不启动配置；lazy.nvim、plugins、LSP 和 DAP 后置。

## 5. Tmux

> 详见 `.config/tmux/README.md`

根 dotfiles 集成统一运行 `/env-setup`；它先创建安全链接并在私有 socket 验证，只有用户明确许可才 source 当前 server。完成后即可使用 `prefix=C-z`、`h/j/k/l` 导航和 `\`/`-` 分屏；`prefix + Enter` 进入原生复制模式，支持按字符或搜索跳转，不需要第三方插件；tldr 和 Yazi 按需安装。

---

## 6. clangd

用户级配置，关闭 clang-tidy 的命名风格检查（"invalid case style for variable ..."），其它检查保留。

```bash
ln -sf ~/dotfiles/.config/clangd ~/.config/clangd
```

---

## 7. iTerm2 (macOS)

```bash
ln -sf ~/dotfiles/iterm2/iterm2.json \
  ~/Library/Application\ Support/iTerm2/DynamicProfiles/iterm2.json
```
