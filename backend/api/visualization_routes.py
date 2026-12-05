"""Visualization configuration endpoints (illustrative animation only).

The current configuration is kept in memory for this server process. It is a convenience for a
single local user, not shared or persistent storage.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from backend.api.resources import Resources, get_resources
from backend.api.schemas import ErrorResponse
from backend.visualization.simulation_config import SimulationConfig, build_scene

router = APIRouter()
ERRORS = {404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}


def _current(request: Request) -> SimulationConfig:
    if not hasattr(request.app.state, "sim_config"):
        request.app.state.sim_config = SimulationConfig()
    return request.app.state.sim_config


@router.get("/config", response_model=SimulationConfig, summary="Current visualization configuration")
def get_config(request: Request) -> SimulationConfig:
    return _current(request)


@router.put("/config", responses=ERRORS, summary="Replace the visualization configuration (validated)")
def put_config(config: SimulationConfig, request: Request, res: Resources = Depends(get_resources)) -> dict:
    scene = build_scene(config, res.table(), res.particles(), res.reactions())  # 404/422 before anything is stored
    request.app.state.sim_config = config
    return {"message": "Configuration updated", "configuration": config.model_dump(), "scene": scene}


@router.post("/visualization/config", responses=ERRORS, summary="Resolve a configuration into a scene description without storing it")
def scene_for(config: SimulationConfig, res: Resources = Depends(get_resources)) -> dict:
    return build_scene(config, res.table(), res.particles(), res.reactions())
