# dotfiles

My dotfiles managed with git submodules.

## What's Included

| Config | Repo | Description |
|--------|------|-------------|
| Neovim | [dotfiles-nvim](https://github.com/LostmanMing/dotfiles-nvim) | Full Neovim IDE setup |
| Tmux | [dotfiles](https://github.com/LostmanMing/dotfiles) | Terminal multiplexer config |
| Lazygit | [dotfiles](https://github.com/LostmanMing/dotfiles) | Git TUI theme config |
| Claude Code | [dotfiles-claude](https://github.com/LostmanMing/dotfiles-claude) | AI assistant config |
| Agent Skills | [dotfiles](https://github.com/LostmanMing/dotfiles) | Shared project skills（`.agents/skills/`） |
| iTerm2 | [dotfiles](https://github.com/LostmanMing/dotfiles) | Terminal profile |

## Installation

Clone only the root repository over HTTPS; do not start with recursive submodules:

```bash
git clone https://github.com/LostmanMing/dotfiles.git ~/dotfiles
```

Bundled skills live in `.agents/skills/<name>/SKILL.md`, a shared project layout for agents that support it, including Codex. Refresh and confirm discovery using the current host's commands, then invoke `/env-setup`.

Hosts with different discovery paths can link individual packages into their native skill directory. For example, Claude Code uses `.claude/skills/` or `~/.claude/skills/`. Check for collisions first; do not overwrite existing skills or modify the Claude submodule merely to register skills. Reload/list commands depend on the host.

Without a skill host, run the bundled implementation directly:

```bash
bash ~/dotfiles/.agents/skills/env-setup/scripts/install.sh --check
bash ~/dotfiles/.agents/skills/env-setup/scripts/install.sh --apply
# If Git, tmux >= 3.8a and Neovim >= 0.13 are already usable, skip source builds:
# bash ~/dotfiles/.agents/skills/env-setup/scripts/activate-shell.sh --apply
# bash ~/dotfiles/.agents/skills/env-setup/scripts/bootstrap.sh --apply
# Restore executable links from preserved builds, without rebuilding:
bash ~/dotfiles/.agents/skills/env-setup/scripts/install.sh --link-only
```

The installer compiles tmux 3.8a and Neovim 0.13.0 from official Git release tags on macOS and Debian/Ubuntu rather than installing their Homebrew/apt binaries. Sources, build caches and versioned installations remain in the repository's ignored `tmp_build/` directory, with executable links in `/usr/local/bin` (may require sudo). `--link-only` restores those links without compiling or changing configuration. Upgrade with explicit `TMUX_VERSION`/`NVIM_VERSION`; override locations with `DOTFILES_BUILD_ROOT`/`DOTFILES_BIN_DIR`. Unrelated system files/links are never overwritten. The minimum also includes fzf >= 0.59, Starship, and shared aliases. `activate-shell.sh --apply` reuses installed tools, otherwise uses Homebrew on macOS or pinned, checksum-verified upstream releases in `~/.local/bin` on Linux x86_64/aarch64. It safely links `~/.aliases` and `~/.config/starship.toml`, then appends a managed source line to the selected shell rc without replacing existing content. Set `DOTFILES_SHELL=zsh` or `bash` if needed. `bootstrap.sh --apply` activates only tmux/Neovim configuration.

The bootstrap reuses a valid `~/dotfiles-nvim`, otherwise initializes only the pinned `.config/nvim` submodule over HTTPS. It refuses link collisions, validates tmux on a private socket, and does not launch Neovim or install plugins. Sourcing an active tmux server requires the explicit `--source-active-tmux` option.

After the minimum environment works, `/env-setup` reports completion, activates the managed Shell source line and reloads a compatible active tmux only when authorized. A subprocess cannot source its parent terminal; it verifies a new real interactive Shell and supplies the matching `source ~/.zshrc` / `source ~/.bashrc` command when needed. It then asks whether to complete the full terminal development environment. Only after consent does the Agent use the per-module dependency checklist to install/configure each missing item and recheck it; desktop tools and Claude are not included.

```bash
bash ~/dotfiles/.agents/skills/env-setup/scripts/environment.sh --check
bash ~/dotfiles/.agents/skills/env-setup/scripts/environment.sh --check --module shell
bash ~/dotfiles/.agents/skills/env-setup/scripts/environment.sh --check --module git --tsv
bash ~/dotfiles/.agents/skills/env-setup/scripts/run-step.sh shell-check -- bash ~/dotfiles/.agents/skills/env-setup/scripts/environment.sh --check --module shell
```

Use the single interaction-check entry instead of temporary Agent-written drivers:

```bash
python3 ~/dotfiles/.agents/skills/env-setup/scripts/verify-runtime.py zsh --full
python3 ~/dotfiles/.agents/skills/env-setup/scripts/verify-runtime.py tmux
python3 ~/dotfiles/.agents/skills/env-setup/scripts/verify-runtime.py nvim
# Focus on the changed feature:
python3 ~/dotfiles/.agents/skills/env-setup/scripts/verify-runtime.py tmux --cases path
python3 ~/dotfiles/.agents/skills/env-setup/scripts/verify-runtime.py nvim --cases lsp --servers lua_ls
python3 ~/dotfiles/.agents/skills/env-setup/scripts/verify-runtime.py nvim --cases notifications,lsp-progress
```

The tmux/Neovim checks use private attached clients, keep the active server/configuration untouched, and save `report.json`, screenshots and diagnostics under ignored `tmp_build/verify-*`. Neovim uses isolated resource copies and disables automatic installation/update inside those copies. Exit 0 means all requested cases passed; 1 is failure; 2 means skipped/unavailable coverage. Internal implementations live under `scripts/runtime/`. Use each module's `--help` for supported cases; LLDB and other unlisted flows are not implied to be verified.

The inventory covers minimum tools, build dependencies, the current Shell, Git/Delta, tmux tools, Neovim plugins plus each configured LSP/parser and DAP dependency, and clangd. `[x]` means the dependency check passed, `[ ]` means missing/outdated/inactive, and `[-]` needs manual verification; installed files are not a substitute for feature tests. Installation and Agent-led steps write timestamped, exit-code-bearing logs under ignored `tmp_build/logs/`. Logs do not dump command arguments or environment variables, but command output must still be checked/redacted before sharing.

## Recovering after a container is destroyed

Keep the whole checkout on a **private persistent mount**, at the same path if possible. `tmp_build/` is already Git-ignored: `src/` and `install/` retain the source builds, and `persist/` holds the private backups. Stop the agents and editors before copying; do not run two containers against the same live profile at once.

```bash
scripts=~/dotfiles/.agents/skills/env-setup/scripts # adjust to your mounted checkout
# Before destroying the old container (omit --apply to preview):
python3 "$scripts/persist.py" backup --env --agent qoder --agent claude --apply

# In the new container, before first launch of agents, Neovim or TPM:
python3 "$scripts/persist.py" restore --env --agent qoder --agent claude --apply
bash "$scripts/install.sh" --link-only # if the saved builds run on this image
# Then run /env-setup to activate the configs and complete missing system dependencies.
```

Select only the agents you use, repeat `--agent NAME` for other `~/.NAME` directories, or pass `--path .config/example` for specific paths. `--env` saves Neovim data/state (including plugins, parsers and Mason), TPM plugins, ble.sh, and home-installed fzf/Starship if present. Agent binaries and system packages are reinstalled on the new image; shell/Git identity and unrelated home files are not collected by default. Nested symlinks are kept without copying their targets, so keep those paths available separately. Source builds and native plugins are best reused with the same image, architecture and mount paths; use `--profile NAME` for independent containers or incompatible images.

Restore refuses to replace existing files or unrelated symlinks. Restored directories are live symlinks into the saved data; future writes go to the persistent mount. Standalone files such as `~/.claude.json` are copied instead because the client may replace them atomically; run `backup` again before destroying the container to capture their changes. Keep the mount private (same UID across containers); its contents may contain credentials and conversations. Some sessions depend on absolute workspace paths or login state, so keep the workspace paths and re-authenticate when needed. Git ignore is not encryption or protection against losing the persistent volume.

## Agent Skills

| Skill | Purpose |
|-------|---------|
| `/env-setup` | 脚本安装可用最小环境，确认后由 Agent 按依赖清单补全终端配置，保留逐步日志 |
| `/develop-dotfiles` | 总入口；协调根仓库、子模块和跨模块修改 |
| `/develop-neovim` | Neovim 插件、Lua、键位、LSP/DAP 与真实启动验证 |
| `/develop-tmux` | tmux 配置、脚本、popup、状态和隔离 server 验证 |

按当前 Agent 宿主的原生方式刷新并确认所需技能可用。总入口在任务涉及 Neovim 或 tmux 时会调用对应子 skill。

## Structure

```
~/dotfiles/
├── .config/
│   ├── nvim/          → LostmanMing/dotfiles-nvim (submodule)
│   ├── tmux/          → tmux config
│   ├── clangd/        → clang-tidy 调整
│   └── starship.toml  → prompt (bash/zsh 共用)
├── .claude/           → LostmanMing/dotfiles-claude (submodule)
├── .agents/
│   └── skills/        → shared project skill packages
├── iterm2/            → iTerm2 profile
├── .zshrc
├── .zprofile
├── .bashrc
├── .aliases
├── .gitconfig         → git + delta（追加到本地）
└── AGENTS.md
```

## How It Works

Some configs live directly in this root repo; Neovim and Claude are submodules. On fresh machines, Neovim may also be linked directly from an existing `~/dotfiles-nvim` checkout instead of initializing the submodule immediately. Symlinks from `~/.config/<app>` point to whichever checked-out config you choose.

```
dotfiles/          ~/.config/
├── .config/      ├── nvim → ~/dotfiles/.config/nvim
│   └── nvim/  ←──┘
```

## Adding a New Config

```bash
cd ~/dotfiles
git submodule add <repo-url> .config/<app-name>
ln -s ~/dotfiles/.config/<app-name> ~/.config/<app-name>
git commit -m "feat: add <app-name> config"
```

## Updating Submodules

```bash
cd ~/dotfiles

# Preferred: update only the component you are working on.
git submodule update --remote --merge .config/nvim
# or:
git submodule update --remote --merge .claude

# Only when intentionally updating everything:
git submodule update --remote --merge
git commit -m "chore: update submodules"
```
