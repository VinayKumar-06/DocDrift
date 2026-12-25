"""Serve the REST API and production React bundle on one origin."""

import asyncio
import base64
from contextlib import asynccontextmanager
from hashlib import sha256
import hmac
import os
from pathlib import Path
import secrets
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from docdrift.core import CheckError, Config, Pull, check, test_connection
from docdrift.core.providers import PRESETS
from docdrift.core.vault import Binding, Sealed, Vault
from .store import Store, ident, now


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Submit(Body):
    url: str
    connection_id: str = "rules"


class Credential(Body):
    provider: str
    model: str
    key: SecretStr


class Save(Credential):
    receipt: str


class Revision(Body):
    revision: int = Field(ge=0)


class Review(Revision):
    status: Literal["open", "fixed", "ignored", "wrong"]


def digest(text):
    return sha256(text.encode()).hexdigest()


def load_master(path, env, secure):
    if value := env.get("DOCDRIFT_MASTER_KEY"):
        key = base64.b64decode(value, validate=True)
    elif secure:
        raise RuntimeError("Set DOCDRIFT_MASTER_KEY for a public deployment.")
    else:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not path.exists():
            with open(
                path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)
            ) as out:
                out.write(secrets.token_bytes(32))
        key = path.read_bytes()
    if len(key) != 32:
        raise RuntimeError("Expected a 32-byte master key.")
    return key


def create_app(env=None, workers=2):
    env = dict(os.environ if env is None else env)
    home = Path(env.get("DOCDRIFT_DATA", ".data"))
    origin = env.get("DOCDRIFT_ORIGIN", "http://127.0.0.1:8765").rstrip("/")
    secure = origin.startswith("https://")
    if not secure and not origin.startswith(("http://127.0.0.1:", "http://localhost:")):
        raise RuntimeError("Use HTTPS for public deployments.")
    master = load_master(home / "master.key", env, secure)
    vault = Vault({1: master}, 1)
    store = Store(home / "docdrift.sqlite")
    receipts = {}
    presets = dict(PRESETS)
    if env.get("LLM_BASE_URL") and env.get("LLM_PROVIDER") == "custom":
        presets["custom"] = (
            env.get("LLM_PROTOCOL", "chat"),
            env["LLM_BASE_URL"].rstrip("/"),
        )
    default = Config.from_env(env) if env.get("LLM_API_KEY") else None

    def keyed(value):
        return hmac.digest(master, value.encode(), "sha256").hex()

    def configuration(provider, model, key):
        if provider not in presets:
            raise CheckError("provider", "Unknown provider.")
        return Config(provider, model, key, *presets[provider])

    def resolve(sid, connection):
        if connection == "rules":
            return None
        if connection == "server":
            if not default:
                raise CheckError("connection", "Server model is unavailable.")
            return default
        r = store.one(
            "SELECT * FROM provider_connections WHERE session_id=? AND id=?",
            sid,
            connection,
        )
        bind = Binding(sid, connection, r["provider"], r["endpoint_id"], r["model"])
        key = vault.open(bind, Sealed(r["key_version"], r["nonce"], r["ciphertext"]))
        cfg = configuration(bind.provider, bind.model, key)
        if cfg.endpoint_id != bind.endpoint_id:
            raise CheckError("connection", "Destination changed. Reconnect this model.")
        return cfg

    async def worker():
        while True:
            job = store.claim()
            if not job:
                await asyncio.sleep(0.35)
                continue
            cid = job["id"]

            def current():
                selection = job["connection_id"] or (
                    "rules" if job["provider"] == "rules" else "server"
                )
                cfg = resolve(job["session_id"], selection)
                if cfg and (
                    cfg.endpoint_id != job["endpoint_id"] or cfg.model != job["model"]
                ):
                    raise CheckError(
                        "connection", "Model settings changed. Submit a new check."
                    )
                return cfg

            def progress(stage):
                if stage == "analyzing":
                    current()
                store.write("UPDATE checks SET stage=? WHERE id=?", stage, cid)

            try:
                report = await check(
                    f"https://github.com/{job['repository']}/pull/{job['pr_number']}",
                    current(),
                    github_token=env.get("GITHUB_TOKEN"),
                    progress=progress,
                )
                store.finish(cid, report)
            except Exception as error:
                if isinstance(error, HTTPException):
                    error = CheckError(
                        "connection_removed", "The connection was removed."
                    )
                elif not isinstance(error, CheckError):
                    import logging

                    logging.error("Check %s failed (%s)", cid, type(error).__name__)
                    error = CheckError(
                        "internal", "The check could not finish. Please retry."
                    )
                retry = now() + 1000 * error.retry_after if error.retry_after else None
                store.write(
                    """UPDATE checks SET stage='failed',error_code=?,error_message=?,
                    retry_at=?,finished_at=? WHERE id=?""",
                    error.code,
                    str(error),
                    retry,
                    now(),
                    cid,
                )

    async def cleanup():
        while True:
            store.write("DELETE FROM sessions WHERE expires_at<=?", now())
            store.write(
                "DELETE FROM rate_windows WHERE window_start<?", now() // 1000 - 86400
            )
            for token, (end, _) in list(receipts.items()):
                if end < now():
                    receipts.pop(token, None)
            await asyncio.sleep(60)

    @asynccontextmanager
    async def lifespan(app):
        tasks = [asyncio.create_task(worker()) for _ in range(workers)] + [
            asyncio.create_task(cleanup())
        ]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(title="DocDrift", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.store = store

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        return JSONResponse({"detail": "Invalid request fields."}, 422)

    @app.exception_handler(CheckError)
    async def core_error(request, error):
        status = 429 if "rate_limit" in error.code else 400
        return JSONResponse(
            {"detail": str(error), "code": error.code},
            status,
            headers={"Retry-After": str(error.retry_after or 60)}
            if status == 429
            else {},
        )

    @app.middleware("http")
    async def protect(req: Request, call_next):
        if req.headers.get("host") != origin.split("://")[1]:
            return JSONResponse({"detail": "Unexpected request host."}, 400)
        if req.method not in ("GET", "HEAD"):
            if (
                req.headers.get("origin") != origin
                or req.headers.get("x-docdrift") != "1"
            ):
                return JSONResponse(
                    {"detail": "Use the same-origin DocDrift client."}, 403
                )
            size = req.headers.get(
                "content-length", "0" if req.method == "DELETE" else ""
            )
            if (
                not size.isdigit()
                or len(size) > 5
                or int(size) > 4096
                or "transfer-encoding" in req.headers
            ):
                return JSONResponse({"detail": "Request exceeds 4 KiB."}, 413)
        cookie = None
        if req.url.path.startswith("/api/"):
            sid = digest(req.cookies.get("ddsession", ""))
            if not store.rows(
                "SELECT id FROM sessions WHERE id=? AND expires_at>?", sid, now()
            ):
                cookie = secrets.token_urlsafe(32)
                sid = digest(cookie)
                store.write("INSERT INTO sessions VALUES(?,?)", sid, now() + 2592000000)
            req.state.sid = sid
            req.state.buckets = (sid, keyed("ip:" + req.client.host))
        response = await call_next(req)
        if cookie:
            response.set_cookie(
                "ddsession",
                cookie,
                httponly=True,
                secure=secure,
                samesite="strict",
                max_age=2592000,
            )
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
                "Cache-Control": "no-store",
            }
        )
        return response

    @app.get("/health")
    async def health():
        return {"status": "ok", "database": store.one("SELECT 1 AS ready")["ready"]}

    @app.get("/api/providers")
    async def providers():
        return {
            "presets": [{"id": k, "endpoint": v[1]} for k, v in presets.items()],
            "server": {"provider": default.provider, "model": default.model}
            if default
            else None,
        }

    @app.get("/api/connections")
    async def connections(req: Request):
        return store.rows(
            "SELECT id,provider,model,tested_at FROM provider_connections WHERE session_id=?",
            req.state.sid,
        )

    def fingerprint(sid, cfg):
        return keyed(
            "receipt:" + repr((sid, cfg.provider, cfg.endpoint_id, cfg.model, cfg.key))
        )

    @app.post("/api/connections/test")
    async def probe(req: Request, body: Credential):
        store.limit("probe", req.state.buckets, 5, 600)
        cfg = configuration(body.provider, body.model, body.key.get_secret_value())
        usage = await test_connection(cfg)
        ticket = ident()
        receipts[ticket] = (now() + 120000, fingerprint(req.state.sid, cfg))
        return {"receipt": ticket, "usage": usage}

    @app.post("/api/connections", status_code=201)
    async def save(req: Request, body: Save):
        sid = req.state.sid
        cfg = configuration(body.provider, body.model, body.key.get_secret_value())
        deadline, proof = receipts.pop(body.receipt, (0, ""))
        if deadline < now() or not hmac.compare_digest(proof, fingerprint(sid, cfg)):
            raise HTTPException(409, "Test this connection again before saving.")
        cid = ident()
        sealed = vault.seal(
            Binding(sid, cid, cfg.provider, cfg.endpoint_id, cfg.model), cfg.key
        )
        with store.db(True) as db:
            db.execute(
                """DELETE FROM provider_connections WHERE session_id=? AND provider=?
                          AND endpoint_id=? AND model=?""",
                (sid, cfg.provider, cfg.endpoint_id, cfg.model),
            )
            db.execute(
                "INSERT INTO provider_connections VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    cid,
                    sid,
                    cfg.provider,
                    cfg.endpoint_id,
                    cfg.model,
                    sealed.key_version,
                    sealed.nonce,
                    sealed.ciphertext,
                    now(),
                    deadline - 120000,
                ),
            )
        return {"id": cid}

    @app.delete("/api/connections/{cid}")
    async def remove(req: Request, cid: str):
        if not store.write(
            "DELETE FROM provider_connections WHERE id=? AND session_id=?",
            cid,
            req.state.sid,
        ):
            raise HTTPException(404, "Connection unavailable.")
        return {"removed": True}

    @app.post("/api/checks", status_code=202)
    async def submit(req: Request, body: Submit):
        pull = Pull.parse(body.url)
        cfg = resolve(req.state.sid, body.connection_id)
        store.limit("checks", req.state.buckets, 5, 600)
        if body.connection_id == "server":
            store.limit(
                "daily", ("server",), int(env.get("DOCDRIFT_DAILY_CALLS", 50)), 86400
            )
        cid = store.enqueue(
            req.state.sid,
            pull,
            None if body.connection_id in ("rules", "server") else body.connection_id,
            cfg,
        )
        return {"id": cid, "stage": "queued"}

    @app.get("/api/checks")
    async def history(req: Request, q: str = "", cursor: str = ""):
        rows = store.rows(
            """SELECT id,repository,pr_number,stage,created_at,sync_score,
                  finding_count,reviewed_count,provider,model FROM check_summary
                  WHERE session_id=? AND instr(lower(repository||'#'||pr_number),lower(?))>0
                  AND (?='' OR (created_at,id)<(SELECT created_at,id FROM checks WHERE id=? AND session_id=?))
                  ORDER BY created_at DESC,id DESC LIMIT 21""",
            req.state.sid,
            q[:160],
            cursor,
            cursor,
            req.state.sid,
        )
        return {"items": rows[:20], "next": rows[19]["id"] if len(rows) > 20 else None}

    @app.get("/api/repositories/{owner}/{repo}/trend")
    async def trend(req: Request, owner: str, repo: str):
        return store.rows(
            """SELECT id,created_at,sync_score,stage,model,provider,pr_number
            FROM check_summary WHERE session_id=? AND repository=? COLLATE NOCASE
            AND finished_at IS NOT NULL ORDER BY created_at DESC,id DESC LIMIT 60""",
            req.state.sid,
            owner + "/" + repo,
        )[::-1]

    @app.get("/api/checks/{cid}")
    async def get_check(req: Request, cid: str):
        return store.report(req.state.sid, cid)

    @app.patch("/api/findings/{fid}")
    async def review(req: Request, fid: str, body: Review):
        return store.review(req.state.sid, fid, body.revision, body.status)

    @app.post("/api/findings/{fid}/undo")
    async def undo(req: Request, fid: str, body: Revision):
        return store.review(req.state.sid, fid, body.revision)

    @app.get("/setup/{name}")
    async def setup(name: str):
        if name not in ("DocDrift-Action.zip", "docdrift.yml", "docdrift-publish.yml"):
            raise HTTPException(404)
        target = Path("dist/setup") / name
        if not target.is_file():
            raise HTTPException(503, "Build the Action bundle first.")
        return FileResponse(target, filename=name)

    if Path("web/dist/index.html").exists():
        app.mount("/", StaticFiles(directory="web/dist", html=True), name="web")
    return app
