"""Awkward command-line values: one-line errors up front, never a broken file or a quiet wrong answer."""

from __future__ import annotations

import json
import subprocess

import pytest
from conftest import Sandbox

from testedtree import config
from testedtree.gitio import Repo


def _fails_cleanly(p: subprocess.CompletedProcess[str], needle: str) -> None:
    out = p.stderr + p.stdout
    assert p.returncode != 0, out
    assert "Traceback" not in out, out
    assert needle in out, out


@pytest.mark.parametrize(
    "spec,needle",
    [
        ("noequals", "expected NAME=COMMAND"),
        ("=cmd", "bad check name"),
        ("bad name=true", "bad check name"),
        ('x"y=true', "bad check name"),
        ("x=", "has no command"),
        ("x=   ", "has no command"),
    ],
)
def test_init_check_rejects_a_bad_spec_and_writes_nothing(sb: Sandbox, spec: str, needle: str) -> None:
    p = sb.tt("init", "--check", spec)
    _fails_cleanly(p, needle)
    assert not (sb.root / ".testedtree.toml").exists()
    assert not (sb.root / ".testedtree").exists()


def test_init_check_rejects_a_check_defined_twice(sb: Sandbox) -> None:
    p = sb.tt("init", "--check", "x=true", "--check", "x=false")
    _fails_cleanly(p, "defined twice: x")
    assert not (sb.root / ".testedtree.toml").exists()


def test_init_check_with_a_dot_in_the_name_round_trips(sb: Sandbox) -> None:
    """`[checks.a.b]` is a nested table in TOML; the name must be quoted so the file loads."""
    assert sb.tt("init", "--check", "unit.fast=true", "--check", "lint=true").returncode == 0
    text = (sb.root / ".testedtree.toml").read_text()
    assert '[checks."unit.fast"]' in text and "[checks.lint]" in text
    cfg = config.load(Repo.find(sb.root))
    assert list(cfg.checks) == ["unit.fast", "lint"]
    assert sb.tt("run", "--all").returncode == 0


def test_init_check_command_keeps_equals_signs(sb: Sandbox) -> None:
    assert sb.tt("init", "--check", "t=FOO=1 python -c 'print(1)'").returncode == 0
    cfg = config.load(Repo.find(sb.root))
    assert cfg.checks["t"].run == "FOO=1 python -c 'print(1)'"


@pytest.mark.parametrize("sub", [["ledger", "-n"], ["report", "--limit"]])
@pytest.mark.parametrize("value,needle", [("0", "at least 1"), ("-3", "at least 1"), ("abc", "not a whole number")])
def test_count_options_reject_zero_negative_and_junk(sb: Sandbox, sub: list[str], value: str, needle: str) -> None:
    # argparse reads "-3" as a flag-like token for -n; "=" form keeps it a value
    args = [*sub[:-1], f"{sub[-1]}={value}"] if value.startswith("-") else [*sub, value]
    _fails_cleanly(sb.tt(*args), needle)


def test_ledger_n_shows_exactly_n_records(sb: Sandbox) -> None:
    sb.write("check_app.py", "import sys\nsys.exit(0)\n")
    sb.config("observe")
    sb.commit_all("adopt")
    for _ in range(3):
        assert sb.tt("run", "--quiet").returncode == 0
    assert len(sb.tt("ledger", "-n", "2").stdout.strip().splitlines()) == 2
    assert len(sb.tt("ledger").stdout.strip().splitlines()) == 3


@pytest.mark.parametrize("rng", ["nosuch", "nosuch..HEAD", "HEAD..nosuch", "nosuch...HEAD", "HEAD...nosuch", "nosuch..alsono"])
def test_checklist_unknown_revision_is_an_error_not_an_empty_diff(sb: Sandbox, rng: str) -> None:
    sb.config("observe")
    sb.commit_all("adopt")
    p = sb.tt("checklist", "--range", rng)
    _fails_cleanly(p, "unknown revision 'nosuch'")
    assert "No checklist items" not in p.stdout


def test_checklist_valid_ranges_still_work(sb: Sandbox) -> None:
    sb.config("observe")
    sb.commit_all("adopt")
    sb.write("app.py", "x = 2\n")
    sb.commit_all("change")
    for rng in ["HEAD~1", "HEAD~1..HEAD", "HEAD~1..", "HEAD~1...HEAD", "..", "..."]:
        p = sb.tt("checklist", "--range", rng)
        assert p.returncode == 0, (rng, p.stderr)
    assert sb.tt("checklist").returncode == 0


def test_install_git_rejects_claude_only_options(sb: Sandbox) -> None:
    p = sb.tt("install", "--settings", str(sb.root / "s.json"))
    _fails_cleanly(p, "only applies to `testedtree install claude`")
    assert not (sb.root / ".git" / "hooks" / "pre-commit").exists()


def test_install_claude_unwritable_path_is_one_line(sb: Sandbox) -> None:
    blocker = sb.root / "afile"
    blocker.write_text("x")
    p = sb.tt("install", "claude", "--settings", str(blocker / "sub" / "agent.json"))
    _fails_cleanly(p, "testedtree:")


@pytest.mark.parametrize(
    "content,needle",
    [
        ("{not json", "not valid JSON"),
        ("[]", "not a JSON object"),
        ('{"hooks": []}', '"hooks" must be an object'),
        ('{"hooks": {"PreToolUse": {}}}', "hooks.PreToolUse must be a list"),
    ],
)
def test_install_claude_malformed_file_names_it_and_changes_nothing(sb: Sandbox, content: str, needle: str) -> None:
    path = sb.root / "agent.json"
    path.write_text(content)
    p = sb.tt("install", "claude", "--settings", str(path))
    _fails_cleanly(p, needle)
    assert str(path) in p.stderr
    assert path.read_text() == content


def test_install_claude_tolerates_odd_entries_in_the_hook_list(sb: Sandbox) -> None:
    path = sb.root / "agent.json"
    path.write_text(json.dumps({"hooks": {"PreToolUse": [{"hooks": "nope"}, 5, {"matcher": "x"}]}}))
    assert sb.tt("install", "claude", "--settings", str(path)).returncode == 0
    data = json.loads(path.read_text())
    assert any(
        "testedtree hook claude" in h["command"]
        for e in data["hooks"]["PreToolUse"]
        if isinstance(e, dict)
        for h in (e.get("hooks") if isinstance(e.get("hooks"), list) else [])
        if isinstance(h, dict)
    )
