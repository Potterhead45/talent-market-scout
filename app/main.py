import re
from collections.abc import Callable
from contextlib import asynccontextmanager
from ipaddress import ip_address
from pathlib import Path
from secrets import token_urlsafe
from uuid import UUID

from fastapi import APIRouter, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from app.api.policy import LOCAL_ORIGINS, WebPolicy, error_response
from app.api.schemas import Capabilities, ErrorResponse, Example, NewRun, ProgressEvent, ResumeRun, RunSnapshot
from app.core.config import Settings, load_settings
from app.schemas.report import MarketBrief
from app.services.demo import EXAMPLES
from app.services.run_manager import RunManager, RunProblem, owner_fingerprint
from app.services.runtime import Runtime, make_runtime

_COOKIE = "talent_scout_session"
_RENDER_COOKIE = "__Host-talent_scout_session"
_TOKEN_SHAPE = re.compile(r"^[A-Za-z0-9_-]{43}$")
_FRONTEND = Path(__file__).resolve().parents[1] / "frontend" / "dist"


def _local(request: Request) -> bool:
    try:
        return request.client is not None and ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def create_app(settings: Settings | None = None, *, runtime_factory: Callable[..., Runtime] = make_runtime,
               render_hostname: str | None = None) -> FastAPI:
    cookie = _RENDER_COOKIE if render_hostname else _COOKIE
    origins = [f"https://{render_hostname}"] if render_hostname else LOCAL_ORIGINS
    hosts = [render_hostname] if render_hostname else ["127.0.0.1", "localhost", *(["testserver"] if settings else [])]

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.runs = RunManager(settings or load_settings(), runtime_factory,
                                            capacity=16 if render_hostname else 32,
                                            absolute_retention=bool(render_hostname))
        try:
            yield
        finally:
            application.state.runs.close()

    application = FastAPI(
        title="Talent Market Scout API", version="1.0.0", lifespan=lifespan,
        description="Local recruiter research, LangGraph clarification, and validated market briefs.",
        openapi_url=None if render_hostname else "/openapi.json",
        redirect_slashes=not render_hostname,
    )
    application.add_middleware(WebPolicy, render_hostname=render_hostname)
    application.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                               allow_methods=["GET", "POST"], allow_headers=["Content-Type"],
                               expose_headers=["Content-Disposition"])
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts, www_redirect=False)

    @application.exception_handler(RunProblem)
    async def run_problem(_request, error: RunProblem):
        return error_response(error.http, error.problem.code, error.problem.message)

    @application.exception_handler(RequestValidationError)
    async def validation_error(_request, _error):
        return error_response(422, "invalid_request", "Check the request fields and try again.")

    @application.exception_handler(HTTPException)
    async def http_error(_request, error: HTTPException):
        return error_response(error.status_code, "not_found" if error.status_code == 404 else "request_failed",
                              "This resource is unavailable." if error.status_code == 404 else "The request was rejected.")

    @application.exception_handler(Exception)
    async def unknown_error(_request, _error):
        return error_response(500, "server_error", "The server could not complete this request.")

    api = APIRouter(prefix="/api", responses={
        403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse},
        413: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 429: {"model": ErrorResponse},
    })

    def manager(request: Request) -> RunManager:
        return request.app.state.runs

    def owner(request: Request, response: Response | None = None) -> str:
        token = request.cookies.get(cookie, "")
        if _TOKEN_SHAPE.fullmatch(token):
            return owner_fingerprint(token)
        if response is None:
            raise RunProblem(404, "run_not_found", "This run is unavailable or has expired.")
        token = token_urlsafe(32)
        response.set_cookie(cookie, token, path="/" if render_hostname else "/api", httponly=True, samesite="strict",
                            secure=bool(render_hostname) or request.url.scheme == "https")
        return owner_fingerprint(token)

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/capabilities")
    def capabilities(request: Request, response: Response) -> Capabilities:
        owner(request, response)
        runs = manager(request)
        markets = runs.live_markets() if not render_hostname and _local(request) else []
        return Capabilities(live_enabled=bool(markets), live_markets=markets,
                            report_import_enabled=not render_hostname,
                            session_ttl_minutes=runs.settings.web_session_ttl_minutes,
                            limits={"target_postings": 100, "max_provider_calls": 12, "max_analysis_calls": 20})

    @api.get("/examples")
    def examples() -> list[Example]:
        return list(EXAMPLES.values())

    @api.get("/examples/{example_id}")
    def example(example_id: str) -> Example:
        if example_id not in EXAMPLES:
            raise RunProblem(404, "example_not_found", "This synthetic example is unavailable.")
        return EXAMPLES[example_id]

    @api.post("/runs", status_code=202)
    def start_run(request: Request, response: Response, body: NewRun) -> RunSnapshot:
        if body.mode == "live" and render_hostname:
            raise RunProblem(403, "live_disabled", "Live research is unavailable on the public demonstration.")
        if body.mode == "live" and not _local(request):
            raise RunProblem(403, "live_local_only", "Live provider execution is restricted to the local machine.")
        return manager(request).start(owner(request, response), body)

    @api.get("/runs/{run_id}")
    def get_run(request: Request, run_id: UUID) -> RunSnapshot:
        return manager(request).get(owner(request), run_id)

    @api.post("/runs/{run_id}/resume", status_code=202)
    def resume_run(request: Request, run_id: UUID, body: ResumeRun) -> RunSnapshot:
        return manager(request).resume(owner(request), run_id, body)

    @api.post("/runs/{run_id}/cancel", status_code=202)
    def cancel_run(request: Request, run_id: UUID) -> RunSnapshot:
        return manager(request).cancel(owner(request), run_id)

    @api.get("/runs/{run_id}/events")
    def read_events(request: Request, run_id: UUID, after: int = Query(default=0, ge=0)) -> list[ProgressEvent]:
        return [event for event in manager(request).get(owner(request), run_id).events if event.sequence > after]

    if not render_hostname:
        @api.post("/reports/import", status_code=201)
        def import_report(request: Request, response: Response, body: MarketBrief) -> RunSnapshot:
            return manager(request).import_report(owner(request, response), body)

    @api.get("/runs/{run_id}/report")
    def get_report(request: Request, run_id: UUID) -> MarketBrief:
        return manager(request).output(owner(request), run_id)[0]

    def download(request: Request, run_id: UUID, extension: str) -> Response:
        report, rendered = manager(request).output(owner(request), run_id)
        return Response(rendered["json_text" if extension == "json" else "markdown"],
                        media_type="application/json" if extension == "json" else "text/markdown",
                        headers={"Content-Disposition": f'attachment; filename="market-brief-{report.report_id}.{extension}"'})

    @api.get("/runs/{run_id}/report.json", response_class=Response,
             responses={200: {"content": {"application/json": {"schema": {"type": "string", "format": "binary"}}}}})
    def download_json(request: Request, run_id: UUID) -> Response:
        return download(request, run_id, "json")

    @api.get("/runs/{run_id}/report.md", response_class=Response,
             responses={200: {"content": {"text/markdown": {"schema": {"type": "string"}}}}})
    def download_markdown(request: Request, run_id: UUID) -> Response:
        return download(request, run_id, "md")

    application.include_router(api)
    if (_FRONTEND / "index.html").is_file():
        application.mount("/", StaticFiles(directory=_FRONTEND, html=True), name="frontend")
    return application


def create_synthetic_app(*, render_hostname: str | None = None) -> FastAPI:
    if render_hostname is None:
        return create_app(Settings(web_live_enabled=False))
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.onrender\.com", render_hostname):
        raise ValueError("A valid Render service hostname is required.")
    if not (_FRONTEND / "index.html").is_file():
        raise RuntimeError("The public demonstration requires built frontend assets.")
    settings = Settings(web_live_enabled=False, web_max_active_runs=1, web_session_ttl_minutes=10)
    return create_app(settings, render_hostname=render_hostname)


app = create_app()
