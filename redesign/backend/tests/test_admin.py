"""Admin approval endpoints, with Supabase replaced by a fake."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import admin, main
from app.auth import CurrentUser, current_user


class FakeProfiles:
    def __init__(self, rows):
        self.rows, self.filters, self.changes = rows, {}, None

    def table(self, _name):
        self.filters, self.changes = {}, None
        return self

    def select(self, _fields):
        return self

    def update(self, changes):
        self.changes = changes
        return self

    def eq(self, col, value):
        self.filters[col] = value
        return self

    def execute(self):
        hit = [r for r in self.rows if all(r.get(k) == v for k, v in self.filters.items())]
        if self.changes:
            for r in hit:
                r.update(self.changes)
        return SimpleNamespace(data=hit)


def _worker(id, approved, created):
    return {"id": id, "role": "health_worker", "approved": approved, "is_demo": False, "created_at": created}


@pytest.fixture
def setup(monkeypatch):
    rows = [
        _worker("old_ok", True, "2026-12-01T00:00:00+00:00"),
        _worker("new_wait", False, "2026-12-10T00:00:00+00:00"),
        {"id": "mom", "role": "mother", "approved": False, "is_demo": False, "created_at": "2026-12-05T00:00:00+00:00"},
    ]
    fake = FakeProfiles(rows)
    monkeypatch.setattr(admin, "admin_client", lambda: fake)

    def as_role(role):
        main.app.dependency_overrides[current_user] = lambda: CurrentUser(profile={"id": "a", "role": role}, db=None)
        return TestClient(main.app)

    yield as_role, rows
    main.app.dependency_overrides.clear()


def test_only_admin_can_use_it(setup):
    as_role, _ = setup
    for role in ("mother", "health_worker"):
        c = as_role(role)
        assert c.get("/admin/health-workers").status_code == 403
        assert c.patch("/admin/health-workers/new_wait", json={"approved": True}).status_code == 403


def test_list_shows_waiting_workers_first_and_no_mothers(setup):
    as_role, _ = setup
    ids = [w["id"] for w in as_role("admin").get("/admin/health-workers").json()]
    assert ids == ["new_wait", "old_ok"]


def test_approve_and_block(setup):
    as_role, rows = setup
    c = as_role("admin")
    assert c.patch("/admin/health-workers/new_wait", json={"approved": True}).json() == {"id": "new_wait", "approved": True}
    assert rows[1]["approved"] is True
    c.patch("/admin/health-workers/new_wait", json={"approved": False})
    assert rows[1]["approved"] is False


def test_cannot_touch_mothers(setup):
    as_role, rows = setup
    c = as_role("admin")
    assert c.patch("/admin/health-workers/mom", json={"approved": True}).status_code == 404
    assert rows[2]["approved"] is False
