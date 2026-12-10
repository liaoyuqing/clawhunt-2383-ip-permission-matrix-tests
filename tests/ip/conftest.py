"""Shared fixtures for the /api/ip permission-matrix suite.

Fictional data only (示例空间 A（虚构） / 示例空间 B（虚构）, example.invalid accounts).
Each test gets an isolated in-memory SQLite database and a freshly built FastAPI app.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest

# Configure test env before importing the app modules.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("TEST_MODE", "1")   # 只有测试模式才允许 X-User-Id 身份注入
os.environ.setdefault("TEST_SIGNING_KEY", "unit-test-signing-key-not-a-secret")
os.environ.setdefault("IP_LINK_TTL_SECONDS", "3600")
os.environ.setdefault("IP_PAGE_LIMIT_MAX", "100")
os.environ.setdefault("IP_PAGE_LIMIT_DEFAULT", "20")
os.environ.setdefault("IP_STORAGE_PREFIX", "ip/artifacts")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.engine import URL  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import clock  # noqa: E402
from app.db import Base  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (Artifact, Audio, Confirmation, Organization, Project,  # noqa: E402
                        Site, Transcript, User, new_id)

BASE_TIME = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


class FakeClock:
    """Controllable clock used to simulate the passage of an hour without sleeping."""

    def __init__(self) -> None:
        self._now = BASE_TIME

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: int) -> None:
        self._now = self._now + timedelta(seconds=seconds)

    def set(self, moment: datetime) -> None:
        self._now = moment


@pytest.fixture()
def engine():
    eng = create_engine(
        URL.create("sqlite", database=":memory:"),
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@pytest.fixture()
def seeded(session_factory):
    """Create two fictional organizations, sites, role users and a set of owned resources."""
    db = session_factory()

    org_a = Organization(name="示例空间 A（虚构）")
    org_b = Organization(name="示例空间 B（虚构）")
    org_c = Organization(name="示例空间 C（虚构）")
    db.add_all([org_a, org_b, org_c])
    db.flush()

    site_a1 = Site(org_id=org_a.id, name="站点 A1（虚构）")
    site_a2 = Site(org_id=org_a.id, name="站点 A2（虚构）")
    site_b1 = Site(org_id=org_b.id, name="站点 B1（虚构）")
    site_c1 = Site(org_id=org_c.id, name="站点 C1（虚构）")
    db.add_all([site_a1, site_a2, site_b1, site_c1])
    db.flush()

    users = {}
    spec = [
        ("employee", org_a.id, site_a1.id, "emp.a@example.invalid"),
        ("editor", org_a.id, site_a1.id, "editor.a@example.invalid"),
        ("supervisor", org_a.id, site_a1.id, "sup.a@example.invalid"),
        ("other_supervisor", org_b.id, site_b1.id, "sup.b@example.invalid"),
    ]
    for role, org_id, site_id, email in spec:
        u = User(role=role, org_id=org_id, site_id=site_id, display_name=email)
        db.add(u)
        users[role] = u
    # 第三个虚构组织的主管：角色仍是 supervisor（MANAGE），但 org C 名下没有任何资源，
    # 用于验证「跨 org 列表返回 200 + 空列表（items=[]）」而不是 404。
    third = User(role="supervisor", org_id=org_c.id, site_id=site_c1.id, display_name="sup.c@example.invalid")
    db.add(third)
    users["third_supervisor"] = third
    db.flush()

    # Owned resources in org A / site A1 (the "target" resources for the matrix).
    p1 = Project(org_id=org_a.id, site_id=site_a1.id, name="项目甲（虚构）", created_by=users["supervisor"].id)
    db.add(p1)
    db.flush()
    audio1 = Audio(project_id=p1.id, org_id=org_a.id, site_id=site_a1.id, filename="clip-1.wav")
    transcript1 = Transcript(project_id=p1.id, org_id=org_a.id, site_id=site_a1.id, content="转写稿示意文本")
    artifact1 = Artifact(project_id=p1.id, org_id=org_a.id, site_id=site_a1.id,
                         storage_key="ip/artifacts/" + new_id() + "/v1.bin")
    confirm1 = Confirmation(project_id=p1.id, org_id=org_a.id, site_id=site_a1.id,
                            created_by=users["supervisor"].id)
    db.add_all([audio1, transcript1, artifact1, confirm1])
    db.flush()

    # Foreign resources: another org (org B / site B1) and another site (org A / site A2).
    p_other_org = Project(org_id=org_b.id, site_id=site_b1.id, name="项目乙（虚构）", created_by=users["other_supervisor"].id)
    p_other_site = Project(org_id=org_a.id, site_id=site_a2.id, name="项目丙（虚构）", created_by=users["supervisor"].id)
    db.add_all([p_other_org, p_other_site])
    db.commit()

    ids = {
        "org_a": org_a.id, "org_b": org_b.id, "org_c": org_c.id,
        "site_a1": site_a1.id, "site_a2": site_a2.id, "site_b1": site_b1.id, "site_c1": site_c1.id,
        "project": p1.id, "audio": audio1.id, "transcript": transcript1.id, "artifact": artifact1.id,
        "confirmation": confirm1.id,
        "project_other_org": p_other_org.id, "project_other_site": p_other_site.id,
    }
    user_map = {role: u.id for role, u in users.items()}
    db.close()
    return {"ids": ids, "users": user_map, "db_factory": session_factory}


@pytest.fixture()
def client(session_factory):
    app = create_app(session_factory=session_factory)
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def as_role(seeded):
    """Return a function (role, org='A', site='A1') -> request headers for that fictional user."""
    users = seeded["users"]

    def _headers(role: str, org: str = "A", site: str = "A1"):
        if role == "anonymous":
            return {}
        if role == "other_supervisor":
            return {"X-User-Id": users["other_supervisor"]}
        return {"X-User-Id": users[role]}

    return _headers


@pytest.fixture()
def ip_fixtures(seeded):
    return seeded["ids"]


@pytest.fixture()
def freeze_clock(monkeypatch):
    fc = FakeClock()
    monkeypatch.setattr(clock, "now", fc.now)
    return fc
