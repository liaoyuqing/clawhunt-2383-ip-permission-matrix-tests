"""FastAPI application exposing the /api/ip/* interfaces under test.

This is a testable stub of the "personal IP content assistant" back end. It faithfully implements the
authorization semantics the ticket asks us to verify (401/403/404 boundaries, data isolation by
org_id/site_id, signed-link expiry, audit logging, pagination clamping) so the permission-matrix suite
has a real target. Interfaces owned by other tickets (S2-IAM, object storage, transcription) are
stubbed; see README "对接点".
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from . import clock, security
from .config import settings
from .db import build_engine, get_session_factory
from .models import (Artifact, Audio, AuditLog, Confirmation, Consent, Export, Organization,
                     Project, Site, Transcript, User, new_id)
from .registry import (ALL_ENDPOINTS, CONTENT_ROLES, MANAGE_ROLES, READ_ROLES)

# Accounts the test-only identity stub may impersonate. Real users never carry this domain.
TEST_ACCOUNT_DOMAIN = "@example.invalid"

# Capability each operation kind needs.
KIND_CAPABILITY = {
    "read_list": "read",
    "read_item": "read",
    "write_top": "content",
    "write_child": "content",
    "write_item": "content",
    "manage_child": "manage",
}

ROLE_CAPS = {
    "employee": {"read"},
    "editor": {"read", "content"},
    "supervisor": {"read", "content", "manage"},
    "other_supervisor": {"read", "content", "manage"},
}


def err(status: int, code: str) -> JSONResponse:
    """Uniform error body. 404 intentionally carries NO permission hint."""
    return JSONResponse(status_code=status, content={"error": code})


def get_session(request: Request):
    factory = request.app.state.session_factory
    db = factory()
    try:
        yield db
    finally:
        db.close()


def auth(request: Request, db: Session = Depends(get_session)) -> User | None:
    """Resolve the caller.

    The X-User-Id header is a TEST-ONLY impersonation hook, gated by three independent conditions
    that must all hold; if any one fails the request is treated as anonymous (401):

    1. TEST_MODE=1 -- the flag the suite sets;
    2. APP_ENV=test -- the deployment environment must be the test environment, so a TEST_MODE flag
       leaked into staging/production does not switch impersonation on;
    3. the resolved account must be a fictional test account whose display_name ends with
       @example.invalid -- even in test mode the header cannot address a real user.
    """
    uid = request.headers.get("X-User-Id")
    if not uid:
        return None
    if not settings.test_mode:
        return None
    if settings.app_env != "test":
        return None
    user = db.get(User, uid)
    if user is None or not (user.display_name or "").endswith(TEST_ACCOUNT_DOMAIN):
        return None
    return user


def _scope_ok(user: User, obj) -> bool:
    return obj is not None and obj.org_id == user.org_id and obj.site_id == user.site_id


def _require(user: User | None, kind: str):
    """Return an error response if the caller cannot perform this kind, else None."""
    if user is None:
        return err(401, "unauthorized")
    if KIND_CAPABILITY[kind] not in ROLE_CAPS.get(user.role, set()):
        return err(403, "forbidden")
    return None


def _audit(db: Session, action: str, user: User, target_id: str, detail: str = "") -> None:
    db.add(AuditLog(action=action, actor_id=user.id, target_id=target_id,
                    org_id=user.org_id, site_id=user.site_id, detail=detail))


def _clamp_limit(raw) -> int:
    try:
        value = int(raw) if raw is not None else settings.page_limit_default
    except (TypeError, ValueError):
        value = settings.page_limit_default
    if value < 1:
        value = 1
    if value > settings.page_limit_max:
        value = settings.page_limit_max
    return value


def create_app(session_factory=None) -> FastAPI:
    app = FastAPI(title="Personal IP Content Assistant (stub)", version="1.0.0")
    if session_factory is None:
        session_factory = get_session_factory()
    app.state.session_factory = session_factory
    engine = build_engine() if session_factory is None else None

    # ---------- 项目 projects ----------
    @app.get("/api/ip/projects")
    def list_projects(request: Request, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "read_list")
        if bad:
            return bad
        limit = _clamp_limit(request.query_params.get("limit"))
        rows = (db.query(Project)
                .filter(Project.org_id == user.org_id, Project.site_id == user.site_id,
                        Project.deleted_at.is_(None)).limit(limit).all())
        return {"items": [{"id": p.id, "name": p.name} for p in rows], "limit": limit}

    @app.post("/api/ip/projects")
    def create_project(request: Request, payload: dict, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "write_top")
        if bad:
            return bad
        p = Project(org_id=user.org_id, site_id=user.site_id, name=str(payload.get("name", "")), created_by=user.id)
        db.add(p)
        db.commit()
        return JSONResponse(status_code=201, content={"id": p.id, "name": p.name})

    @app.patch("/api/ip/projects/{project_id}")
    def update_project(project_id: str, request: Request, payload: dict, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "write_item")
        if bad:
            return bad
        p = db.get(Project, project_id)
        if not _scope_ok(user, p):
            return err(404, "not_found")
        if "name" in payload:
            p.name = str(payload["name"])
        db.commit()
        return {"id": p.id, "name": p.name}

    # ---------- 音频 audio ----------
    @app.get("/api/ip/audio")
    def list_audio(request: Request, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "read_list")
        if bad:
            return bad
        limit = _clamp_limit(request.query_params.get("limit"))
        rows = (db.query(Audio).filter(Audio.org_id == user.org_id, Audio.site_id == user.site_id)
                .limit(limit).all())
        return {"items": [{"id": a.id, "filename": a.filename} for a in rows], "limit": limit}

    @app.post("/api/ip/audio")
    def create_audio(request: Request, payload: dict, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "write_child")
        if bad:
            return bad
        project = db.get(Project, str(payload.get("project_id", "")))
        if not _scope_ok(user, project):
            return err(404, "not_found")
        a = Audio(project_id=project.id, org_id=user.org_id, site_id=user.site_id,
                  filename=str(payload.get("filename", "clip.wav")))
        db.add(a)
        db.commit()
        return JSONResponse(status_code=201, content={"id": a.id})

    # ---------- 授权 consents ----------
    @app.post("/api/ip/consents")
    def create_consent(request: Request, payload: dict, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "write_child")
        if bad:
            return bad
        project = db.get(Project, str(payload.get("project_id", "")))
        if not _scope_ok(user, project):
            return err(404, "not_found")
        c = Consent(project_id=project.id, org_id=user.org_id, site_id=user.site_id,
                    scope=str(payload.get("scope", "")))
        db.add(c)
        db.commit()
        return JSONResponse(status_code=201, content={"id": c.id})

    # ---------- 转写稿 transcripts ----------
    @app.get("/api/ip/transcripts/{transcript_id}")
    def get_transcript(transcript_id: str, request: Request, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "read_item")
        if bad:
            return bad
        t = db.get(Transcript, transcript_id)
        if not _scope_ok(user, t):
            return err(404, "not_found")
        return {"id": t.id, "content": t.content}

    # ---------- 产出物 artifacts ----------
    @app.get("/api/ip/artifacts")
    def list_artifacts(request: Request, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "read_list")
        if bad:
            return bad
        limit = _clamp_limit(request.query_params.get("limit"))
        rows = (db.query(Artifact).filter(Artifact.org_id == user.org_id, Artifact.site_id == user.site_id)
                .limit(limit).all())
        return {"items": [{"id": x.id, "storage_key": x.storage_key, "sensitive": x.sensitive} for x in rows],
                "limit": limit}

    @app.post("/api/ip/artifacts")
    def create_artifact(request: Request, payload: dict, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "write_child")
        if bad:
            return bad
        project = db.get(Project, str(payload.get("project_id", "")))
        if not _scope_ok(user, project):
            return err(404, "not_found")
        storage_key = f"{settings.storage_prefix}/{uuid.uuid4()}/v1.bin"
        art = Artifact(project_id=project.id, org_id=user.org_id, site_id=user.site_id,
                       storage_key=storage_key)
        db.add(art)
        db.commit()
        return JSONResponse(status_code=201, content={"id": art.id, "storage_key": storage_key})

    @app.patch("/api/ip/artifacts/{artifact_id}/sensitive")
    def mark_sensitive(artifact_id: str, request: Request, payload: dict, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "write_item")
        if bad:
            return bad
        art = db.get(Artifact, artifact_id)
        if not _scope_ok(user, art):
            return err(404, "not_found")
        art.sensitive = bool(payload.get("sensitive", True))
        art.sensitive_level = str(payload.get("level", "high"))
        _audit(db, "ip.mark_sensitive", user, art.id, detail=art.sensitive_level)
        db.commit()
        return {"id": art.id, "sensitive": art.sensitive, "level": art.sensitive_level}

    # ---------- 导出 exports ----------
    @app.post("/api/ip/exports")
    def create_export(request: Request, payload: dict, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "manage_child")
        if bad:
            return bad
        project = db.get(Project, str(payload.get("project_id", "")))
        if not _scope_ok(user, project):
            return err(404, "not_found")
        ex = Export(project_id=project.id, org_id=user.org_id, site_id=user.site_id, created_by=user.id)
        db.add(ex)
        _audit(db, "ip.export", user, ex.id, detail=project.id)
        db.commit()
        return JSONResponse(status_code=201, content={"id": ex.id, "status": ex.status})

    # ---------- 确认包 confirmations ----------
    @app.post("/api/ip/confirmations")
    def create_confirmation(request: Request, payload: dict, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "manage_child")
        if bad:
            return bad
        project = db.get(Project, str(payload.get("project_id", "")))
        if not _scope_ok(user, project):
            return err(404, "not_found")
        cf = Confirmation(project_id=project.id, org_id=user.org_id, site_id=user.site_id, created_by=user.id)
        db.add(cf)
        _audit(db, "ip.confirm", user, cf.id, detail=project.id)
        db.commit()
        return JSONResponse(status_code=201, content={"id": cf.id, "status": cf.status})

    # ---------- 签名下载 sign / downloads ----------
    @app.post("/api/ip/artifacts/{artifact_id}/sign")
    def sign_artifact(artifact_id: str, request: Request, user: User | None = Depends(auth), db: Session = Depends(get_session)):
        bad = _require(user, "write_item")
        if bad:
            return bad
        art = db.get(Artifact, artifact_id)
        if not _scope_ok(user, art):
            return err(404, "not_found")
        now = clock.now()
        expires = now + timedelta(seconds=settings.link_ttl_seconds)
        payload = {
            "artifact_id": art.id,
            "org_id": art.org_id,
            "site_id": art.site_id,
            "exp": int(expires.timestamp()),
        }
        token = security.make_token(payload, settings_str_key())
        return {"token": token, "expires_at": expires.isoformat(), "url": "/api/ip/downloads?token=" + token}

    @app.get("/api/ip/downloads")
    def download(request: Request):
        token = request.query_params.get("token", "")
        payload, why = security.verify_token(token, settings_str_key())
        if why:
            return err(401, "bad_signature")
        if clock.now().timestamp() > int(payload.get("exp", 0)):
            return err(403, "link_expired")
        return {"artifact_id": payload.get("artifact_id"), "storage_key": "resolved-from-token"}

    # ---------- 复核回调 review callback ----------
    @app.post("/api/ip/callbacks/review")
    async def review_callback(request: Request, db: Session = Depends(get_session)):
        raw = await request.body()
        sig = request.headers.get("X-Signature", "")
        expected = security.sign_body(raw, settings_str_key())
        import hmac as _hmac
        if not sig or not _hmac.compare_digest(sig, expected):
            return err(401, "bad_signature")
        body = {}
        try:
            import json as _json
            body = _json.loads(raw or b"{}")
        except Exception:
            body = {}
        target = str(body.get("confirmation_id", ""))
        cf = db.get(Confirmation, target) if target else None
        if cf is not None:
            cf.status = "reviewed"
        db.add(AuditLog(action="ip.review_callback", actor_id="callback", target_id=target,
                        org_id=(cf.org_id if cf else ""), site_id=(cf.site_id if cf else ""),
                        detail="signature_ok"))
        db.commit()
        return {"status": "accepted"}

    return app


def settings_str_key() -> str:
    from .config import get_signing_key
    return get_signing_key()


app = create_app()
