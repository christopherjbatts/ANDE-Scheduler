import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# Importing app.main builds a module-level app; point it at a throwaway DB.
os.environ.setdefault("ENV", "test")
os.environ.setdefault("DATABASE_PATH", str(Path(os.environ.get("TMPDIR", "/tmp")) / "ande_pytest_import.db"))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

HDR = {"X-Requested-With": "ande-scheduler"}


@pytest.fixture()
def settings(tmp_path):
    return Settings(env="test", db_path=tmp_path / "test.db", secret_key="test-secret-key",
                    admin_username="chief", admin_password="admin-password-123",
                    viewer_username="field", viewer_password="viewer-password-123",
                    cookie_secure=False, pbkdf2_iterations=1000)


@pytest.fixture()
def app(settings):
    return create_app(settings)


def make_client(app, username=None, password=None):
    c = TestClient(app)
    c.headers.update(HDR)
    if username:
        r = c.post("/api/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, r.text
    return c


@pytest.fixture()
def admin(app):
    return make_client(app, "chief", "admin-password-123")


@pytest.fixture()
def viewer(app):
    return make_client(app, "field", "viewer-password-123")


@pytest.fixture()
def lead(app, admin):
    r = admin.post("/api/users", json={"username": "lead1", "display_name": "Lead One", "role": "lead", "password": "lead-password-123"})
    assert r.status_code == 201, r.text
    return make_client(app, "lead1", "lead-password-123")


@pytest.fixture()
def anon(app):
    c = TestClient(app)
    c.headers.update(HDR)
    return c
