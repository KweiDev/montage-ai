"""Local API. Routes map transport DTOs to application use cases."""
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel

from montage.apps.api.security import SessionManager
from montage.apps.api.design import make_router
from montage.apps.api.generation import make_router as make_generation_router
from montage.apps.api.preparation import make_router as make_preparation_router
from montage.apps.api.backup import BackupSession, make_router as make_backup_router
from montage.packages.application.design import DesignService
from montage.packages.application.media import MediaService
from montage.packages.application.generation import GenerationService
from montage.packages.application.preparation import PreparationService
from montage.packages.domain.media import MAX_UPLOAD_BYTES
from montage.packages.domain.version import APP_VERSION
from montage.packages.persistence.database import Database
from montage.packages.persistence.design import DesignRepository
from montage.packages.persistence.files import FileStore
from montage.packages.persistence.generation import GenerationRepository
from montage.packages.persistence.home import HomeRepository
from montage.packages.persistence.preparation import PreparationRepository
from montage.packages.ai_gateway.credential_vault import WindowsCredentialVault


class BootstrapBody(BaseModel):
    bootstrap_nonce: str


def create_app(data_root: Path, port: int, bootstrap_nonce=None) -> FastAPI:
    data_root = Path(data_root).resolve()
    db = Database(data_root / "montage.sqlite3")
    files = FileStore(data_root)
    media = MediaService(db, files)
    design = DesignService(DesignRepository(db, files), media)
    generation_repo = GenerationRepository(db,files)
    generation_repo.recover_unknown()
    generation = GenerationService(design,media,generation_repo,
                                   vault=WindowsCredentialVault(data_root / "credentials"))
    preparation = PreparationService(design,generation,PreparationRepository(db,files))
    backups = BackupSession(data_root)
    sessions = SessionManager(bootstrap_nonce)
    app = FastAPI(title="Montage Local API", version=APP_VERSION,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.bootstrap_nonce = sessions.bootstrap_nonce
    app.state.data_root = data_root
    app.state.design = design
    app.state.generation = generation
    app.state.preparation = preparation
    app.include_router(make_router(design))
    app.include_router(make_generation_router(generation))
    app.include_router(make_preparation_router(preparation))
    app.include_router(make_backup_router(data_root, backups))
    app.add_event_handler("shutdown", backups.close)
    expected_host = f"127.0.0.1:{port}"
    expected_origin = f"http://{expected_host}"

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {"code":"HTTP_ERROR","message":str(exc.detail)}
        return JSONResponse(detail, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, _exc: RequestValidationError):
        return JSONResponse({"code":"VALIDATION_ERROR","message":"Request fields are invalid."}, status_code=422)

    @app.middleware("http")
    async def local_guard(request: Request, call_next):
        if request.headers.get("host", "").lower() != expected_host:
            return JSONResponse({"code":"INVALID_HOST","message":"Only the local app origin is allowed."}, status_code=403)
        origin = request.headers.get("origin")
        if origin and origin != expected_origin:
            return JSONResponse({"code":"INVALID_ORIGIN","message":"Cross-origin requests are blocked."}, status_code=403)
        if request.url.path.startswith("/api/v1/") and request.url.path != "/api/v1/session":
            auth = request.headers.get("authorization", "")
            if not auth.startswith("Bearer ") or not sessions.valid(auth[7:]):
                return JSONResponse({"code":"AUTH_REQUIRED","message":"Open the app using its launcher."}, status_code=401)
        if request.url.path.startswith("/api/v1/") and request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not request.url.path.startswith("/api/v1/backups/") and (backups.operation or backups.restart_required):
                return JSONResponse({"code":"RESTART_REQUIRED" if backups.restart_required else "BACKUP_IN_PROGRESS",
                    "message":"请等待备份完成；若刚恢复数据，请重启应用。"}, status_code=423)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'self'; connect-src 'self'; img-src 'self' blob:; script-src 'self'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'"
        return response

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.get("/api/v1/system/status")
    def system_status():
        import sqlite3
        with sqlite3.connect(db.path) as conn:
            schema = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        return {"app_version": APP_VERSION, "schema_version": schema,
                "backup_format_version": 2, "data_ready": db.path.is_file()}

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (Path(__file__).resolve().parents[1] / "web" / "stage2.html").read_text(encoding="utf-8")

    @app.get("/stage2.js")
    def stage2_js():
        return Response((Path(__file__).resolve().parents[1] / "web" / "stage2.js").read_text(encoding="utf-8"), media_type="application/javascript")

    @app.get("/stage2_api.js")
    def stage2_api_js():
        return Response((Path(__file__).resolve().parents[1] / "web" / "stage2_api.js").read_text(encoding="utf-8"), media_type="application/javascript")

    @app.get("/stage2_geometry.js")
    def stage2_geometry_js():
        return Response((Path(__file__).resolve().parents[1] / "web" / "stage2_geometry.js").read_text(encoding="utf-8"), media_type="application/javascript")

    @app.get("/stage4_generation.js")
    def stage4_generation_js():
        return Response((Path(__file__).resolve().parents[1] / "web" / "stage4_generation.js").read_text(encoding="utf-8"), media_type="application/javascript")

    @app.get("/stage2.css")
    def stage2_css():
        return Response((Path(__file__).resolve().parents[1] / "web" / "stage2.css").read_text(encoding="utf-8"), media_type="text/css")

    @app.get("/home.css")
    def home_css():
        return Response((Path(__file__).resolve().parents[1] / "web" / "home.css").read_text(encoding="utf-8"), media_type="text/css")

    @app.get("/home.js")
    def home_js():
        return Response((Path(__file__).resolve().parents[1] / "web" / "home.js").read_text(encoding="utf-8"), media_type="application/javascript")

    web_assets = Path(__file__).resolve().parents[1] / "web" / "assets"

    @app.get("/favicon.ico")
    def favicon():
        return FileResponse(Path(__file__).resolve().parents[2] / "packaging" / "montage.ico",
                            media_type="image/x-icon")

    @app.get("/app-icon-192.png")
    def app_icon_192():
        return FileResponse(web_assets / "icon-192.png", media_type="image/png")

    @app.get("/app-icon-512.png")
    def app_icon_512():
        return FileResponse(web_assets / "icon-512.png", media_type="image/png")

    @app.get("/site.webmanifest")
    def web_manifest():
        return Response((web_assets.parent / "site.webmanifest").read_text(encoding="utf-8"),
                        media_type="application/manifest+json")

    @app.get("/stage1.js")
    def js():
        path = Path(__file__).resolve().parents[1] / "web" / "stage1.js"
        return Response(path.read_text(encoding="utf-8"), media_type="application/javascript")

    @app.get("/stage1.css")
    def css():
        path = Path(__file__).resolve().parents[1] / "web" / "stage1.css"
        return Response(path.read_text(encoding="utf-8"), media_type="text/css")

    @app.post("/api/v1/session", status_code=201)
    def start_session(body: BootstrapBody):
        result = sessions.issue(body.bootstrap_nonce)
        if not result:
            raise HTTPException(status_code=401, detail={"code":"AUTH_REQUIRED","message":"Invalid launch token."})
        return {"token": result[0], "expires_at": result[1]}

    @app.get("/api/v1/dashboard")
    def dashboard():
        return db.dashboard()

    @app.get("/api/v1/home")
    def home():
        return HomeRepository(db).summary()

    @app.get("/api/v1/inbox/images")
    def list_images(origin: str = None):
        try:
            return media.list_images(origin)
        except ValueError:
            raise HTTPException(status_code=422, detail={"code":"INVALID_ORIGIN","message":"Invalid image origin."})

    @app.post("/api/v1/uploads", status_code=201)
    async def upload_image(file: UploadFile = File(...)):
        payload = await file.read(MAX_UPLOAD_BYTES + 1)
        await file.close()
        try:
            return media.upload(payload)
        except ValueError as exc:
            code = str(exc)
            status = 413 if code == "upload_size_out_of_range" and len(payload) > MAX_UPLOAD_BYTES else 422
            raise HTTPException(status_code=status, detail={"code":code,"message":"The selected file is not an accepted image."})

    def asset_response(image_id: str, role: str):
        try:
            UUID(image_id)
        except (ValueError, TypeError):
            raise HTTPException(status_code=404, detail={"code":"IMAGE_NOT_FOUND","message":"Image not found."})
        asset = media.get_asset(image_id, role)
        if asset is None:
            raise HTTPException(status_code=404, detail={"code":"IMAGE_NOT_FOUND","message":"Image not found."})
        path, mime, digest = asset
        if role == "original":
            extension = {"image/jpeg":"jpg","image/png":"png","image/webp":"webp"}.get(mime, "bin")
            return FileResponse(path, media_type="application/octet-stream", filename=f"montage-{image_id}.{extension}",
                                headers={"ETag": digest})
        return FileResponse(path, media_type="image/png", headers={"ETag": digest})

    @app.get("/api/v1/images/{image_id}/asset")
    def view_image(image_id: str):
        return asset_response(image_id, "display")

    @app.get("/api/v1/images/{image_id}/download")
    def download_image(image_id: str):
        return asset_response(image_id, "original")

    return app
