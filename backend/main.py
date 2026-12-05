"""FastAPI application entry point.

Run from the project root:

    uvicorn backend.main:app --reload

- API under ``/api``; interactive documentation at ``/docs``.
- The static frontend (``frontend/index.html``) is served at ``/`` once it exists (Stage 8).
  Until then, ``/`` returns service information as JSON.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.routing import Match, Mount

from backend import __version__
from backend.api import ml_routes, physics_routes, visualization_routes
from backend.api.errors import install_error_handlers
from backend.api.resources import Resources
from backend.api.routes import APP_DESCRIPTION, APP_NAME, router, service_info
from backend.api.schemas import ServiceInfo
from backend.settings import Settings
from backend.utils.logging_config import configure_logging, get_logger


class RevalidatingStaticFiles(StaticFiles):
    """Static files that browsers must revalidate before reuse (Cache-Control: no-cache).

    Without this, browsers reuse cached ES modules after an update, so a new index.html can run
    against old scripts. Revalidation stays cheap: unchanged files answer 304 via ETag.
    """

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


class FrontendMount(Mount):
    """Serves the frontend at '/', but never answers for /api paths.

    A mount at '/' matches every path. Without this guard it would catch API mistakes: a wrong
    method on a real endpoint would get the static 404 instead of 405, and a path such as
    /api/nuclides/../.. would be normalised to the site root and return index.html.
    """

    def matches(self, scope):
        path = scope.get("path", "")
        if path == "/api" or path.startswith("/api/"):
            return Match.NONE, {}
        return super().matches(scope)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    configure_logging(settings.log_level)
    log = get_logger("app")

    app = FastAPI(
        title=APP_NAME,
        version=__version__,
        description=APP_DESCRIPTION,
        openapi_tags=[
            {"name": "service", "description": "Health and service information"},
            {"name": "catalog", "description": "Elements, nuclides (AME2020), particles and curated reactions"},
            {"name": "physics", "description": "Q-values, conservation, channels, kinematics (deterministic)"},
            {"name": "machine learning", "description": "S-factor predictions inside the validated domain, model card, metrics, graph data"},
            {"name": "data", "description": "Provenance and availability of the processed data"},
            {"name": "visualization", "description": "Illustrative animation settings (no physical meaning)"},
        ],
    )
    app.state.settings = settings
    app.state.resources = Resources(settings)
    install_error_handlers(app)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST", "PUT"],
            allow_headers=["Content-Type"],
        )
        log.info("CORS enabled for %s", ", ".join(settings.cors_origins))

    app.include_router(router, prefix="/api", tags=["service"])
    app.include_router(physics_routes.catalog_router, prefix="/api", tags=["catalog"])
    app.include_router(physics_routes.router, prefix="/api", tags=["physics"])
    app.include_router(ml_routes.ml_router, prefix="/api", tags=["machine learning"])
    app.include_router(ml_routes.data_router, prefix="/api", tags=["data"])
    app.include_router(visualization_routes.router, prefix="/api", tags=["visualization"])

    if settings.frontend_index.is_file():
        # Added last so /api and /docs keep precedence over static files.
        app.router.routes.append(FrontendMount("/", app=RevalidatingStaticFiles(directory=settings.frontend_dir, html=True), name="frontend"))
        log.info("Serving frontend from %s", settings.display_path(settings.frontend_dir))
    else:

        @app.get("/", response_model=ServiceInfo, summary="Service information (no frontend installed)")
        def root() -> ServiceInfo:
            return service_info(settings)

        log.info("No frontend found at %s; '/' returns service information", settings.display_path(settings.frontend_index))

    return app


app = create_app()
