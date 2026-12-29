#!/usr/bin/env python3
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import tempfile
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def invoke(module, *arguments):
    with mock.patch("sys.argv", ["test", *arguments]), contextlib.redirect_stdout(io.StringIO()):
        module.main()


def verify_persistence():
    with tempfile.TemporaryDirectory(prefix="verify-persist-") as temp:
        base = Path(temp).resolve()
        scripts = base / "repo/.agents/skills/env-setup/scripts"
        scripts.mkdir(parents=True)
        repo = base / "repo"
        old_home, new_home, blocked_home = (base / name for name in ("old", "new", "blocked"))
        for home in (old_home, new_home, blocked_home):
            home.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=5)
        (repo / ".gitignore").write_text("/tmp_build/\n")
        shutil.copy2(SCRIPTS / "persist.py", scripts)
        src = old_home / ".qoder"
        src.mkdir()
        (src / "session").write_text("fixture-private-session")
        (src / "nested").symlink_to("session")
        outside = base / "outside"
        outside.write_text("fixture-external")
        (src / "external").symlink_to(outside)
        os.mkfifo(src / "transient")
        (repo / ".claude").mkdir()
        (repo / ".claude" / "settings.json").write_text("fixture-config")
        (old_home / ".claude").symlink_to(repo / ".claude")
        (old_home / ".claude.json").write_text("fixture-private-state")
        plugins = old_home / ".local/share/nvim/lazy/plugin/.git"
        plugins.mkdir(parents=True)
        (plugins / "HEAD").write_text("ref: refs/heads/main\n")
        store = repo / "tmp_build/persist"

        def run(mode, home, *flags, success=True):
            env = dict(os.environ, HOME=str(home), XDG_DATA_HOME="", XDG_STATE_HOME="")
            completed = subprocess.run([sys.executable, "-I", str(scripts / "persist.py"), mode, "--env", "--agent", "qoder", "--agent", "claude", *flags], env=env, capture_output=True, text=True, timeout=10)
            assert "fixture-private" not in completed.stdout + completed.stderr
            assert (completed.returncode == 0) == success, completed.stdout + completed.stderr
            return completed.stdout + completed.stderr

        run("backup", old_home)
        assert not store.exists()
        (repo / ".gitignore").write_text("")
        assert "non-ignored" in run("backup", old_home, "--apply", success=False)
        assert not store.exists()
        (repo / ".gitignore").write_text("/tmp_build/\n")
        run("backup", old_home, "--apply")
        assert store.stat().st_mode & 0o077 == 0
        assert not src.is_symlink() and (src / "session").is_file()
        run("restore", new_home)
        assert not list(new_home.iterdir())
        (blocked_home / ".claude").symlink_to(base / "missing")
        assert "existing path preserved" in run("restore", blocked_home, "--apply", success=False)
        assert not (blocked_home / ".qoder").exists() and (blocked_home / ".claude").is_symlink()
        run("restore", new_home, "--apply")
        run("restore", new_home, "--apply")
        qoder = new_home / ".qoder"
        assert qoder.is_symlink() and (qoder / "nested").read_text() == "fixture-private-session"
        assert (qoder / "external").is_symlink() and (qoder / "external").readlink() == outside
        assert not (qoder / "transient").exists()
        assert (new_home / ".claude").is_symlink()
        assert (new_home / ".claude/settings.json").read_text() == "fixture-config"
        assert (new_home / ".local/share/nvim/lazy/plugin/.git/HEAD").is_file()
        state = new_home / ".claude.json"
        assert not state.is_symlink() and state.read_text() == "fixture-private-state"
        assert state.stat().st_mode & 0o077 == 0
        (qoder / "session").write_text("new message")
        state.write_text("new state")
        assert "already persistent" in run("backup", new_home, "--apply")
        next_home = base / "next"
        next_home.mkdir()
        run("restore", next_home, "--apply")
        assert (next_home / ".qoder/session").read_text() == "new message"
        assert (next_home / ".claude.json").read_text() == "new state"
        assert (src / "session").read_text() == "fixture-private-session"
    print("OK private container backup, ignored storage, no-clobber restore, and live session persistence")


def main():
    verify_persistence()
    fetch = load("fetch-plugin")
    complete = load("complete-item")
    with tempfile.TemporaryDirectory(prefix="verify-setup-helpers.") as temp:
        home = Path(temp) / "home"
        home.mkdir()
        build = Path(temp) / "build"
        with mock.patch.dict(os.environ, {"HOME": str(home), "DOTFILES_BUILD_ROOT": str(build)}):
            with mock.patch.object(fetch, "run", side_effect=AssertionError("network in check mode")):
                try:
                    invoke(fetch, "zsh-autosuggestions", "--check")
                except SystemExit as error:
                    assert error.code == 1
                else:
                    raise AssertionError("missing plugin accepted")
            assert not build.exists()
            calls = []
            def download(arguments, timeout, env=None):
                calls.append((arguments, timeout, env))
                if "ls-remote" in arguments:
                    return (0 if "-c" in arguments else 124), ""
                if "clone" in arguments:
                    destination = Path(arguments[-1])
                    destination.mkdir()
                    (destination / "zsh-autosuggestions.zsh").write_text("fixture\n")
                    (destination / ".git").mkdir()
                    return 0, ""
                raise AssertionError("unexpected Git operation")
            with mock.patch.object(fetch, "run", side_effect=download):
                invoke(fetch, "zsh-autosuggestions", "--apply")
            target = build / "src/zsh-autosuggestions"
            assert (target / "zsh-autosuggestions.zsh").is_file()
            assert [call[1] for call in calls] == [10, 10, 90]
            assert "StrictHostKeyChecking=yes" in calls[1][2]["GIT_SSH_COMMAND"]
            assert not list(target.parent.glob(".zsh-autosuggestions-*"))
            expected = "https://github.com/zsh-users/zsh-autosuggestions.git"
            def reuse(arguments, timeout, env=None):
                assert arguments[-3:] == ["remote", "get-url", "origin"]
                return 0, expected
            with mock.patch.object(fetch, "run", side_effect=reuse):
                invoke(fetch, "zsh-autosuggestions", "--apply")
            original = (target / "zsh-autosuggestions.zsh").read_bytes()
            with mock.patch.object(fetch, "run", return_value=(0, "https://github.com/unrelated/repository.git")):
                try:
                    invoke(fetch, "zsh-autosuggestions", "--apply")
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("unrelated checkout accepted")
            assert (target / "zsh-autosuggestions.zsh").read_bytes() == original
            with mock.patch.object(fetch, "run", return_value=(124, "")) as network:
                try:
                    invoke(fetch, "zsh-syntax-highlighting", "--apply")
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("failed probes accepted")
                assert network.call_count == 2
            assert not (build / "src/zsh-syntax-highlighting").exists()
            print("OK bounded download, read-only check, atomic destination, reuse and collision preservation")
            ready = ["build", "build.ninja", "ok", "Ninja", "", ""]
            with mock.patch.object(complete, "inventory", return_value=ready), mock.patch.object(complete, "command", side_effect=AssertionError("installed item reinstalled")):
                invoke(complete, "build.ninja", "--apply")
            config = home / ".gitconfig"
            config.write_text("[user]\n name = fixture\n")
            with mock.patch.object(complete.os, "access", return_value=False), mock.patch.object(complete.subprocess, "run", side_effect=AssertionError("protected config retried")):
                try:
                    complete.include_git(home)
                except RuntimeError as error:
                    assert "MANUAL" in str(error)
                else:
                    raise AssertionError("protected Git config accepted")
            assert config.read_text() == "[user]\n name = fixture\n"
            with mock.patch.object(complete.sys, "platform", "darwin"), mock.patch.object(complete.shutil, "which", return_value="brew"), mock.patch.object(complete.subprocess, "run", return_value=SimpleNamespace(returncode=1)), mock.patch.object(complete, "command") as install:
                complete.install_package("build.ninja", home)
                arguments, env = install.call_args.args
                assert arguments == ["brew", "install", "ninja"]
                assert env["HOMEBREW_NO_AUTO_UPDATE"] == "1"
                assert env["HOMEBREW_NO_INSTALL_CLEANUP"] == "1"
            missing = ["build", "build.ninja", "missing", "Ninja", "", ""]
            with mock.patch.object(complete, "inventory", side_effect=[missing, ready]) as check, mock.patch.object(complete, "install_package") as install:
                invoke(complete, "build.ninja", "--apply")
                assert check.call_count == 2 and install.call_count == 1
            manual = ["nvim", "nvim.lldb", "manual", "LLDB", "verify compatibility", ""]
            with mock.patch.object(complete, "inventory", return_value=manual), mock.patch.object(complete, "command", side_effect=AssertionError("manual item retried")):
                try:
                    invoke(complete, "nvim.lldb", "--apply")
                except RuntimeError as error:
                    assert "MANUAL" in str(error)
                else:
                    raise AssertionError("manual item accepted")
            print("OK one-item completion, maintenance suppression, protected Git preflight and exact recheck")
            archive = Path(temp) / "fixture-fzf.tar.gz"
            payload = b"#!/bin/sh\nprintf '0.74.4\\n'\n"
            with complete.tarfile.open(archive, "w:gz") as release:
                member = complete.tarfile.TarInfo("fzf")
                member.size = len(payload)
                release.addfile(member, io.BytesIO(payload))
            checksum = complete.hashlib.sha256(archive.read_bytes()).hexdigest()
            def copy_release(arguments):
                assert arguments[-1].endswith("/releases/download/v0.74.4/fixture-fzf.tar.gz")
                complete.shutil.copyfile(archive, arguments[arguments.index("--output") + 1])
            target = home / ".local/bin/fzf"
            with mock.patch.object(complete.os, "uname", return_value=SimpleNamespace(machine="x86_64")), mock.patch.object(complete.shutil, "which", return_value="curl"), mock.patch.object(complete, "command", side_effect=copy_release) as download_release:
                fixture = ("junegunn/fzf", "0.74.4", {"x86_64": (archive.name, "0" * 64)})
                with mock.patch.dict(complete.SHELL_RELEASES, {"fzf": fixture}):
                    try:
                        complete.install_linux_shell_tool("fzf", home)
                    except RuntimeError as error:
                        assert "checksum mismatch" in str(error)
                    else:
                        raise AssertionError("bad checksum accepted")
                assert not target.exists()
                fixture[2]["x86_64"] = (archive.name, checksum)
                with mock.patch.dict(complete.SHELL_RELEASES, {"fzf": fixture}):
                    complete.install_linux_shell_tool("fzf", home)
                    assert target.read_bytes() == payload and os.access(target, os.X_OK)
                    try:
                        complete.install_linux_shell_tool("fzf", home)
                    except RuntimeError as error:
                        assert "existing executable preserved" in str(error)
                    else:
                        raise AssertionError("existing executable replaced")
                    assert download_release.call_count == 2 and target.read_bytes() == payload
            with mock.patch.object(complete.sys, "platform", "darwin"), mock.patch.object(complete.shutil, "which", return_value="brew"), mock.patch.object(complete.subprocess, "run", return_value=SimpleNamespace(returncode=0)), mock.patch.object(complete, "command") as brew:
                complete.install_shell_tool("shell.fzf", home, "outdated")
                assert brew.call_args.args[0] == ["brew", "upgrade", "fzf"]
            print("OK minimum shell tools use targeted Homebrew upgrades and verified Linux archives without overwriting local tools")
            runtime = load("runtime/session")
            report = runtime.Report(home)
            def unavailable():
                raise runtime.Unavailable("fixture dependency missing")
            def broken():
                raise TypeError("fixture case failure")
            with contextlib.redirect_stdout(io.StringIO()):
                report.case("missing", unavailable)
                assert report.exit_code() == 2
                report.case("broken", broken)
                report.case("independent", lambda: None)
            assert report.exit_code() == 1
            assert report.results[-1]["status"] == "pass"
            assert (home / "report.json").is_file()
            session = runtime.PrivateTmux(home, env={"TMUX": "user-server", "TMUX_PANE": "%999"})
            assert "TMUX" not in session.env and "TMUX_PANE" not in session.env
            with mock.patch.object(runtime.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="fixture", stderr="")) as commands:
                assert session.tx("list-panes") == "fixture"
                session.started = True
                session.close()
                for call in commands.call_args_list:
                    assert call.args[0][:3] == ["tmux", "-S", session.socket]
            print("OK runtime reports preserve skips/failures and cleanup always targets a private socket")


if __name__ == "__main__":
    main()
