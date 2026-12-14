"""Studio server with same-origin, explicitly confirmed prepared-print controls."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal
from contextlib import asynccontextmanager, suppress
import asyncio
import logging

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, UUID4
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, bambuddy, core, shop, history
from .prepared_api import router as prepared_router, _session
from . import project_delete, color_api

@asynccontextmanager
async def lifespan(app):
    from . import workbench
    workbench.recover_operations()
    async def observe():
        while True:
            try:
                await asyncio.to_thread(bambuddy.reconcile_active_jobs)
            except Exception:
                logging.getLogger("printlab").exception("Read-only reconciliation failed")
            await asyncio.sleep(30)
    task = asyncio.create_task(observe())
    async def sync_history():
        while True:
            try:
                await asyncio.to_thread(history.view)
            except Exception:
                logging.getLogger('printlab').exception('Read-only history sync failed')
            await asyncio.sleep(60)
    history_task = asyncio.create_task(sync_history())
    try:
        yield
    finally:
        task.cancel()
        history_task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        with suppress(asyncio.CancelledError):
            await history_task


app = FastAPI(title="PrintLab Studio", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)


@app.exception_handler(core.WorkflowError)
async def workflow_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=404)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    # Embedding in the local Bambuddy panel is intentional. Never allow scripts in user documents.
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/prepared") else "no-cache"
    if request.url.path.startswith("/api/prepared"):
        response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__, "read_only": False,
            "features": ["native-observation-v2", "material-slots-v2", "confirmation-card", "traceable-retry", "print-history-v1", "prepared-print-v1", "project-delete-v1", "color-design-v1", "project-create-v1"]}


@app.get('/api/history')
def print_history():
    return history.view()


@app.get('/api/onboarding')
def onboarding_status():
    from . import onboarding
    with ThreadPoolExecutor(max_workers=2) as pool:
        device = pool.submit(bambuddy.device)
        inventory = pool.submit(bambuddy.material_view)
        return onboarding.view(device.result(), inventory.result())


@app.get("/api/projects")
def projects():
    return {"projects": core.list_projects()}


class CreateProject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID4
    name: str = Field(min_length=1, max_length=120, pattern=r"^[^\x00-\x1f]+$")
    kind: Literal["functional", "sculpture"]
    summary: str = Field(max_length=2000)
    brief: str = Field(max_length=2000 + 2 + 4000)  # Purpose, paragraph break and notes


@app.post("/api/projects", status_code=201)
def create_project(body: CreateProject, request: Request):
    _session(request, write=True)
    try:
        project = core.new_project(body.name.strip(), body.kind, body.brief, body.summary,
                                   request_id=str(body.request_id))
    except core.WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (OSError, ValueError):
        logging.getLogger("printlab").exception("Could not save a new project")
        raise HTTPException(409, "Could not save the project. Check workspace permissions and templates.") from None
    return {"id": project["id"]}


@app.get("/api/projects/{pid}")
def project(pid: str):
    return core.detail(pid)


class DeleteProject(BaseModel):
    model_config = ConfigDict(extra='forbid')
    confirm_id: str


@app.delete("/api/projects/{pid}")
def delete_project(pid: str, body: DeleteProject, request: Request):
    _session(request, write=True)
    try:
        return project_delete.delete(pid, body.confirm_id, studio_origin=str(request.base_url).rstrip('/'))
    except project_delete.ProjectMissing as exc:
        raise HTTPException(404, str(exc)) from exc
    except core.WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        logging.getLogger("printlab").exception("Project %s cleanup failed", pid)
        raise HTTPException(409, '清理未完成，请检查文件占用、工作区权限和本地记录后重试') from exc


@app.get("/api/projects/{pid}/confirmation")
def confirmation_card(pid: str, job: str | None = None):
    from . import confirmation
    card = confirmation.card(pid, job)
    if card.get("job_id"):
        directory = core.job_path(pid, card["job_id"])
        card["validation_alerts"] = core.read_json(directory / "validation-alerts.json", [])
    return card


@app.get("/api/library")
def library():
    return core.library()


@app.get("/api/shop")
def shopping(project: str | None = None):
    return shop.view(project)


@app.get("/api/device")
def device():
    return bambuddy.device()


@app.get("/api/overview")
def overview():
    from . import onboarding
    projects = core.list_projects()
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(bambuddy.device), pool.submit(bambuddy.material_view)
        device, inventory = a.result(), b.result()
    counts = {s: sum(p.get("status") == s for p in projects) for s in ("designing", "awaiting_review", "printing", "completed")}
    counts["total"] = len(projects)
    counts["active"] = sum(p.get("status") in {"preparing", "running", "printing", "paused", "dispatching", "submitted"} for p in projects)
    actions = [{"title": p["name"], "detail": "模型待确认" if p["status"] == "awaiting_review" else "打印结束，等待实物检查", "project_id": p["id"]} for p in projects if p.get("status") in {"awaiting_review", "awaiting_physical_review"}]
    if device["state"] != "online" or device.get("stale"):
        actions.append({"title": "设备连接待核验", "detail": device["message"]})
    return {"projects": projects, "counts": counts, "device": device, "inventory": inventory,
            "onboarding": onboarding.view(device, inventory),
            # An internal service URL is not necessarily reachable in a browser.
            "bambuddy_url": core.config().get("bambuddy_public_url", core.config().get("bambuddy_url", "http://127.0.0.1:8017")),
            "updated_at": core.now(), "library_count": len(core.library()["documents"]), "action_items": actions}


def artifact_response(path: Path):
    inline = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".glb": "model/gltf-binary", ".pdf": "application/pdf"}
    if path.suffix.lower() in inline:
        return FileResponse(path, media_type=inline[path.suffix.lower()])
    if path.suffix.lower() in {".md", ".txt", ".json", ".py", ".svg", ".html", ".js"}:
        return FileResponse(path, media_type="text/plain", headers={"Content-Security-Policy": "default-src 'none'; sandbox"})
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


@app.get("/api/files/{pid}/{relative:path}")
def project_file(pid: str, relative: str):
    return artifact_response(core.public_project_file(pid, relative))


@app.get("/api/documents/{relative:path}")
def document(relative: str):
    return artifact_response(core.public_document(relative))


app.include_router(prepared_router)
app.include_router(color_api.router)

# Mount last so a SPA route cannot shadow an API endpoint.
dist = core.SOURCE_ROOT / "Harness/studio/dist"
if dist.is_dir():
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}")
    def frontend(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        target = core.safe_path(dist, path or "index.html", require_file=False)
        if not target.is_file():
            target = dist / "index.html"
        return FileResponse(target)
