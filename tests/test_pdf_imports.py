from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from app.api.schemas.pdf_imports import GroupBounds, ImportPreview
from app.infrastructure.db.repositories.quiz_repository import QuizRepository
from app.infrastructure.db.sql import Sql
from app.services.pdf_import_service import PdfImportService, _plan
from tests.helpers import class_with_student, create_user
from tests.test_quizzes import _published, _true_false

PDF = b"%PDF-1.7\nsynthetic test fixture\n%%EOF"


def upload(teacher, base, key="create-1", kind="ASSIGNMENT", content=PDF, name="Demo.pdf"):
    return teacher.client.post(
        base,
        headers={**teacher.headers(), "Idempotency-Key": key},
        files={"file": (name, content, "application/pdf")},
        data={"kind": kind},
    )


def post(teacher, url, version, body=None, key=None):
    headers = teacher.headers(version)
    if key:
        headers["Idempotency-Key"] = key
    return teacher.client.post(url, headers=headers, json=body)


def ready(service, job_id):
    lease = service.claim(job_id)
    assert lease is not None
    assert service.record_extraction(job_id, lease, preview=ImportPreview(fields={}), issues=[])


def setup(api):
    course = class_with_student(api)
    state = api.app.state
    return (
        course,
        PdfImportService(state.database, state.settings.private_files_dir),
        f"/api/v1/offerings/{course.offering_id}/pdf-imports",
    )


def test_create_race_and_private_source(api, database):
    course, service, base = setup(api)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: upload(course.prof, base), range(2)))
    assert [result.status_code for result in results] == [202, 202]
    job_id = results[0].json()["jobId"]
    assert results[1].json()["jobId"] == job_id
    url = f"{base}/{job_id}"
    assert upload(course.prof, base, content=PDF + b"changed").status_code == 409
    assert upload(course.prof, base, kind="QUIZ").status_code == 409
    assert upload(course.prof, base, content=b"fake PDF").status_code == 422
    assert upload(course.student, base).status_code == 403
    assert course.student.get(url).status_code == 403
    assert course.outsider.get(url + "/source").status_code == 404
    assert (
        course.prof.get(
            f"/api/v1/offerings/{course.offering_id + 999}/pdf-imports/{job_id}"
        ).status_code
        == 404
    )
    co = create_user(api, course.admin, "import-co@elio.test", "INSTRUCTOR")
    co_member = course.prof.post(
        f"/api/v1/offerings/{course.offering_id}/teaching-team",
        json={"email": "import-co@elio.test", "reason": "Demo"},
    )
    assert co_member.status_code == 201
    assert co.get(url).status_code == 404
    assert co.get(url + "/source").status_code == 404
    assert post(co, url + "/retry", 1).status_code == 404
    preview = course.prof.get(url)
    assert preview.headers["etag"] == '"1"'
    assert preview.headers["cache-control"] == "private, no-store"
    assert "sourceKey" not in preview.json()["source"]
    source = course.prof.get(url + "/source")
    assert source.content == PDF
    assert source.headers["content-disposition"].startswith("attachment;")
    assert source.headers["cache-control"] == "private, no-store"
    with database.read_connection() as connection:
        sql = Sql(connection)
        assert sql.scalar("SELECT COUNT(*) FROM pdf_imports") == 1
        assert sql.scalar("SELECT COUNT(*) FROM activities") == 0
        key = sql.scalar("SELECT source_key FROM pdf_imports WHERE job_id=%s", job_id)
    assert len(list(service.storage.root.glob("*/*"))) == 1
    service.storage.path_for(key).write_bytes(b"tampered")
    assert course.prof.get(url + "/source").json()["code"] == "SOURCE_HASH_MISMATCH"


def assignment_payload(student_id):
    t = datetime.now(UTC)
    return {
        "kind": "ASSIGNMENT",
        "assignment": {
            "title": "Team hand-in",
            "mode": "GROUP",
            "minGroupSize": 1,
            "maxGroupSize": 2,
            "openAt": t.isoformat(),
            "dueAt": (t + timedelta(days=1)).isoformat(),
            "cutoffAt": (t + timedelta(days=2)).isoformat(),
            "maxScore": "2.00",
        },
        "groups": [{"name": "Team A", "memberIds": [student_id]}],
    }


@pytest.mark.parametrize(("size", "expected"), [(43, [8, 7, 7, 7, 7, 7]), (10, []), (0, [])])
def test_group_plan_balances_eligible_students(size, expected):
    roster = [{"id": n, "displayName": f"Student {n}"} for n in range(1, size + 1)]
    bounds = GroupBounds(minGroupSize=6, maxGroupSize=8)
    result = _plan(roster, bounds)
    assert result == _plan(roster, bounds)
    assert result["feasible"] is bool(expected)
    assert [len(group["memberIds"]) for group in result["groups"]] == expected
    if expected:
        assert [n for group in result["groups"] for n in group["memberIds"]] == list(
            range(1, size + 1)
        )


def test_individual_confirm_does_not_create_groups(api, database):
    course, service, base = setup(api)
    job_id = upload(course.prof, base).json()["jobId"]
    ready(service, job_id)
    url = f"{base}/{job_id}/confirm"
    payload = assignment_payload(course.student.account_id)
    payload["assignment"].update(mode="INDIVIDUAL", minGroupSize=None, maxGroupSize=None)
    payload["groups"] = []
    saved = post(course.prof, url, 3, payload, "individual")
    assert saved.status_code == 201
    assert post(course.prof, url, 1, payload, "individual").json() == saved.json()
    with database.read_connection() as connection:
        sql = Sql(connection)
        assert sql.scalar("SELECT COUNT(*) FROM assignments WHERE min_group_size IS NULL") == 1
        assert sql.scalar("SELECT COUNT(*) FROM assignment_groups") == 0
        assert sql.scalar("SELECT COUNT(*) FROM activities WHERE status='DRAFT'") == 1


def test_group_confirm_saves_once_and_keeps_receipt_after_expiry(api, database):
    course, service, base = setup(api)
    job_id = upload(course.prof, base).json()["jobId"]
    url = f"{base}/{job_id}"
    payload = assignment_payload(course.student.account_id)
    unready = post(course.prof, url + "/confirm", 1, payload, "confirm-1")
    assert unready.status_code == 409
    ready(service, job_id)
    check = post(course.prof, url + "/group-plan", 3, {"minGroupSize": 2, "maxGroupSize": 3})
    assert check.json()["groupPlan"]["feasible"] is False
    reply = post(course.prof, url + "/group-plan", 4, {"minGroupSize": 1, "maxGroupSize": 2})
    assert reply.headers["etag"] == '"5"'
    plan = reply.json()["groupPlan"]
    assert plan["groups"][0]["memberIds"] == [course.student.account_id]
    payload["rosterFingerprint"] = plan["rosterFingerprint"]
    invalid = payload | {"groups": [{"name": "Invalid", "memberIds": [course.outsider.account_id]}]}
    assert post(course.prof, url + "/confirm", 5, invalid, "confirm-1").status_code == 422
    assert post(course.prof, url + "/confirm", 4, payload, "confirm-1").status_code == 412
    with database.transaction() as connection:
        Sql(connection).execute(
            "UPDATE users SET status='LOCKED' WHERE user_id=%s", course.student.account_id
        )
    stale_roster = post(course.prof, url + "/confirm", 5, payload, "confirm-1")
    assert stale_roster.json()["code"] == "ROSTER_CHANGED"
    with database.transaction() as connection:
        sql = Sql(connection)
        assert sql.scalar("SELECT COUNT(*) FROM assignments") == 0
        sql.execute("UPDATE users SET status='ACTIVE' WHERE user_id=%s", course.student.account_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: post(course.prof, url + "/confirm", 5, payload, "confirm-1"), range(2)
            )
        )
    assert [item.status_code for item in results] == [201, 201]
    saved = results[0].json()
    assert saved == results[1].json()
    assert post(course.prof, url + "/confirm", 1, payload, "other-key").status_code == 409
    changed = payload | {"assignment": payload["assignment"] | {"title": "Different"}}
    assert post(course.prof, url + "/confirm", 1, changed, "confirm-1").status_code == 409
    equivalent = payload | {"assignment": payload["assignment"] | {"maxScore": 2}}
    assert post(course.prof, url + "/confirm", 1, equivalent, "confirm-1").json() == saved
    with database.transaction() as connection:
        sql = Sql(connection)
        assert sql.scalar("SELECT COUNT(*) FROM assignments WHERE min_group_size=1") == 1
        assert sql.scalar("SELECT COUNT(*) FROM assignment_groups") == 1
        assert sql.scalar("SELECT COUNT(*) FROM group_members") == 1
        assert (
            sql.scalar("SELECT status FROM activities WHERE activity_id=%s", saved["draftId"])
            == "DRAFT"
        )
        sql.execute("UPDATE pdf_imports SET expires_at=UTC_TIMESTAMP(6) WHERE job_id=%s", job_id)
    assert service.cleanup_expired() == 1
    assert not list(service.storage.root.glob("*/*"))
    assert course.prof.get(url + "/source").status_code == 410
    assert course.prof.get(url).json()["receipt"] == saved
    assert post(course.prof, url + "/confirm", 1, payload, "confirm-1").json() == saved


def test_lease_retry_expiry_and_tombstone(api, database):
    course, service, base = setup(api)
    job_id = upload(course.prof, base).json()["jobId"]
    url = f"{base}/{job_id}"
    assert course.prof.client.post(url + "/retry", headers={"If-Match": '"1"'}).status_code == 403
    old = service.claim(job_id)
    assert service.record_extraction(
        job_id, old, preview=None, issues=[], failure_code="TIMEOUT", retryable=True
    )
    assert post(course.prof, url + "/retry", 3).json()["status"] == "QUEUED"
    assert post(course.prof, url + "/retry", 3).status_code == 412
    current = service.claim(job_id)
    assert current != old
    assert not service.record_extraction(job_id, old, preview=ImportPreview(fields={}), issues=[])
    with database.transaction() as connection:
        Sql(connection).execute(
            "UPDATE pdf_imports SET expires_at=UTC_TIMESTAMP(6) WHERE job_id=%s", job_id
        )
    assert course.prof.get(url).json()["status"] == "EXPIRED"
    assert not service.record_extraction(
        job_id, current, preview=ImportPreview(fields={}), issues=[]
    )
    assert post(course.prof, url + "/retry", 5).status_code == 410
    assert service.cleanup_expired() == 1
    assert upload(course.prof, base).json()["jobId"] == job_id
    assert course.prof.get(url).json()["source"] is None
    assert upload(course.prof, base, content=PDF + b"new").status_code == 409


def test_quiz_confirm_is_atomic_and_preserves_published_snapshot(api, database, monkeypatch):
    course, service, base = setup(api)
    previous = _published(course, _true_false(answer=True))
    previous_url = f"/api/v1/quizzes/{previous['id']}"
    snapshot = course.prof.get(previous_url).json()["questions"]
    job_id = upload(course.prof, base, kind="QUIZ").json()["jobId"]
    url = f"{base}/{job_id}"
    ready(service, job_id)
    t = datetime.now(UTC)
    body = {
        "kind": "QUIZ",
        "quiz": {
            "title": "Two questions",
            "openAt": t.isoformat(),
            "closeAt": (t + timedelta(hours=1)).isoformat(),
            "durationMinutes": 20,
            "totalPoints": 3,
        },
        "questions": [
            {"type": "TRUE_FALSE", "text": "First", "correctAnswer": False, "points": 1},
            {
                "type": "SINGLE_CHOICE",
                "text": "Second",
                "options": ["A", "B"],
                "correctOption": 2,
                "points": 2,
            },
        ],
    }
    assert post(course.student, url + "/confirm", 3, body, "saved").status_code == 403
    assert (
        post(
            course.prof,
            url + "/confirm",
            3,
            body | {"quiz": body["quiz"] | {"totalPoints": 5}},
            "saved",
        ).status_code
        == 422
    )
    for field in ("correctAnswer", "points"):
        invalid = dict(body["questions"][0])
        del invalid[field]
        changed = body | {"questions": [invalid, body["questions"][1]]}
        assert post(course.prof, url + "/confirm", 3, changed, "saved").status_code == 400
    unsupported = body["questions"][0] | {"type": "ESSAY"}
    assert (
        post(
            course.prof, url + "/confirm", 3, body | {"questions": [unsupported]}, "saved"
        ).status_code
        == 400
    )

    insert = QuizRepository.insert_question

    def unavailable(repo, *, bank_id, data):
        if data["text"] == "Second":
            raise RuntimeError("synthetic failure during the second question")
        return insert(repo, bank_id=bank_id, data=data)

    with monkeypatch.context() as patch:
        patch.setattr(QuizRepository, "insert_question", unavailable)
        with pytest.raises(RuntimeError, match="synthetic failure"):
            post(course.prof, url + "/confirm", 3, body, "saved")
    assert course.prof.get(url).json()["status"] == "READY"
    with database.read_connection() as connection:
        sql = Sql(connection)
        assert sql.scalar("SELECT COUNT(*) FROM quiz_questions") == 1

    saved = post(course.prof, url + "/confirm", 3, body, "saved")
    assert saved.status_code == 201, saved.text
    assert post(course.prof, url + "/confirm", 1, body, "saved").json() == saved.json()
    draft_url = f"/api/v1/quizzes/{saved.json()['draftId']}"
    draft = course.prof.get(draft_url).json()
    assert draft["status"] == "DRAFT"
    assert draft["questions"][0]["correctAnswer"] is False
    assert draft["questions"][1]["correctOption"] == 2
    assert [question["text"] for question in draft["questions"]] == ["First", "Second"]
    assert course.student.get(draft_url).status_code == 404
    assert course.prof.get(previous_url).json()["questions"] == snapshot
    with database.transaction() as connection:
        sql = Sql(connection)
        assert sql.scalar("SELECT COUNT(*) FROM quiz_questions") == 3
        assert sql.scalar("SELECT COUNT(*) FROM quiz_snapshot_questions") == 1
        sql.execute(
            "UPDATE course_offerings SET state='ARCHIVED', archived_at=UTC_TIMESTAMP(6) WHERE offering_id=%s",
            course.offering_id,
        )
    assert course.prof.get(url).status_code == 409
    assert course.prof.get(url + "/source").status_code == 409
    assert post(course.prof, url + "/confirm", 3, body, "saved").status_code == 409


def test_additive_migrations_preserve_legacy_group_and_can_rerun(api, database):
    from scripts.migrate import apply_migrations

    course, _, _ = setup(api)
    now = datetime.now(UTC)
    result = course.prof.post(
        f"/api/v1/offerings/{course.offering_id}/assignments",
        json={
            "title": "Legacy group assignment",
            "mode": "GROUP",
            "maxGroupSize": 4,
            "openAt": now.isoformat(),
            "dueAt": (now + timedelta(days=1)).isoformat(),
            "cutoffAt": (now + timedelta(days=2)).isoformat(),
            "maxScore": 10,
            "status": "PUBLISHED",
        },
    )
    assert result.status_code == 201
    assignment_id = result.json()["id"]
    with database.transaction() as connection:
        sql = Sql(connection)
        group_id = sql.insert(
            "INSERT INTO assignment_groups (assignment_id,name) VALUES (%s,'Legacy team')",
            assignment_id,
        )
        sql.execute(
            "INSERT INTO group_members (group_id,assignment_id,student_id) VALUES (%s,%s,%s)",
            group_id,
            assignment_id,
            course.student.account_id,
        )
        # This fixture can only run on a disposable database whose name ends in _test.
        sql.execute("DROP TABLE pdf_imports")
        sql.execute(
            "ALTER TABLE assignments DROP CHECK CK_assignments_min_group_size, DROP COLUMN min_group_size"
        )
        sql.execute(
            """DELETE FROM schema_migrations
               WHERE migration_id IN ('014_pdf_imports','015_assignment_min_group_size')"""
        )
    apply_migrations(database)
    apply_migrations(database)
    with database.read_connection() as connection:
        sql = Sql(connection)
        assert sql.one(
            "SELECT max_group_size,min_group_size FROM assignments WHERE activity_id=%s",
            assignment_id,
        ) == {"max_group_size": 4, "min_group_size": None}
        assert (
            sql.scalar("SELECT student_id FROM group_members WHERE group_id=%s", group_id)
            == course.student.account_id
        )
        assert sql.scalar("SELECT COUNT(*) FROM pdf_imports") == 0
