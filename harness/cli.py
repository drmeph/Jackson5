"""Jackson5 CLI: ``harness init|run|status|destroy|memory``.

Thin wrapper over the workflow runner. v1 runs the workflow via
``scripts/run-workflow.sh`` (plain bash, no Archon dependency). When Archon is
installed, you can also run ``archon run jackson5-feature.yaml`` directly.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from . import config as cfg
from . import memory as mem
from . import projects as proj

app = typer.Typer(
    add_completion=False,
    help="Jackson5 — 5-agent AI coding harness with mandatory human approval gates.",
    no_args_is_help=True,
)

memory_app = typer.Typer(help="Project memory commands.", no_args_is_help=True)
app.add_typer(memory_app, name="memory")

console = Console()
err_console = Console(stderr=True, style="red")

# Resolve the workflow script bundled in this repo. We anchor to the package
# install location, then walk up to find the repo root containing scripts/.
_PKG_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _PKG_DIR.parent
_BASH_RUNNER = _REPO_ROOT / "scripts" / "run-workflow.sh"
_ARCHON_WORKFLOW = _REPO_ROOT / ".archon" / "workflows" / "jackson5-feature.yaml"


def _store(c: cfg.Config) -> mem.LocalMemoryStore:
    return mem.LocalMemoryStore(c.memory_dir)


def _projects(c: cfg.Config) -> proj.ProjectsManager:
    return proj.ProjectsManager(c.projects_dir)


@app.command()
def init(
    name: str = typer.Argument(..., help="Project name (slug used for paths)."),
    repo: str = typer.Option(..., "--repo", "-r", help="Git URL to clone."),
) -> None:
    """Clone a target repo and initialize project memory."""
    c = cfg.ensure_initialized()
    pm = _projects(c)
    try:
        state = pm.init(name, repo, _REPO_ROOT)
    except FileExistsError as e:
        err_console.print(str(e))
        raise typer.Exit(2)
    except subprocess.CalledProcessError as e:
        err_console.print(
            f"git clone failed (exit {e.returncode}). "
            f"Check the URL and your auth (SSH key for git@... or PAT for https://)."
        )
        err_console.print(f"  command: {' '.join(str(a) for a in e.cmd)}")
        # If git left a partially-created dir, remove it so re-running works.
        partial = pm.worktree_for(name)
        if partial.exists():
            shutil.rmtree(partial, ignore_errors=True)
        raise typer.Exit(e.returncode)
    _store(c).init_project(name)
    console.print(f"[green]Initialized[/green] project [bold]{name}[/bold]")
    console.print(f"  worktree:        {state.worktree}")
    console.print(f"  memory:          {c.memory_dir / name}")
    console.print(f"  archon assets:   symlinked into {state.worktree}/.archon/")


@app.command()
def run(
    name: str = typer.Argument(..., help="Project name (must be initialized)."),
    spec: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True,
        help="Path to the spec markdown file.",
    ),
    use_archon: bool = typer.Option(
        False, "--archon", help="Run via `archon run` instead of the bash fallback.",
    ),
    model_opus: str = typer.Option(
        "opus", "--opus-model", help="Claude alias for Architect/Reviewer.",
    ),
    model_sonnet: str = typer.Option(
        "sonnet", "--sonnet-model", help="Claude alias for Coder/Tester/Ops.",
    ),
) -> None:
    """Run the 5-agent workflow against a project's spec."""
    c = cfg.ensure_initialized()
    pm = _projects(c)
    state = pm.load(name)

    spec_abs = spec.resolve()
    env = {
        **os.environ,
        "PROJECT": name,
        "SPEC_FILE": str(spec_abs),
        "WORKTREE": str(state.worktree),
        "MEMORY_DIR": str(c.memory_dir),
        "OPUS_MODEL": model_opus,
        "SONNET_MODEL": model_sonnet,
        # Where the Jackson5 harness repo lives (so workflow can find
        # .archon/commands/*.md from any cwd).
        "REPO_ROOT": str(_REPO_ROOT),
        # Make sure Claude Code uses the user's logged-in subscription.
        "CLAUDE_USE_GLOBAL_AUTH": os.environ.get("CLAUDE_USE_GLOBAL_AUTH", "true"),
    }

    if use_archon:
        if not shutil.which(c.archon_binary):
            err_console.print(
                f"archon binary '{c.archon_binary}' not found on PATH. "
                f"Install via `brew install coleam00/archon/archon` or omit --archon."
            )
            raise typer.Exit(2)
        # Archon discovers workflows from <cwd>/.archon/workflows/. We `cd`
        # to the target worktree (where init symlinked our workflow) and
        # pass the spec path as $ARGUMENTS to the workflow.
        # `--no-worktree` operates on the current branch directly so the
        # post-run memory update and the git diff agents see the same files.
        env["ARCHON_SUPPRESS_NESTED_CLAUDE_WARNING"] = "1"
        cmd = [
            c.archon_binary, "workflow", "run", "jackson5-feature",
            "--no-worktree",
            str(spec_abs),
        ]
    else:
        if not _BASH_RUNNER.exists():
            err_console.print(f"Workflow runner missing: {_BASH_RUNNER}")
            raise typer.Exit(2)
        cmd = ["bash", str(_BASH_RUNNER)]

    console.print(f"[cyan]Running[/cyan] workflow on [bold]{name}[/bold] (worktree: {state.worktree})")
    proc = subprocess.run(cmd, env=env, cwd=state.worktree)
    if proc.returncode != 0:
        err_console.print(f"Workflow exited with code {proc.returncode}")
        raise typer.Exit(proc.returncode)

    # Append cycle outputs to project memory.
    mem.update_from_worktree(_store(c), name, state.worktree, spec_abs.name)
    console.print(f"[green]Cycle complete[/green]. Memory updated under {c.memory_dir / name}")


@app.command()
def status(
    name: str = typer.Argument(None, help="Project name. Omit to list all."),
) -> None:
    """Show project state. With no name, lists all projects."""
    c = cfg.ensure_initialized()
    pm = _projects(c)
    if name is None:
        items = pm.list_all()
        if not items:
            console.print("[yellow]No projects initialized yet.[/yellow]")
            return
        t = Table("Name", "Repo", "Worktree")
        for s in items:
            t.add_row(s.name, s.repo_url, str(s.worktree))
        console.print(t)
        return
    state = pm.load(name)
    console.print(f"[bold]{state.name}[/bold]")
    console.print(f"  repo:     {state.repo_url}")
    console.print(f"  worktree: {state.worktree}")
    console.print(f"  memory files: {_store(c).list_files(name)}")


@app.command()
def destroy(
    name: str = typer.Argument(..., help="Project to tear down."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation."),
    keep_worktree: bool = typer.Option(
        False, "--keep-worktree", help="Don't delete the local clone.",
    ),
) -> None:
    """Tear down a project. v1: removes local worktree only.

    v2 will also destroy ephemeral cloud compute (Modal containers, etc.).
    """
    c = cfg.ensure_initialized()
    pm = _projects(c)
    state = pm.load(name)

    console.print("[yellow]v1 stub: no cloud resources to destroy.[/yellow]")
    if keep_worktree:
        console.print(f"Keeping worktree at {state.worktree}.")
        return

    if not yes:
        confirm = typer.confirm(f"Delete local worktree {state.worktree}?")
        if not confirm:
            raise typer.Exit(0)

    pm.remove_local(name)
    console.print(f"[green]Removed[/green] {state.worktree}")


@memory_app.command("show")
def memory_show(name: str = typer.Argument(..., help="Project name.")) -> None:
    """Print all three memory files for a project."""
    c = cfg.ensure_initialized()
    store = _store(c)
    files = store.list_files(name)
    if not files:
        err_console.print(f"No memory found for project '{name}'.")
        raise typer.Exit(2)
    for f in files:
        console.rule(f"[bold]{f}[/bold]")
        console.print(store.read_file(name, f))


@memory_app.command("update")
def memory_update(
    project: str = typer.Option(..., "--project", help="Project name."),
    worktree: Path = typer.Option(
        None, "--worktree",
        help="Worktree path (defaults to the project's registered worktree).",
    ),
    spec_filename: str = typer.Option(
        "spec.md", "--spec-filename",
        help="Filename to record as the spec source for this cycle.",
    ),
) -> None:
    """Manually append a finished cycle's planning/ outputs to memory.

    Normally invoked as the final node of the workflow; exposed for recovery.
    """
    c = cfg.ensure_initialized()
    pm = _projects(c)
    if worktree is None:
        worktree = pm.load(project).worktree
    mem.update_from_worktree(_store(c), project, worktree, spec_filename)
    console.print(f"[green]Memory updated[/green] for {project}")


def main() -> None:
    """setuptools entry point."""
    try:
        app()
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
