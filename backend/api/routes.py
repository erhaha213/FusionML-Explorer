"""Service-level API routes. Scientific endpoints are added in Stage 7."""

from __future__ import annotations

from fastapi import APIRouter, Request

from backend import __version__
from backend.api.schemas import HealthResponse, ServiceInfo
from backend.settings import Settings
from backend.utils.system_status import component_statuses, library_versions, python_version

APP_NAME = "FusionML Explorer"
APP_DESCRIPTION = (
    "Educational fusion-physics explorer: an illustrative visualization, a physics calculator based on "
    "AME2020 masses and CODATA 2022 constants, and an S-factor regression model trained on EXFOR "
    "experimental data. It does not provide guidance for real fusion apparatus."
)

router = APIRouter()


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def service_info(settings: Settings) -> ServiceInfo:
    return ServiceInfo(
        app=APP_NAME,
        version=__version__,
        description=APP_DESCRIPTION,
        docs_url="/docs",
        health_url="/api/health",
        frontend_available=settings.frontend_index.is_file(),
    )


@router.get("", response_model=ServiceInfo, summary="Service information")
def api_root(request: Request) -> ServiceInfo:
    return service_info(_settings(request))


@router.get("/health", response_model=HealthResponse, summary="Liveness and component availability")
def health(request: Request) -> HealthResponse:
    """Report that the service is up and list which data and model artifacts are present.

    ``ready`` is false until every artifact exists. Endpoints that need a missing artifact refuse
    the request rather than returning a fabricated result.
    """
    components = component_statuses(_settings(request))
    missing = [c.name for c in components if not c.available]
    return HealthResponse(
        status="ok",
        ready=not missing,
        app=APP_NAME,
        version=__version__,
        python=python_version(),
        libraries=library_versions(),
        components=components,
        missing=missing,
    )
