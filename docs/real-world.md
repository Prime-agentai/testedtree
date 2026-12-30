# Real-world check: do the default checklist items fire on the right commits?

The README says checklist items "fire only when the diff can show it matters". That claim was
untested on real history until 0.1.5. This page records what happened when the four example
items that `testedtree init` writes were replayed over real commits, what was wrong, and what
changed.

## Method (how these numbers were obtained)

- Three public Python projects, cloned on 2026-12-30: `pallets/click` (HEAD `fb0a8e1`), `encode/httpx`
  (`e347fb5`), `simonw/llm` (`57cacca`). Each: the 400 most recent non-merge commits (1,199 in total
  with a parent; httpx has 399).
- Each commit's own diff (parent tree to commit tree) went through `checklist.parse_diff` and
  `checklist.match`, the same code `testedtree checklist --range` runs, with the 0.1.4 defaults and then
  the 0.1.5 defaults.
- Ground truth for dependency items: the commit really changed a dependency table, judged by parsing
  `pyproject.toml` before and after with `tomllib` and comparing `project.dependencies`,
  optional dependencies, dependency groups and `build-system.requires`. Two commits in `llm` were
  scored "real" only because the old file was not valid TOML; they are counted as noise below.
- Ground truth for `test-weakened`: there is no oracle for "the test got weaker". I read 8 commits
  the new default stopped flagging and 8 it still flags (random sample, fixed seed) and judged them.
- Nothing here ran a test suite or an agent; it measures the checklist only. Three Python libraries
  are a small, one-ecosystem sample. Items for npm, Go and Cargo manifests were not measured.

## What was wrong in 0.1.4

| Item | Fired on | Problem |
|---|---|---|
| `dependency-change` (any edit to `pyproject.toml`) | 103 commits touching a `pyproject.toml` | Only 32 changed a dependency (31% precision). The other 71 were release version bumps (24 of `llm`'s 40 hits), tox/pytest/coverage settings, sdist includes, package-find tables. |
| `test-weakened` (any removed `assert` line in a test file) | 150 commits | In the 16-commit sample, all 8 commits flagged by 0.1.4 and not by 0.1.5 were rewrites, reformatting or moves of assertions inside the same file (for example `assert (` multi-line form folded to one line, `assert x == 1` changed to `assert x == 2`). |

A checklist that fires on a third of all commits teaches people to skip it, and `report` then
prints a prune list for exactly the item you most wanted.

## What changed in 0.1.5

1. New item option `net = true` (needs `removed`, no `added`). A file counts only when more of its
   lines match the `removed` regexes than lines it gained that match them. Judged per file, so
   adding new tests elsewhere cannot hide a loss in another file. The default `test-weakened` uses it.
2. The default `dependency-change` no longer includes `pyproject.toml`. A new `python-dependency-change`
   item covers it with two regexes: a quoted requirement followed by a specifier, extras, URL or marker
   (`"click>=8.1"`, `"rich[jupyter] ; python_version<'3.13'"`), or a line that is only a quoted package name
   (`"httpx",`).

## Result (same commits, 0.1.4 vs 0.1.5 defaults)

| Item | 0.1.4 fires | 0.1.5 fires | Notes |
|---|---|---|---|
| `test-weakened` | 150 | 50 | 59 / 47 / 44 per repo (click / httpx / llm) became 25 / 16 / 9 |
| `pyproject.toml` dependency item | 103 | 38 | 32 real changes, all 32 still caught (0 missed); 6 false alarms remain (84% precision, was 31%) |
| all dependency items together | 237 | 206 | 168 `dependency-change` (lock files, requirements, other manifests) + 38 `python-dependency-change`; `requirements.txt` edits in httpx are mostly bot bumps and are true positives |
| `migration-reversible` | 2 | 2 | unchanged |

The 6 remaining `python-dependency-change` false alarms are lines that look like a bare quoted name
inside a non-dependency list (for example a lone `"py3.14t",` in a tox env list or a ruff rule code).
That is the price of catching `"httpx",` with no version.

The 8 commits `test-weakened` still flags, hand-judged: 4 removed assertions for real (a revert, deleted
deprecated functionality, a dropped `assert not recwarn.list`), 3 moved tests between files (still flagged;
per-file judging cannot see a move), 1 unclear. So expect roughly half of its hits to be worth a
look, not all of them.

## Not covered

- Moving a test from one file to another still looks like a loss in the file it left.
- Poetry-style `name = "^1.2"` dependency tables are not matched by `python-dependency-change`.
- `package.json`, `Cargo.toml` and `go.mod` still fire on every edit, version bumps included.
- Existing repos keep their own `.testedtree/checklist.toml`; nothing is rewritten. To get the new
  behaviour add `net = true` to your `test-weakened` item, or copy the items from
  `testedtree init` into a scratch repo.
