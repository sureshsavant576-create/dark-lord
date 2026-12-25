import logging
from pathlib import Path
import uuid
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from backend.app.api.accessibility import router as accessibility_router
from backend.app.api.audit import router as audit_router
from backend.app.api.auth import router as auth_router
from backend.app.api.brands import router as brands_router
from backend.app.api.claims import router as claims_router
from backend.app.api.inspections import router as inspections_router
from backend.app.api.knowledge import router as knowledge_router
from backend.app.api.orgs import router as orgs_router
from backend.app.api.reviews import router as reviews_router
from backend.app.api.storage import router as storage_router
from backend.app.api.system import router as system_router
from backend.app.api.workflow import router as workflow_router
from backend.app.api.insights import router as insights_router
from backend.app.core.auth import auth_service
from backend.app.core.config import settings
from backend.app.core.rate_limiter import RateLimitMiddleware
from backend.app.core.security import (
    SecurityPathTraversalError,
    TenantIsolationViolationError,
    safe_join_path,
    sanitize_filename,
)

logger = logging.getLogger(__name__)

class SecurityHeadersMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), "
            "microphone=(), payment=(), usb=()"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self' 'unsafe-inline' data: blob:; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: blob: http: https:; "
            "connect-src 'self' http: https: ws: wss:; "
            "frame-ancestors 'none';"
        )
        return response

app = FastAPI(
    title=settings.APP_NAME,
    description="Intelligent Brand Inspection & Governance Platform",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(system_router, prefix=settings.API_V1_PREFIX)
app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
app.include_router(orgs_router, prefix=settings.API_V1_PREFIX)
app.include_router(brands_router, prefix=settings.API_V1_PREFIX)
app.include_router(inspections_router, prefix=settings.API_V1_PREFIX)
app.include_router(knowledge_router, prefix=settings.API_V1_PREFIX)
app.include_router(reviews_router, prefix=settings.API_V1_PREFIX)
app.include_router(claims_router, prefix=settings.API_V1_PREFIX)
app.include_router(accessibility_router, prefix=settings.API_V1_PREFIX)
app.include_router(workflow_router, prefix=settings.API_V1_PREFIX)
app.include_router(insights_router, prefix=settings.API_V1_PREFIX)
app.include_router(audit_router, prefix=settings.API_V1_PREFIX)
app.include_router(storage_router, prefix=settings.API_V1_PREFIX)

# Global Security & Robust Error Handlers
@app.exception_handler(SecurityPathTraversalError)
@app.exception_handler(TenantIsolationViolationError)
async def handle_security_violation(request: Request, exc: Exception):
    logger.warning("Security access blocked for %s: %s", request.url.path, exc)
    return JSONResponse(
        status_code=403,
        content={"detail": f"Forbidden: {str(exc)}"}
    )

@app.exception_handler(Exception)
async def handle_unhandled_exception(request: Request, exc: Exception):
    req_id = str(uuid.uuid4())[:8]
    logger.error("Internal Server Error on %s [request_id=%s]: %s", request.url.path, req_id, exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An internal server error occurred. System operators have been notified.",
            "request_id": req_id
        }
    )

STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
settings.init_directories()

# Initialize default enterprise knowledge base
if not settings.is_production:
    try:
        from backend.app.services.knowledge_service import knowledge_service
        knowledge_service.seed_enterprise_knowledge_base("default-org", "apex-cloud")
    except Exception:
        pass

def _request_user(request: Request):
    auth_hdr = request.headers.get("Authorization") or ""
    token = auth_hdr[7:].strip() if auth_hdr.startswith("Bearer ") else ""
    if not token:
        token = request.query_params.get("token", "").strip()
    return auth_service.verify_token(token) if token else None


@app.get("/storage/uploads/{file_name:path}")
async def get_uploaded_storage_file(
    file_name: str,
    request: Request
):
    """
    Access-controlled storage resolver.

    Only files that actually live in the bundled public samples directory are
    public. (Previously any tenant file whose *name* contained "preview",
    "creative", "sample", ... was served unauthenticated, and the resolver
    searched every tenant's folder and returned the first match.)
    Tenant files are served only to a user from that same tenant.
    """
    clean_name = sanitize_filename(file_name)

    sample_candidate = STATIC_DIR / "samples" / clean_name
    if sample_candidate.exists() and sample_candidate.is_file():
        return FileResponse(sample_candidate)

    user = _request_user(request)
    if not user:
        logger.warning("Unauthenticated file access blocked: '%s'", clean_name)
        return JSONResponse(
            status_code=401,
            content={"detail": "Authentication required to access uploaded company assets."}
        )

    # The caller's own tenant folder first, then the shared uploads root
    # (legacy layout; still authenticated-only).
    norm = lambda v: str(v or "").replace("-", "_").lower()
    candidates = [
        settings.STORAGE_DIR / "tenants" / user.org_id / "uploads" / clean_name,
        settings.STORAGE_DIR / "tenants" / norm(user.org_id) / "uploads" / clean_name,
        safe_join_path(settings.UPLOADS_DIR, clean_name),
    ]
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return FileResponse(cand)
    return Response(status_code=404, content="File not found")

@app.get("/storage/guidelines/{file_name:path}")
async def get_guideline_storage_file(
    file_name: str,
    request: Request
):
    """
    Access-controlled storage resolver for proprietary brand guidelines.
    """
    clean_name = sanitize_filename(file_name)
    target_path = safe_join_path(settings.GUIDELINES_DIR, clean_name)
    if not target_path.exists() or not target_path.is_file():
        return Response(status_code=404, content="Guideline document not found")

    auth_hdr = request.headers.get("Authorization") or ""
    token = auth_hdr.split("Bearer ", 1)[1].strip() if auth_hdr.startswith("Bearer ") else None
    if not token:
        token = request.query_params.get("token") or request.cookies.get("sanket_session_token")
    user = auth_service.verify_token(token) if token else None
    if not user:
        return JSONResponse(
            status_code=401,
            content={"detail": "Authentication required to access confidential brand guidelines."}
        )
    return FileResponse(target_path)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

PUBLIC_BRAND_DIR = Path("public/brand")
if PUBLIC_BRAND_DIR.exists():
    app.mount("/public/brand", StaticFiles(directory=str(PUBLIC_BRAND_DIR)), name="public_brand")

@app.get("/favicon.ico", include_in_schema=False)
@app.get("/favicon.svg", include_in_schema=False)
async def get_favicon():
    fav_path = STATIC_DIR / "brand" / "favicon.svg"
    if fav_path.exists():
        return FileResponse(fav_path, media_type="image/svg+xml")
    return Response(status_code=404)


@app.get("/")
@app.get("/company")
@app.get("/company-portal")
@app.get("/vibes")
@app.get("/check")
@app.get("/check-vibe")
@app.get("/developer")
@app.get("/inspect")
def serve_index():
    """
    Serves the strictly 3-page application:
      1. /         -> Home Page
      2. /company  -> Company Puts Their Vibes
      3. /check    -> Developer Checks Whether Their Work Matches
    """
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return HTMLResponse(
            content=index_file.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "Expires": "0"}
        )
    return {"message": "Sanket AI API is operational. Visit /docs for OpenAPI specifications."}
