"""Jackson5 harness configuration.

Loaded from ``~/.jackson5/config.json``. Created on first ``harness init`` run.
JSON (not TOML) keeps the dependency surface minimal across Python versions.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from pathlib import Path

CONFIG_DIR = Path(os.path.expanduser("~/.jackson5"))
CONFIG_PATH = CONFIG_DIR / "config.json"

DEFAULT_PROJECTS_DIR = Path(os.path.expanduser("~/jackson5-projects"))
DEFAULT_MEMORY_DIR = DEFAULT_PROJECTS_DIR / "_memory"


@dataclass
class Config:
    projects_dir: Path
    memory_dir: Path
    archon_binary: str  # "archon" if on PATH; absolute path otherwise

    @classmethod
    def default(cls) -> "Config":
        return cls(
            projects_dir=DEFAULT_PROJECTS_DIR,
            memory_dir=DEFAULT_MEMORY_DIR,
            archon_binary="archon",
        )

    def to_dict(self) -> dict:
        d = asdict(self)
        d["projects_dir"] = str(self.projects_dir)
        d["memory_dir"] = str(self.memory_dir)
        return d


def load() -> Config:
    """Load config from disk, falling back to defaults if missing."""
    if not CONFIG_PATH.exists():
        return Config.default()
    raw = json.loads(CONFIG_PATH.read_text())
    return Config(
        projects_dir=Path(os.path.expanduser(raw["projects_dir"])),
        memory_dir=Path(os.path.expanduser(raw["memory_dir"])),
        archon_binary=raw.get("archon_binary", "archon"),
    )


def save(cfg: Config) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg.to_dict(), indent=2) + "\n")


def ensure_initialized() -> Config:
    """Load config; if it doesn't exist, write defaults and return them."""
    if not CONFIG_PATH.exists():
        cfg = Config.default()
        save(cfg)
        return cfg
    return load()
