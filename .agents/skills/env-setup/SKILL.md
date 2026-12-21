---
name: env-setup
description: Script-first setup of a usable tmux/Neovim environment, followed by an optional Agent-led completion of Shell, Git, tmux, Neovim/LSP/DAP and clangd. Includes read-only dependency checklists and persistent per-step logs. Use on new machines, after clone, environment recovery, or missing Shell suggestions/completion.
argument-hint: "[check, minimum install, or complete terminal environment]"
---

# Environment Setup

Resolve the physical `<SKILL_DIR>` and its `../../..` as `<DOTFILES_ROOT>`. Use scripts to get the minimum environment working quickly, then complete remaining details only after the user agrees. Exclude desktop components and Claude from full installation.

## Minimum environment

1. Read root `AGENTS.md`, preserve Git/submodule dirty state and identify the user's actual interactive Shell. Use `DOTFILES_SHELL=zsh` or `bash` consistently when the login Shell differs from the terminal being configured.
2. Run `bash <SKILL_DIR>/scripts/environment.sh --check --module minimal` first. If the runtime tools/configuration are ready, run only `bootstrap.sh --check`; skip build inventory and source-cache checks. Otherwise check `--module build` and `install.sh --check`. Exit 1 from a checklist means gaps, not a failed installation.
3. If the user requested environment installation, run `bash <SKILL_DIR>/scripts/install.sh --apply`. For an existing usable tmux >= 3.8a and Neovim >= 0.13, use `bootstrap.sh --apply` to activate quickly without recompiling; source compilation remains the default when tools must be installed. If only links were lost, use `install.sh --link-only`.
4. The user's request to set up and source the minimum environment authorizes reloading the active tmux after private verification. When `TMUX` is set and the server is >= 3.8a, add `--source-active-tmux`. Do not restart/kill it. If they said not to touch their current session, omit the flag and report that exception. An old server must finish naturally; client upgrade does not upgrade it.
5. Run `bash <SKILL_DIR>/scripts/run-step.sh shell-activation -- bash <SKILL_DIR>/scripts/activate-shell.sh --apply`. Never overwrite the rc. For Zsh, run `run-step.sh shell-source --timeout 45 -- python3 <SKILL_DIR>/scripts/verify-runtime.py zsh --minimum`; reuse this PTY verifier instead of writing an inline harness. For Bash, source/verify in an isolated terminal you control. Never send keys to the user's editor/Agent pane. Give `source ~/.zshrc` or `source ~/.bashrc` for the inaccessible parent terminal and state that only an isolated Shell was verified.
6. Tell the user the minimum environment is complete, which checkout was used, what was sourced and where the log is. Do not wait until full installation to provide this milestone.
7. Immediately call `AskUserQuestion`: “最小环境已安装并完成可执行的 source 验证，是否继续全量补全终端开发环境？” Offer “继续全量补全” (Shell, Git, tmux, Neovim/LSP/DAP and clangd) and “仅保留最小环境”. Describe any parent-Shell/source limitation in the milestone first. If they decline, stop; do not install optional packages. If the tool is unavailable, stop and ask in text rather than inferring consent.

## Full completion after approval

1. Run `bash <SKILL_DIR>/scripts/run-step.sh dependency-check -- bash <SKILL_DIR>/scripts/environment.sh --check`. The checker is read-only, never launches configured Neovim or prints rc/credential contents. It detects current OS and Bash/Zsh; macOS and Debian/Ubuntu have different package/command names. `--tsv` gives module, stable item ID, status, label, detail and installation hint for automation.
2. Present the complete checklist grouped by `minimal`, `build`, `shell`, `git`, `tmux`, `nvim` and `clangd`. Statuses: `[x] ok`, `[ ] missing/outdated/inactive`, `[-] manual`. Files/directories alone do not prove interactive feature success; detail fields identify what still needs functional verification.
3. For unchecked IDs supported by `complete-item.py --help`, run `run-step.sh <item> --timeout 300 -- python3 <SKILL_DIR>/scripts/complete-item.py <item> --apply`. The helper reuses installed items, selects platform packages and rechecks the exact item; do not duplicate these operations or rerun the full inventory after every item. For other IDs, perform only the required targeted action. Do not replace Node/Python environments. Keep manual/failed items pending with logs, do not retry the same blocker, and continue independent work. Run the full inventory once at the end.
4. Shell: install only missing fzf >= 0.59, zoxide, Starship and listed tools. Use `complete-item.py` for Zsh plugin IDs; it calls `fetch-plugin.py`, which probes HTTPS for at most 10 seconds, then tests existing strict-known-host SSH once, downloads into staging and reuses correct checkouts without updating pins. Never change Git/SSH settings, add hosts or bypass restrictions to obtain network access. Load plugins via `shell-integration.sh`; do not install Oh My Zsh/Znap. Run `run-step.sh zsh-features --timeout 120 -- python3 <SKILL_DIR>/scripts/verify-runtime.py zsh --full` for real suggestions, right-arrow acceptance, colors, Tab, fzf select/cancel and Ctrl-Z. Do not rewrite this harness or rerun unrelated suites for an installation-only task. Use 7-Zip for RAR/7z. For Bash, install completion/ble.sh and safely link `.blerc`; ble.sh owns fzf integration. Safely link shared aliases/prompt only if missing or already correct.
5. Git: after full-configuration approval, use `complete-item.py git.delta --apply` and `git.config --apply`. The latter checks write access before appending and preserves identity/network/credentials. If it reports a protected/root-owned file, stop that item immediately; do not try chmod/sudo, switch interfaces or repeatedly reopen it. Verify Delta rendering independently and leave include activation pending. Never change global Git settings during ordinary code work or commits.
6. tmux: use the single-item helper for TPM/tmux-jump/Yazi and reuse installed dependencies. After completing the module, run `run-step.sh tmux-runtime --timeout 180 -- python3 <SKILL_DIR>/scripts/verify-runtime.py tmux`. It drives attached private clients for navigation/paste, path select/empty-query cancel, Yazi enter/return/quit and Ruby jump/cancel. Select only relevant `--cases navigation,path,yazi,jump` for focused changes. Do not write temporary PTY scripts or run TPM's installer for existing plugins. Never reload/kill the user's server for tests. Respect the tldr client's actual cache.
7. Neovim: use the existing startup verifier, then `run-step.sh nvim-runtime --timeout 300 -- python3 <SKILL_DIR>/scripts/verify-runtime.py nvim`. The runtime script snapshots config/resources (APFS copy-on-write), disables installation/update only inside the copy, validates eleven parsers/eight LSPs and drives real `K`, `db/dc` keys through a private attached client. It bounds waits, captures timer errors, checks source lockfile preservation and cleans successful runtime copies. Use `--cases parsers,lsp,hover,python-dap,notifications,plugin-notifications,lsp-progress`, `--servers lua_ls` or `--parsers lua` for focused checks, and `--config <nvim-worktree>`/`--nvim-bin <binary>` when needed. Do not generate temporary Lua/Python drivers or manually copy resources. The `lsp-progress` case injects a 20-task fixture and a paused 10%→40%→75%→complete sequence through a real Pyright client's bridge. It checks one-message coalescing, visibility beyond ui2 timeout, retained actual percentages, unknown-percentage behavior and stopped refresh after completion; it does not claim the server generated those fixture events. The `plugin-notifications` case uses real Treesitter/Blink entry points: offline TSInstall of already-installed parsers, unsupported-language warnings, a local invalid-grammar build failure, Blink severity/history, explicit TSLog, ordinary echo and native input prompts. It never downloads parser sources. Extend the maintained runtime case implementation when new coverage is needed. Use item helpers for native Treesitter/ShellCheck/shfmt/debugpy; preserve Node/Python environments and PEP 668. LLDB launch/attach and terminal font selection remain separate manual items; do not claim this script covers them.
8. clangd: install the platform compiler/LSP and safely activate the user config. Finish by re-running the whole checklist, verifying real Shell/tmux/Neovim flows and reporting completed, failed and manual items separately. Do not claim “all complete” while any required configuration or runtime check is pending.

## Source builds and recovery

- Compile official tmux 3.8a/Neovim 0.13.0 tags when installing missing tools. Homebrew/apt installs build prerequisites only. Existing matching dedicated source installations are reused; never compile every run.
- Retain source, build caches, logs and complete versioned runtimes under ignored `<DOTFILES_ROOT>/tmp_build`; system links go to `/usr/local/bin`. Keep this directory ahead of other installations on PATH. `DOTFILES_BUILD_ROOT`, `DOTFILES_BIN_DIR`, `TMUX_VERSION` and `NVIM_VERSION` can override defaults.
- `--link-only` restores only executable links and writes a diagnostic log; it does not download, rebuild, install dependencies or activate configuration. Preserve Neovim's share/runtime directory as well as its binary.
- Dedicated program-source worktrees must have the expected origin and no tracked changes. Fetch only the selected missing release tag and preserve build caches/old runtimes. Never fetch/reset/checkout an existing dotfiles-nvim configuration worktree or blanket-initialize submodules.
- Reject unrelated executable/configuration collisions, unsupported systems and build errors. Never bypass signing, cloud-shell restrictions or failed package-manager checks.

## Logs

- `install.sh --apply/--link-only` records phases, timestamps, source commits, output, failure phase/line and exit code in `tmp_build/logs/env-setup-*.log`. `--check` remains read-only.
- `run-step.sh <step> [--timeout <seconds>] -- <command>` records output, duration and real exit code; timeout returns 124 and terminates only its command group. Use bounded, unbuffered execution for network/interactive steps, not long background tasks that need manual stopping. Never eval or dump arguments/environment.
- For selected Homebrew packages, set `HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1` as the item helper does. Refresh metadata once only when needed; never disable CLT/security checks or run cleanup to resolve failures.
- `verify-runtime.py zsh|tmux|nvim` is the only public interaction-check entry; `scripts/runtime/` holds internal implementations/resources. Preserve its PTY readiness, screen settling, explicit private sockets and bounded cleanup. Do not replace it with inline harnesses or unbounded signal waits.
- tmux/Neovim write `report.json`, private screenshots and diagnostics under ignored `tmp_build/verify-*`. Exit 0 means all requested cases passed, 1 means failure, and 2 means skipped/unavailable coverage; never mark exit 2 complete. Successful Neovim runs remove only their own large runtime copies; `--keep-runtime` retains them.
- Run `verify.sh` once when modifying the setup scripts themselves, not after every successfully installed package.
- Logs have restrictive permissions and are ignored by Git. Command output may still contain sensitive information: redact before sharing. On failure provide the log path and phase; do not repeatedly reinstall before reading the failure.

```bash
bash <SKILL_DIR>/scripts/environment.sh --check
bash <SKILL_DIR>/scripts/environment.sh --check --module shell --tsv
bash <SKILL_DIR>/scripts/install.sh --check
bash <SKILL_DIR>/scripts/install.sh --apply
bash <SKILL_DIR>/scripts/install.sh --link-only
python3 <SKILL_DIR>/scripts/complete-item.py git.config --check
bash <SKILL_DIR>/scripts/run-step.sh shell.highlighting --timeout 150 -- python3 <SKILL_DIR>/scripts/complete-item.py shell.highlighting --apply
bash <SKILL_DIR>/scripts/run-step.sh zsh-features --timeout 120 -- python3 <SKILL_DIR>/scripts/verify-runtime.py zsh --full
bash <SKILL_DIR>/scripts/run-step.sh tmux-runtime --timeout 180 -- python3 <SKILL_DIR>/scripts/verify-runtime.py tmux
bash <SKILL_DIR>/scripts/run-step.sh nvim-runtime --timeout 300 -- python3 <SKILL_DIR>/scripts/verify-runtime.py nvim
bash <SKILL_DIR>/scripts/verify.sh
```
