#!/usr/bin/env python3
import argparse
from contextlib import contextmanager, nullcontext
import fcntl
import filecmp
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[4]
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
VERSION = re.compile(r"[0-9]{20}-[a-z0-9_]+\Z")


def exists(path):
    return path.exists() or path.is_symlink()


def private_dir(path, create=False):
    if create and not exists(path):
        path.mkdir(mode=0o700, exist_ok=True)
    mode = path.lstat() if exists(path) else None
    if mode and (not stat.S_ISDIR(mode.st_mode) or mode.st_uid != os.geteuid() or mode.st_mode & 0o077):
        raise ValueError(f"storage must be a real, private directory owned by your UID: {path}")


def home_path(home, relative, create=False):
    parent = home
    for part in relative.parts[:-1]:
        parent = parent / part
        if exists(parent) and (parent.is_symlink() or not parent.is_dir()):
            raise ValueError(f"existing parent preserved; select its real location instead: {parent}")
        if create:
            parent.mkdir(exist_ok=True)
    return home / relative


def selection(args, home):
    selected = {}
    if args.env:
        for var, default in (("XDG_DATA_HOME", ".local/share"), ("XDG_STATE_HOME", ".local/state")):
            base = Path(os.environ.get(var) or home / default)
            try:
                relative = base.relative_to(home)
            except ValueError:
                raise ValueError(f"{var} is outside HOME; persist it at its existing mount separately") from None
            if ".." in relative.parts:
                raise ValueError(f"{var} must not contain '..'")
            selected[relative / "nvim"] = False
        for path in (".tmux/plugins", ".local/share/blesh", ".local/bin/fzf", ".local/bin/starship"):
            selected[Path(path)] = False
    for agent in args.agent:
        if not NAME.fullmatch(agent):
            raise ValueError("agent name must contain only letters, digits, hyphens or underscores")
        selected[Path("." + agent)] = True
        if agent == "claude":
            selected[Path(".claude.json")] = False
    for raw in args.path:
        relative = Path(raw)
        if relative.is_absolute() or not relative.parts or not relative.parts[0].startswith(".") or ".." in relative.parts:
            raise ValueError("--path must be a HOME-relative dot path, without '..'")
        selected[relative] = True
    if not selected:
        raise ValueError("select --env, --agent NAME or --path .PATH")
    for relative in selected:
        if any(parent in selected for parent in relative.parents):
            raise ValueError(f"overlapping selections: {relative}")
    return selected


@contextmanager
def storage_lock(profile):
    fd = os.open(profile / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("another backup or restore is running for this profile") from None
        yield
    finally:
        os.close(fd)


def latest(slot):
    if not slot.exists():
        return None
    versions = sorted(path for path in slot.iterdir() if VERSION.fullmatch(path.name))
    if not versions:
        return None
    private_dir(versions[-1])
    data = versions[-1] / "data"
    if data.is_symlink() or not (data.is_dir() or data.is_file()):
        raise ValueError("latest saved copy is invalid; inspect the private profile")
    return data


def backup(source, slot):
    private_dir(slot, create=True)
    with tempfile.TemporaryDirectory(prefix=".copy-", dir=slot) as scratch:
        stage = Path(scratch) / "snapshot"
        stage.mkdir(mode=0o700)
        data = stage / "data"
        skipped = [0, 0]

        def ignore_special(directory, names):
            ignored = []
            for name in names:
                path = Path(directory) / name
                mode = path.lstat().st_mode
                if stat.S_ISLNK(mode):
                    target = Path(os.readlink(path))
                    resolved = Path(os.path.abspath(path.parent / target))
                    if target.is_absolute() or (resolved != source and source not in resolved.parents):
                        skipped[0] += 1
                if (name == ".git" and not stat.S_ISDIR(mode)) or not (
                    stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)
                ):
                    ignored.append(name)
                    skipped[1] += 1
            return ignored

        if source.is_dir():
            shutil.copytree(source, data, symlinks=True, ignore=ignore_special)
        else:
            shutil.copy2(source, data)
        version = f"{time.time_ns():020d}-{Path(scratch).name[6:]}"
        stage.rename(slot / version)
        if any(skipped):
            print(f"NOTE {skipped[0]} absolute/external links preserved without following; {skipped[1]} Git metadata/special entries skipped")


def restore(home, relative, data):
    target = home_path(home, relative, create=True)
    if data.is_dir():
        target.symlink_to(data, target_is_directory=True)
    else:
        # Some clients atomically replace HOME files, which would silently detach a symlink.
        with tempfile.TemporaryDirectory(prefix=".persist-", dir=target.parent) as scratch:
            copy = Path(scratch) / "data"
            shutil.copy2(data, copy)
            copy.chmod(copy.stat().st_mode & 0o700)
            os.link(copy, target)


def actions(args, home, profile, selected):
    result = []
    for relative, required in selected.items():
        path = home_path(home, relative)
        if path == ROOT or path in ROOT.parents:
            raise ValueError(f"selection includes the repository itself: {relative}")
        slot = profile / quote(relative.as_posix(), safe="")
        private_dir(slot)
        previous = latest(slot)
        if previous and path.is_symlink() and path.resolve() == previous:
            print(f"OK already persistent: {relative}")
            continue
        if args.mode == "backup":
            source = path
            if path.is_symlink():
                source = path.resolve()
                if not any(parent in source.parents for parent in (home, ROOT)):
                    if required:
                        raise ValueError(f"external link preserved; its target is outside HOME and dotfiles: {relative}")
                    print(f"SKIP external link (not copied): {relative}")
                    continue
            if source == ROOT or source in ROOT.parents or (ROOT / "tmp_build") in source.parents or source == ROOT / "tmp_build":
                raise ValueError(f"selection overlaps the repository or build storage: {relative}")
            if not source.exists():
                if required:
                    raise ValueError(f"missing backup source: {relative}")
                print(f"SKIP not installed: {relative}")
            elif source.is_dir() or source.is_file():
                result.append((relative, source, slot))
            else:
                raise ValueError(f"not a regular file or directory: {relative}")
        elif not previous:
            if required:
                raise ValueError(f"no saved copy: {relative}")
            print(f"SKIP no saved copy: {relative}")
        elif exists(path):
            if previous.is_file() and not path.is_symlink() and path.is_file() and filecmp.cmp(path, previous, shallow=False):
                print(f"OK matching file: {relative}")
            else:
                raise ValueError(f"existing path preserved; move it aside before restore: {relative}")
        else:
            result.append((relative, previous, path))
    return result


def main():
    parser = argparse.ArgumentParser(description="Local private container backup and recovery; dry run unless --apply is passed.")
    parser.add_argument("mode", choices=("backup", "restore"))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--profile", default="default", help="separate incompatible images or independent containers")
    parser.add_argument("--env", action="store_true", help="include Neovim data/state, TPM plugins, ble.sh and local fzf/Starship")
    parser.add_argument("--agent", action="append", default=[], help="include ~/.NAME; repeat for each agent")
    parser.add_argument("--path", action="append", default=[], help="include an explicit HOME-relative dot path; repeat as needed")
    args = parser.parse_args()
    if not NAME.fullmatch(args.profile):
        raise ValueError("invalid profile name")
    home = Path.home().resolve(strict=True)
    selected = selection(args, home)
    store = ROOT / "tmp_build/persist"
    if store.parent.is_symlink():
        raise ValueError("tmp_build must be a real directory or mount under the persistent checkout")
    profile = store / args.profile
    if args.apply:
        ignored = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", "--", "tmp_build/persist/"], timeout=5)
        tracked = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "--", "tmp_build/persist"], timeout=5)
        if ignored.returncode or tracked:
            raise ValueError("refusing to store private data in a tracked or non-ignored path")
        if args.mode == "backup":
            store.parent.mkdir(exist_ok=True)
    private_dir(store, create=args.apply and args.mode == "backup")
    private_dir(profile, create=args.apply and args.mode == "backup")
    if args.mode == "restore" and not profile.is_dir():
        raise ValueError(f"no backup profile: {args.profile}")
    with storage_lock(profile) if args.apply else nullcontext():
        for relative, source, target in actions(args, home, profile, selected):
            verb = "copy" if args.mode == "backup" or source.is_file() else "link"
            print(f"{'APPLY' if args.apply else 'PLAN'} {verb}: {relative}", flush=True)
            if args.apply:
                if args.mode == "backup":
                    backup(source, target)
                else:
                    restore(home, relative, source)
    print(f"OK {args.mode} {'complete' if args.apply else 'preview'}: {profile}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"FAIL {error}", file=sys.stderr)
        raise SystemExit(1)
