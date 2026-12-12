"""Import geometry and derive display assets; never approve or send a print."""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import core


def _geometry_dependencies():
    try:
        import numpy
        import trimesh
    except ImportError as exc:
        raise core.WorkflowError('Model import requires numpy and trimesh in the selected Python environment') from exc
    return numpy, trimesh


def _mesh(path):
    _, trimesh = _geometry_dependencies()
    obj = trimesh.load(str(path), force='scene', allow_remote=False)
    meshes = list(obj.dump()) if isinstance(obj, trimesh.Scene) else [obj]
    meshes = [mesh for mesh in meshes if isinstance(mesh, trimesh.Trimesh) and len(mesh.faces)]
    if not meshes:
        raise core.WorkflowError('Model contains no usable mesh')
    if Path(path).suffix.lower() == '.3mf':
        try:
            for mesh in meshes:
                mesh.convert_units('mm', guess=False)
        except (ValueError, KeyError) as exc:
            raise core.WorkflowError('3MF units are missing or unsupported') from exc
    result = trimesh.util.concatenate(meshes)
    result.units = 'mm'
    return result


def _glb(mesh, target):
    _, trimesh = _geometry_dependencies()
    view = mesh.copy()
    view.apply_scale(0.001)
    view.units = 'm'
    view.apply_transform(trimesh.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
    view.export(str(target))


def _render(out, preview):
    blender = core.config().get('blender_path')
    if not blender or not Path(blender).is_file():
        raise core.WorkflowError('Configure blender_path before generating model previews')
    preview.mkdir(parents=True, exist_ok=True)
    run = subprocess.run([blender, '--background', '--factory-startup', '--python-exit-code', '1',
        '--python', str(Path(__file__).resolve().parents[1] / 'build_model.py'), '--',
        '--worker', 'render', '--output', str(out), '--preview', str(preview)],
        capture_output=True, text=True, timeout=240)
    if run.returncode:
        raise core.WorkflowError('Preview generation failed: ' + (run.stderr or run.stdout)[-1000:])
    for name in ('cover.png', 'front.png', 'right.png', 'top.png'):
        target = preview / name
        if not target.is_file() or not target.stat().st_size:
            raise core.WorkflowError('Renderer did not produce ' + name)


def _paths(project, revision):
    if not re.fullmatch(r'v\d{3,}', str(revision)):
        raise core.WorkflowError('Revision must be vNNN')
    return tuple(core.safe_path(project, f'{category}/{revision}', require_file=False)
                 for category in ('Exports', 'Design', 'Preview'))


def require_preview(project, revision):
    """Read-only gate for new manifests; old frozen versions stay unchanged."""
    out, _, _ = _paths(project, revision)
    manifest_path = core.safe_path(project, f'Exports/{revision}/build.json', require_file=False)
    manifest = core.read_json(manifest_path, {})
    if manifest.get('preview_required') is not True:
        return {'status': 'legacy_not_checked', 'limits': 'Run an explicit preview repair; old manifests are not rewritten'}
    artifacts = manifest.get('artifacts', {})
    for relative in (f'Exports/{revision}/model.glb', f'Preview/{revision}/cover.png'):
        path = core.safe_path(project, relative)
        if (not path.stat().st_size or not isinstance(artifacts, dict)
                or artifacts.get(relative) != core.digest(path)):
            raise core.WorkflowError('Required preview is missing, empty or differs from the verified build: ' + relative)
    return {'status': 'available', 'limits': 'Hash-bound preview availability does not establish physical acceptance'}


def ensure_preview(project, revision):
    """Fill absent display assets from frozen geometry without rewriting the build.

    Call while holding the project write lock. Existing assets are immutable;
    an empty/corrupt existing file requires a new revision or explicit repair.
    This checks availability, not visual correspondence or physical acceptance.
    """
    out, _, preview = _paths(project, revision)
    glb = core.safe_path(project, f'Exports/{revision}/model.glb', require_file=False)
    cover = core.safe_path(project, f'Preview/{revision}/cover.png', require_file=False)
    for asset in (glb, cover):
        if asset.exists() and (not asset.is_file() or not asset.stat().st_size):
            raise core.WorkflowError('Existing display asset is empty or invalid; explicit repair required')
    if glb.is_file() and cover.is_file():
        return {'status': 'available', 'generated': []}
    source = next((out / name for name in ('model.stl', 'model.3mf') if (out / name).is_file()), None)
    if source is None:
        raise core.WorkflowError('Current revision has no source geometry for previews')
    source = core.safe_path(project, source.relative_to(project).as_posix())
    source_hash = core.digest(source)
    generated = []
    with tempfile.TemporaryDirectory(dir=project) as directory:
        staged = Path(directory)
        if glb.exists():
            shutil.copy2(glb, staged / 'model.glb')
        else:
            _glb(_mesh(source), staged / 'model.glb')
        if not cover.exists():
            _render(staged, staged / 'preview')
        if core.digest(source) != source_hash:
            raise core.WorkflowError('Source geometry changed while generating previews')
        pending = [] if glb.exists() else [(staged / 'model.glb', glb)]
        if not cover.exists():
            preview.mkdir(parents=True, exist_ok=True)
            for name in ('cover.png', 'front.png', 'right.png', 'top.png'):
                dest = core.safe_path(project, f'Preview/{revision}/{name}', require_file=False)
                if not dest.exists():
                    pending.append((staged / 'preview' / name, dest))
        for src, dest in pending:
            # The caller's project lock coordinates writers, including deletion.
            if dest.exists():
                raise core.WorkflowError('Display destination appeared during recovery')
            os.replace(src, dest)
            generated.append(dest.relative_to(project).as_posix())
        core.write_json(preview / 'display-recovery.json', {
            'source': source.relative_to(project).as_posix(), 'source_sha256': source_hash,
            'generated_at': core.now(), 'artifacts': {rel: core.digest(project / rel) for rel in generated},
            'limits': 'Derived display only; existing build and print records remain unchanged'})
    return {'status': 'available', 'generated': generated}


def ingest(pid, revision, source, note=''):
    project = core.project_path(pid)
    out, design, preview = _paths(project, revision)
    source = Path(source).expanduser().absolute()
    if source.is_symlink() or any(parent.is_symlink() for parent in source.parents):
        # /tmp is a platform alias on macOS, so use a resolved explicit source.
        raise core.WorkflowError('Resolve the source path explicitly; linked model sources are not imported')
    if not source.is_file() or source.suffix.lower() not in ('.step', '.stp', '.stl', '.3mf'):
        raise core.WorkflowError('Source must be a STEP, STL or 3MF file')
    numpy, _ = _geometry_dependencies()
    with core.project_write_lock(project):
        if any(path.exists() for path in (out, design, preview)):
            raise core.WorkflowError('Revision already exists; import cannot overwrite it')
        with tempfile.TemporaryDirectory(dir=project) as directory:
            temp = Path(directory)
            staged = temp / 'Exports'; staged.mkdir()
            staged_design = temp / 'Design'; staged_design.mkdir()
            frozen = staged_design / ('source' + source.suffix.lower())
            source_hash = core.digest(source)
            shutil.copy2(source, frozen)
            if core.digest(frozen) != source_hash or core.digest(source) != source_hash:
                raise core.WorkflowError('Source changed while being copied')
            if frozen.suffix.lower() in ('.step', '.stp'):
                try:
                    import cadquery as cq
                except ImportError as exc:
                    raise core.WorkflowError('STEP import requires CadQuery in the selected Python environment') from exc
                shape = cq.importers.importStep(str(frozen))
                if not shape.val().isValid():
                    raise core.WorkflowError('Invalid STEP geometry')
                cq.exporters.export(shape, str(staged / 'model.stl'), tolerance=0.025, angularTolerance=0.1)
                mesh = _mesh(staged / 'model.stl')
            else:
                mesh = _mesh(frozen)
                mesh.export(str(staged / 'model.stl'))
            checks = {'finite': bool(numpy.isfinite(mesh.vertices).all()), 'watertight': bool(mesh.is_watertight),
                'consistent_winding': bool(mesh.is_winding_consistent), 'positive_volume': bool(mesh.volume > 0),
                'nonzero_dimensions': bool((mesh.extents > 0).all())}
            if not all(checks.values()):
                raise core.WorkflowError('Imported mesh failed geometry checks: ' + str(checks))
            mesh.export(str(staged / 'model.3mf'))
            _glb(mesh, staged / 'model.glb')
            staged_preview = temp / 'Preview'; _render(staged, staged_preview)
            manifest = {'engine': 'ingest', 'revision': revision, 'built_at': core.now(), 'note': note,
                'units': {'stl': 'mm', 'glb': 'm'}, 'dimensions_mm': [round(float(x), 3) for x in mesh.extents],
                'volume_mm3': round(float(mesh.volume), 3), 'checks': checks, 'verified': True,
                'preview_required': True,
                'source_sha256': {f'Design/{revision}/{frozen.name}': core.digest(frozen)},
                'artifacts': {f'{category}/{revision}/{file.name}': core.digest(file)
                    for category, folder in (('Exports', staged), ('Preview', staged_preview))
                    for file in folder.iterdir() if file.is_file()},
                'verification_limits': ['STL input coordinates are interpreted as millimeters',
                    '3MF output is geometry only: original part colors, modifiers, profiles and sliced toolpaths are not retained',
                    'The original source is preserved; physical fit and printer compatibility are not verified']}
            core.write_json(staged / 'build.json', manifest)
            original = core.read_json(project / 'project.json')
            installed = []
            try:
                for src, dest in ((staged_design, design), (staged, out), (staged_preview, preview)):
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(src, dest); installed.append(dest)
                data = dict(original)
                data.update(current_revision=revision, status='awaiting_review', updated_at=core.now())
                core.write_json(project / 'project.json', data)
            except Exception:
                for dest in reversed(installed):
                    shutil.rmtree(dest)
                raise
            return manifest
