# Jackson5

A 5-agent AI coding harness with mandatory human approval gates.

A spec goes in. **Architect → Coder + Tester → Reviewer → Ops** runs end-to-end
against a target git repo. You approve at three gates. A complete feature comes
out — code, tests, CI changes — with project memory updated automatically.

## Agents (strict role separation)

| Agent     | Model        | Writes to                     | Hard rule                                |
|-----------|--------------|-------------------------------|------------------------------------------|
| Architect | `opus`       | `planning/spec.md`            | Never writes code.                       |
| Coder     | `sonnet`     | `src/` (and similar)          | Never makes architectural decisions.     |
| Tester    | `sonnet`     | `tests/blackbox/`, `tests/unit/` | Never merges or approves PRs.         |
| Reviewer  | `opus`       | `planning/review.md`          | Never writes code.                       |
| Ops       | `sonnet`     | `.github/`, `Dockerfile`, etc.| Only agent that touches infra config.    |

Boundaries are enforced two ways: each role's `.archon/commands/<role>.md`
opens with a "You never…" rule, and each Claude Code invocation passes
`--allowed-tools` / `--disallowed-tools` flags so the role *physically can't*
write outside its scope.

## Workflow

```
spec.md ──▶ Architect ──▶ [GATE 1] ──▶ Coder ─┬─▶ Reviewer ──▶ [GATE 2] ──▶ Ops ──▶ [GATE 3] ──▶ memory update
                                              │
                          Tester (black-box) ─┘
                                              │
                          Tester (unit) ◀─────┘
```

If GATE 2 returns **request-changes**, the workflow loops back through
Coder → Tester (unit) → Reviewer with the human's feedback in
`planning/.gate2.feedback`.

## Prerequisites

- macOS or Linux.
- Python ≥ 3.9.
- [Claude Code CLI](https://docs.claude.com/en/docs/claude-code) on `PATH`.
- A Claude Pro/Max subscription, logged in via `claude /login`. The harness sets
  `CLAUDE_USE_GLOBAL_AUTH=true` so all agent calls bill against your subscription.
- (Optional, for v1) [Archon](https://archon.diy):
  `brew install coleam00/archon/archon`. v1 also ships a pure-bash runner so you
  can use Jackson5 without Archon installed.

## Install

```bash
git clone <this-repo>
cd Jackson5
pip install -e .
```

This installs the `harness` console command.

## Quickstart

```bash
# 1. Create an empty target repo (or use any existing one).
gh repo create you/your-app --private --add-readme

# 2. Initialize the project (clones the repo, sets up memory + Archon symlinks).
harness init smoketest --repo https://github.com/you/your-app.git

# 3. Cycle 1 — bootstrap the project from scratch.
harness run smoketest specs/example-product.md

# 4. Cycle 2 — add a feature to what cycle 1 built.
harness run smoketest specs/example-feature.md

# 5. Inspect what Jackson5 learned across both cycles.
harness memory show smoketest

# 6. Review and commit the generated work.
cd ~/jackson5-projects/smoketest
git status && git diff
```

### The two example specs

| Spec | Use it when |
|---|---|
| `specs/example-product.md` | Fresh / empty repo. Bootstraps a tiny FastAPI service end-to-end (code + tests + CI). |
| `specs/example-feature.md`  | After product cycle (or any existing FastAPI app). Adds a `/healthz` endpoint. |

You can run them in either order, but running `example-product.md` first
gives `example-feature.md` something to extend — and exercises the project
memory in a more interesting way.

To run via Archon instead of the bash fallback, add `--archon`:

```bash
harness run --archon smoketest specs/example-feature.md
```

Under the hood this `cd`s into the project worktree and runs
`archon workflow run jackson5-feature --no-worktree <spec-path>`. The
workflow and role files are symlinked into `<worktree>/.archon/` by
`harness init`, and added to `.git/info/exclude` so they don't show up in
`git status`.

### Archon vs bash runner — v1 differences

| Behavior                  | Bash runner                          | Archon path                        |
|---------------------------|--------------------------------------|------------------------------------|
| Gate UX                   | `read` from `/dev/tty`               | Archon's `approval` node prompts   |
| Iterative gate-rejection  | Loops back through Coder → Tester → Reviewer | One-shot. Feedback is passed downstream as text. To re-run, invoke the workflow again. |
| Tool allowlist enforcement| `claude --allowed-tools=…` per call  | `allowed_tools:` / `denied_tools:` per node |
| Reviewer write protection | denied via `--disallowed-tools`      | `denied_tools: [Write, Edit]`; review is captured from final response and written by the next bash node |
| Run isolation             | runs directly in the cloned worktree | `--no-worktree` (same)             |

If you need iterative revision, use the bash runner. If you want Archon's
SQLite run history, web UI (`archon serve`), and per-node config files,
use `--archon`.

## CLI reference

| Command                                                  | What it does                                                |
|----------------------------------------------------------|-------------------------------------------------------------|
| `harness init <name> --repo <git-url>`                   | Clone a repo, init project memory.                          |
| `harness run <name> <spec.md> [--archon]`                | Run the 5-agent workflow against a spec.                    |
| `harness status [<name>]`                                | Show project state. No arg lists all.                       |
| `harness memory show <name>`                             | Print the three memory files.                               |
| `harness memory update --project <name> ...`             | Manually append a finished cycle to memory.                 |
| `harness destroy <name> [--yes] [--keep-worktree]`       | v1 stub: removes the local worktree. v2 will tear down cloud. |

## Project memory

For each project, three living markdown files in `~/jackson5-projects/_memory/<project>/`:

- `current-architecture.md` — system structure as it stands.
- `features-implemented.md` — append-only log of completed cycles.
- `decisions.md` — append-only log of review notes / architectural calls.

Updated automatically at the end of every approved cycle.

## What's in v1 vs v2

| Capability                       | v1 (this release) | v2 (planned)                            |
|----------------------------------|-------------------|------------------------------------------|
| 5 agents with strict boundaries  | ✅                | ✅                                       |
| 3 human approval gates           | ✅                | ✅                                       |
| Multi-repo (one project at a time) | ✅              | ✅ + parallel multi-project              |
| Local execution                  | ✅                | ✅ (Mac Mini for orchestrator)           |
| Project memory                   | ✅ local FS       | S3 (durable)                             |
| Ephemeral cloud compute          | ❌                | ✅ Modal                                 |
| `harness destroy` cloud teardown | ❌ stub           | ✅                                       |

The v1 → v2 seams are deliberate: `harness/memory.py` exposes a `MemoryStore`
Protocol so swapping `LocalMemoryStore` for `S3MemoryStore` is a one-line
change. Workflow `bash` nodes can be swapped to `modal run …` without changing
the DAG topology.

## Repository layout

```
Jackson5/
├── .archon/
│   ├── workflows/jackson5-feature.yaml   # 9-node DAG (Archon path)
│   └── commands/{architect,coder,reviewer,tester,ops}.md
├── harness/                              # Python CLI package
├── scripts/run-workflow.sh               # Pure-bash workflow runner (no Archon needed)
├── specs/example-feature.md              # Sample spec
└── pyproject.toml
```
