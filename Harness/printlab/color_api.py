"""Local workbench controls for color design only."""
from time import monotonic
from fastapi import APIRouter, HTTPException, Request
from . import colors, core
from .prepared_api import _session

router = APIRouter(prefix='/api/projects/{pid}/colors')


# Reuse a short-lived display snapshot during color picking. Never used for dispatch.
_chart = None


def _swatches():
    global _chart
    cached = _chart
    if cached is None or cached[0] != core.ROOT or monotonic() >= cached[1]:
        rows = colors.palette()
        cached = _chart = core.ROOT, monotonic() + 20, rows
    return cached[2]


@router.get('')
def read(pid: str):
    return colors.get(pid, swatches=_swatches())


@router.get('/token')
def token(pid: str):
    state = colors.get(pid, with_palette=False)
    return {'token': state['token']}


@router.post('')
def write(pid: str, request: Request, body: dict):
    _session(request, write=True)
    try:
        return colors.edit(pid, body, actor='studio', swatches=_swatches())
    except colors.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except core.WorkflowError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get('/check/{job_id}')
def check_slice(pid: str, job_id: str):
    from . import color_check
    return color_check.check(pid, job_id)
