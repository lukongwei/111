"""Runtime configuration for the example application."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(frozen=True)
class AppConfig:
    data_file: Path
    default_limit: int = 5
    decay_days: int = 30
    minimum_score: float = 0.15

    def with_data_file(self, path: Path | str) -> "AppConfig":
        return AppConfig(Path(path), self.default_limit, self.decay_days, self.minimum_score)


def load_config(data_file: Path | str | None = None) -> AppConfig:
    selected = data_file or os.getenv("INTEREST_TRACKER_DATA", "data/interests.jsonl")
    limit = int(os.getenv("INTEREST_TRACKER_LIMIT", "5"))
    decay = int(os.getenv("INTEREST_TRACKER_DECAY_DAYS", "30"))
    return AppConfig(Path(selected), max(1, limit), max(1, decay))


def ensure_config_directory(config: AppConfig) -> Path:
    config.data_file.parent.mkdir(parents=True, exist_ok=True)
    return config.data_file
