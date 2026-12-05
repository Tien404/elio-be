import argparse
import json
import sys
from datetime import UTC, datetime


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Inspect without running jobs")
    parser.add_argument("--process-quizzes", action="store_true")
    parser.add_argument("--cleanup-staging", action="store_true")
    parser.add_argument("--process-pdf-imports", action="store_true")
    parser.add_argument("--serve-pdf-imports", action="store_true")
    args = parser.parse_args()
    if args.process_pdf_imports or args.serve_pdf_imports:
        return run_pdf_imports(serve=args.serve_pdf_imports)
    if args.process_quizzes:
        return run_job("quiz-finalizer", finalize_quizzes)
    if args.cleanup_staging:
        return run_job("staging-cleanup", cleanup_staging)
    if args.check:
        print("Quiz finalizer, staging cleanup and PDF imports are available.")
        return 0
    print("NOT IMPLEMENTED: no jobs started; not working.")
    return 2


def run_job(name, job):
    try:
        processed = job()
    except Exception as error:
        print(
            json.dumps(
                {
                    "job": name,
                    "event": "worker_failed",
                    "at": datetime.now(UTC).isoformat(),
                    "error_type": type(error).__name__,
                }
            ),
            file=sys.stderr,
            flush=True,
        )
        return 1
    print(
        json.dumps(
            {
                "job": name,
                "event": "worker_succeeded",
                "at": datetime.now(UTC).isoformat(),
                "processed": processed,
            }
        ),
        flush=True,
    )
    return 0


def finalize_quizzes():
    from app.core.config import Settings
    from app.infrastructure.db.connection import MySQLDatabase
    from app.services.quiz_service import QuizService

    return QuizService(MySQLDatabase(Settings())).finalize_expired_attempts()


def run_pdf_imports(*, serve):
    import signal
    from pathlib import Path
    from threading import Event

    from app.core.config import Settings
    from app.infrastructure.db.connection import MySQLDatabase
    from app.services.pdf_extraction import configured_provider, process_one
    from app.services.pdf_import_service import PdfImportService

    settings = Settings()
    try:
        provider = configured_provider(settings)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    service = PdfImportService(MySQLDatabase(settings), settings.private_files_dir)

    def process():
        return process_one(service, provider)

    if not serve:
        return run_job("pdf-import", process)
    stop = Event()

    def shutdown(_signal, _frame):
        stop.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    heartbeat = Path("/tmp/elio-pdf-heartbeat")
    heartbeat.unlink(missing_ok=True)
    service.database.check_connection()
    heartbeat.touch()
    while not stop.is_set():
        if run_job("pdf-import", process) == 0:
            heartbeat.touch()
        stop.wait(5)
    return 0


def cleanup_staging():
    from app.core.config import Settings
    from app.infrastructure.db.connection import MySQLDatabase
    from app.infrastructure.db.sql import Sql
    from app.infrastructure.file_storage import FileStorage
    from app.services.pdf_import_service import PdfImportService

    settings = Settings()
    database = MySQLDatabase(settings)
    with database.transaction() as connection:
        sql = Sql(connection)
        rows = sql.all(
            "SELECT file_id,file_key FROM file_assets WHERE state='STAGING' AND expires_at<=UTC_TIMESTAMP(6) ORDER BY file_id LIMIT 100 FOR UPDATE"
        )
        for row in rows:
            FileStorage(settings.private_files_dir).delete(row["file_key"])
            sql.execute(
                "DELETE FROM file_assets WHERE file_id=%s AND state='STAGING'", row["file_id"]
            )
    return len(rows) + PdfImportService(database, settings.private_files_dir).cleanup_expired()


if __name__ == "__main__":
    sys.exit(main())
