import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app
from app.worker import run_job


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"session_cookie_secure": False}, "secure session cookies"),
        ({"self_registration_enabled": True}, "self-registration"),
        ({"database_url": ""}, "database URL"),
    ],
)
def test_production_settings_fail_fast(overrides, message):
    values = {"database_url": "mysql://test:placeholder@db/elio_test"}
    with pytest.raises(ValidationError, match=message) as error:
        Settings(_env_file=None, environment="production", **(values | overrides))
    assert "placeholder" not in str(error.value)


def test_release_version_is_separate_from_readiness():
    sha = "a" * 40
    with TestClient(
        create_app(Settings(_env_file=None, environment="test", database_url="", release_sha=sha))
    ) as client:
        response = client.get("/health/version")
        assert response.json() == {"sha": sha}
        assert response.headers["cache-control"] == "no-store"
        assert client.get("/health/ready").status_code == 503
        result = client.head("/health/ready")
        assert result.status_code == 503
        assert result.content == b""


def test_head_readiness_matches_get_for_installed_schema(api):
    assert api.get("/health/ready").status_code == 200
    result = api.head("/health/ready")
    assert result.status_code == 200
    assert result.content == b""


def test_worker_heartbeat_only_on_success(capsys):
    assert run_job("quiz-finalizer", lambda: 3) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["event"] == "worker_succeeded"
    assert json.loads(captured.out)["processed"] == 3

    def fails():
        raise RuntimeError("private text")

    assert run_job("quiz-finalizer", fails) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert json.loads(captured.err)["event"] == "worker_failed"
    assert "private text" not in captured.err
