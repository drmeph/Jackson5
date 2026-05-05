"""Project memory: living markdown files updated after each successful cycle.

The ``MemoryStore`` Protocol is the v2 seam — today only ``LocalMemoryStore``
exists; v2 will add ``S3MemoryStore`` without changing callers.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

MEMORY_FILES = (
    "current-architecture.md",
    "features-implemented.md",
    "decisions.md",
)


@dataclass(frozen=True)
class CycleSummary:
    project: str
    spec_path: str
    spec_text: str  # full text of planning/spec.md
    review_text: str  # full text of planning/review.md (may be empty)
    deploy_notes: str  # full text of planning/deploy-notes.md (may be empty)


class MemoryStore(Protocol):
    def init_project(self, project: str) -> None: ...
    def read_file(self, project: str, name: str) -> str: ...
    def append_cycle(self, summary: CycleSummary) -> None: ...
    def list_files(self, project: str) -> list[str]: ...


class LocalMemoryStore:
    """Stores memory under ``<root>/<project>/<file>``.

    All three memory files are created (empty with a header) on ``init_project``.
    ``append_cycle`` adds a dated section to each file based on the cycle summary.
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _project_dir(self, project: str) -> Path:
        return self.root / project

    def init_project(self, project: str) -> None:
        d = self._project_dir(project)
        d.mkdir(parents=True, exist_ok=True)
        seeds = {
            "current-architecture.md": (
                "# Current Architecture\n\n"
                "_Living description of the system as it stands. "
                "Updated by Jackson5 after every approved cycle._\n"
            ),
            "features-implemented.md": (
                "# Features Implemented\n\n"
                "_Append-only log of features completed by Jackson5._\n"
            ),
            "decisions.md": (
                "# Decisions Log\n\n"
                "_Append-only log of architectural and design decisions._\n"
            ),
        }
        for name, body in seeds.items():
            target = d / name
            if not target.exists():
                target.write_text(body)

    def read_file(self, project: str, name: str) -> str:
        return (self._project_dir(project) / name).read_text()

    def list_files(self, project: str) -> list[str]:
        d = self._project_dir(project)
        if not d.exists():
            return []
        return sorted(p.name for p in d.iterdir() if p.is_file())

    def append_cycle(self, summary: CycleSummary) -> None:
        d = self._project_dir(summary.project)
        d.mkdir(parents=True, exist_ok=True)
        ts = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # features-implemented.md gets the spec summary
        features = d / "features-implemented.md"
        features.write_text(
            features.read_text()
            + f"\n## {ts} — {summary.spec_path}\n\n"
            + summary.spec_text.strip()
            + "\n"
        )
        # decisions.md gets review notes (if any non-trivial review)
        if summary.review_text.strip():
            decisions = d / "decisions.md"
            decisions.write_text(
                decisions.read_text()
                + f"\n## {ts} — review notes\n\n"
                + summary.review_text.strip()
                + "\n"
            )
        # current-architecture.md gets deploy/infra notes appended as drift log
        if summary.deploy_notes.strip():
            arch = d / "current-architecture.md"
            arch.write_text(
                arch.read_text()
                + f"\n## {ts} — infra change\n\n"
                + summary.deploy_notes.strip()
                + "\n"
            )


def update_from_worktree(
    store: MemoryStore, project: str, worktree: Path, spec_filename: str
) -> None:
    """Read the planning/ outputs from a finished cycle and append them to memory.

    Called by the workflow's final node (or by ``harness memory update``).
    """
    planning = worktree / "planning"
    summary = CycleSummary(
        project=project,
        spec_path=spec_filename,
        spec_text=_safe_read(planning / "spec.md"),
        review_text=_safe_read(planning / "review.md"),
        deploy_notes=_safe_read(planning / "deploy-notes.md"),
    )
    store.append_cycle(summary)


def _safe_read(p: Path) -> str:
    try:
        return p.read_text()
    except FileNotFoundError:
        return ""
