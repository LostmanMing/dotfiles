#!/usr/bin/env python3
import argparse
from pathlib import Path
import runpy
import signal
import sys

MODULES = {"zsh": "zsh.py", "bash": "zsh.py", "tmux": "tmux.py", "nvim": "neovim.py"}


def interrupted(signum, _):
    print("FAIL runtime verification interrupted; closing private session", file=sys.stderr)
    raise SystemExit(128 + signum)


def main():
    parser = argparse.ArgumentParser(description="One entry for isolated Shell/tmux/Neovim interaction checks; pass --help after a module for its options.")
    parser.add_argument("module", choices=MODULES)
    parser.add_argument("options", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent / "runtime"
    script = directory / MODULES[args.module]
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(directory))
    sys.argv = [str(script), *args.options]
    signal.signal(signal.SIGINT, interrupted)
    signal.signal(signal.SIGTERM, interrupted)
    runpy.run_path(str(script), init_globals={"SHELL_KIND": args.module}, run_name="__main__")


if __name__ == "__main__":
    main()
