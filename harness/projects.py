"""Per-project workspace management: clone repo, track state, list."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

STATE_FILENAME = ".jackson5-project.json"


@dataclass
class ProjectState:
    name: str
    repo_url: str
    worktree: Path

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "repo_url": self.repo_url,
            "worktree": str(self.worktree),
        }


class ProjectsManager:
    def __init__(self, projects_dir: Path) -> None:
        self.root = Path(projects_dir)

    def worktree_for(self, name: str) -> Path:
        return self.root / name

    def state_path(self, name: str) -> Path:
        return self.worktree_for(name) / STATE_FILENAME

    def exists(self, name: str) -> bool:
        return self.state_path(name).exists()

    def init(self, name: str, repo_url: str, harness_repo: Path) -> ProjectState:
        worktree = self.worktree_for(name)
        if worktree.exists():
            raise FileExistsError(
                f"Project '{name}' already initialized at {worktree}. "
                f"Remove it first or pick a different name."
            )
        worktree.parent.mkdir(parents=True, exist_ok=True)
        # Shell out to git so we don't take a Python git dep.
        subprocess.run(
            ["git", "clone", repo_url, str(worktree)],
            check=True,
        )
        self._link_archon_assets(worktree, harness_repo)
        state = ProjectState(name=name, repo_url=repo_url, worktree=worktree)
        self.state_path(name).write_text(json.dumps(state.to_dict(), indent=2))
        return state

    @staticmethod
    def _link_archon_assets(worktree: Path, harness_repo: Path) -> None:
        """Symlink the harness repo's .archon/ assets into the target worktree.

        Archon discovers workflows from ``<cwd>/.archon/workflows/`` and
        commands from ``<cwd>/.archon/commands/``. Since we run Archon from
        the target worktree (not the harness repo), we need our workflow and
        role files to be visible there. Symlinks keep one source of truth.

        Symlinks are added to the worktree's local-only ``.git/info/exclude``
        so they don't show up in ``git status``.
        """
        src_workflow = harness_repo / ".archon" / "workflows" / "jackson5-feature.yaml"
        src_commands = harness_repo / ".archon" / "commands"
        if not src_workflow.exists():
            raise FileNotFoundError(f"Workflow not found at {src_workflow}")
        if not src_commands.is_dir():
            raise FileNotFoundError(f"Commands dir not found at {src_commands}")

        dst_archon = worktree / ".archon"
        (dst_archon / "workflows").mkdir(parents=True, exist_ok=True)
        (dst_archon / "commands").mkdir(parents=True, exist_ok=True)

        dst_workflow = dst_archon / "workflows" / "jackson5-feature.yaml"
        if dst_workflow.is_symlink() or dst_workflow.exists():
            dst_workflow.unlink()
        dst_workflow.symlink_to(src_workflow.resolve())

        excluded_paths: list[str] = [".archon/workflows/jackson5-feature.yaml"]
        for cmd_file in sorted(src_commands.glob("*.md")):
            dst = dst_archon / "commands" / cmd_file.name
            if dst.is_symlink() or dst.exists():
                dst.unlink()
            dst.symlink_to(cmd_file.resolve())
            excluded_paths.append(f".archon/commands/{cmd_file.name}")

        # Make these untracked-but-ignored locally so they don't pollute git
        # status for users of the target repo.
        exclude_file = worktree / ".git" / "info" / "exclude"
        if exclude_file.parent.exists():
            existing = exclude_file.read_text() if exclude_file.exists() else ""
            additions = [p for p in excluded_paths if p not in existing]
            if additions:
                with exclude_file.open("a") as f:
                    if existing and not existing.endswith("\n"):
                        f.write("\n")
                    f.write("# Jackson5 harness assets (local-only symlinks)\n")
                    for p in additions:
                        f.write(f"{p}\n")

    def load(self, name: str) -> ProjectState:
        if not self.exists(name):
            raise FileNotFoundError(
                f"No project '{name}' under {self.root}. Run `harness init {name} --repo <url>` first."
            )
        raw = json.loads(self.state_path(name).read_text())
        return ProjectState(
            name=raw["name"],
            repo_url=raw["repo_url"],
            worktree=Path(raw["worktree"]),
        )

    def list_all(self) -> list[ProjectState]:
        if not self.root.exists():
            return []
        out: list[ProjectState] = []
        for d in sorted(self.root.iterdir()):
            if d.is_dir() and (d / STATE_FILENAME).exists():
                out.append(self.load(d.name))
        return out

    def remove_local(self, name: str) -> None:
        worktree = self.worktree_for(name)
        if worktree.exists():
            shutil.rmtree(worktree)
