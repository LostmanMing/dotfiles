#!/usr/bin/env python3
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile

PACKAGES = {
    "build.libtool": ("libtool", "libtool"),
    "build.cmake": ("cmake", "cmake"),
    "build.ninja": ("ninja", "ninja-build"),
    "shell.7zip": ("sevenzip", "p7zip-full"),
    "shell.rar": ("sevenzip", "p7zip-full"),
    "git.delta": ("git-delta", "git-delta"),
    "tmux.yazi": ("yazi", None),
    "nvim.tree-sitter": ("tree-sitter-cli", None),
    "nvim.shellcheck": ("shellcheck", "shellcheck"),
    "nvim.shfmt": ("shfmt", "shfmt"),
}
SHELL_RELEASES = {
    "fzf": ("junegunn/fzf", "0.74.4", {
        "x86_64": ("fzf-0.74.4-linux_amd64.tar.gz", "05e6813a337cc722c3ed07e54a764b75cc5d671e2e60459db0ba696ee5fa7504"),
        "aarch64": ("fzf-0.74.4-linux_arm64.tar.gz", "5d673b849f494f0d64ec471d8640b153ca8849e3846a31da17abdcfce8df6b46"),
    }),
    "starship": ("starship/starship", "1.26.0", {
        "x86_64": ("starship-x86_64-unknown-linux-musl.tar.gz", "b7c232b0e8249d8e55a40beb79c5c43a7d370f3f9408bd215deb0170daeaadf3"),
        "aarch64": ("starship-aarch64-unknown-linux-musl.tar.gz", "dc30189378d2f2e287384e8a692d3f95ad1df64cf0e8c36aa9201516028aed6b"),
    }),
}
SHELL_TOOLS = tuple("shell." + tool for tool in SHELL_RELEASES)
PLUGINS = {
    "shell.autosuggestions": "zsh-autosuggestions",
    "shell.highlighting": "zsh-syntax-highlighting",
    "tmux.tpm": "tpm",
    "tmux.jump": "tmux-jump",
}
ITEMS = tuple(PACKAGES) + tuple(PLUGINS) + SHELL_TOOLS + ("git.config", "nvim.debugpy", "nvim.lldb", "nvim.font")
SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parents[3]


def inventory(item):
    module = "minimal" if item in SHELL_TOOLS else item.split(".")[0]
    result = subprocess.run(["bash", str(SCRIPTS / "environment.sh"), "--check", "--module", module, "--tsv"], capture_output=True, text=True, timeout=20)
    if result.returncode not in (0, 1):
        raise RuntimeError("dependency inventory failed")
    for line in result.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) == 6 and fields[1] == item:
            return fields
    raise RuntimeError("item not applicable to the selected platform/Shell")


def command(arguments, env=None):
    subprocess.run(arguments, env=env, check=True)


def native_cli():
    path = shutil.which("tree-sitter")
    return path is not None and Path(path).resolve().suffix != ".js" and "node_modules" not in str(Path(path).resolve())


def include_git(home):
    target = home / ".gitconfig"
    if target.exists() and not os.access(target, os.W_OK):
        raise RuntimeError("MANUAL ~/.gitconfig is not writable; do not chmod, sudo or retry")
    if not target.exists() and not os.access(home, os.W_OK):
        raise RuntimeError("MANUAL HOME is not writable")
    keys = ("user.name", "user.email", "http.version", "credential.helper")
    def get(key):
        return subprocess.run(["git", "config", "--global", "--get-all", key], capture_output=True, text=True, timeout=5).stdout
    before = {key: get(key) for key in keys}
    include = str(ROOT / ".gitconfig")
    if include not in get("include.path").splitlines():
        quoted = include.replace("\\", "\\\\").replace('"', '\\"')
        with target.open("a") as stream:
            stream.write('\n[include]\n\tpath = "' + quoted + '"\n')
    if before != {key: get(key) for key in keys}:
        raise RuntimeError("existing identity/network/credential values changed")


def install_linux_shell_tool(tool, home):
    repo, version, assets = SHELL_RELEASES[tool]
    asset = assets.get(os.uname().machine)
    if not asset or not shutil.which("curl"):
        raise RuntimeError("MANUAL install the official " + tool + " release for this platform (curl and Linux x86_64/aarch64 required)")
    name, checksum = asset
    destination = home / ".local/bin" / tool
    if destination.exists() or destination.is_symlink():
        raise RuntimeError("MANUAL existing executable preserved: " + str(destination))
    with tempfile.TemporaryDirectory(prefix=tool + "-download-") as download:
        archive = Path(download) / name
        command(["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https",
                 "--connect-timeout", "10", "--max-time", "90", "--output", str(archive),
                 f"https://github.com/{repo}/releases/download/v{version}/{name}"])
        digest = hashlib.sha256()
        with archive.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != checksum:
            raise RuntimeError(tool + " release checksum mismatch")
        with tarfile.open(archive, "r:gz") as release:
            members = [member for member in release if member.name in (tool, "./" + tool) and member.isfile()]
            if len(members) != 1:
                raise RuntimeError(tool + " release must contain one regular executable")
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="." + tool + "-", dir=destination.parent) as staging:
                executable = Path(staging) / tool
                with release.extractfile(members[0]) as source, executable.open("xb") as output:
                    shutil.copyfileobj(source, output)
                executable.chmod(0o755)
                os.link(executable, destination)


def install_shell_tool(item, home, status):
    tool = item.split(".")[1]
    if sys.platform == "darwin" and shutil.which("brew"):
        env = dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_INSTALL_CLEANUP="1")
        result = subprocess.run(["brew", "list", "--versions", tool], capture_output=True, timeout=20)
        if result.returncode == 0 and status != "outdated":
            raise RuntimeError("MANUAL Homebrew already installed " + tool + "; check PATH")
        command(["brew", "upgrade" if result.returncode == 0 else "install", tool], env)
    elif sys.platform.startswith("linux"):
        install_linux_shell_tool(tool, home)
    else:
        raise RuntimeError("MANUAL install " + tool + " with Homebrew or an official release")


def install_package(item, home):
    brew, apt = PACKAGES[item]
    env = os.environ.copy()
    if sys.platform == "darwin":
        if not shutil.which("brew"):
            raise RuntimeError("MANUAL Homebrew is unavailable")
        env["HOMEBREW_NO_AUTO_UPDATE"] = "1"
        env["HOMEBREW_NO_INSTALL_CLEANUP"] = "1"
        installed = subprocess.run(["brew", "list", "--versions", brew], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if installed.returncode:
            command(["brew", "install", brew], env)
        if item == "nvim.tree-sitter":
            prefix = subprocess.run(["brew", "--prefix", brew], capture_output=True, text=True, check=True).stdout.strip()
            binary = Path(prefix) / "bin/tree-sitter"
            if not binary.is_file():
                raise RuntimeError("native Treesitter binary was not installed")
            link = home / ".local/bin/tree-sitter"
            if link.exists() or link.is_symlink():
                if link.resolve() != binary.resolve():
                    raise RuntimeError("MANUAL existing Treesitter link/file preserved")
            else:
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(binary)
    elif sys.platform.startswith("linux") and apt and shutil.which("apt-get"):
        privilege = [] if os.geteuid() == 0 else ["sudo", "-n"]
        command([*privilege, "apt-get", "install", "-y", "--no-install-recommends", apt], env)
    else:
        raise RuntimeError("MANUAL choose an official platform package/release; no blind fallback")


def main():
    parser = argparse.ArgumentParser(description="Complete one approved checklist item; never install the entire environment.")
    parser.add_argument("item", choices=ITEMS)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    home = Path(os.environ.get("HOME", ""))
    if not home.is_absolute() or not home.is_dir():
        raise RuntimeError("HOME must be an existing absolute directory")
    if args.item in SHELL_TOOLS:
        os.environ["PATH"] = os.environ.get("DOTFILES_BIN_DIR", "/usr/local/bin") + ":" + str(home / ".local/bin") + ":" + os.environ.get("PATH", "")
    row = inventory(args.item)
    needs_native = args.item == "nvim.tree-sitter" and not native_cli()
    print(row[2].upper() + " " + args.item + (": use native CLI, not npm" if needs_native else ""), flush=True)
    if args.check:
        return
    if row[2] == "manual":
        raise RuntimeError("MANUAL " + row[4] + "; no repeated attempts")
    if row[2] == "ok" and not needs_native:
        print("OK reused existing item; verify its real feature separately")
        return
    if args.item in PLUGINS:
        command([sys.executable, str(SCRIPTS / "fetch-plugin.py"), PLUGINS[args.item], "--apply"])
    elif args.item == "git.config":
        include_git(home)
    elif args.item == "nvim.debugpy":
        if (Path(sysconfig.get_path("stdlib")) / "EXTERNALLY-MANAGED").exists():
            raise RuntimeError("MANUAL select an isolated Python; do not bypass PEP 668")
        command([sys.executable, "-m", "pip", "install", "--user", "--timeout", "20", "--retries", "1", "debugpy"])
    elif args.item in SHELL_TOOLS:
        install_shell_tool(args.item, home, row[2])
    elif args.item in PACKAGES:
        install_package(args.item, home)
    else:
        raise RuntimeError("MANUAL no automatic action for this item")
    if args.item not in SHELL_TOOLS:
        os.environ["PATH"] = str(home / ".local/bin") + ":" + os.environ.get("PATH", "")
    if inventory(args.item)[2] != "ok" or (args.item == "nvim.tree-sitter" and not native_cli()):
        raise RuntimeError("item remains incomplete after installation; inspect log before retrying")
    print("OK installation and dependency recheck: " + args.item)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        print("FAIL external step exited with code " + str(error.returncode), file=sys.stderr)
        raise SystemExit(1)
    except subprocess.TimeoutExpired:
        print("FAIL dependency probe exceeded its deadline", file=sys.stderr)
        raise SystemExit(1)
    except (OSError, RuntimeError) as error:
        print("FAIL " + str(error), file=sys.stderr)
        raise SystemExit(1)
