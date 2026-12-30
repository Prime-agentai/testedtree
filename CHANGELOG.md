# Changelog

## 0.1.5 (2026-12-30)

The four example checklist items were replayed over 1,199 real commits (click, httpx, llm; [docs/real-world.md](docs/real-world.md)). Two of them fired far too often.

- New item option `net = true` (with `removed`, no `added`): a file counts only if it loses more matching lines than it gains. An assertion that was reformatted, rewritten or moved inside a file is no longer "removed". Judged per file, so new tests elsewhere cannot hide a loss. The default `test-weakened` item uses it: 150 -> 50 hits on the 1,199 commits.
- The default `dependency-change` item no longer lists `pyproject.toml`, which fired on every release version bump and tool-setting edit (103 commits, 32 of them real dependency changes). A new default `python-dependency-change` item fires only on dependency-shaped lines: 38 hits, all 32 real changes still caught.
- **Upgrade note:** `testedtree init` writes these items only into new checklists. In an existing `.testedtree/checklist.toml`, add `net = true` to your assertion item to get the quieter behaviour; nothing is rewritten for you.

## 0.1.4 (2026-12-19)

- `git merge -m "msg"` commits are stamped properly. Git hands the commit-msg hook a message with no final newline there, and `git interpret-trailers` then glued `Tested-Tree:` onto the subject line with no blank line. That line is not a trailer, so `git log --format=%(trailers)` found nothing and `testedtree report` counted the merge as unstamped. The hook now ends the message with a newline first. Found by probing merge, cherry-pick, rebase and amend in a scratch repo; `tests/test_hooks.py` has two tests for it, both failing on 0.1.3.
- README "Honest limits" now says that `git cherry-pick` and `git rebase` do not run the pre-commit hook (checked on git 2.43: an untested cherry-picked commit went in with no stamp and no block), so those commits show up as `unstamped` in `report`.
- Also in this release, the two fixes below that were merged after 0.1.3:

Two more ways the working-tree snapshot could be steered from inside the repo. Each was shown with a test that failed on 0.1.3.

- A filter driver defined in repo config no longer runs. `.gitattributes` plus `filter.<name>.clean` (or `process`, or a file pulled in by `include.path`) made the snapshot's `git add` run any program, outside the agent's sandbox when the hook fired. Drivers the repo config touches are now pinned to their global or system definition, or to none, so Git LFS set up with `git lfs install` keeps working. **Upgrade note:** a driver defined only in `.git/config` (for example `git lfs install --local`) no longer applies to the snapshot, so its files read as changed; define it globally instead.
- An edit made in the same second as the last index write, keeping the file's size and mtime, no longer slips past the snapshot. The scratch index copy now keeps the real index's mtime, which git's racy-entry check relies on. Before, `run` could record evidence for the staged version while the check had read a different one on disk, and the gate then let the untested staged version commit.

## 0.1.3 (2026-12-08)

- The Claude Code hook no longer ignores environment prefixes when it decides whether a command was a check. `PYTEST_ADDOPTS=-k smoke python -m pytest -q` used to count as a full run of `python -m pytest -q`. A prefixed command now counts only if `run` or a `match` regex includes the prefix. **Upgrade note:** if your agent runs checks as `CI=1 <check>`, add `match = ['CI=1 <check>']`.

## 0.1.2 (2026-12-08)

Trust-boundary hardening: an agent can write `.git/config`, hook files and the index, and testedtree's own git calls run in that repo, sometimes outside the agent's sandbox (the Claude Code hook) or for a human or CI. The pattern comes from [FreeDaDon/tac](https://github.com/FreeDaDon/tac), which hardened its orchestrator's git the same way. Each item below was shown with a test that failed on 0.1.1.

- No testedtree git call runs a program from repo config or hook files any more. `core.fsmonitor`, `core.hooksPath` (a `post-index-change` hook fired on every snapshot) and `log.showSignature` (which ran `gpg.program` during `report`) are pinned on the command line. `testedtree install` still writes to your real `core.hooksPath`.
- The checklist diff ignores textconv drivers and binary attributes, and pins the `a/` `b/` prefixes. Before, a `*.py -diff` line in a committed `.gitattributes` hid every added line from the checklist, in CI too; a textconv driver could run a program and rewrite the lines; `diff.noprefix` moved files under `b/` out of an item's scope.
- The snapshot is the bytes on disk. Files marked assume-unchanged or skip-worktree that exist on disk are read, and the stat check is pinned to its full form (`core.checkStat`, `core.trustctime`). Before, a check could pass on the disk copy while the snapshot, and so the stamp, vouched for a different staged blob.
- The `Tested-Tree` trailer is added with no git config at all. Before, `trailer.Tested-Tree.cmd` in repo config rewrote an untested commit's `none (...)` stamp to `tests@...`, and every other trailer with a configured `cmd` was added to each commit.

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
