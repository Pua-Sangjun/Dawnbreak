"""Intel Database: TV 작품·시즌·에피소드 조회 (TVMaze)."""

from fastapi import APIRouter, Query

from ..tools import run_tool
from .common import unwrap

router = APIRouter(prefix="/api/intel", tags=["intel"])


@router.get("/shows")
def search_shows(q: str = Query(min_length=1, max_length=100)):
    return unwrap(run_tool("search_candidates", query=q))


@router.get("/shows/{show_id}")
def show_details(show_id: int):
    return unwrap(run_tool("get_show_details", show_id=show_id))


@router.get("/shows/{show_id}/episodes")
def show_episodes(show_id: int, season: int = Query(ge=1)):
    return unwrap(run_tool("get_show_runtime", show_id=show_id, season=season))
