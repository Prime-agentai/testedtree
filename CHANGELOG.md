# Changelog

## 0.1.1 (2026-12-03)

Argument and settings-file hardening, found by running the CLI with awkward values.

- `init --check`: a spec with no `=`, an empty or invalid name, an empty command or a name given twice is now a one-line error and nothing is written. Before, `--check =cmd` or `--check "bad name=true"` wrote a `.testedtree.toml` that no later command could load, and a bare `--check x` printed Python's `dictionary update sequence element #0 has length 1`.
- `init --check a.b=...`: a dotted name is quoted in the file (`[checks."a.b"]`). Before it became a nested TOML table and the config failed with "unknown key(s): b".
- `checklist --range`: an unknown revision is an error (`unknown revision 'x'`). Before, a mistyped range was read as an empty tree and printed "No checklist items match this diff", which in CI looks like a clean result. Empty ends (`..`, `A...`) mean HEAD, as in git.
- `ledger -n` and `report --limit`: values below 1 are rejected. `ledger -n 0` used to print the whole ledger and `-n -1` all but the first record; `report --limit -3` was read as "no limit".
- `install --settings/--print/--command` without `claude` were silently ignored while git hooks were installed; now an error.
- `install claude`: an unwritable path, invalid JSON, or a `hooks` value of the wrong type is one error naming the file, and the file is left untouched (it used to be a traceback or a bare "Expecting value: line 1 column 1").

## 0.1.0 (2026-11-23)

First release.

- `run`: runs the configured checks and records the result against the git tree id it ran on (`mutates = true` checks are recorded against the tree they leave behind).
- `pre-commit` gate: checks the exact staged tree, with path or exact coverage, in `off`, `observe` or `enforce` mode. A blocked session can get through after N blocks, recorded as an override. `TESTEDTREE_SKIP` lets humans skip the gate. Paths listed in `exempt` are not checked.
- `commit-msg` stamp: every commit gets a `Tested-Tree:` trailer, `none (...)` included. An empty message is left alone, so an aborted commit stays aborted.
- Diff-triggered checklist read from HEAD or a base ref. Items match path globs plus regexes on added or removed lines.
- Claude Code adapter (`hook claude`): picks up the agent's exact check commands through PreToolUse, PostToolUse and PostToolUseFailure. After three failures in a session it tells the agent to stop. It also passes the session id to the git hook, so escapes are counted per session. Verified live on Claude Code 2.1.330.
- `report`: tested, none, override, skipped and unstamped commits, split agent vs human. Lists policy changes and checklist hits, so stale items can be pruned. Outputs markdown or JSON, and `--fail-on` makes it usable as a CI gate.
- Composite GitHub Action: writes the PR report and the checklist to the job summary.
- Zero dependencies. Python 3.11+.
