#!/usr/bin/env python3
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

PLUGINS = {
    "zsh-autosuggestions": ("zsh-users/zsh-autosuggestions", "zsh-autosuggestions.zsh"),
    "zsh-syntax-highlighting": ("zsh-users/zsh-syntax-highlighting", "zsh-syntax-highlighting.zsh"),
    "tpm": ("tmux-plugins/tpm", "tpm"),
    "tmux-jump": ("schasse/tmux-jump", "scripts/tmux-jump.sh"),
}


def run(arguments, timeout, env=None):
    process = subprocess.Popen(arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, start_new_session=True)
    try:
        stdout, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
        return 124, ""
    return process.returncode, stdout.decode(errors="replace").strip()


def main():
    parser = argparse.ArgumentParser(description="Reuse or atomically download a known public plugin; never change Git settings.")
    parser.add_argument("plugin", choices=PLUGINS)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    home = Path(os.environ.get("HOME", ""))
    if not home.is_absolute() or not home.is_dir():
        raise RuntimeError("HOME must be an existing absolute directory")
    root = Path(__file__).resolve().parents[4]
    build = Path(os.environ.get("DOTFILES_BUILD_ROOT", str(root / "tmp_build")))
    if not build.is_absolute():
        raise RuntimeError("build directory must be absolute")
    repository, entry = PLUGINS[args.plugin]
    url = "https://github.com/" + repository + ".git"
    target = home / ".tmux/plugins" / args.plugin if args.plugin in ("tpm", "tmux-jump") else build / "src" / args.plugin
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    if target.exists() or target.is_symlink():
        status, origin = run(["git", "-C", str(target), "remote", "get-url", "origin"], 5, env)
        origins = {url, url[:-4], "git@github.com:" + repository + ".git", "ssh://git@github.com/" + repository + ".git"}
        if status or origin not in origins or not (target / entry).is_file():
            raise RuntimeError("existing plugin directory needs review; preserved: " + str(target))
        print("OK reused plugin without fetching or changing pins: " + args.plugin)
        return
    if args.check:
        print("MISSING " + args.plugin + ": " + str(target))
        raise SystemExit(1)
    https, _ = run(["git", "ls-remote", "--exit-code", url, "HEAD"], 10, env)
    options = []
    if https:
        print("HTTPS probe failed or timed out; trying known-host SSH once", flush=True)
        env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8"
        options = ["-c", "url.git@github.com:.insteadOf=https://github.com/"]
        ssh, _ = run(["git", *options, "ls-remote", "--exit-code", url, "HEAD"], 10, env)
        if ssh:
            raise RuntimeError("HTTPS/known-host SSH unavailable; no retry or configuration change")
        print("OK using existing SSH access for this download only")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="." + args.plugin + "-", dir=str(target.parent)))
    downloaded = staging / "repository"
    status, _ = run(["git", *options, "clone", "--depth", "1", url, str(downloaded)], 90, env)
    if status or not (downloaded / entry).is_file():
        raise RuntimeError("download failed or timed out; staging preserved: " + str(staging))
    if target.exists() or target.is_symlink():
        raise RuntimeError("destination appeared during download; staging preserved: " + str(staging))
    downloaded.rename(target)
    staging.rmdir()
    print("OK installed " + args.plugin + ": " + str(target))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        print("FAIL " + str(error), file=sys.stderr)
        raise SystemExit(1)
