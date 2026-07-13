import argparse
import asyncio

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.services.backup_service import DatabaseBackupError, create_database_backup
from app.services.sync_service import sync_current_data


def main() -> int:
    parser = argparse.ArgumentParser(description="Operaciones programables del Atera Dashboard.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("sync", help="Sincroniza la base local con Atera.")
    subcommands.add_parser("backup", help="Crea una copia consistente de la base SQLite.")
    args = parser.parse_args()

    init_db()
    settings = get_settings()
    if args.command == "sync":
        with SessionLocal() as db:
            result = asyncio.run(sync_current_data(db, settings))
        if result.success:
            print(
                f"Sincronización completada: {result.customers_count} empresas, "
                f"{result.devices_count} equipos, {result.alerts_count} alertas."
            )
            return 0
        print(f"Sincronización fallida: {result.error_message or 'sin detalle'}")
        return 1

    try:
        result = create_database_backup(settings)
    except DatabaseBackupError as exc:
        print(f"Copia fallida: {exc}")
        return 1
    print(f"Copia creada: {result.path} ({result.removed_count} copias antiguas eliminadas).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
