import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.config import PROJECT_ROOT, Settings
from app.db import engine


class DatabaseBackupError(RuntimeError):
    pass


@dataclass(frozen=True)
class BackupResult:
    path: Path
    removed_count: int


def create_database_backup(settings: Settings) -> BackupResult:
    """Create a consistent SQLite backup without stopping the web application."""
    if not str(engine.url).startswith("sqlite") or engine.url.database in {None, ":memory:"}:
        raise DatabaseBackupError("Las copias automáticas solo están disponibles para SQLite en disco.")

    source_path = Path(engine.url.database)
    if not source_path.is_absolute():
        source_path = PROJECT_ROOT / source_path
    if not source_path.exists():
        raise DatabaseBackupError(f"No existe la base de datos: {source_path}")

    destination_dir = Path(settings.backup_dir)
    if not destination_dir.is_absolute():
        destination_dir = PROJECT_ROOT / destination_dir
    destination_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_path = destination_dir / f"atera_dashboard_{timestamp}.sqlite"
    with sqlite3.connect(source_path) as source, sqlite3.connect(backup_path) as target:
        source.backup(target)

    removed_count = _remove_expired_backups(destination_dir, settings.backup_retention_days)
    return BackupResult(path=backup_path, removed_count=removed_count)


def _remove_expired_backups(directory: Path, retention_days: int) -> int:
    if retention_days < 1:
        return 0

    cutoff = datetime.now(UTC).timestamp() - retention_days * 24 * 60 * 60
    removed = 0
    for candidate in directory.glob("atera_dashboard_*.sqlite"):
        if candidate.stat().st_mtime < cutoff:
            candidate.unlink()
            removed += 1
    return removed
