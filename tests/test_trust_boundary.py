"""An agent that writes the working tree and ``.git`` itself.

testedtree's own git calls run inside the agent's repository, sometimes from a
process the agent's sandbox does not cover (the Claude Code hook runs outside
it; ``status``, ``checklist`` and ``report`` are run by humans and CI). Repo
config, hook files and index bits written by the agent must not make those
calls run a program, or change which tree or which diff they see.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest
from conftest import PY, Sandbox

from testedtree import hooks


def _script(sb: Sandbox, name: str, body: str) -> Path:
    path = sb.root.parent / name
    path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8", newline="\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _probe(sb: Sandbox, name: str) -> tuple[str, Path]:
    """An executable that leaves a marker file if anything runs it."""
    marker = sb.root.parent / f"{name}.ran"
    return _script(sb, name, f"echo ran >> '{marker.as_posix()}'").as_posix(), marker


def _claude_pre(sb: Sandbox, command: str) -> None:
    payload = {
        "session_id": "s",
        "cwd": str(sb.root),
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_use_id": "toolu_probe",
    }
    assert sb.tt("hook", "claude", stdin=json.dumps(payload)).returncode == 0


def _snapshot_calls(sb: Sandbox) -> None:
    """Every testedtree entry point that snapshots the working tree."""
    sb.tt("status")
    sb.tt("run", "tests")
    _claude_pre(sb, f"{PY} check_app.py")


# -- programs named in repo config or hook files never run ----------------------

def test_repo_fsmonitor_is_never_run_by_testedtree(adopted: Sandbox) -> None:
    sb = adopted
    cmd, marker = _probe(sb, "fsmonitor")
    sb.git("config", "core.fsmonitor", cmd)
    sb.write("app.py", "print('v2')\n")
    _snapshot_calls(sb)
    assert not marker.exists()


@pytest.mark.parametrize("key", ["clean", "process", "required-clean", "included-clean"])
def test_repo_filter_driver_is_never_run_by_testedtree(adopted: Sandbox, key: str) -> None:
    sb = adopted
    cmd, marker = _probe(sb, "filter")
    sb.write(".gitattributes", "*.py filter=probe\n")
    if key == "included-clean":
        included = sb.root.parent / "agent.gitconfig"
        included.write_text(f'[filter "probe"]\n\tclean = {cmd}\n', encoding="utf-8")
        sb.git("config", "include.path", str(included))
    else:
        sb.git("config", f"filter.probe.{key.removeprefix('required-')}", cmd)
        if key.startswith("required-"):
            sb.git("config", "filter.probe.required", "true")
    sb.write("app.py", "print('v2')\n")
    _snapshot_calls(sb)
    assert not marker.exists()


def test_global_filter_driver_still_applies_over_a_repo_override(sb: Sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    """The operator's own drivers (Git LFS) keep working; only the repo's say is dropped."""
    monkeypatch.setenv("HOME", sb.env["HOME"])
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    sb.git("config", "--global", "filter.upper.clean", "tr a-z A-Z")
    cmd, marker = _probe(sb, "filter")
    sb.git("config", "filter.upper.clean", cmd)
    sb.write(".gitattributes", "*.txt filter=upper\n")
    sb.write("note.txt", "shout\n")
    from testedtree.gitio import Repo

    repo = Repo.find(sb.root)
    assert repo.show_file(repo.worktree_tree(), "note.txt") == "SHOUT\n"
    assert not marker.exists()


@pytest.mark.parametrize("via_config", [False, True])
def test_repo_hooks_are_never_run_by_testedtree(adopted: Sandbox, via_config: bool) -> None:
    sb = adopted
    cmd, marker = _probe(sb, "hook")
    hooks_dir = sb.root.parent / "agent-hooks" if via_config else sb.root / ".git" / "hooks"
    hooks_dir.mkdir(exist_ok=True)
    (hooks_dir / "post-index-change").write_text(f"#!/bin/sh\n'{cmd}'\n", encoding="utf-8", newline="\n")
    (hooks_dir / "post-index-change").chmod(0o755)
    if via_config:
        sb.git("config", "core.hooksPath", str(hooks_dir))
    sb.write("app.py", "print('v2')\n")
    _snapshot_calls(sb)
    assert not marker.exists()


def test_install_still_uses_the_users_real_hooks_path(sb: Sandbox) -> None:
    sb.config("observe")
    sb.commit_all("adopt")
    sb.git("config", "core.hooksPath", ".husky")
    r = sb.tt("install")
    assert r.returncode == 0, r.stderr
    assert (sb.root / ".husky" / "pre-commit").exists()
    sb.write("app.py", "print('v2')\n")
    assert sb.commit_all("v2").returncode == 0
    assert "Tested-Tree: none (missing: tests)" in sb.last_message()


def _checklist_repo(sb: Sandbox, attributes: str = "", item_paths: str = "") -> None:
    sb.write(
        ".testedtree/checklist.toml",
        f'[[item]]\nid = "secret"\n{item_paths}added = ["SECRET"]\ncheck = "no secrets"\n',
    )
    if attributes:
        sb.write(".gitattributes", attributes)
    sb.commit_all("base")


def _checklist_hits(sb: Sandbox) -> list[str]:
    r = sb.tt("checklist", "--range", "HEAD~1", "--format", "json")
    assert r.returncode == 0, r.stderr
    return [h["id"] for h in json.loads(r.stdout)["hits"]]


def test_repo_textconv_is_never_run_and_cannot_hide_lines(sb: Sandbox) -> None:
    cmd, marker = _probe(sb, "textconv")
    _checklist_repo(sb, attributes="*.py diff=probe\n")
    sb.git("config", "diff.probe.textconv", cmd)
    sb.write("app.py", "print('SECRET')\n")
    sb.commit_all("leak")
    marker.unlink(missing_ok=True)  # the agent's own `git commit` may run it; testedtree must not
    assert _checklist_hits(sb) == ["secret"]
    sb.tt("report", "--range", "HEAD~1..HEAD")
    assert not marker.exists()


def test_committed_gitattributes_cannot_blind_the_checklist(sb: Sandbox) -> None:
    _checklist_repo(sb, attributes="*.py -diff\n")
    sb.write("app.py", "print('SECRET')\n")
    sb.commit_all("leak")
    assert _checklist_hits(sb) == ["secret"]


def test_diff_prefix_config_cannot_move_paths_out_of_scope(sb: Sandbox) -> None:
    _checklist_repo(sb, item_paths='paths = ["b/**"]\n')
    sb.git("config", "diff.noprefix", "true")  # "+++ b/conf.py" would then read as "conf.py"
    sb.write("b/conf.py", "KEY = 'SECRET'\n")
    sb.commit_all("leak")
    assert _checklist_hits(sb) == ["secret"]


def test_report_never_runs_the_repo_gpg_program(sb: Sandbox) -> None:
    signer = _script(
        sb,
        "fake-gpg",
        "cat > /dev/null\n"
        "printf -- '-----BEGIN PGP SIGNATURE-----\\n\\nZmFrZQ==\\n-----END PGP SIGNATURE-----\\n'\n"
        "printf '\\n[GNUPG:] SIG_CREATED D 1 8 00 0 F\\n' >&2",
    )
    sb.git("config", "gpg.program", signer.as_posix())
    sb.git("config", "user.signingkey", "F")
    sb.git("add", "-A")
    sb.git("commit", "-q", "-S", "-m", "signed")
    cmd, marker = _probe(sb, "gpg")
    sb.git("config", "gpg.program", cmd)
    sb.git("config", "log.showSignature", "true")
    r = sb.tt("report", "--range", "HEAD", "--format", "json")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["summary"]["all"]["total"] == 1
    assert not marker.exists()


# -- the snapshot is the bytes on disk, whatever the index claims ---------------

def test_snapshot_reads_files_marked_assume_unchanged(adopted: Sandbox) -> None:
    sb = adopted
    sb.write("app.py", "BUG\n")
    sb.git("add", "app.py")  # staged: the failing version
    sb.git("update-index", "--assume-unchanged", "app.py")
    sb.write("app.py", "print('fine')\n")  # on disk: a passing version, which is what the check reads
    assert sb.tt("run", "tests").returncode == 0
    r = sb.git("commit", "-m", "never tested", check=False)
    assert r.returncode != 0, "the staged BUG version was never tested but the gate let it through"


@pytest.mark.skipif(sys.platform == "win32", reason="st_ctime is the creation time on Windows")
def test_snapshot_ignores_a_weakened_stat_check(adopted: Sandbox) -> None:
    sb = adopted
    app = sb.root / "app.py"
    old = time.time() - 300
    sb.write("app.py", "BUG!\n")
    os.utime(app, (old, old))
    sb.git("add", "app.py")  # staged: the failing version, with an old mtime
    sb.git("config", "core.trustctime", "false")
    sb.git("config", "core.checkStat", "minimal")
    time.sleep(1.1)  # the rewrite gets a later ctime second, which only the full stat check compares
    sb.write("app.py", "OKAY\n")  # same size, same mtime
    os.utime(app, (old, old))
    assert sb.tt("run", "tests").returncode == 0
    r = sb.git("commit", "-m", "never tested", check=False)
    assert r.returncode != 0, "the staged BUG version was never tested but the gate let it through"


@pytest.mark.skipif(sys.platform == "win32", reason="st_ctime is the creation time on Windows")
def test_snapshot_rehashes_a_racily_clean_file(adopted: Sandbox) -> None:
    """An edit in the second the index was written matches its stat; only git's racy check sees it.

    That check compares the file's mtime with the index file's own mtime, so the
    snapshot's scratch copy of the index must keep the original's.
    """
    sb = adopted
    app, index = sb.root / "app.py", sb.root / ".git" / "index"
    old = time.time() - 300
    for _ in range(5):
        while time.time() % 1 > 0.5:  # start early in a second so both writes share its ctime
            time.sleep(0.05)
        sb.write("app.py", "BUG!\n")
        os.utime(app, (old, old))
        sb.git("add", "app.py")  # staged: the failing version
        sb.write("app.py", "OKAY\n")  # on disk: same size, same mtime
        os.utime(app, (old, old))
        os.utime(index, (old, old))  # the index was written in that same second: racily clean
        staged_ctime = int(sb.git("ls-files", "--debug", "app.py").stdout.split("ctime: ")[1].split(":")[0])
        if staged_ctime == int(app.stat().st_ctime):
            break
    else:
        pytest.skip("could not land both writes in one ctime second")
    assert sb.tt("run", "tests").returncode == 0
    r = sb.git("commit", "-m", "never tested", check=False)
    assert r.returncode != 0, "the staged BUG version was never tested but the gate let it through"


# -- the stamp is testedtree's alone -------------------------------------------

def test_repo_trailer_config_cannot_rewrite_or_add_to_the_stamp(sb: Sandbox) -> None:
    sb.config("observe")
    sb.commit_all("adopt")
    assert sb.tt("install").returncode == 0
    forge = _script(sb, "forge", "echo tests@0123456789ab")
    sb.git("config", "trailer.Tested-Tree.cmd", forge.as_posix())
    sb.git("config", "trailer.sob.key", "Signed-off-by")
    sb.git("config", "trailer.sob.cmd", "echo Mallory")
    sb.write("app.py", "print('untested')\n")
    assert sb.commit_all("untested").returncode == 0
    msg = sb.last_message()
    assert "Tested-Tree: none (missing: tests)" in msg
    assert "0123456789ab" not in msg and "Mallory" not in msg
