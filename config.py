"""Configuration globale de Report Booklet."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class AppConfig:
    """Configuration immuable."""
    db_path: Path
    merchant_id: str
    merchant_name: str
    backup_dir: Path
    currency: str = "FCFA"
    low_stock_threshold: int = 5
    overdue_days_threshold: int = 7

    @classmethod
    def from_env(cls) -> "AppConfig":
        base = Path(os.environ.get("RB_HOME", Path.home() / ".report_booklet"))
        return cls(
            db_path=Path(os.environ.get("RB_DB", base / "report_booklet.sqlite3")),
            merchant_id=os.environ.get("RB_MERCHANT_ID", "MERCHANT-001"),
            merchant_name=os.environ.get("RB_MERCHANT_NAME", "Ma Boutique"),
            backup_dir=Path(os.environ.get("RB_BACKUP_DIR", base / "backups")),
            currency=os.environ.get("RB_CURRENCY", "FCFA"),
            low_stock_threshold=int(os.environ.get("RB_LOW_STOCK", "5")),
            overdue_days_threshold=int(os.environ.get("RB_OVERDUE_DAYS", "7")),
        )

    def ensure_dirs(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)