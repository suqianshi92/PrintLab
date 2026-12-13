#!/usr/bin/env python3
"""Explicit offline A2L acceptance: official profiles, real slice, archive readback.

Creates evidence only in a new --output-dir. Does not approve, upload or print.
Run inside the workbench container after the slicing bridge is ready.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

SOURCE = Path(__file__).resolve().parents[2]
NS = '{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}'
PRODUCTION = '{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}'


def dimensions(points):
    if not points or any(not math.isfinite(value) for point in points for value in point):
        raise ValueError('Geometry has no finite vertices')
    return [max(point[i] for point in points) - min(point[i] for point in points) for i in range(3)]


def write_cantilever(path):
    """Closed, consistently wound 24 x 12 x 14 mm L-section with an overhang."""
    polygon = [(0, 0), (6, 0), (6, 10), (24, 10), (24, 14), (0, 14)]
    vertices = [(x, y, z) for y in (0, 12) for x, z in polygon]
    triangles = [(0, 1, 2), (0, 2, 5), (2, 3, 4), (2, 4, 5)]
    triangles += [(c + 6, b + 6, a + 6) for a, b, c in triangles[:]]
    for i in range(6):
        j = (i + 1) % 6
        triangles += [(i, i + 6, j + 6), (i, j + 6, j)]
    with path.open('w') as stream:
        stream.write('solid printlab_offline_acceptance\n')
        for ids in triangles:
            stream.write('facet normal 0 0 0\n outer loop\n')
            for index in ids:
                stream.write('  vertex %g %g %g\n' % vertices[index])
            stream.write(' endloop\nendfacet\n')
        stream.write('endsolid printlab_offline_acceptance\n')
    return dimensions(vertices)


def stl_dimensions(path):
    raw = path.read_bytes()
    count = struct.unpack_from('<I', raw, 80)[0] if len(raw) >= 84 else -1
    if 84 + count * 50 == len(raw):
        points = [struct.unpack_from('<fff', raw, 84 + triangle * 50 + 12 + vertex * 12)
                  for triangle in range(count) for vertex in range(3)]
    else:
        points = [tuple(map(float, match)) for match in re.findall(
            r'\bvertex\s+([\d.eE+-]+)\s+([\d.eE+-]+)\s+([\d.eE+-]+)', raw.decode())]
    return dimensions(points)


def archive_dimensions(archive):
    """Apply 3MF component and build transforms before measuring mesh bounds."""
    models = {}

    def model(path):
        if path not in models:
            root = ET.fromstring(archive.read(path))
            if root.get('unit', 'millimeter') != 'millimeter':
                raise ValueError('Acceptance expects millimeter 3MF geometry')
            models[path] = (root, {obj.attrib['id']: obj for obj in root.findall(NS + 'resources/' + NS + 'object')})
        return models[path]

    def transformed(points, text):
        if not text:
            return points
        m = [float(value) for value in text.split()]
        if len(m) != 12 or any(not math.isfinite(value) for value in m):
            raise ValueError('Invalid 3MF transform')
        return [tuple(x * m[i] + y * m[i + 3] + z * m[i + 6] + m[i + 9] for i in range(3))
                for x, y, z in points]

    def component_file(parent, element):
        path = element.get(PRODUCTION + 'path')
        if not path:
            return parent
        path = path.lstrip('/') if path.startswith('/') else posixpath.normpath(posixpath.join(posixpath.dirname(parent), path))
        if '..' in PurePosixPath(path).parts or '\\' in path:
            raise ValueError('Unsafe component path')
        return path

    def points(path, oid, stack=()):
        identity = (path, oid)
        if identity in stack or len(stack) > 20:
            raise ValueError('Cyclic or excessively deep 3MF assembly')
        _, objects = model(path)
        obj = objects[oid]
        mesh = obj.find(NS + 'mesh')
        if mesh is not None:
            return [tuple(float(vertex.attrib[axis]) for axis in ('x', 'y', 'z'))
                    for vertex in mesh.findall(NS + 'vertices/' + NS + 'vertex')]
        result = []
        for component in obj.findall(NS + 'components/' + NS + 'component'):
            result += transformed(points(component_file(path, component), component.attrib['objectid'],
                                         (*stack, identity)), component.get('transform'))
        return result

    path = '3D/3dmodel.model'
    root, _ = model(path)
    result = []
    for item in root.findall(NS + 'build/' + NS + 'item'):
        result += transformed(points(component_file(path, item), item.attrib['objectid']), item.get('transform'))
    return dimensions(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True,
                        help='New directory beneath workspace Project or shared cache/tmp')
    parser.add_argument('--model', type=Path, help='Optional existing STL; copied into the evidence directory')
    parser.add_argument('--filament-profile', default='Bambu PLA Basic @BBL A2L 0.4 nozzle')
    parser.add_argument('--bed-type', help='Studio plate type, defaults to the configured A2L plate')
    parser.add_argument('--inspect', action='store_true', help='Require startup and independent A2L inspection')
    parser.add_argument('--prepare-only', action='store_true', help='Resolve profiles and geometry without invoking the slicer')
    args = parser.parse_args()
    sys.path.insert(0, str(SOURCE / 'Harness'))
    from printlab import core, machine_profiles, platforms, slicer_guard

    out = args.output_dir.expanduser().absolute()
    allowed = (core.ROOT / 'Project', Path(os.environ.get('TMPDIR', '/data/printlab/cache/tmp')))
    if not any(out.is_relative_to(root) for root in allowed) or any(p.is_symlink() for p in (out, *out.parents)):
        parser.error('--output-dir must be within shared Project or TMPDIR, without symlinks')
    out.mkdir(parents=True, exist_ok=False)
    model = out / 'acceptance.stl'
    if args.model:
        if args.model.suffix.lower() != '.stl':
            parser.error('--model must be an STL')
        shutil.copy2(args.model, model)
        original_dimensions = stl_dimensions(model)
    else:
        original_dimensions = write_cantilever(model)
    spec = importlib.util.spec_from_file_location('acceptance_profiles', SOURCE / 'Harness/resolve_bambu_profiles.py')
    resolver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(resolver)
    profiles = platforms.profile_directory(core.config()) / 'BBL'
    names = {'machine': 'Bambu Lab A2L 0.4 nozzle', 'process': '0.20mm Standard @BBL A2L',
             'filament': args.filament_profile}
    sources = {}
    candidates = {}
    for kind, name in names.items():
        candidate = out / (kind + '.json')
        sources[kind] = resolver.write_candidate(profiles / kind / (name + '.json'), candidate)
        candidates[kind] = candidate
    # Use the actual workbench's machine API as an independent profile lookup.
    machine = machine_profiles.read(names['machine'])
    if machine_profiles.model_id(machine['settings']['printer_model']) != 'A2L':
        raise ValueError('Resolved machine is not A2L')
    process = core.read_json(candidates['process'])
    bed = machine_profiles.bed_type(args.bed_type or machine_profiles.installed_a2l_bed() or 'Textured PEI Plate')
    if bed not in machine_profiles.STUDIO_BEDS:
        parser.error('Unsupported A2L acceptance plate')
    overrides = {'curr_bed_type': bed, 'enable_support': '1',
                 'support_type': 'normal(auto)', 'support_on_build_plate_only': '1',
                 'sparse_infill_density': '20%', 'sparse_infill_pattern': 'gyroid', 'wall_loops': '3'}
    process.update(overrides)
    core.write_json(candidates['process'], process)
    provenance = sources['process']
    provenance.update(parent_output_sha256=provenance['output_sha256'],
                      output_sha256=core.digest(candidates['process']), acceptance_overrides=overrides)
    core.write_json(candidates['process'].with_suffix('.sources.json'), provenance)
    output = out / 'acceptance.gcode.3mf'
    client = core.config().get('slicer_path', str(SOURCE / 'deploy/linux/slicer-client'))
    command = [client, '--load-settings', ';'.join(str(candidates[x]) for x in ('machine', 'process')),
               '--load-filaments', str(candidates['filament']), '--rotate', '90', '--arrange', '1',
               '--slice', '1', '--export-3mf', str(output), str(model)]
    record = {'scope': 'Offline slicing acceptance only; no printer, AMS, external feeding or dispatch validated',
              'status': 'prepared', 'created_at': core.now(), 'command': command, 'profiles': sources,
              'model_sha256': core.digest(model), 'source_dimensions_mm': original_dimensions,
              'expected_dimensions_mm': [original_dimensions[1], original_dimensions[0], original_dimensions[2]],
              'requested': {'rotation_z_degrees': 90, **overrides},
              'engine_sha256': os.environ.get('PRINTLAB_SLICER_ENGINE_SHA256'),
              'actual_print_sent': False}
    core.write_json(out / 'acceptance.json', record)
    if args.prepare_only:
        print(json.dumps({'status': 'prepared', 'evidence': str(out / 'acceptance.json')}))
        return 0
    try:
        run = subprocess.run(command, capture_output=True, text=True, timeout=900)
        (out / 'slicing.log').write_text(run.stdout + '\n' + run.stderr)
        if run.returncode:
            raise RuntimeError('Official slicer failed; inspect slicing.log')
        core.validate_3mf(output)
        metadata = core.slice_metadata(output)
        with zipfile.ZipFile(output) as archive:
            settings = json.loads(archive.read('Metadata/project_settings.config'))
            actual_dimensions = archive_dimensions(archive)
            gcode = archive.read('Metadata/plate_1.gcode').decode('utf-8', errors='replace')
            features = sorted(set(re.findall(r'^;\s*(?:FEATURE|TYPE):\s*([^\r\n]+)', gcode, re.M)))
        actual = {key: settings.get(key) for key in overrides}
        errors = []
        for key, expected in overrides.items():
            value = actual[key]
            if isinstance(value, list) and len(value) == 1:
                value = value[0]
            if str(value) != expected:
                errors.append(f'{key}: expected {expected!r}, got {value!r}')
        if machine_profiles.model_id(metadata['sliced_printer_model']) != 'A2L':
            errors.append('Sliced printer model differs from A2L')
        if metadata['sliced_filament_types'] != json.loads(candidates['filament'].read_text())['filament_type']:
            errors.append('Sliced material differs from the selected filament profile')
        if any(abs(a - b) > 0.02 for a, b in zip(actual_dimensions, record['expected_dimensions_mm'])):
            errors.append('Exported geometry does not preserve the requested 90-degree Z rotation')
        try:
            startup_audit = slicer_guard.inspect_archive(output)
        except Exception as exc:
            startup_audit = {'ok': False, 'error': str(exc), 'scope': 'Existing guard could not validate this A2L slice'}
        if args.inspect:
            from printlab import inspection
            if not startup_audit.get('ok'):
                errors.append('Startup audit failed')
            checked = inspection.inspect(out, {'artifact': output.name, 'artifact_sha256': core.digest(output), 'plate': 1})
            record['independent_inspection'] = checked
        record.update(status='passed' if not errors else 'failed', output_sha256=core.digest(output),
                      slice_metadata=metadata, actual_settings=actual, actual_dimensions_mm=actual_dimensions,
                      gcode_features=features, support_paths_present=any('support' in f.lower() for f in features),
                      startup_audit=startup_audit, errors=errors,
                      dispatch_eligible=False, completed_at=core.now())
        core.write_json(out / 'acceptance.json', record)
        print(json.dumps({'status': record['status'], 'evidence': str(out / 'acceptance.json'), 'errors': errors}))
        return 1 if errors else 0
    except Exception as exc:
        record.update(status='failed', error=str(exc), completed_at=core.now())
        core.write_json(out / 'acceptance.json', record)
        print(json.dumps({'status': 'failed', 'evidence': str(out / 'acceptance.json'), 'error': str(exc)}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
