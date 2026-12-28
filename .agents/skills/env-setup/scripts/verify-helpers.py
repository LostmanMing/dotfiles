#!/usr/bin/env python3
import contextlib
import importlib.util
import io
import os
from pathlib import Path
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


def main():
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
