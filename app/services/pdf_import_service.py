"""Private upload, extraction state and atomic teacher confirmation."""

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from app.api.schemas.pdf_imports import ConfirmAssignment, ImportIssue, ImportPreview, ImportReceipt
from app.core.errors import ApiError, conflict, not_found, version_conflict
from app.domain.context import Actor
from app.infrastructure.db.repositories.assessment_repository import AssessmentRepository
from app.infrastructure.db.repositories.course_repository import CourseRepository
from app.infrastructure.db.repositories.group_repository import GroupRepository
from app.infrastructure.db.sql import Sql, violated_constraint
from app.infrastructure.file_storage import CHUNK, FileStorage
from app.services.access import require_teacher
from app.services.pdf_parser import MAX_BYTES
from app.services.quiz_service import QuizService
from app.services.submission_service import SubmissionService

MAX_ATTEMPTS = 3
LIFETIME = timedelta(hours=24)
LEASE = timedelta(minutes=2)


def _json(value):
    def convert(item):
        if isinstance(item, datetime):
            return item.astimezone(UTC).isoformat()
        if isinstance(item, Decimal):
            return format(item.normalize(), "f") if item else "0"
        raise TypeError(type(item).__name__)

    return json.dumps(
        value, default=convert, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def _hash(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _expired():
    return ApiError(410, "IMPORT_EXPIRED", "This PDF import has expired.")


def _check_version(row, expected):
    if row["version"] != expected:
        raise version_conflict(row["version"])


def _active(row, now):
    if row["expires_at"] <= now:
        raise _expired()


def _view(row, now):
    expired = row["expires_at"] <= now
    status = "EXPIRED" if expired and row["status"] != "SAVED" else row["status"]
    source = None
    if not expired and row["source_key"]:
        source = {
            "fileName": row["source_name"],
            "sizeBytes": row["source_size"],
            "sha256": row["source_sha256"],
        }
    preview = json.loads(row["preview"]) if not expired and row["preview"] else None
    plan = json.loads(row["group_plan"]) if not expired and row["group_plan"] else None
    return {
        "jobId": row["job_id"],
        "kind": row["kind"],
        "status": status,
        "version": row["version"] + int(expired and row["source_key"] is not None),
        "schemaVersion": row["schema_version"],
        "expiresAt": row["expires_at"],
        "attempts": row["attempts"],
        "retryable": not expired and bool(row["retryable"]) and row["attempts"] < MAX_ATTEMPTS,
        "failureCode": None if expired else row["failure_code"],
        "source": source,
        "preview": preview,
        "previewHash": _hash({"preview": preview, "groupPlan": plan}) if preview else None,
        "issues": json.loads(row["issues"]) if not expired and row["issues"] else [],
        "groupPlan": plan,
        "receipt": json.loads(row["receipt"]) if row["receipt"] else None,
    }


def _job(sql, job_id):
    return sql.one("SELECT * FROM pdf_imports WHERE job_id=%s FOR UPDATE", job_id)


def _owned_job(sql, actor, offering_id, job_id):
    require_teacher(CourseRepository(sql), actor, offering_id)
    row = sql.one(
        "SELECT * FROM pdf_imports WHERE job_id=%s AND offering_id=%s AND created_by=%s FOR UPDATE",
        job_id,
        offering_id,
        actor.user_id,
    )
    if not row:
        raise not_found("PDF import")
    return row


def _source_digest(stream):
    if stream.read(5) != b"%PDF-":
        raise ApiError(422, "INVALID_PDF", "Choose a PDF file.")
    stream.seek(0)
    digest = hashlib.sha256()
    size = 0
    while chunk := stream.read(CHUNK):
        size += len(chunk)
        if size > MAX_BYTES:
            raise ApiError(413, "FILE_TOO_LARGE", "Choose a PDF up to 10 MiB.")
        digest.update(chunk)
    stream.seek(0)
    return size, digest.hexdigest()


def _roster(sql, offering_id):
    rows = sql.all(
        """SELECT u.user_id AS id, u.full_name AS displayName, u.status, u.role
           FROM course_memberships m JOIN users u ON u.user_id=m.user_id
           WHERE m.offering_id=%s AND m.course_role='STUDENT' AND m.status='ACTIVE'
           ORDER BY u.user_id FOR UPDATE""",
        offering_id,
    )
    return [
        {"id": row["id"], "displayName": row["displayName"]}
        for row in rows
        if row["status"] == "ACTIVE" and row["role"] == "STUDENT"
    ]


def _plan(roster, bounds):
    ids = [member["id"] for member in roster]
    low, high = bounds.minGroupSize, bounds.maxGroupSize
    count = (len(ids) + high - 1) // high
    feasible = 0 < count <= len(ids) // low
    groups = []
    if feasible:
        size, extra = divmod(len(ids), count)
        start = 0
        for index in range(count):
            end = start + size + (index < extra)
            groups.append({"name": f"Group {index + 1}", "memberIds": ids[start:end]})
            start = end
    return {
        **bounds.model_dump(),
        "rosterFingerprint": _hash(ids),
        "roster": roster,
        "groups": groups,
        "feasible": feasible,
        "origin": "ALGORITHM",
    }


class PdfImportService:
    def __init__(self, database, private_files_dir: Path):
        self.database = database
        self.storage = FileStorage(private_files_dir / "pdf-imports")

    def create(self, actor, offering_id, kind, key, filename, stream):
        with self.database.transaction() as connection:
            require_teacher(CourseRepository(Sql(connection)), actor, offering_id)
        size, digest = _source_digest(stream)
        request_hash = _hash({"kind": kind, "sha256": digest})
        name = Path((filename or "").replace("\\", "/")).name
        name = "".join(char for char in name if char.isprintable())[:255] or "source.pdf"
        with self.database.transaction() as connection:
            sql = Sql(connection)
            require_teacher(CourseRepository(sql), actor, offering_id)
            now = AssessmentRepository(sql).db_now()
            existing = sql.one(
                """SELECT * FROM pdf_imports
                   WHERE offering_id=%s AND created_by=%s AND create_key=%s FOR UPDATE""",
                offering_id,
                actor.user_id,
                key,
            )
            if existing:
                if existing["create_hash"] != request_hash:
                    raise conflict("IMPORT_KEY_CONFLICT", "This key was used with different input.")
                return _view(existing, now)

            source = self.storage.save(stream, max_bytes=MAX_BYTES)
            try:
                job_id = sql.insert(
                    """INSERT INTO pdf_imports
                       (offering_id, created_by, kind, expires_at, source_key, source_name,
                        source_size, source_sha256, create_key, create_hash)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    offering_id,
                    actor.user_id,
                    kind,
                    now + LIFETIME,
                    source.key,
                    name,
                    size,
                    digest,
                    key,
                    request_hash,
                )
            except Exception:
                self.storage.delete(source.key)
                raise
            return _view(_job(sql, job_id), now)

    def get(self, actor, offering_id, job_id):
        with self.database.transaction() as connection:
            sql = Sql(connection)
            row = _owned_job(sql, actor, offering_id, job_id)
            return _view(row, AssessmentRepository(sql).db_now())

    def source(self, actor, offering_id, job_id):
        with self.database.transaction() as connection:
            sql = Sql(connection)
            row = _owned_job(sql, actor, offering_id, job_id)
            _active(row, AssessmentRepository(sql).db_now())
            path = self.storage.path_for(row["source_key"])
            try:
                stream = path.open("rb")
            except FileNotFoundError:
                raise not_found("PDF source") from None
            try:
                if hashlib.file_digest(stream, "sha256").hexdigest() != row["source_sha256"]:
                    raise conflict(
                        "SOURCE_HASH_MISMATCH", "The PDF source failed its integrity check."
                    )
                stream.seek(0)
            except BaseException:
                stream.close()
                raise
            return stream, row["source_name"], row["source_size"]

    def retry(self, actor, offering_id, job_id, version):
        with self.database.transaction() as connection:
            sql = Sql(connection)
            row = _owned_job(sql, actor, offering_id, job_id)
            now = AssessmentRepository(sql).db_now()
            _active(row, now)
            _check_version(row, version)
            if row["status"] != "FAILED" or not row["retryable"] or row["attempts"] >= MAX_ATTEMPTS:
                raise conflict("IMPORT_NOT_RETRYABLE", "This import cannot be retried.")
            sql.execute(
                """UPDATE pdf_imports SET status='QUEUED', retryable=FALSE, failure_code=NULL,
                   issues=NULL, version=version+1 WHERE job_id=%s""",
                job_id,
            )
            return _view(_job(sql, job_id), now)

    def group_plan(self, actor, offering_id, job_id, version, bounds):
        with self.database.transaction() as connection:
            sql = Sql(connection)
            row = _owned_job(sql, actor, offering_id, job_id)
            now = AssessmentRepository(sql).db_now()
            _active(row, now)
            _check_version(row, version)
            if row["status"] != "READY" or row["kind"] != "ASSIGNMENT":
                raise conflict("GROUP_PLAN_UNAVAILABLE", "This assignment preview is not ready.")
            plan = _plan(_roster(sql, offering_id), bounds)
            sql.execute(
                """UPDATE pdf_imports SET group_plan=%s, roster_fingerprint=%s, version=version+1
                   WHERE job_id=%s""",
                _json(plan),
                plan["rosterFingerprint"],
                job_id,
            )
            return _view(_job(sql, job_id), now)

    def confirm(self, actor, offering_id, job_id, version, key, body):
        payload_hash = _hash(body.model_dump())
        with self.database.transaction() as connection:
            sql = Sql(connection)
            row = _owned_job(sql, actor, offering_id, job_id)
            if row["status"] == "SAVED":
                if (row["confirm_key"], row["confirm_hash"]) != (key, payload_hash):
                    raise conflict("IMPORT_CONFIRM_CONFLICT", "This import already has a draft.")
                return json.loads(row["receipt"])

            now = AssessmentRepository(sql).db_now()
            _active(row, now)
            _check_version(row, version)
            if row["status"] != "READY":
                raise conflict("IMPORT_NOT_READY", "Review a ready preview before saving.")
            if row["kind"] != body.kind:
                raise ApiError(422, "IMPORT_KIND_MISMATCH", "Review the import type before saving.")

            if isinstance(body, ConfirmAssignment):
                draft_id = self._save_assignment(sql, actor, offering_id, row, body)
            else:
                if sum(question.points for question in body.questions) != body.quiz.totalPoints:
                    raise ApiError(
                        422, "INVALID_POINTS", "Question points must add up to the quiz total."
                    )
                draft_id = QuizService(self.database).insert_quiz(
                    sql,
                    actor,
                    offering_id,
                    body.quiz.model_dump(),
                    imported_questions=[question.model_dump() for question in body.questions],
                )
            receipt = ImportReceipt(jobId=job_id, kind=body.kind, draftId=draft_id, savedAt=now)
            sql.execute(
                """UPDATE pdf_imports SET status='SAVED', confirm_key=%s, confirm_hash=%s,
                   draft_id=%s, receipt=%s, version=version+1 WHERE job_id=%s""",
                key,
                payload_hash,
                draft_id,
                receipt.model_dump_json(),
                job_id,
            )
            return receipt

    def _save_assignment(self, sql, actor, offering_id, row, body):
        data = body.assignment.model_dump()
        if data["mode"] == "GROUP":
            self._validate_groups(sql, offering_id, row, body)
            data["groupFormation"] = "INSTRUCTOR"
        elif body.groups or body.rosterFingerprint is not None or data["minGroupSize"] is not None:
            raise ApiError(422, "INVALID_GROUP_PLAN", "Individual work cannot include groups.")
        assignment_id = SubmissionService(self.database, self.storage).insert_assignment(
            sql, actor, offering_id, data
        )
        repo = GroupRepository(sql)
        for group in body.groups:
            try:
                group_id = repo.insert_group(assignment_id, group.name)
            except Exception as error:
                if violated_constraint(error) == "UQ_assignment_groups_name":
                    raise ApiError(
                        422, "INVALID_GROUP_PLAN", "Group names must be unique."
                    ) from None
                raise
            repo.set_members(group_id, assignment_id, group.memberIds)
        return assignment_id

    @staticmethod
    def _validate_groups(sql, offering_id, row, body):
        ids = [member["id"] for member in _roster(sql, offering_id)]
        if not row["roster_fingerprint"] or body.rosterFingerprint != row["roster_fingerprint"]:
            raise conflict("GROUP_PLAN_REQUIRED", "Review the current group plan before saving.")
        if _hash(ids) != row["roster_fingerprint"]:
            raise conflict("ROSTER_CHANGED", "The class roster changed. Review a new group plan.")
        plan = json.loads(row["group_plan"])
        low, high = body.assignment.minGroupSize, body.assignment.maxGroupSize
        assigned = [member for group in body.groups for member in group.memberIds]
        if (
            not plan["feasible"]
            or (low, high) != (plan["minGroupSize"], plan["maxGroupSize"])
            or sorted(assigned) != ids
            or any(not low <= len(group.memberIds) <= high for group in body.groups)
        ):
            raise ApiError(
                422, "INVALID_GROUP_PLAN", "Each eligible student needs one valid group."
            )

    def claim_next(self):
        with self.database.read_connection() as connection:
            rows = Sql(connection).all(
                """SELECT p.job_id FROM pdf_imports p
                   JOIN users u ON u.user_id=p.created_by
                   JOIN course_offerings o ON o.offering_id=p.offering_id
                   JOIN course_memberships m ON m.offering_id=p.offering_id AND m.user_id=p.created_by
                   WHERE p.expires_at>UTC_TIMESTAMP(6) AND o.state<>'ARCHIVED'
                   AND m.status='ACTIVE' AND m.course_role IN ('PRIMARY_INSTRUCTOR','CO_INSTRUCTOR')
                   AND u.status='ACTIVE' AND u.role='INSTRUCTOR' AND u.must_change_pwd=FALSE
                   AND (p.status='QUEUED' OR (p.status='PROCESSING'
                       AND p.lease_expires_at<=UTC_TIMESTAMP(6)))
                   ORDER BY p.job_id LIMIT 20"""
            )
        for row in rows:
            token = self.claim(row["job_id"])
            if token:
                return row["job_id"], token
        return None

    def leased_source(self, job_id, token):
        """Recheck the current owner and lease immediately before accessing source or using AI."""
        with self.database.transaction() as connection:
            sql = Sql(connection)
            owner = self._active_owner(sql, job_id)
            if owner is None:
                return None
            try:
                row = _owned_job(
                    sql, Actor(owner["created_by"], "INSTRUCTOR"), owner["offering_id"], job_id
                )
            except ApiError:
                return None
            now = AssessmentRepository(sql).db_now()
            if (
                row["status"] != "PROCESSING"
                or row["lease_token"] != token
                or row["lease_expires_at"] <= now
                or row["expires_at"] <= now
            ):
                return None
            return row["kind"], row["source_key"], row["source_sha256"]

    @staticmethod
    def _active_owner(sql, job_id):
        return sql.one(
            """SELECT p.offering_id, p.created_by FROM pdf_imports p
               JOIN users u ON u.user_id=p.created_by
               WHERE p.job_id=%s AND u.role='INSTRUCTOR' AND u.status='ACTIVE'
               AND u.must_change_pwd=FALSE""",
            job_id,
        )

    def claim(self, job_id):
        """Reserve one attempt for a trusted worker. No provider invocation here."""
        with self.database.transaction() as connection:
            sql = Sql(connection)
            owner = self._active_owner(sql, job_id)
            if not owner:
                return None
            actor = Actor(owner["created_by"], "INSTRUCTOR")
            try:
                row = _owned_job(sql, actor, owner["offering_id"], job_id)
            except ApiError:
                return None
            now = AssessmentRepository(sql).db_now()
            lease_lost = row["status"] == "PROCESSING" and row["lease_expires_at"] <= now
            if row["expires_at"] <= now or (row["status"] != "QUEUED" and not lease_lost):
                return None
            if row["attempts"] >= MAX_ATTEMPTS:
                sql.execute(
                    """UPDATE pdf_imports SET status='FAILED', failure_code='ATTEMPTS_EXHAUSTED',
                       retryable=FALSE, lease_token=NULL, lease_expires_at=NULL, version=version+1
                       WHERE job_id=%s""",
                    job_id,
                )
                return None
            token = secrets.token_hex(16)
            sql.execute(
                """UPDATE pdf_imports SET status='PROCESSING', attempts=attempts+1,
                   lease_token=%s, lease_expires_at=%s, version=version+1 WHERE job_id=%s""",
                token,
                min(now + LEASE, row["expires_at"]),
                job_id,
            )
            return token

    def record_extraction(
        self,
        job_id,
        token,
        *,
        preview: ImportPreview | None,
        issues: list[ImportIssue],
        failure_code: str | None = None,
        retryable: bool = False,
    ):
        """Store a validated result only while its worker still owns the lease."""
        if (preview is None) == (failure_code is None):
            raise ValueError("Supply either a preview or a failure code.")
        with self.database.transaction() as connection:
            updated = Sql(connection).execute(
                """UPDATE pdf_imports SET status=%s, preview=%s, issues=%s, failure_code=%s,
                   retryable=%s AND attempts < %s, lease_token=NULL, lease_expires_at=NULL,
                   version=version+1
                   WHERE job_id=%s AND status='PROCESSING' AND lease_token=%s
                   AND lease_expires_at>UTC_TIMESTAMP(6) AND expires_at>UTC_TIMESTAMP(6)""",
                "READY" if preview is not None else "FAILED",
                preview.model_dump_json() if preview is not None else None,
                _json([issue.model_dump() for issue in issues]),
                failure_code,
                retryable and failure_code is not None,
                MAX_ATTEMPTS,
                job_id,
                token,
            )
            return updated == 1

    def cleanup_expired(self):
        """Purge source and preview, retaining compact replay records."""
        with self.database.transaction() as connection:
            sql = Sql(connection)
            rows = sql.all(
                """SELECT job_id, source_key FROM pdf_imports
                   WHERE expires_at<=UTC_TIMESTAMP(6) AND source_key IS NOT NULL
                   ORDER BY expires_at, job_id LIMIT 100 FOR UPDATE SKIP LOCKED"""
            )
            for row in rows:
                self.storage.delete(row["source_key"])
                sql.execute(
                    """UPDATE pdf_imports SET status=IF(status='SAVED','SAVED','EXPIRED'),
                       source_key=NULL, source_name=NULL, source_size=NULL, source_sha256=NULL,
                       preview=NULL, issues=NULL, group_plan=NULL, roster_fingerprint=NULL,
                       failure_code=NULL, retryable=FALSE, lease_token=NULL, lease_expires_at=NULL,
                       version=version+1 WHERE job_id=%s""",
                    row["job_id"],
                )
        self._cleanup_orphaned_sources()
        return len(rows)

    def _cleanup_orphaned_sources(self):
        # A file left by a killed uploader cannot be referenced until its transaction commits.
        # Leave an extra lease window before inspecting it.
        cutoff = datetime.now(UTC).timestamp() - (LIFETIME + LEASE).total_seconds()
        with self.database.read_connection() as connection:
            sql = Sql(connection)
            for path in self.storage.root.glob("*/*"):
                key = path.stem
                if len(key) != 32 or not all(char in "0123456789abcdef" for char in key):
                    continue
                try:
                    old = path.stat().st_mtime < cutoff
                except FileNotFoundError:
                    continue
                if old and not sql.scalar("SELECT 1 FROM pdf_imports WHERE source_key=%s", key):
                    path.unlink(missing_ok=True)
