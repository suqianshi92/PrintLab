from concurrent.futures import ThreadPoolExecutor
import uuid

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from printlab import core, bambuddy
from printlab.api import app


def test_api_file_boundaries(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    core.new_project("API fixture")
    core.write_json(tmp_path / "Runtime/private/bambuddy.json", {"write_api_key": "hidden-sentinel"})
    (tmp_path / "Library").mkdir()
    (tmp_path / "Library/untrusted.html").write_text("<script>alert('untrusted')</script>")
    (tmp_path / "Library/key.txt").symlink_to(tmp_path / "Runtime/private/bambuddy.json")
    client = TestClient(app)
    assert client.get("/api/health").json()["read_only"] is False
    assert client.get("/api/projects").json()["projects"][0]["id"] == "P001"
    assert client.get("/api/projects/P001").status_code == 200
    for path in ["/api/documents/Runtime/private/bambuddy.json", "/api/documents/Library/key.txt", "/api/files/P001/Preview/%2e%2e/%2e%2e/%2e%2e/Runtime/private/bambuddy.json"]:
        r = client.get(path)
        assert r.status_code == 404
        assert "hidden-sentinel" not in r.text
    r = client.get("/api/documents/Library/untrusted.html")
    assert r.headers["content-type"].startswith("text/plain")
    assert "sandbox" in r.headers["content-security-policy"]
    assert client.post("/api/projects").status_code == 422
    assert len(core.list_projects()) == 1


def test_unconfigured_is_not_live(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    result = TestClient(app).get("/api/device").json()
    assert result["state"] == "unconfigured"
    assert result["printer"] is None
    assert result["updated_at"] is None


@pytest.mark.parametrize("kind", ["functional", "sculpture"])
def test_create_project_requires_session_and_saves_the_brief_once(tmp_path, monkeypatch, kind):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    base = "http://127.0.0.1:8018"
    client = TestClient(app, base_url=base)
    data = {"name": "  Headphone stand 耳机架  ", "summary": "Desk stand", "kind": kind,
            "brief": "Keep 25 mm clear.\n保留原文", "request_id": str(uuid.uuid4())}
    assert "project-create-v1" in client.get("/api/health").json()["features"]
    route = "/api/projects"
    assert client.post(route, json=data).status_code == 403
    token = client.get("/api/prepared/session").json()["csrf_token"]
    headers = {"Origin": base, "X-PrintLab-CSRF": token}
    for invalid in ({"Origin": base}, {**headers, "Origin": "https://example.org"},
                    {**headers, "Sec-Fetch-Site": "cross-site"}):
        assert client.post(route, json=data, headers=invalid).status_code == 403
    for invalid in ({"kind": "unknown"}, {"name": "a\nb"}, {"brief": "x" * 6003},
                    {"request_id": "invalid"}, {"print_authorized": True}):
        assert client.post(route, json={**data, **invalid}, headers=headers).status_code == 422
    assert client.post(route, json={**data, "name": "../"}, headers=headers).status_code == 409
    assert not core.list_projects()
    with ThreadPoolExecutor(max_workers=2) as pool:
        def save(_):
            return client.post(route, json=data, headers=headers)
        results = list(pool.map(save, range(2)))
    for response in results:
        assert response.status_code == 201
        assert response.json() == {"id": "P001"}
    # A restarted page may have a new session but must reuse the same request ID.
    reconnected = TestClient(app, base_url=base)
    token = reconnected.get("/api/prepared/session").json()["csrf_token"]
    replay = reconnected.post(route, json=data, headers={"Origin": base, "X-PrintLab-CSRF": token})
    assert replay.status_code == 201 and replay.json() == {"id": "P001"}
    assert client.post(route, json={**data, "brief": "different"}, headers=headers).status_code == 409
    other_kind = "sculpture" if kind == "functional" else "functional"
    assert client.post(route, json={**data, "kind": other_kind}, headers=headers).status_code == 409
    assert len(core.list_projects()) == 1
    detail = client.get("/api/projects/P001").json()
    assert detail["name"] == "Headphone stand 耳机架"
    assert detail["kind"] == kind
    assert detail["summary"] == data["summary"]
    assert data["brief"] in detail["brief"]
    assert detail["status"] == "designing" and not detail["prints"]
    assert not (tmp_path / "Runtime/private/bambuddy.json").exists()


def test_interrupted_project_creation_leaves_no_partial_record(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    template = tmp_path / "Templates/Project/brief.md"
    template.parent.mkdir(parents=True)
    template.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        core.new_project("Incomplete")
    assert not list((tmp_path / "Project").iterdir())
    template.write_text("# {{project_name}}", encoding="utf-8")
    assert core.new_project("Retry")["id"] == "P001"


def test_damaged_gallery_summary_does_not_lose_id_or_creation_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    for i in range(1, 7):
        core.new_project(f"Previous {i}")
    request = {"name": "Original", "request_id": str(uuid.uuid4())}
    original = core.new_project(**request)
    assert original["id"] == "P007"
    folder = core.project_path("P007")
    core.write_json(folder / "project.json", {**original, "current_revision": "v001"})
    build = folder / "Exports/v001/build.json"
    build.parent.mkdir()
    build.write_text("{", encoding="utf-8")
    assert core.new_project(**request)["id"] == "P007"
    assert core.new_project("Next", request_id=str(uuid.uuid4()))["id"] == "P008"
    assert core.project_path("P007") == folder
    assert build.read_text(encoding="utf-8") == "{"
    core.write_json(build, {})
    assert len(core.list_projects()) == 8


def test_reserve_incomplete_folders_and_stop_on_duplicate_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    projects = tmp_path / "Project"
    (projects / "P999-Incomplete").mkdir(parents=True)
    assert core.new_project("After interruption")["id"] == "P1000"
    (projects / "P999-Other").mkdir()
    with pytest.raises(core.WorkflowError, match="Multiple folders use P999"):
        core.new_project("Ambiguous")
    assert not list(projects.glob("P1001-*"))


def test_custom_project_brief_keeps_front_matter_and_unicode(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    template = tmp_path / "Templates/Project/brief.md"
    template.parent.mkdir(parents=True)
    source = "---\nname: {{project_name}}\n---\n\n    Formatted text\n"
    template.write_text(source, encoding="utf-8")
    core.new_project("花瓶", kind="sculpture", brief="保留底座")
    saved = (core.project_path("P001") / "brief.md").read_text(encoding="utf-8")
    assert saved.startswith(source.replace("{{project_name}}", "花瓶"))
    assert saved.count("保留底座") == 1
