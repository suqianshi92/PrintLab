from pathlib import Path
import io
import zipfile

import pytest
from PIL import Image
from printlab import core, ingest

trimesh = pytest.importorskip('trimesh')


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.new_project('Import fixture')
    def render(out, preview):
        # Mesh export is real; keep CI independent of a graphical renderer.
        model = trimesh.load(out / 'model.glb', force='scene')
        assert len(model.geometry)
        preview.mkdir(parents=True, exist_ok=True)
        for name in ('cover.png', 'front.png', 'right.png', 'top.png'):
            Image.new('RGB', (8, 8), 'gray').save(preview / name)
    monkeypatch.setattr(ingest, '_render', render)
    return core.project_path('P001')


def test_import_freezes_source_units_and_immutable_revision(project, tmp_path):
    source = tmp_path / 'box.stl'
    trimesh.creation.box(extents=[20, 10, 6]).export(source)
    original = source.read_bytes()
    result = ingest.ingest('P001', 'v001', source)
    assert result['dimensions_mm'] == [20, 10, 6] and result['verified']
    assert (project / 'Design/v001/source.stl').read_bytes() == original
    assert source.read_bytes() == original
    scene = trimesh.load(project / 'Exports/v001/model.glb', force='scene')
    assert sorted(scene.extents) == pytest.approx([.006, .010, .020])
    core.validate_build_lineage(project, 'v001', result)
    assert ingest.require_preview(project, 'v001')['status'] == 'available'
    with pytest.raises(core.WorkflowError, match='already exists'):
        ingest.ingest('P001', 'v001', source)
    assert core.read_json(project / 'project.json')['current_revision'] == 'v001'


def test_step_import_preserves_measured_geometry(project, tmp_path):
    cq = pytest.importorskip('cadquery')
    source = tmp_path / 'fixture.step'
    cq.exporters.export(cq.Workplane('XY').box(17, 12, 9), str(source))
    result = ingest.ingest('P001', 'v001', source)
    assert result['dimensions_mm'] == [17, 12, 9]
    assert result['volume_mm3'] == pytest.approx(1836)


def test_3mf_units_converted_to_millimeters(project, tmp_path):
    source = tmp_path / 'inch.3mf'
    mesh = trimesh.creation.box(extents=[1, 2, 3])
    with zipfile.ZipFile(io.BytesIO(mesh.export(file_type='3mf'))) as original, zipfile.ZipFile(source, 'w') as output:
        for name in original.namelist():
            content = original.read(name)
            if name == '3D/3dmodel.model':
                content = content.replace(b'unit="millimeter"', b'unit="inch"')
            output.writestr(name, content)
    result = ingest.ingest('P001', 'v001', source)
    assert result['dimensions_mm'] == pytest.approx([25.4, 50.8, 76.2])


def test_render_failure_leaves_no_half_revision(project, tmp_path, monkeypatch):
    source = tmp_path / 'box.stl'; trimesh.creation.box().export(source)
    def fail(*args):
        raise core.WorkflowError('synthetic renderer failure')
    monkeypatch.setattr(ingest, '_render', fail)
    before = (project / 'project.json').read_bytes()
    with pytest.raises(core.WorkflowError, match='renderer failure'):
        ingest.ingest('P001', 'v001', source)
    assert before == (project / 'project.json').read_bytes()
    assert not any((project / folder / 'v001').exists() for folder in ('Exports', 'Design', 'Preview'))


def test_invalid_geometry_does_not_create_revision(project, tmp_path):
    source = tmp_path / 'open.stl'
    mesh = trimesh.creation.box(); mesh.update_faces(list(range(len(mesh.faces) - 1))); mesh.export(source)
    with pytest.raises(core.WorkflowError, match='geometry checks'):
        ingest.ingest('P001', 'v001', source)
    assert not (project / 'Exports/v001').exists()


def test_preview_recovery_preserves_frozen_source_and_manifest(project):
    out = project / 'Exports/v001'; out.mkdir()
    trimesh.creation.box(extents=[4, 5, 6]).export(out / 'model.stl')
    (out / 'build.json').write_text('{"immutable":true}')
    before = {file.name: core.digest(file) for file in out.iterdir()}
    with core.project_write_lock(project):
        result = ingest.ensure_preview(project, 'v001')
    assert len(result['generated']) == 5
    assert all(core.digest(out / name) == sha for name, sha in before.items())
    recovery = core.read_json(project / 'Preview/v001/display-recovery.json')
    assert recovery['source_sha256'] == before['model.stl']
    with core.project_write_lock(project):
        assert ingest.ensure_preview(project, 'v001')['generated'] == []


def test_preview_does_not_overwrite_empty_asset(project):
    out = project / 'Exports/v001'; out.mkdir()
    (out / 'model.glb').touch()
    with pytest.raises(core.WorkflowError, match='explicit repair'):
        ingest.ensure_preview(project, 'v001')


def test_path_escape_and_existing_preview_rejected(project, tmp_path):
    source = tmp_path / 'box.stl'; trimesh.creation.box().export(source)
    with pytest.raises(core.WorkflowError, match='Revision'):
        ingest.ingest('P001', '../escape', source)
    (project / 'Preview/v001').mkdir()
    with pytest.raises(core.WorkflowError, match='already exists'):
        ingest.ingest('P001', 'v001', source)


def test_recovery_respects_existing_other_views(project):
    out = project / 'Exports/v001'; out.mkdir()
    trimesh.creation.box().export(out / 'model.stl')
    preview = project / 'Preview/v001'; preview.mkdir()
    original = preview / 'front.png'; original.write_bytes(b'preserved historical view')
    with core.project_write_lock(project):
        ingest.ensure_preview(project, 'v001')
    assert original.read_bytes() == b'preserved historical view'


def test_required_preview_fails_closed_without_rewriting(project, tmp_path):
    source = tmp_path / 'box.stl'; trimesh.creation.box().export(source)
    ingest.ingest('P001', 'v001', source)
    (project / 'Preview/v001/cover.png').write_bytes(b'changed')
    with pytest.raises(core.WorkflowError, match='differs'):
        ingest.require_preview(project, 'v001')
    assert (project / 'Preview/v001/cover.png').read_bytes() == b'changed'


def test_legacy_preview_gate_is_read_only(project):
    assert ingest.require_preview(project, 'v001')['status'] == 'legacy_not_checked'
    assert not (project / 'Exports/v001').exists()
