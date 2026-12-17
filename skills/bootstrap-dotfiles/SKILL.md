---
name: bootstrap-dotfiles
description: Install and safely activate the minimum tmux and Neovim environment using bundled scripts. Use on fresh machines, after clone, when tmux prefix bindings are inactive, when reusing ~/dotfiles-nvim, or when recursive SSH submodules are slow or blocked.
argument-hint: [check or install and activate the base environment]
---

# Bootstrap Dotfiles

Use the bundled scripts; do not research or reconstruct installation commands on every run.

## Workflow

1. Run `bash <SKILL_DIR>/scripts/install.sh --check` once. Report missing tools and configuration collisions.
2. If the user requested installation of the minimum environment, run `bash <SKILL_DIR>/scripts/install.sh --apply`; otherwise obtain approval for installing the reported tools. The script installs build prerequisites only, builds both tools from official Git release tags in persistent directories, links their installed executables, then calls `bootstrap.sh --apply`. Existing matching source-built installations are reused, not rebuilt. Never replace this with Homebrew tmux/Neovim formulas or binary release downloads.
3. Resolve collisions with the user; never overwrite, move or delete their existing configuration. If only activation is needed, use `bash <SKILL_DIR>/scripts/bootstrap.sh --apply` directly.
4. Do not run configured Neovim or install optional components. Report the selected checkout and any failures; do not repeat installation steps the script already completed.
5. Never source an active tmux server unless the user explicitly approves `--source-active-tmux`. Neither script restarts or kills that server.

## Installation Boundaries

- Both macOS and Debian/Ubuntu compile official tmux 3.8a and Neovim 0.13.0 sources. Homebrew/apt installs build prerequisites only; macOS also requires working Command Line Tools. Never bypass workspace restrictions or signing failures.
- Default persistent root: `<DOTFILES_ROOT>/tmp_build`, resolved relative to the script rather than the current working directory. The root `.gitignore` excludes this entire directory. Despite its name, it is not automatically cleaned. Source worktrees are `src/tmux` and `src/neovim`; their build outputs, Neovim `.deps` cache and versioned `install/tmux-<version>` / `install/nvim-<version>` runtimes remain after completion or failure. No compilation runs in `/tmp`.
- Executables are symlinked into `/usr/local/bin`. `sudo` may be required for this directory. `DOTFILES_BUILD_ROOT` and `DOTFILES_BIN_DIR` can override the locations; no rc or global Git config is edited. Keep this directory ahead of other tmux/Neovim installations on PATH.
- `--link-only` restores both links from existing builds without network, compilation, dependency installation or configuration activation. Preserve the entire runtime, including Neovim's share directory, not only the binary.
- Upgrades use explicit `TMUX_VERSION` / `NVIM_VERSION` release tags. Existing source worktrees must have the expected origin and no tracked changes; fetch only the requested missing tag, preserve untracked build caches and older installations. This permission applies only to these dedicated program sources, not the user's dotfiles-nvim configuration worktree.
- Matching managed links may be updated; unrelated links and regular system executables are never overwritten. Unsupported platforms, source/build/dependency errors stop the script before switching executable links. Both source installation and activation require tmux >= 3.8a (3.8 and 3.8 prereleases do not meet the minimum).
- TPM, fzf/tldr, ripgrep, ruby, yazi, plugins, tree-sitter-cli, LSP/DAP, Claude and shell decoration remain optional follow-up work.

## Safety Rules

- `--check` is read-only. No global Git configuration, user rc or active server changes.
- Prefer a valid `~/dotfiles-nvim`; preserve its commit, branch, dirty state and remotes. Otherwise initialize only the pinned `.config/nvim` submodule over HTTPS, never recursively.
- Never fetch, pull, reset, clean or check out an existing Neovim configuration worktree.
- Configuration links are created only when missing. Neovim is version-checked without launching its configuration; tmux is verified on a private socket.

## Commands

```bash
bash <SKILL_DIR>/scripts/install.sh --check
bash <SKILL_DIR>/scripts/install.sh --apply

# Recover system executable links without rebuilding or touching configurations.
bash <SKILL_DIR>/scripts/install.sh --link-only

# To upgrade, explicitly set the desired release tags in TMUX_VERSION/NVIM_VERSION.
# Only when explicitly approved; reloads without restarting.
bash <SKILL_DIR>/scripts/install.sh --apply --source-active-tmux

# Regression tests use isolated homes, servers and mocked package managers.
bash <SKILL_DIR>/scripts/verify.sh
```
